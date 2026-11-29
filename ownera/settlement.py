"""Owner-attested receipt ledger for accepted OWNERA orders.

This ledger records what an owner says was received. It does not independently
verify bank transfers, payment-provider events, invoices, or on-chain transfers.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID, uuid4

from ownera.event_store import SQLiteEventStore
from ownera.near_settlement import NearNep141SettlementVerifier


class SettlementError(RuntimeError):
    """Base error for receipt-ledger operations."""


class ReceiptConflict(SettlementError):
    """An idempotency key or order terms conflict with an existing record."""


class ReceiptLimitExceeded(SettlementError):
    """Recorded receipts would exceed the accepted order amount."""


class SettlementIntegrityError(SettlementError):
    """Receipt rows do not match their append-only event evidence."""


@dataclass(frozen=True)
class ReceiptRecord:
    receipt_id: UUID
    order_id: UUID
    accepted_amount: Decimal
    amount: Decimal
    currency: str
    payment_reference: str
    evidence_sha256: str
    recorded_by: str
    recorded_at: datetime
    idempotency_key: str
    verification_level: str = "OWNER_ATTESTED"


@dataclass(frozen=True)
class VerifiedNearReceipt:
    receipt_id: UUID
    order_id: UUID
    accepted_amount: Decimal
    amount: Decimal
    currency: str
    transaction_hash: str
    token_contract: str
    sender_account_id: str
    recipient_account_id: str
    amount_atomic: str
    token_decimals: int
    evidence_sha256: str
    recorded_by: str
    recorded_at: datetime
    idempotency_key: str
    verification_level: str = "NEAR_RPC_VERIFIED"


class SQLiteSettlementLedger:
    """Append-only SQLite ledger for owner-attested incoming receipts."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        if self.database_path == ":memory:":
            raise ValueError("settlement ledger requires a file-backed database")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self.event_store = SQLiteEventStore(database_path)
        connection = self._connect()
        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS settlement_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    accepted_amount TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    payment_reference TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    recorded_by TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    verification_level TEXT NOT NULL
                        CHECK(verification_level = 'OWNER_ATTESTED')
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_settlement_receipts_order
                ON settlement_receipts(order_id, recorded_at)
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS verified_near_payouts (
                    receipt_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    accepted_amount TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    transaction_hash TEXT NOT NULL UNIQUE,
                    token_contract TEXT NOT NULL,
                    sender_account_id TEXT NOT NULL,
                    recipient_account_id TEXT NOT NULL,
                    amount_atomic TEXT NOT NULL,
                    token_decimals INTEGER NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    recorded_by TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    verification_level TEXT NOT NULL
                        CHECK(verification_level = 'NEAR_RPC_VERIFIED')
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_verified_near_payouts_order
                ON verified_near_payouts(order_id, recorded_at)
            """)
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path, timeout=10, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    def _record_receipt(
        self,
        *,
        order_id: UUID,
        accepted_amount: Decimal,
        amount: Decimal,
        currency: str,
        payment_reference: str,
        evidence_sha256: str,
        recorded_by: str,
        idempotency_key: str,
        recorded_at: datetime | None = None,
    ) -> ReceiptRecord:
        accepted = self._money(accepted_amount, "accepted_amount")
        received = self._money(amount, "amount")
        normalized_currency = currency.upper()
        if accepted <= 0 or received <= 0:
            raise ValueError("accepted_amount and amount must be positive")
        if len(normalized_currency) != 3 or not normalized_currency.isalpha():
            raise ValueError("currency must be a three-letter code")
        if not payment_reference.strip() or not recorded_by.strip():
            raise ValueError("payment_reference and recorded_by are required")
        if not re.fullmatch(r"[0-9a-f]{64}", evidence_sha256):
            raise ValueError("evidence_sha256 must be a lowercase SHA-256 digest")
        if not idempotency_key.strip():
            raise ValueError("idempotency_key is required")
        timestamp = recorded_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("recorded_at must be timezone-aware")
        timestamp_text = timestamp.astimezone(timezone.utc).isoformat()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM verified_near_payouts WHERE order_id = ?",
                (str(order_id),),
            ).fetchone():
                raise ReceiptConflict("cannot mix owner-attested and NEAR-verified receipts for one order")
            existing = connection.execute(
                "SELECT * FROM settlement_receipts WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                candidate = (
                    str(order_id), str(accepted), str(received), normalized_currency,
                    payment_reference, evidence_sha256, recorded_by,
                )
                stored = (
                    existing["order_id"], existing["accepted_amount"],
                    existing["amount"], existing["currency"],
                    existing["payment_reference"], existing["evidence_sha256"],
                    existing["recorded_by"],
                )
                if candidate != stored:
                    raise ReceiptConflict("idempotency key reused with different receipt data")
                connection.commit()
                return self._to_record(existing)

            prior = connection.execute(
                """SELECT accepted_amount, currency, amount
                   FROM settlement_receipts WHERE order_id = ?""",
                (str(order_id),),
            ).fetchall()
            if prior and any(
                row["accepted_amount"] != str(accepted)
                or row["currency"] != normalized_currency
                for row in prior
            ):
                raise ReceiptConflict("accepted order amount or currency changed")
            total = sum((Decimal(row["amount"]) for row in prior), Decimal("0"))
            if total + received > accepted:
                raise ReceiptLimitExceeded(
                    "cumulative receipts cannot exceed the accepted order amount"
                )

            receipt_id = uuid4()
            event_version = len(
                self.event_store.load("settlement_receipts", str(order_id))
            )
            self.event_store.append_in_transaction(
                connection,
                aggregate_type="settlement_receipts",
                aggregate_id=str(order_id),
                event_type="ReceiptOwnerAttested",
                payload={
                    "receipt_id": str(receipt_id),
                    "amount": str(received),
                    "accepted_amount": str(accepted),
                    "currency": normalized_currency,
                    "payment_reference": payment_reference,
                    "evidence_sha256": evidence_sha256,
                    "recorded_by": recorded_by,
                    "verification_level": "OWNER_ATTESTED",
                },
                expected_version=event_version,
                idempotency_key=f"receipt:{idempotency_key}",
                occurred_at=timestamp,
            )
            connection.execute(
                """INSERT INTO settlement_receipts (
                    receipt_id, order_id, accepted_amount, amount, currency,
                    payment_reference, evidence_sha256, recorded_by, recorded_at,
                    idempotency_key, verification_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OWNER_ATTESTED')""",
                (
                    str(receipt_id), str(order_id), str(accepted), str(received),
                    normalized_currency, payment_reference, evidence_sha256,
                    recorded_by, timestamp_text, idempotency_key,
                ),
            )
            connection.commit()
            return ReceiptRecord(
                receipt_id=receipt_id, order_id=order_id,
                accepted_amount=accepted, amount=received,
                currency=normalized_currency, payment_reference=payment_reference,
                evidence_sha256=evidence_sha256, recorded_by=recorded_by,
                recorded_at=datetime.fromisoformat(timestamp_text),
                idempotency_key=idempotency_key,
            )
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def record_near_payout(
        self,
        *,
        verifier: NearNep141SettlementVerifier,
        order_id: UUID,
        accepted_amount: Decimal,
        currency: str,
        transaction_hash: str,
        signer_account_id: str,
        token_contract: str,
        recipient_account_id: str,
        expected_amount_atomic: str,
        token_decimals: int,
        recorded_by: str,
        idempotency_key: str,
        expected_sender_account_id: str | None = None,
        recorded_at: datetime | None = None,
    ) -> VerifiedNearReceipt:
        """Verify and persist a NEP-141 payout without owner-attested metadata."""
        if not isinstance(verifier, NearNep141SettlementVerifier):
            raise TypeError("verifier must be a NearNep141SettlementVerifier")
        accepted = self._money(accepted_amount, "accepted_amount")
        normalized_currency = currency.upper()
        if accepted <= 0:
            raise ValueError("accepted_amount must be positive")
        if not re.fullmatch(r"[A-Z0-9]{2,12}", normalized_currency):
            raise ValueError("currency must be a 2-12 character token symbol")
        if isinstance(token_decimals, bool) or not isinstance(token_decimals, int) or not 0 <= token_decimals <= 24:
            raise ValueError("token_decimals must be an integer from 0 to 24")
        if not recorded_by.strip() or not idempotency_key.strip():
            raise ValueError("recorded_by and idempotency_key are required")

        verified = verifier.verify_payout(
            transaction_hash=transaction_hash,
            signer_account_id=signer_account_id,
            token_contract=token_contract,
            recipient_account_id=recipient_account_id,
            expected_amount_atomic=expected_amount_atomic,
            expected_sender_account_id=expected_sender_account_id,
        )
        amount = Decimal(verified.amount_atomic) / (Decimal(10) ** token_decimals)
        if amount <= 0:
            raise ValueError("verified payout amount must be positive")
        timestamp = recorded_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("recorded_at must be timezone-aware")
        timestamp_text = timestamp.astimezone(timezone.utc).isoformat()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM verified_near_payouts WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            candidate = (
                str(order_id), str(accepted), str(amount), normalized_currency,
                verified.transaction_hash, verified.token_contract,
                verified.sender_account_id, verified.recipient_account_id,
                verified.amount_atomic, token_decimals, verified.rpc_response_sha256,
                recorded_by,
            )
            if existing is not None:
                stored = (
                    existing["order_id"], existing["accepted_amount"],
                    existing["amount"], existing["currency"],
                    existing["transaction_hash"], existing["token_contract"],
                    existing["sender_account_id"], existing["recipient_account_id"],
                    existing["amount_atomic"], existing["token_decimals"],
                    existing["evidence_sha256"], existing["recorded_by"],
                )
                if candidate != stored:
                    raise ReceiptConflict("idempotency key reused with different verified payout data")
                connection.commit()
                return self._to_verified_record(existing)

            if connection.execute(
                "SELECT 1 FROM verified_near_payouts WHERE transaction_hash = ?",
                (verified.transaction_hash,),
            ).fetchone():
                raise ReceiptConflict("NEAR transaction hash has already been recorded")
            if connection.execute(
                "SELECT 1 FROM settlement_receipts WHERE order_id = ?",
                (str(order_id),),
            ).fetchone():
                raise ReceiptConflict("cannot mix owner-attested and NEAR-verified receipts for one order")

            prior = connection.execute(
                "SELECT accepted_amount, currency, amount FROM verified_near_payouts WHERE order_id = ?",
                (str(order_id),),
            ).fetchall()
            if prior and any(
                row["accepted_amount"] != str(accepted)
                or row["currency"] != normalized_currency
                for row in prior
            ):
                raise ReceiptConflict("accepted order amount or currency changed")
            total = sum((Decimal(row["amount"]) for row in prior), Decimal("0"))
            if total + amount > accepted:
                raise ReceiptLimitExceeded(
                    "cumulative verified payouts cannot exceed the accepted order amount"
                )

            receipt_id = uuid4()
            event_version = len(
                self.event_store.load("verified_near_payouts", str(order_id))
            )
            payload = {
                "receipt_id": str(receipt_id),
                "accepted_amount": str(accepted),
                "amount": str(amount),
                "currency": normalized_currency,
                "transaction_hash": verified.transaction_hash,
                "token_contract": verified.token_contract,
                "sender_account_id": verified.sender_account_id,
                "recipient_account_id": verified.recipient_account_id,
                "amount_atomic": verified.amount_atomic,
                "token_decimals": token_decimals,
                "evidence_sha256": verified.rpc_response_sha256,
                "recorded_by": recorded_by,
                "verification_level": "NEAR_RPC_VERIFIED",
            }
            self.event_store.append_in_transaction(
                connection,
                aggregate_type="verified_near_payouts",
                aggregate_id=str(order_id),
                event_type="NearPayoutRpcVerified",
                payload=payload,
                expected_version=event_version,
                idempotency_key=f"near-payout:{idempotency_key}",
                occurred_at=timestamp,
            )
            connection.execute(
                """INSERT INTO verified_near_payouts (
                    receipt_id, order_id, accepted_amount, amount, currency,
                    transaction_hash, token_contract, sender_account_id,
                    recipient_account_id, amount_atomic, token_decimals,
                    evidence_sha256, recorded_by, recorded_at, idempotency_key,
                    verification_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEAR_RPC_VERIFIED')""",
                (
                    str(receipt_id), str(order_id), str(accepted), str(amount),
                    normalized_currency, verified.transaction_hash,
                    verified.token_contract, verified.sender_account_id,
                    verified.recipient_account_id, verified.amount_atomic,
                    token_decimals, verified.rpc_response_sha256, recorded_by,
                    timestamp_text, idempotency_key,
                ),
            )
            connection.commit()
            return VerifiedNearReceipt(
                receipt_id=receipt_id,
                order_id=order_id,
                accepted_amount=accepted,
                amount=amount,
                currency=normalized_currency,
                transaction_hash=verified.transaction_hash,
                token_contract=verified.token_contract,
                sender_account_id=verified.sender_account_id,
                recipient_account_id=verified.recipient_account_id,
                amount_atomic=verified.amount_atomic,
                token_decimals=token_decimals,
                evidence_sha256=verified.rpc_response_sha256,
                recorded_by=recorded_by,
                recorded_at=datetime.fromisoformat(timestamp_text),
                idempotency_key=idempotency_key,
            )
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list_verified_near_payouts(
        self, order_id: UUID
    ) -> tuple[VerifiedNearReceipt, ...]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """SELECT * FROM verified_near_payouts
                   WHERE order_id = ? ORDER BY recorded_at, receipt_id""",
                (str(order_id),),
            ).fetchall()
        finally:
            connection.close()
        return tuple(self._to_verified_record(row) for row in rows)

    def total_verified_near_payouts(self, order_id: UUID) -> Decimal:
        return sum(
            (record.amount for record in self.list_verified_near_payouts(order_id)),
            Decimal("0"),
        )

    def total_received(self, order_id: UUID) -> Decimal:
        owner_records = self.list_for_order(order_id)
        verified_records = self.list_verified_near_payouts(order_id)
        if owner_records and verified_records:
            raise SettlementIntegrityError(
                "owner-attested and NEAR-verified receipts cannot be mixed for one order"
            )
        return (
            self.total_owner_attested(order_id)
            if owner_records
            else self.total_verified_near_payouts(order_id)
        )

    def list_for_order(self, order_id: UUID) -> tuple[ReceiptRecord, ...]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """SELECT * FROM settlement_receipts
                   WHERE order_id = ? ORDER BY recorded_at, receipt_id""",
                (str(order_id),),
            ).fetchall()
        finally:
            connection.close()
        return tuple(self._to_record(row) for row in rows)

    def total_owner_attested(self, order_id: UUID) -> Decimal:
        return sum(
            (record.amount for record in self.list_for_order(order_id)),
            Decimal("0"),
        )

    def verify(self, order_id: UUID) -> bool:
        aggregate_id = str(order_id)
        self.event_store.verify("settlement_receipts", aggregate_id)
        records = self.list_for_order(order_id)
        events = self.event_store.load("settlement_receipts", aggregate_id)
        if len(records) != len(events):
            raise SettlementIntegrityError("receipt rows and event history differ in length")
        by_id = {str(record.receipt_id): record for record in records}
        if len(by_id) != len(records):
            raise SettlementIntegrityError("duplicate receipt identifiers")
        for event in events:
            payload = event.payload
            record = by_id.get(payload.get("receipt_id"))
            if record is None:
                raise SettlementIntegrityError("event references a missing receipt row")
            expected = {
                "amount": str(record.amount),
                "accepted_amount": str(record.accepted_amount),
                "currency": record.currency,
                "payment_reference": record.payment_reference,
                "evidence_sha256": record.evidence_sha256,
                "recorded_by": record.recorded_by,
                "verification_level": record.verification_level,
            }
            if any(payload.get(key) != value for key, value in expected.items()):
                raise SettlementIntegrityError("receipt row differs from event evidence")
        self._verify_near_payouts(order_id)
        return True

    def _verify_near_payouts(self, order_id: UUID) -> bool:
        aggregate_id = str(order_id)
        records = self.list_verified_near_payouts(order_id)
        events = self.event_store.load("verified_near_payouts", aggregate_id)
        if not records and not events:
            return True
        self.event_store.verify("verified_near_payouts", aggregate_id)
        if len(records) != len(events):
            raise SettlementIntegrityError("verified payout rows and event history differ in length")
        by_id = {str(record.receipt_id): record for record in records}
        if len(by_id) != len(records):
            raise SettlementIntegrityError("duplicate verified payout identifiers")
        for event in events:
            payload = event.payload
            record = by_id.get(payload.get("receipt_id"))
            if record is None:
                raise SettlementIntegrityError("verified payout event references a missing row")
            expected = {
                "accepted_amount": str(record.accepted_amount),
                "amount": str(record.amount),
                "currency": record.currency,
                "transaction_hash": record.transaction_hash,
                "token_contract": record.token_contract,
                "sender_account_id": record.sender_account_id,
                "recipient_account_id": record.recipient_account_id,
                "amount_atomic": record.amount_atomic,
                "token_decimals": record.token_decimals,
                "evidence_sha256": record.evidence_sha256,
                "recorded_by": record.recorded_by,
                "verification_level": record.verification_level,
            }
            if any(payload.get(key) != value for key, value in expected.items()):
                raise SettlementIntegrityError("verified payout row differs from event evidence")
        return True

    @staticmethod
    def _money(value: Decimal, name: str) -> Decimal:
        if isinstance(value, (float, bool)):
            raise TypeError(f"{name} must not use float or boolean values")
        try:
            amount = Decimal(value)
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a valid decimal amount") from exc
        if not amount.is_finite():
            raise ValueError(f"{name} must be finite")
        return amount

    @staticmethod
    def _to_verified_record(row: sqlite3.Row) -> VerifiedNearReceipt:
        return VerifiedNearReceipt(
            receipt_id=UUID(row["receipt_id"]),
            order_id=UUID(row["order_id"]),
            accepted_amount=Decimal(row["accepted_amount"]),
            amount=Decimal(row["amount"]),
            currency=row["currency"],
            transaction_hash=row["transaction_hash"],
            token_contract=row["token_contract"],
            sender_account_id=row["sender_account_id"],
            recipient_account_id=row["recipient_account_id"],
            amount_atomic=row["amount_atomic"],
            token_decimals=row["token_decimals"],
            evidence_sha256=row["evidence_sha256"],
            recorded_by=row["recorded_by"],
            recorded_at=datetime.fromisoformat(row["recorded_at"]),
            idempotency_key=row["idempotency_key"],
            verification_level=row["verification_level"],
        )

    @staticmethod
    def _to_record(row: sqlite3.Row) -> ReceiptRecord:
        return ReceiptRecord(
            receipt_id=UUID(row["receipt_id"]),
            order_id=UUID(row["order_id"]),
            accepted_amount=Decimal(row["accepted_amount"]),
            amount=Decimal(row["amount"]),
            currency=row["currency"],
            payment_reference=row["payment_reference"],
            evidence_sha256=row["evidence_sha256"],
            recorded_by=row["recorded_by"],
            recorded_at=datetime.fromisoformat(row["recorded_at"]),
            idempotency_key=row["idempotency_key"],
            verification_level=row["verification_level"],
        )

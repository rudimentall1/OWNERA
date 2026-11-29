import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from ownera.near_settlement import NearNep141SettlementVerifier
from ownera.owner_control import AuthenticatedPrincipal, OwnerControlError
from ownera.settlement import (
    ReceiptConflict,
    ReceiptLimitExceeded,
    SQLiteSettlementLedger,
)
from ownera.settlement_control import OwnerSettlementControl

SIGNER = "marketplace.near"
TOKEN = "usdc.near"
SENDER = "treasury.near"
RECIPIENT = "ownera.near"


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def _verifier(transaction_hash, amount_atomic):
    log = "EVENT_JSON:" + json.dumps({
        "standard": "nep141",
        "version": "1.0.0",
        "event": "ft_transfer",
        "data": [{
            "old_owner_id": SENDER,
            "new_owner_id": RECIPIENT,
            "amount": amount_atomic,
        }],
    })
    response = {
        "jsonrpc": "2.0",
        "id": "1",
        "result": {
            "transaction": {"hash": transaction_hash, "signer_id": SIGNER},
            "status": {"SuccessValue": ""},
            "receipts_outcome": [{
                "id": "receipt-" + transaction_hash[:6],
                "block_hash": "block-1",
                "outcome": {
                    "executor_id": TOKEN,
                    "status": {"SuccessValue": ""},
                    "logs": [log],
                },
            }],
        },
    }

    def opener(request, timeout):
        assert request.get_method() == "POST"
        return _Response(response)

    return NearNep141SettlementVerifier(opener=opener)


def _record(ledger, *, order_id, transaction_hash, amount_atomic, accepted="10", key="near-1"):
    return ledger.record_near_payout(
        verifier=_verifier(transaction_hash, amount_atomic),
        order_id=order_id,
        accepted_amount=Decimal(accepted),
        currency="USDC",
        transaction_hash=transaction_hash,
        signer_account_id=SIGNER,
        token_contract=TOKEN,
        recipient_account_id=RECIPIENT,
        expected_amount_atomic=amount_atomic,
        token_decimals=6,
        expected_sender_account_id=SENDER,
        recorded_by="settlement-worker",
        idempotency_key=key,
    )


def test_verified_near_payout_is_persisted_and_reconciled(tmp_path):
    database = tmp_path / "ownera.sqlite3"
    order_id = uuid4()
    ledger = SQLiteSettlementLedger(database)
    tx = "1" * 44
    receipt = _record(
        ledger, order_id=order_id, transaction_hash=tx, amount_atomic="9500000"
    )
    reopened = SQLiteSettlementLedger(database)

    assert receipt.verification_level == "NEAR_RPC_VERIFIED"
    assert receipt.amount == Decimal("9.5")
    assert receipt.amount_atomic == "9500000"
    assert reopened.list_verified_near_payouts(order_id) == (receipt,)
    assert reopened.total_verified_near_payouts(order_id) == Decimal("9.5")
    assert reopened.total_received(order_id) == Decimal("9.5")
    assert reopened.verify(order_id) is True


def test_verified_near_payout_retry_is_idempotent(tmp_path):
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    order_id = uuid4()
    kwargs = {"order_id": order_id, "transaction_hash": "2" * 44, "amount_atomic": "5000000"}
    first = _record(ledger, **kwargs)
    retry = _record(ledger, **kwargs)
    assert retry == first
    assert len(ledger.list_verified_near_payouts(order_id)) == 1


def test_partial_verified_payouts_accumulate_without_exceeding_order(tmp_path):
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    order_id = uuid4()
    _record(ledger, order_id=order_id, transaction_hash="3" * 44,
            amount_atomic="4000000", key="near-part-1")
    _record(ledger, order_id=order_id, transaction_hash="4" * 44,
            amount_atomic="5000000", key="near-part-2")
    assert ledger.total_received(order_id) == Decimal("9")


def test_verified_payout_cannot_exceed_accepted_order_amount(tmp_path):
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    with pytest.raises(ReceiptLimitExceeded):
        _record(ledger, order_id=uuid4(), transaction_hash="5" * 44,
                amount_atomic="9500000", accepted="9")


def test_verified_transaction_cannot_be_recorded_for_two_orders(tmp_path):
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    tx = "6" * 44
    _record(ledger, order_id=uuid4(), transaction_hash=tx, amount_atomic="5000000")
    with pytest.raises(ReceiptConflict, match="already been recorded"):
        _record(ledger, order_id=uuid4(), transaction_hash=tx,
                amount_atomic="5000000", key="near-duplicate")


def test_owner_attested_receipts_cannot_be_mixed_with_near_verified_payouts(tmp_path):
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    order_id = uuid4()
    _record(ledger, order_id=order_id, transaction_hash="7" * 44, amount_atomic="5000000")
    with pytest.raises(ReceiptConflict, match="cannot mix"):
        ledger._record_receipt(
            order_id=order_id, accepted_amount=Decimal("10"), amount=Decimal("1"),
            currency="USD", payment_reference="bank-transfer-1",
            evidence_sha256="a" * 64, recorded_by="owner-1",
            idempotency_key="owner-receipt",
        )


class _OrderEvidence:
    def __init__(self, value):
        self.value = value

    def load_order_acceptance_evidence(self, order_id):
        return self.value


class _Authenticator:
    def authenticate(self, credential):
        if credential != "owner-token":
            raise ValueError("invalid credential")
        now = datetime.now(timezone.utc)
        return AuthenticatedPrincipal(
            issuer="https://identity.example.test",
            subject="owner-1",
            roles=frozenset({"owner:settlement"}),
            authenticated_at=now - timedelta(seconds=1),
            expires_at=now + timedelta(minutes=5),
            authentication_method="webauthn",
            session_id="settlement-session",
        )


def test_owner_control_records_near_payout_only_from_accepted_order_terms(tmp_path):
    order_id = uuid4()
    evidence = {
        "order_id": str(order_id),
        "accepted_amount": "10",
        "currency": "USDC",
        "payout": {
            "rail": "NEP141",
            "signer_account_id": SIGNER,
            "token_contract": TOKEN,
            "recipient_account_id": RECIPIENT,
            "expected_amount_atomic": "9500000",
            "token_decimals": 6,
            "currency": "USDC",
            "accepted_amount": "9.5",
            "sender_account_id": SENDER,
        },
    }
    ledger = SQLiteSettlementLedger(tmp_path / "ownera.sqlite3")
    control = OwnerSettlementControl(ledger, _OrderEvidence(evidence), _Authenticator())
    tx = "8" * 44
    receipt = control.record_near_payout(
        "owner-token",
        verifier=_verifier(tx, "9500000"),
        order_id=order_id,
        transaction_hash=tx,
        signer_account_id=SIGNER,
        token_contract=TOKEN,
        recipient_account_id=RECIPIENT,
        expected_amount_atomic="9500000",
        token_decimals=6,
        idempotency_key="owner-near-verified-1",
    )
    assert receipt.recorded_by == "owner-1"
    assert receipt.verification_level == "NEAR_RPC_VERIFIED"
    assert ledger.total_received(order_id) == Decimal("9.5")


def test_owner_control_rejects_near_payout_without_canonical_rail_terms(tmp_path):
    order_id = uuid4()
    evidence = {"order_id": str(order_id), "accepted_amount": "10", "currency": "USDC"}
    control = OwnerSettlementControl(
        SQLiteSettlementLedger(tmp_path / "ownera.sqlite3"),
        _OrderEvidence(evidence),
        _Authenticator(),
    )
    tx = "9" * 44
    with pytest.raises(OwnerControlError, match="canonical accepted-order payout evidence"):
        control.record_near_payout(
            "owner-token",
            verifier=_verifier(tx, "9500000"),
            order_id=order_id,
            transaction_hash=tx,
            signer_account_id=SIGNER,
            token_contract=TOKEN,
            recipient_account_id=RECIPIENT,
            expected_amount_atomic="9500000",
            token_decimals=6,
            idempotency_key="owner-near-missing-terms",
        )

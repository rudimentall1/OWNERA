"""Authenticated owner boundary for recording settlement receipts."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from .owner_control import AuthenticatedPrincipal, CredentialAuthenticator, OwnerControlError
from ownera.near_settlement import NearNep141SettlementVerifier

from .settlement import ReceiptRecord, SQLiteSettlementLedger, VerifiedNearReceipt


class AcceptedOrderEvidenceSource(Protocol):
    """Trusted source that verifies persisted order-acceptance evidence."""

    def load_order_acceptance_evidence(self, order_id: UUID) -> dict:
        ...


class OwnerSettlementControl:
    """Require an authenticated owner before recording receipt attestations."""

    REQUIRED_ROLE = "owner:settlement"

    def __init__(
        self,
        ledger: SQLiteSettlementLedger,
        order_evidence: AcceptedOrderEvidenceSource,
        authenticator: CredentialAuthenticator,
    ) -> None:
        self._ledger = ledger
        self._order_evidence = order_evidence
        self._authenticator = authenticator

    def _owner(self, credential: str) -> AuthenticatedPrincipal:
        if not isinstance(credential, str) or not credential.strip():
            raise OwnerControlError("owner credential is required")
        try:
            principal = self._authenticator.authenticate(credential)
        except Exception as exc:
            raise OwnerControlError("owner authentication failed") from exc

        if not isinstance(principal, AuthenticatedPrincipal):
            raise OwnerControlError("authenticator returned an invalid principal")
        now = datetime.now(timezone.utc)
        if (
            not principal.issuer.strip()
            or not principal.subject.strip()
            or not principal.session_id.strip()
            or not principal.authentication_method.strip()
            or principal.expires_at.tzinfo is None
            or principal.expires_at <= now
            or principal.authenticated_at.tzinfo is None
            or principal.authenticated_at > now
        ):
            raise OwnerControlError("authenticated principal is invalid or expired")
        if self.REQUIRED_ROLE not in principal.roles:
            raise OwnerControlError("owner settlement permission required")
        return principal

    def record_near_payout(
        self,
        credential: str,
        *,
        verifier: NearNep141SettlementVerifier,
        order_id: UUID,
        transaction_hash: str,
        signer_account_id: str,
        token_contract: str,
        recipient_account_id: str,
        expected_amount_atomic: str,
        token_decimals: int,
        idempotency_key: str,
    ) -> VerifiedNearReceipt:
        """Record a payout only against payout terms in accepted-order evidence."""
        owner = self._owner(credential)
        try:
            evidence = self._order_evidence.load_order_acceptance_evidence(order_id)
            if evidence.get("order_id") != str(order_id):
                raise ValueError("order evidence does not match requested order")
            payout = evidence.get("payout")
            if not isinstance(payout, dict) or payout.get("rail") != "NEP141":
                raise ValueError("accepted order does not specify a NEP-141 payout rail")
            expected = {
                "signer_account_id": signer_account_id,
                "token_contract": token_contract,
                "recipient_account_id": recipient_account_id,
                "expected_amount_atomic": expected_amount_atomic,
                "token_decimals": token_decimals,
            }
            if any(payout.get(key) != value for key, value in expected.items()):
                raise ValueError("payout details do not match accepted-order terms")
            currency = payout.get("currency")
            accepted_amount = Decimal(evidence["accepted_amount"])
            expected_sender = payout.get("sender_account_id")
            if expected_sender is not None and not isinstance(expected_sender, str):
                raise ValueError("accepted payout sender is invalid")
            if not isinstance(currency, str) or not currency.strip():
                raise ValueError("accepted payout currency is missing")
        except Exception as exc:
            raise OwnerControlError(
                "canonical accepted-order payout evidence is unavailable or invalid"
            ) from exc
        return self._ledger.record_near_payout(
            verifier=verifier,
            order_id=order_id,
            accepted_amount=accepted_amount,
            currency=currency,
            transaction_hash=transaction_hash,
            signer_account_id=signer_account_id,
            token_contract=token_contract,
            recipient_account_id=recipient_account_id,
            expected_amount_atomic=expected_amount_atomic,
            token_decimals=token_decimals,
            expected_sender_account_id=expected_sender,
            recorded_by=owner.subject,
            idempotency_key=idempotency_key,
        )

    def record_receipt(
        self,
        credential: str,
        *,
        order_id: UUID,
        amount: Decimal,
        payment_reference: str,
        evidence_sha256: str,
        idempotency_key: str,
    ) -> ReceiptRecord:
        owner = self._owner(credential)
        try:
            evidence = self._order_evidence.load_order_acceptance_evidence(order_id)
            if evidence.get("order_id") != str(order_id):
                raise ValueError("order evidence does not match requested order")
            accepted_amount = Decimal(evidence["accepted_amount"])
            currency = str(evidence["currency"]).upper()
        except Exception as exc:
            raise OwnerControlError(
                "canonical accepted-order evidence is unavailable or invalid"
            ) from exc
        return self._ledger._record_receipt(
            order_id=order_id,
            accepted_amount=accepted_amount,
            amount=amount,
            currency=currency,
            payment_reference=payment_reference,
            evidence_sha256=evidence_sha256,
            recorded_by=owner.subject,
            idempotency_key=idempotency_key,
        )

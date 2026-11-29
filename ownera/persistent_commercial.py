"""Automatic durable persistence facade for OWNERA commercial transitions."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from ownera.commercial import (
    CommercialAssessment,
    CommercialEngine,
    CommercialEvidenceGate,
    CommercialOpportunity,
    ProposalDraft,
    QualificationResult,
)
from ownera.commercial_gate import ExecutionReadinessError
from ownera.commercial_repository import SQLiteCommercialRepository
from ownera.execution_readiness import ExecutionPlan, check_execution_readiness
from ownera.plan_binding import PlanBindingError, require_same_plan


class PersistentCommercialEngine:
    """Persists each successful commercial transition as a versioned snapshot."""

    def __init__(
        self,
        database_path: str,
        evidence_gate: CommercialEvidenceGate | None = None,
    ) -> None:
        self.repository = SQLiteCommercialRepository(database_path)
        self._evidence_gate = evidence_gate
        snapshot = self.repository.load()
        self._engine = snapshot.engine if snapshot else CommercialEngine()
        self._engine.set_evidence_gate(self._evidence_gate)
        self._version = snapshot.version if snapshot else 0
        self.repository.event_store.verify("commercial_pipeline", "primary")
        self._event_version = len(
            self.repository.event_store.load("commercial_pipeline", "primary")
        )

    @property
    def version(self) -> int:
        return self._version

    @property
    def opportunities(self) -> tuple[CommercialOpportunity, ...]:
        return self._engine.opportunities

    @property
    def proposals(self) -> tuple[ProposalDraft, ...]:
        return self._engine.proposals

    def refresh(self) -> None:
        snapshot = self.repository.load()
        self._engine = snapshot.engine if snapshot else CommercialEngine()
        self._engine.set_evidence_gate(self._evidence_gate)
        self._version = snapshot.version if snapshot else 0
        self._event_version = len(
            self.repository.event_store.load("commercial_pipeline", "primary")
        )

    def _execute(self, operation, *, event_type: str, aggregate_id: str, payload: dict):
        try:
            result = operation()
            canonical = json.dumps(
                payload, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False, allow_nan=False,
            )
            key_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            self._version, event = self.repository.save_with_event(
                self._engine,
                expected_version=self._version,
                expected_event_version=self._event_version,
                event_type=event_type,
                aggregate_id=aggregate_id,
                payload=payload,
                idempotency_key=f"{event_type}:{aggregate_id}:{key_digest}",
            )
            self._event_version = event.version
            return result
        except Exception:
            self.refresh()
            raise

    def add_opportunity(self, opportunity: CommercialOpportunity) -> None:
        self._execute(
            lambda: self._engine.add_opportunity(opportunity),
            event_type="OpportunityDiscovered",
            aggregate_id="primary",
            payload={
                "opportunity_id": str(opportunity.opportunity_id),
                "title": opportunity.title,
                "source_name": opportunity.source_name,
                "source_url": opportunity.source_url,
                "budget_min": str(opportunity.budget_min),
                "budget_max": str(opportunity.budget_max),
                "currency": opportunity.currency,
                "evidence_refs": list(opportunity.evidence_refs),
            },
        )

    def assess(
        self, assessment: CommercialAssessment, *, now: datetime | None = None
    ) -> QualificationResult:
        payload = {
            "opportunity_id": str(assessment.opportunity_id),
            "estimated_delivery_cost": str(assessment.estimated_delivery_cost),
            "platform_fee_rate": str(assessment.platform_fee_rate),
            "contingency_rate": str(assessment.contingency_rate),
            "win_probability": str(assessment.win_probability),
            "minimum_net_margin": str(assessment.minimum_net_margin),
            "terms_reviewed": assessment.terms_reviewed,
            "eligibility_confirmed": assessment.eligibility_confirmed,
        }

        def assess_and_record_outcome() -> QualificationResult:
            result = self._engine.assess(assessment, now=now)
            payload["qualification_result"] = {
                "status": result.status.value,
                "reasons": list(result.reasons),
                "conservative_revenue": str(result.conservative_revenue),
                "estimated_total_cost": str(result.estimated_total_cost),
                "expected_net_profit": str(result.expected_net_profit),
                "expected_net_margin": str(result.expected_net_margin),
                "risk_adjusted_value": str(result.risk_adjusted_value),
            }
            return result

        return self._execute(
            assess_and_record_outcome,
            event_type="OpportunityAssessed",
            aggregate_id="primary",
            payload=payload,
        )

    def _require_plan_digest(
        self, *, event_type: str, subject_field: str, subject_id: str
    ) -> str:
        events = self.repository.event_store.load("commercial_pipeline", "primary")
        for event in reversed(events):
            if (
                event.event_type == event_type
                and event.payload.get(subject_field) == subject_id
            ):
                digest = event.payload.get("execution_plan_digest")
                if not isinstance(digest, str):
                    raise PlanBindingError(
                        f"{event_type} is not bound to an execution plan"
                    )
                return digest
        raise PlanBindingError(f"no {event_type} record exists for {subject_id}")

    def assess_with_plan(
        self,
        assessment: CommercialAssessment,
        *,
        execution_plan: ExecutionPlan,
        now: datetime | None = None,
    ) -> QualificationResult:
        """Qualify economics only after a concrete execution route is ready."""
        if not isinstance(execution_plan, ExecutionPlan):
            raise TypeError("execution_plan must be an ExecutionPlan")
        opportunity = next(
            (item for item in self._engine.opportunities
             if item.opportunity_id == assessment.opportunity_id),
            None,
        )
        if opportunity is None:
            raise ValueError("unknown opportunity")
        readiness = check_execution_readiness(
            opportunity.required_capabilities, execution_plan
        )
        if not readiness.ready:
            raise ExecutionReadinessError(readiness)

        payload = {
            "opportunity_id": str(assessment.opportunity_id),
            "estimated_delivery_cost": str(assessment.estimated_delivery_cost),
            "platform_fee_rate": str(assessment.platform_fee_rate),
            "contingency_rate": str(assessment.contingency_rate),
            "win_probability": str(assessment.win_probability),
            "minimum_net_margin": str(assessment.minimum_net_margin),
            "terms_reviewed": assessment.terms_reviewed,
            "eligibility_confirmed": assessment.eligibility_confirmed,
            "execution_plan_digest": execution_plan.digest,
        }

        def assess_and_record_outcome() -> QualificationResult:
            result = self._engine.assess(assessment, now=now)
            payload["qualification_result"] = {
                "status": result.status.value,
                "reasons": list(result.reasons),
                "conservative_revenue": str(result.conservative_revenue),
                "estimated_total_cost": str(result.estimated_total_cost),
                "expected_net_profit": str(result.expected_net_profit),
                "expected_net_margin": str(result.expected_net_margin),
                "risk_adjusted_value": str(result.risk_adjusted_value),
            }
            return result

        return self._execute(
            assess_and_record_outcome,
            event_type="OpportunityAssessed",
            aggregate_id="primary",
            payload=payload,
        )

    def draft_proposal_with_plan(
        self, proposal: ProposalDraft, *, execution_plan: ExecutionPlan
    ) -> ProposalDraft:
        """Draft only when evidence and the qualified execution plan match."""
        expected = self._require_plan_digest(
            event_type="OpportunityAssessed",
            subject_field="opportunity_id",
            subject_id=str(proposal.opportunity_id),
        )
        require_same_plan(expected, execution_plan.digest)
        bound_proposal = replace(
            proposal, execution_plan_digest=execution_plan.digest
        )
        return self._execute(
            lambda: self._engine.draft_proposal(bound_proposal),
            event_type="ProposalDrafted",
            aggregate_id="primary",
            payload={
                "proposal_id": str(bound_proposal.proposal_id),
                "opportunity_id": str(bound_proposal.opportunity_id),
                "quote_amount": str(bound_proposal.quote_amount),
                "currency": bound_proposal.currency,
                "scope": bound_proposal.scope,
                "acceptance_criteria": list(bound_proposal.acceptance_criteria),
                "execution_plan_digest": execution_plan.digest,
            },
        )

    def approve_proposal_with_plan(
        self,
        proposal_id: UUID,
        owner_id: str,
        *,
        execution_plan: ExecutionPlan,
        now: datetime | None = None,
    ) -> ProposalDraft:
        """Approve only the exact execution plan persisted with the proposal."""
        expected = self._require_plan_digest(
            event_type="ProposalDrafted",
            subject_field="proposal_id",
            subject_id=str(proposal_id),
        )
        bound_proposal = next(
            (item for item in self._engine.proposals if item.proposal_id == proposal_id),
            None,
        )
        if bound_proposal is None or bound_proposal.execution_plan_digest is None:
            raise PlanBindingError("proposal snapshot is not bound to an execution plan")
        require_same_plan(expected, bound_proposal.execution_plan_digest)
        require_same_plan(expected, execution_plan.digest)
        return self._execute(
            lambda: self._engine.approve_proposal(proposal_id, owner_id, now=now),
            event_type="ProposalOwnerApproved",
            aggregate_id="primary",
            payload={
                "proposal_id": str(proposal_id),
                "owner_id": owner_id,
                "execution_plan_digest": execution_plan.digest,
            },
        )

    def draft_proposal(self, proposal: ProposalDraft) -> ProposalDraft:
        return self._execute(
            lambda: self._engine.draft_proposal(proposal),
            event_type="ProposalDrafted",
            aggregate_id="primary",
            payload={
                "proposal_id": str(proposal.proposal_id),
                "opportunity_id": str(proposal.opportunity_id),
                "quote_amount": str(proposal.quote_amount),
                "currency": proposal.currency,
                "scope": proposal.scope,
                "acceptance_criteria": list(proposal.acceptance_criteria),
            },
        )

    def approve_proposal(
        self, proposal_id: UUID, owner_id: str, *, now: datetime | None = None
    ) -> ProposalDraft:
        return self._execute(
            lambda: self._engine.approve_proposal(proposal_id, owner_id, now=now),
            event_type="ProposalOwnerApproved",
            aggregate_id="primary",
            payload={"proposal_id": str(proposal_id), "owner_id": owner_id},
        )

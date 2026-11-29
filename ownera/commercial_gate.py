"""Commercial qualification facade with deterministic execution readiness.

The legacy commercial engine calculates economics. This facade is the boundary
used by application code before an opportunity may become bid eligible: it
requires an explicit bounded plan, an available permitted route, and matching
worker capabilities. Model output can construct a candidate plan, but cannot
bypass these checks.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from ownera.commercial import CommercialAssessment, QualificationResult
from ownera.execution_readiness import (
    ExecutionPlan,
    ReadinessResult,
    check_execution_readiness,
)


class CommercialAssessmentEngine(Protocol):
    def assess(self, assessment: CommercialAssessment) -> QualificationResult: ...


class ExecutionReadinessError(RuntimeError):
    """The opportunity is not executable through an approved route."""

    def __init__(self, result: ReadinessResult) -> None:
        self.result = result
        super().__init__("execution readiness failed: " + ", ".join(result.reasons))


@dataclass(frozen=True)
class GatedQualification:
    opportunity_id: UUID
    commercial: QualificationResult
    execution: ReadinessResult
    plan_digest: str


class GatedCommercialQualification:
    """Run economic qualification only after execution readiness is proven."""

    def __init__(self, engine: CommercialAssessmentEngine) -> None:
        self.engine = engine

    def assess(
        self,
        assessment: CommercialAssessment,
        *,
        required_capabilities: frozenset[str],
        plan: ExecutionPlan | None,
    ) -> GatedQualification:
        readiness = check_execution_readiness(required_capabilities, plan)
        if not readiness.ready or plan is None:
            raise ExecutionReadinessError(readiness)
        result = self.engine.assess(assessment)
        return GatedQualification(
            opportunity_id=assessment.opportunity_id,
            commercial=result,
            execution=readiness,
            plan_digest=plan.digest,
        )

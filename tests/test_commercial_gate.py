from decimal import Decimal
from uuid import uuid4

import pytest

from ownera.commercial import (
    CommercialAssessment,
    CommercialEngine,
    CommercialOpportunity,
)
from ownera.commercial_gate import ExecutionReadinessError, GatedCommercialQualification
from ownera.execution_readiness import (
    ExecutionPlan,
    ExecutionRoute,
    ReadinessStatus,
    check_execution_readiness,
)


def _plan(**route_overrides):
    route_values = {
        "route_id": "local-worker-route",
        "worker_id": "builder",
        "runtime_id": "sandbox-v1",
        "capabilities": frozenset({"python", "qa"}),
    }
    route_values.update(route_overrides)
    route = ExecutionRoute(**route_values)
    return ExecutionPlan(
        route=route,
        steps=("inspect", "implement", "test"),
        inputs=("repository snapshot",),
        outputs=("patch", "test report"),
        acceptance_criteria=("tests pass",),
        budget_limit="100.00",
    )


def test_readiness_fails_closed_without_plan():
    result = check_execution_readiness({"python"}, None)

    assert result.status is ReadinessStatus.NOT_READY
    assert result.reasons == ("execution_plan_missing",)


def test_readiness_rejects_unavailable_or_unpermitted_route():
    result = check_execution_readiness(
        {"python"}, _plan(available=False, permitted=False)
    )

    assert result.status is ReadinessStatus.NOT_READY
    assert "execution_route_unavailable" in result.reasons
    assert "execution_route_not_permitted" in result.reasons


def test_readiness_rejects_missing_capability():
    result = check_execution_readiness({"python", "security"}, _plan())

    assert result.status is ReadinessStatus.NOT_READY
    assert "execution_capabilities_missing:security" in result.reasons


def test_execution_plan_digest_is_stable_and_changes_with_route():
    first = _plan()
    second = _plan()
    changed = _plan(runtime_id="different-runtime")

    assert len(first.digest) == 64
    assert first.digest == second.digest
    assert first.digest != changed.digest


def test_gated_qualification_never_calls_engine_without_ready_route():
    opportunity = CommercialOpportunity(
        title="Bounded Python task",
        description="Produce a tested patch.",
        source_name="controlled-test",
        source_url="https://example.test/opportunity/1",
        budget_min=Decimal("600"),
        budget_max=Decimal("800"),
        currency="USD",
        required_capabilities=frozenset({"python"}),
        evidence_refs=("https://example.test/opportunity/1",),
    )
    engine = CommercialEngine()
    engine.add_opportunity(opportunity)
    assessment = CommercialAssessment(
        opportunity_id=opportunity.opportunity_id,
        estimated_delivery_cost=Decimal("100"),
        platform_fee_rate=Decimal("0.1"),
        contingency_rate=Decimal("0.1"),
        win_probability=Decimal("0.5"),
        minimum_net_margin=Decimal("0.2"),
        terms_reviewed=True,
        eligibility_confirmed=True,
    )

    with pytest.raises(ExecutionReadinessError, match="execution_plan_missing"):
        GatedCommercialQualification(engine).assess(
            assessment,
            required_capabilities=opportunity.required_capabilities,
            plan=None,
        )
    assert engine.opportunities[0].status.value == "DISCOVERED"


def test_gated_qualification_returns_economic_result_for_ready_route():
    opportunity = CommercialOpportunity(
        title="Bounded Python task",
        description="Produce a tested patch.",
        source_name="controlled-test",
        source_url=f"https://example.test/opportunity/{uuid4()}",
        budget_min=Decimal("600"),
        budget_max=Decimal("800"),
        currency="USD",
        required_capabilities=frozenset({"python"}),
        evidence_refs=("https://example.test/evidence/1",),
    )
    engine = CommercialEngine()
    engine.add_opportunity(opportunity)
    assessment = CommercialAssessment(
        opportunity_id=opportunity.opportunity_id,
        estimated_delivery_cost=Decimal("100"),
        platform_fee_rate=Decimal("0.1"),
        contingency_rate=Decimal("0.1"),
        win_probability=Decimal("0.5"),
        minimum_net_margin=Decimal("0.2"),
        terms_reviewed=True,
        eligibility_confirmed=True,
    )

    result = GatedCommercialQualification(engine).assess(
        assessment,
        required_capabilities=opportunity.required_capabilities,
        plan=_plan(),
    )

    assert result.execution.ready
    assert result.commercial.status.value == "QUALIFIED"

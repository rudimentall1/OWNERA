from datetime import datetime, timedelta, timezone
from decimal import Decimal

from ownera.commercial import CommercialAssessment, CommercialOpportunity
from ownera.execution_readiness import ExecutionPlan, ExecutionRoute
from ownera.persistent_commercial import PersistentCommercialEngine


def test_persistent_assessment_records_plan_digest(tmp_path):
    database = tmp_path / "commercial.sqlite3"
    engine = PersistentCommercialEngine(str(database))
    opportunity = CommercialOpportunity(
        title="Bounded Python task",
        description="Produce a tested patch.",
        source_name="controlled-test",
        source_url="https://example.test/opportunity/persistent-plan",
        budget_min=Decimal("600"),
        budget_max=Decimal("800"),
        currency="USD",
        required_capabilities=frozenset({"python"}),
        evidence_refs=("https://example.test/evidence/persistent-plan",),
        deadline=datetime.now(timezone.utc) + timedelta(days=1),
    )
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
    plan = ExecutionPlan(
        route=ExecutionRoute(
            route_id="route-1",
            worker_id="worker-1",
            runtime_id="runtime-1",
            capabilities=frozenset({"python"}),
        ),
        steps=("inspect", "test"),
        inputs=("source",),
        outputs=("report",),
        acceptance_criteria=("report exists",),
        budget_limit="100",
    )

    result = engine.assess_with_plan(
        assessment, execution_plan_digest=plan.digest
    )

    assert result.status.value == "QUALIFIED"
    event = engine.repository.event_store.load("commercial_pipeline", "primary")[-1]
    assert event.payload["execution_plan_digest"] == plan.digest

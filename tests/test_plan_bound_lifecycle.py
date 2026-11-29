from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from ownera.commercial import (
    CommercialAssessment,
    CommercialOpportunity,
    ProposalDraft,
)
from ownera.execution_readiness import ExecutionPlan, ExecutionRoute
from ownera.persistent_commercial import PersistentCommercialEngine
from ownera.plan_binding import PlanBindingError


def _setup_pipeline(tmp_path):
    engine = PersistentCommercialEngine(str(tmp_path / "commercial.sqlite3"))
    opportunity = CommercialOpportunity(
        title="Bounded Python task",
        description="Produce a tested patch.",
        source_name="controlled-test",
        source_url="https://example.test/opportunity/plan-bound-lifecycle",
        budget_min=Decimal("600"),
        budget_max=Decimal("800"),
        currency="USD",
        required_capabilities=frozenset({"python"}),
        evidence_refs=("https://example.test/evidence/plan-bound-lifecycle",),
        deadline=datetime.now(timezone.utc) + timedelta(days=1),
    )
    engine.add_opportunity(opportunity)
    plan = ExecutionPlan(
        route=ExecutionRoute(
            route_id="route-1",
            worker_id="worker-1",
            runtime_id="runtime-1",
            capabilities=frozenset({"python"}),
        ),
        steps=("inspect", "implement", "test"),
        inputs=("source",),
        outputs=("patch", "test-report"),
        acceptance_criteria=("tests pass", "patch applies cleanly"),
        budget_limit="100",
    )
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
    result = engine.assess_with_plan(assessment, execution_plan=plan)
    assert result.status.value == "QUALIFIED"
    return engine, opportunity, plan


def _proposal(opportunity_id):
    return ProposalDraft(
        opportunity_id=opportunity_id,
        scope="Implement and test the requested Python change.",
        acceptance_criteria=("Patch applies", "Tests pass"),
        delivery_plan=("Inspect repository", "Implement patch", "Run tests"),
        quote_amount=Decimal("600"),
        currency="USD",
    )


def test_plan_digest_is_preserved_through_proposal_draft_and_owner_approval(tmp_path):
    engine, opportunity, plan = _setup_pipeline(tmp_path)

    drafted = engine.draft_proposal_with_plan(
        _proposal(opportunity.opportunity_id),
        execution_plan=plan,
    )
    approved = engine.approve_proposal_with_plan(
        drafted.proposal_id,
        "owner-1",
        execution_plan=plan,
    )

    events = engine.repository.event_store.load("commercial_pipeline", "primary")
    bound_events = [
        event for event in events
        if event.event_type in ("OpportunityAssessed", "ProposalDrafted", "ProposalOwnerApproved")
    ]
    assert [event.payload["execution_plan_digest"] for event in bound_events] == [
        plan.digest,
        plan.digest,
        plan.digest,
    ]
    assert approved.status.value == "APPROVED_FOR_SUBMISSION"
    restored = PersistentCommercialEngine(str(tmp_path / "commercial.sqlite3"))
    assert restored.proposals[0].execution_plan_digest == plan.digest


def test_proposal_draft_rejects_plan_changed_after_qualification(tmp_path):
    engine, opportunity, plan = _setup_pipeline(tmp_path)
    changed_plan = ExecutionPlan(
        route=plan.route,
        steps=("inspect", "skip-tests"),
        inputs=plan.inputs,
        outputs=plan.outputs,
        acceptance_criteria=plan.acceptance_criteria,
        budget_limit=plan.budget_limit,
    )

    with pytest.raises(PlanBindingError, match="does not match"):
        engine.draft_proposal_with_plan(
            _proposal(opportunity.opportunity_id),
            execution_plan=changed_plan,
        )


def test_owner_approval_rejects_plan_changed_after_proposal_draft(tmp_path):
    engine, opportunity, plan = _setup_pipeline(tmp_path)
    drafted = engine.draft_proposal_with_plan(
        _proposal(opportunity.opportunity_id),
        execution_plan=plan,
    )
    changed_plan = ExecutionPlan(
        route=plan.route,
        steps=("inspect", "implement", "test", "extra-step"),
        inputs=plan.inputs,
        outputs=plan.outputs,
        acceptance_criteria=plan.acceptance_criteria,
        budget_limit=plan.budget_limit,
    )

    with pytest.raises(PlanBindingError, match="does not match"):
        engine.approve_proposal_with_plan(
            drafted.proposal_id,
            "owner-1",
            execution_plan=changed_plan,
        )

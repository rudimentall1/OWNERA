from ownera.plan_binding import (
    PlanBinding,
    PlanBindingError,
    PlanBindingStage,
    digest_plan,
    require_same_plan,
)


def test_digest_is_canonical_for_mapping_order():
    assert digest_plan({"route": "local", "steps": ["test"]}) == digest_plan(
        {"steps": ["test"], "route": "local"}
    )


def test_binding_payload_is_explicit():
    digest = "a" * 64
    binding = PlanBinding(digest, PlanBindingStage.APPROVAL, "proposal-1")

    assert binding.to_payload() == {
        "execution_plan_digest": digest,
        "plan_binding_stage": "APPROVAL",
        "plan_binding_subject_id": "proposal-1",
    }


def test_binding_rejects_invalid_digest():
    try:
        PlanBinding("not-a-digest", PlanBindingStage.EXECUTION, "task-1")
    except PlanBindingError:
        pass
    else:
        raise AssertionError("invalid digest was accepted")


def test_later_stage_must_match_approved_plan():
    digest = "b" * 64
    require_same_plan(digest, digest)

    try:
        require_same_plan(digest, "c" * 64)
    except PlanBindingError:
        pass
    else:
        raise AssertionError("plan substitution was accepted")

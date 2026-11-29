"""Canonical execution-plan binding across commercial lifecycle stages."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum


_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")


class PlanBindingStage(str, Enum):
    QUALIFICATION = "QUALIFICATION"
    APPROVAL = "APPROVAL"
    ACQUISITION = "ACQUISITION"
    EXECUTION = "EXECUTION"
    EVIDENCE = "EVIDENCE"


class PlanBindingError(ValueError):
    """A lifecycle record is not bound to the approved execution plan."""


@dataclass(frozen=True)
class PlanBinding:
    digest: str
    stage: PlanBindingStage
    subject_id: str

    def __post_init__(self) -> None:
        if not _DIGEST_RE.fullmatch(self.digest):
            raise PlanBindingError("plan digest must be a lowercase SHA-256 digest")
        if not self.subject_id.strip():
            raise PlanBindingError("plan binding subject_id is required")

    def to_payload(self) -> dict[str, str]:
        return {
            "execution_plan_digest": self.digest,
            "plan_binding_stage": self.stage.value,
            "plan_binding_subject_id": self.subject_id,
        }


def digest_plan(payload: Mapping[str, object]) -> str:
    """Hash a JSON-compatible canonical plan without trusting model metadata."""
    try:
        canonical = json.dumps(
            dict(payload),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise PlanBindingError("execution plan is not canonically serializable") from exc
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def require_same_plan(expected: str, actual: str) -> None:
    """Fail closed when a later lifecycle stage changes the approved plan."""
    if not _DIGEST_RE.fullmatch(expected):
        raise PlanBindingError("expected plan digest is invalid")
    if not _DIGEST_RE.fullmatch(actual):
        raise PlanBindingError("actual plan digest is invalid")
    if expected != actual:
        raise PlanBindingError("execution plan digest does not match approved plan")

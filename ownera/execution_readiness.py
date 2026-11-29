"""Deterministic pre-commit execution readiness checks.

LLM planning may propose a route, but this module only accepts explicit,
owner-reviewable facts. It is deliberately independent of model output and
external side effects.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class ReadinessStatus(str, Enum):
    READY = "READY"
    NOT_READY = "NOT_READY"


@dataclass(frozen=True)
class ExecutionRoute:
    """The concrete route that would execute a commercial task."""

    route_id: str
    worker_id: str
    runtime_id: str
    capabilities: frozenset[str]
    available: bool = True
    permitted: bool = True

    def __post_init__(self) -> None:
        for name, value in (
            ("route_id", self.route_id),
            ("worker_id", self.worker_id),
            ("runtime_id", self.runtime_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if not isinstance(self.capabilities, frozenset) or not self.capabilities:
            raise ValueError("route capabilities must be a non-empty frozenset")
        if any(
            not isinstance(item, str) or not item.strip()
            for item in self.capabilities
        ):
            raise ValueError("route capabilities must contain non-empty strings")


@dataclass(frozen=True)
class ExecutionPlan:
    """Bounded plan required before an opportunity can be bid on."""

    route: ExecutionRoute
    steps: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    budget_limit: str

    def __post_init__(self) -> None:
        collections = {
            "steps": self.steps,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "acceptance_criteria": self.acceptance_criteria,
        }
        for name, values in collections.items():
            if not isinstance(values, tuple) or not values:
                raise ValueError(f"{name} must be a non-empty tuple")
            if any(
                not isinstance(item, str) or not item.strip()
                for item in values
            ):
                raise ValueError(f"{name} must contain non-empty strings")
        if not isinstance(self.budget_limit, str) or not self.budget_limit.strip():
            raise ValueError("budget_limit is required")
        try:
            if float(self.budget_limit) < 0:
                raise ValueError("budget_limit cannot be negative")
        except ValueError as exc:
            raise ValueError("budget_limit must be a non-negative number") from exc

    @property
    def digest(self) -> str:
        """Return a stable digest suitable for audit and approval binding."""
        payload = {
            "route_id": self.route.route_id,
            "worker_id": self.route.worker_id,
            "runtime_id": self.route.runtime_id,
            "capabilities": sorted(self.route.capabilities),
            "available": self.route.available,
            "permitted": self.route.permitted,
            "steps": list(self.steps),
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "acceptance_criteria": list(self.acceptance_criteria),
            "budget_limit": self.budget_limit,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReadinessResult:
    status: ReadinessStatus
    reasons: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return self.status is ReadinessStatus.READY


def check_execution_readiness(
    required_capabilities: Iterable[str],
    plan: ExecutionPlan | None,
) -> ReadinessResult:
    """Return READY only when a complete, available, capable route exists."""
    required = frozenset(
        item.strip()
        for item in required_capabilities
        if isinstance(item, str) and item.strip()
    )
    reasons: list[str] = []
    if not required:
        reasons.append("required_capabilities_missing")
    if plan is None:
        reasons.append("execution_plan_missing")
        return ReadinessResult(ReadinessStatus.NOT_READY, tuple(reasons))
    if not plan.route.available:
        reasons.append("execution_route_unavailable")
    if not plan.route.permitted:
        reasons.append("execution_route_not_permitted")
    missing = required - plan.route.capabilities
    if missing:
        reasons.append("execution_capabilities_missing:" + ",".join(sorted(missing)))
    return ReadinessResult(
        ReadinessStatus.READY if not reasons else ReadinessStatus.NOT_READY,
        tuple(reasons),
    )

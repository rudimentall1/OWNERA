"""Deterministic, recoverable orchestration cycle for OWNERA.

This coordinator performs bounded discovery and reconciliation. It never submits
bids or marketplace deliveries unless the operator explicitly enables those
separate actions on the CLI.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ownera.evidence_registry import SQLiteOpportunityEvidenceRegistry
from ownera.near_market import sync_paid_work
from ownera.near_market_assignments import sync_assignments
from ownera.near_market_bidding import BidPolicy, run_bid_cycle
from ownera.near_market_research_dossier import build_active_assignment_dossiers
from ownera.near_market_source_collector import collect_active_assignment_sources
from ownera.opportunity_intelligence import rank_immunefi
from ownera.sources.immunefi import ImmunefiPublicCatalogAdapter
from ownera.sources.openradar import OpenRadarPublicFeedAdapter


class _ReadOnlyAuthenticator:
    def authenticate(self, credential: str):
        raise PermissionError("owner authentication is not configured for discovery")


def _jsonable(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class MainAgentCycle:
    """Run independent discovery/reconciliation steps and persist one cycle report."""

    def __init__(
        self,
        database_path: str | Path,
        *,
        openradar_limit: int = 100,
        max_research_sources: int = 12,
        submit_bids: bool = False,
        resume_deliveries: bool = False,
        step_overrides: dict[str, Callable[[], object]] | None = None,
    ) -> None:
        self.database_path = Path(database_path)
        self.openradar_limit = openradar_limit
        self.max_research_sources = max_research_sources
        self.submit_bids = submit_bids
        self.resume_deliveries = resume_deliveries
        self.step_overrides = step_overrides or {}
        if openradar_limit < 1 or openradar_limit > 500:
            raise ValueError("openradar_limit must be between 1 and 500")
        if max_research_sources < 1 or max_research_sources > 50:
            raise ValueError("max_research_sources must be between 1 and 50")
        marketplace_token_configured = bool(
            os.environ.get("NEAR_AGENT_MARKET_API_TOKEN", "").strip()
        )
        if submit_bids and os.environ.get("OWNERA_NEAR_BIDDING_ENABLED", "").lower() != "true":
            raise PermissionError(
                "live bids require OWNERA_NEAR_BIDDING_ENABLED=true in the environment"
            )
        if (submit_bids or resume_deliveries) and not marketplace_token_configured:
            raise PermissionError(
                "live marketplace actions require NEAR_AGENT_MARKET_API_TOKEN"
            )

    def _default_steps(self) -> list[tuple[str, Callable[[], object]]]:
        def discover_immunefi():
            registry = SQLiteOpportunityEvidenceRegistry(
                self.database_path, authenticator=_ReadOnlyAuthenticator()
            )
            candidates = ImmunefiPublicCatalogAdapter(registry).discover()
            return {"candidate_count": len(candidates)}

        def discover_openradar():
            registry = SQLiteOpportunityEvidenceRegistry(
                self.database_path, authenticator=_ReadOnlyAuthenticator()
            )
            candidates = OpenRadarPublicFeedAdapter(registry).discover(
                limit=self.openradar_limit
            )
            return {"candidate_count": len(candidates)}

        def rank():
            results = rank_immunefi(self.database_path, limit=10)
            return {"result_count": len(results), "results": [_jsonable(item) for item in results]}

        def bid_cycle():
            return run_bid_cycle(
                self.database_path,
                policy=BidPolicy.from_env(),
                dry_run=not self.submit_bids,
            )

        marketplace_token_configured = bool(
            os.environ.get("NEAR_AGENT_MARKET_API_TOKEN", "").strip()
        )
        steps: list[tuple[str, Callable[[], object] | None]] = [
            ("discover_immunefi", discover_immunefi),
            ("discover_openradar", discover_openradar),
            ("sync_near_market", (
                lambda: sync_paid_work(self.database_path).to_dict()
            ) if marketplace_token_configured else None),
            ("rank_immunefi", rank),
            ("sync_near_assignments", (
                lambda: sync_assignments(self.database_path).to_dict()
            ) if marketplace_token_configured else None),
            (
                "collect_near_research",
                lambda: collect_active_assignment_sources(
                    self.database_path, max_sources=self.max_research_sources
                ),
            ),
            (
                "build_near_research_dossiers",
                lambda: build_active_assignment_dossiers(self.database_path),
            ),
            ("bid_near_market", bid_cycle if marketplace_token_configured else None),
        ]
        if self.resume_deliveries:
            from ownera.near_market_lifecycle import retry_pending_deliveries
            steps.append((
                "retry_prepared_deliveries",
                lambda: retry_pending_deliveries(self.database_path),
            ))
        else:
            steps.append(("retry_prepared_deliveries", None))
        return steps

    def _persist(self, report: dict) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        canonical = json.dumps(report, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        with sqlite3.connect(str(self.database_path), timeout=10) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS ownera_agent_cycles (
                    cycle_id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('COMPLETED', 'PARTIAL')),
                    report_json TEXT NOT NULL,
                    report_sha256 TEXT NOT NULL
                )
            """)
            db.execute(
                """INSERT INTO ownera_agent_cycles
                   (cycle_id, started_at, completed_at, status, report_json, report_sha256)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    report["cycle_id"], report["started_at"], report["completed_at"],
                    report["status"], canonical, digest,
                ),
            )
            db.commit()

    def run_once(self) -> dict:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        started = datetime.now(timezone.utc)
        results = []
        overrides = self.step_overrides
        for name, operation in self._default_steps():
            if name == "retry_prepared_deliveries" and not self.resume_deliveries:
                operation = None
            elif name in overrides:
                operation = overrides[name]
            if operation is None:
                results.append({"name": name, "status": "SKIPPED", "reason": "not explicitly enabled"})
                continue
            try:
                value = operation()
                results.append({
                    "name": name,
                    "status": "SUCCEEDED",
                    "result": _jsonable(value),
                })
            except Exception as exc:  # noqa: BLE001 - isolate independent orchestration steps
                results.append({
                    "name": name,
                    "status": "FAILED",
                    "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                })
        completed = datetime.now(timezone.utc)
        report = {
            "schema": "ownera.main-agent-cycle.v1",
            "cycle_id": str(uuid4()),
            "started_at": started.isoformat(),
            "completed_at": completed.isoformat(),
            "status": "PARTIAL" if any(item["status"] == "FAILED" for item in results) else "COMPLETED",
            "database": str(self.database_path),
            "mode": "live_bids" if self.submit_bids else "read_only_discovery_and_dry_run",
            "steps": results,
            "safety": {
                "worker_execution": "not_run",
                "marketplace_delivery_retry": "enabled" if self.resume_deliveries else "disabled",
                "live_bids": "enabled" if self.submit_bids else "disabled",
                "owner_approval": "required for commitments and execution specs",
            },
        }
        self._persist(report)
        return report

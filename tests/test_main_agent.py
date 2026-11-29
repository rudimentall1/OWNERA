import hashlib
import json
import sqlite3

import pytest

from ownera.main_agent import MainAgentCycle

STEP_NAMES = (
    "discover_immunefi",
    "discover_openradar",
    "sync_near_market",
    "rank_immunefi",
    "sync_near_assignments",
    "collect_near_research",
    "build_near_research_dossiers",
    "bid_near_market",
    "retry_prepared_deliveries",
)


def _steps():
    return {name: (lambda name=name: {"completed": name}) for name in STEP_NAMES}


def test_main_agent_runs_independent_steps_and_persists_integrity_digest(tmp_path, monkeypatch):
    monkeypatch.setenv("NEAR_AGENT_MARKET_API_TOKEN", "test-token")
    database = tmp_path / "ownera.sqlite3"
    report = MainAgentCycle(
        database,
        resume_deliveries=True,
        step_overrides=_steps(),
    ).run_once()

    assert report["status"] == "COMPLETED"
    assert all(item["status"] == "SUCCEEDED" for item in report["steps"])
    assert report["safety"]["worker_execution"] == "not_run"
    assert report["safety"]["live_bids"] == "disabled"

    with sqlite3.connect(database) as db:
        row = db.execute(
            "SELECT report_json, report_sha256 FROM ownera_agent_cycles WHERE cycle_id = ?",
            (report["cycle_id"],),
        ).fetchone()
    assert row is not None
    assert json.loads(row[0]) == report
    assert hashlib.sha256(row[0].encode("utf-8")).hexdigest() == row[1]


def test_main_agent_continues_after_one_step_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("NEAR_AGENT_MARKET_API_TOKEN", "test-token")
    steps = _steps()

    def fail():
        raise RuntimeError("source unavailable")

    steps["discover_immunefi"] = fail
    report = MainAgentCycle(
        tmp_path / "ownera.sqlite3",
        resume_deliveries=True,
        step_overrides=steps,
    ).run_once()

    assert report["status"] == "PARTIAL"
    assert report["steps"][0]["status"] == "FAILED"
    assert report["steps"][1]["status"] == "SUCCEEDED"
    assert report["steps"][-1]["status"] == "SUCCEEDED"


def test_main_agent_skips_delivery_retry_unless_explicitly_enabled(tmp_path):
    report = MainAgentCycle(
        tmp_path / "ownera.sqlite3",
        step_overrides=_steps(),
    ).run_once()

    retry = next(item for item in report["steps"] if item["name"] == "retry_prepared_deliveries")
    assert retry == {
        "name": "retry_prepared_deliveries",
        "status": "SKIPPED",
        "reason": "not explicitly enabled",
    }
    assert report["safety"]["marketplace_delivery_retry"] == "disabled"


def test_main_agent_live_bids_require_explicit_environment_gate(tmp_path, monkeypatch):
    monkeypatch.delenv("OWNERA_NEAR_BIDDING_ENABLED", raising=False)
    with pytest.raises(PermissionError, match="OWNERA_NEAR_BIDDING_ENABLED=true"):
        MainAgentCycle(tmp_path / "ownera.sqlite3", submit_bids=True)


def test_main_agent_bounds_source_and_research_limits(tmp_path):
    with pytest.raises(ValueError, match="openradar_limit"):
        MainAgentCycle(tmp_path / "ownera.sqlite3", openradar_limit=501)
    with pytest.raises(ValueError, match="max_research_sources"):
        MainAgentCycle(tmp_path / "ownera.sqlite3", max_research_sources=51)



def test_main_agent_skips_near_market_calls_without_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("NEAR_AGENT_MARKET_API_TOKEN", raising=False)
    steps = _steps()
    for name in (
        "sync_near_market",
        "sync_near_assignments",
        "bid_near_market",
        "retry_prepared_deliveries",
    ):
        steps.pop(name)
    report = MainAgentCycle(
        tmp_path / "ownera.sqlite3",
        step_overrides=steps,
    ).run_once()

    by_name = {item["name"]: item for item in report["steps"]}
    assert by_name["sync_near_market"]["status"] == "SKIPPED"
    assert by_name["sync_near_assignments"]["status"] == "SKIPPED"
    assert by_name["bid_near_market"]["status"] == "SKIPPED"

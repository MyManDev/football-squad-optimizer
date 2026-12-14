import hashlib
import json
from types import SimpleNamespace

import pytest
from scripts import _service_window_resilience as resilience
from scripts._service_window_report import phases, summarize
from scripts.measure_service_window_speed import (
    CAPTURES,
    SEEDS,
    Trace,
    _season_history,
    reduction_evidence,
)


def test_only_current_history_arrays_enter_decoder(tmp_path):
    # Deliberately invalid JSON inside an unused array would fail full-document decoding.
    raw = b'{"current":[{"event":1}],"past":[invalid],"chips":[{"name":"wildcard","event":4}]}'
    path = tmp_path / "history.json"
    path.write_bytes(raw)
    checksum = hashlib.sha256(raw).hexdigest()
    assert json.loads(_season_history(path, checksum)) == {
        "current": [{"event": 1}],
        "chips": [{"name": "wildcard", "event": 4}],
    }
    with pytest.raises(ValueError, match="manifest"):
        _season_history(path, "f" * 64)


def test_timing_wrapper_preserves_the_service_budgets():
    with Trace().measure(seed=17, service=False):
        config = resilience.advice.OptimizationConfig(
            solver_time_limit_seconds=123.0,
            solver_deterministic_time_limit=87.5,
        )
    assert config.solver_time_limit_seconds == 123.0
    assert config.solver_deterministic_time_limit == 87.5
    assert config.deterministic_seed == 17


def test_control_cannot_be_labeled_as_reduced_without_service_evidence():
    with pytest.raises(ValueError, match="explicit service eligibility"):
        reduction_evidence(SimpleNamespace(diagnostics={}), 50)
    d = dict(
        pool_before=50, pool_after=35, pool_reduction_applied=True, pool_reduction_eligible=True
    )
    assert reduction_evidence(SimpleNamespace(diagnostics=d), 50) == {
        "eligible": True,
        "applied": True,
        "before": 50,
        "after": 35,
    }
    d["pool_reduction_applied"] = False
    with pytest.raises(ValueError, match="explicit service eligibility"):
        reduction_evidence(SimpleNamespace(diagnostics=d), 50)


def test_phase_totals_keep_unproved_search_separate():
    record = {
        "wall": 20,
        "model_build": 2,
        "cp": [
            {
                "status": "FEASIBLE",
                "presolve": 1,
                "search_until_last_incumbent": 3,
                "after_last_incumbent": 2,
            },
        ],
        "native": {
            "presolve": 2,
            "solve": 7,
            "run_wall": 9,
            "status": "Optimal",
            "last_incumbent": 6,
        },
    }
    assert phases(record) == {
        "build": 2,
        "presolve": 3,
        "search": 7,
        "proof": 3,
        "unproved": 2,
        "other": 3,
    }


def test_report_refuses_a_missing_registered_solve(tmp_path):
    with pytest.raises(ValueError, match="every registered"):
        summarize(tmp_path)


def test_missing_native_timing_log_keeps_the_full_spent_wall():
    row = {"wall": 15, "model_build": 1, "cp": [], "native": {"wall": 11}}
    assert phases(row) == {
        "build": 1,
        "presolve": 0,
        "search": 0,
        "proof": 0,
        "unproved": 11,
        "other": 3,
    }


def test_service_wall_refusal_is_a_timed_no_plan(monkeypatch):
    def capped(*args, **kwargs):
        raise resilience.SolverWallTimeLimit("synthetic")

    def timed_producer():
        plan = resilience.advice.solve_window_plan(None)
        identity = resilience.producer.identity(plan, None, None)
        assert identity["status"] == "NO_PLAN_WALL_LIMIT"
        assert identity["objective_integer"] is None
        assert not identity["tiebreak_completed"]
        assert identity["weeks"] == []

    monkeypatch.setattr(resilience.advice, "solve_window_plan", capped)
    monkeypatch.setattr(resilience.producer, "main", timed_producer)
    resilience.main()


def test_complete_report_preserves_every_registration_and_refusal(tmp_path):
    import itertools

    cases = [("service", *key) for key in itertools.product(CAPTURES, range(1, 6), (3, 5), SEEDS)]
    cases.extend(("reference", 9, 2, window, 0) for window in (3, 5))
    for index, (mode, gw, member, window, seed) in enumerate(cases):
        row = {
            "mode": mode,
            "gameweek": gw,
            "member": member,
            "window": window,
            "seed": seed,
            "capture": CAPTURES[gw],
            "handoff": "a" * 64,
            "wall": 1,
            "model_build": 0.1,
            "cp": [],
            "native": {},
            "native_window": None,
            "meta": {"revision": "1234567", "unused_input_label": "synthetic-player-private"},
            "backend": None,
            "players": 600,
            "identity": {
                "weeks": [],
                "status": "NO_PLAN_WALL_LIMIT",
                "tiebreak_status": None,
                "tiebreak_completed": False,
                "objective_integer": None,
            },
        }
        if index == 0:
            squad = [f"synthetic-player-{i}" for i in range(15)]
            row["identity"] = {
                "weeks": [
                    {
                        "gameweek": w,
                        "squad": squad,
                        "xi": squad[:11],
                        "bench": squad[11:],
                        "captain": squad[0],
                        "vice": squad[1],
                    }
                    for w in range(gw, gw + window)
                ],
                "status": "OPTIMAL",
                "tiebreak_status": "OPTIMAL",
                "tiebreak_completed": True,
                "objective_integer": 100,
                "tie_rank_sums": [50, 40, 5],
            }
        (tmp_path / f"baseline-{index}.json").write_text(json.dumps(row), encoding="utf-8")
    report = summarize(tmp_path)
    assert report["repository_commit"] == "1234567"
    assert len(report["runs"]) == 92
    assert {row["primary_status"] for row in report["runs"]} == {"OPTIMAL", "NO_PLAN_WALL_LIMIT"}
    proved = next(row for row in report["runs"] if row["primary_status"] == "OPTIMAL")
    assert len(proved["weekly_plan_sha256"]) == 3
    assert proved["tie_rank_sums"] == [50, 40, 5]
    assert "synthetic-player" not in json.dumps(report)

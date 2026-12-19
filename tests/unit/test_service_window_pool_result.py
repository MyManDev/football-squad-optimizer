import hashlib
import itertools
import json
from argparse import Namespace
from copy import deepcopy

import pytest
from scripts import measure_service_window_pool_result as reader


def fixture_case(key, *, trial=False):
    gw, member, horizon, seed = key
    week = {
        "squad": ["fixture-squad"],
        "xi": ["fixture-starter"],
        "bench": ["fixture-substitute"],
        "captain": "fixture-captain",
        "vice": "fixture-vice",
        "in": [],
        "out": [],
        "chip": None,
        "hits": 0,
        "bank_after": 2,
        "free_before": 1,
        "free_after": 2,
    }
    weeks = [{**week, "gameweek": w} for w in range(gw, gw + horizon)]
    return {
        "mode": "service",
        "gameweek": gw,
        "member": member,
        "window": horizon,
        "seed": seed,
        "capture": f"capture-{gw}",
        "handoff": f"handoff-{gw}",
        "players": 80,
        "meta": {
            "revision": reader.TRIAL_COMMIT if trial else reader.SERVICE_BASE,
            "benchmark_sha256": reader.TRIAL_PRODUCER if trial else reader.CONTROL_PRODUCER,
            "cpu": 4,
            "machine": "local",
            "python": "a",
            "ortools": "b",
            "highspy": "c",
            "dirty": False,
        },
        "identity": {
            "weeks": weeks,
            "objective": 0.05,
            "objective_integer": 5,
            "tie_rank_sums": [8, 2, 1],
            "status": "OPTIMAL",
            "tiebreak_completed": True,
            "tiebreak_status": "OPTIMAL",
        },
        "cp": [
            {
                "phase": phase,
                "objective": objective,
                "best_bound": objective,
                "status": "OPTIMAL",
                "wall": 0.1,
            }
            for phase, objective in (("primary", 5), ("tie", 18))
        ],
        "native": {},
        "native_window": None,
        "backend": "ortools-cp-sat",
        "model_build": 0.01,
        "wall": 1.0 if trial else 2.0,
        "pool": {
            "before": 80,
            "after": 40,
            "eligible": True,
            "applied": True,
            "observed": True,
            "seconds": 0.01,
        },
    }


def write_case(root, prefix, key, row):
    path = root / f"{prefix}-service-{'-'.join(map(str, key))}.json"
    path.write_text(json.dumps(row), encoding="utf-8")
    return path


@pytest.fixture
def paired_inputs(tmp_path):
    baseline = tmp_path / "baseline"
    reduced = tmp_path / "candidate"
    baseline.mkdir()
    reduced.mkdir()
    runs = []
    keys = itertools.product(reader.GAMEWEEKS, range(1, 6), (3, 5), reader.SEEDS)
    for i, key in enumerate(keys):
        b, c = fixture_case(key), fixture_case(key, trial=True)
        if not i:
            b["identity"].update(tiebreak_status="FEASIBLE", tiebreak_completed=False)
            b["cp"][-1].update(status="FEASIBLE", best_bound=15)
        write_case(baseline, "baseline", key, b)
        write_case(reduced, "reduced", key, c)
        runs.append(
            {
                **{k: b[k] for k in ("mode", "gameweek", "window", "member", "seed")},
                "primary_status": b["identity"]["status"],
                "tie_status": b["identity"]["tiebreak_status"],
                "seconds": round(b["wall"], 6),
                "objective_integer": b["identity"]["objective_integer"],
                "tie_rank_sums": b["identity"]["tie_rank_sums"],
                "weekly_plan_sha256": [reader.digest(w) for w in b["identity"]["weeks"]],
            }
        )
    record = {
        "meta": {"revision": reader.SERVICE_BASE},
        "runs": runs,
        "captures": {
            str(w): {"capture": f"capture-{w}", "handoff": f"handoff-{w}"} for w in reader.GAMEWEEKS
        },
    }
    registered = tmp_path / "control.json"
    registered.write_text(json.dumps(record), encoding="utf-8")
    (reduced / "trial_run_manifest.json").write_text(
        json.dumps(
            {
                "trial_commit": reader.TRIAL_COMMIT,
                "baseline_commit": reader.PROTOCOL_COMMIT,
                "cpu": 4,
                "baseline_public_record_sha256": hashlib.sha256(
                    registered.read_bytes()
                ).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    return Namespace(baseline=baseline, candidate=reduced, registered=registered)


def test_joint_gate_uses_unrounded_medians_and_separate_proof_transitions(paired_inputs):
    doc = reader.report(paired_inputs)
    assert doc["passed"] and doc["summary"]["identical"] == 90
    assert doc["summary"]["proof_strengthened"] == 1 and doc["summary"]["both_proved"] == 89
    assert all(x["cases"] == 45 for x in doc["by_window"].values())
    assert all(x["cases"] == 30 for x in doc["by_seed"].values())
    assert "fixture-captain" not in json.dumps(doc)
    assert "fixture-captain" not in reader.markdown(doc)
    for p in paired_inputs.candidate.glob("reduced-service-*.json"):
        row = json.loads(p.read_bytes())
        row["wall"] = 1.00000001
        p.write_text(json.dumps(row), encoding="utf-8")
    assert not reader.report(paired_inputs)["gate"]["wall_halved"]


def test_mismatch_and_lost_certificate_remain_among_all_pairs(paired_inputs):
    p = paired_inputs.candidate / "reduced-service-9-2-3-0.json"
    c = json.loads(p.read_bytes())
    c["identity"]["weeks"][0]["bench"] = ["fixture-other"]
    c["cp"][-1]["best_bound"] = 15
    p.write_text(json.dumps(c), encoding="utf-8")
    doc = reader.report(paired_inputs)
    assert doc["gate"] == {"wall_halved": True, "all_identical": False, "all_proven": False}
    assert doc["summary"]["identical"] == 89 and doc["summary"]["proof_lost"] == 1
    assert doc["summary"]["component_matches"]["bench"] == 89
    assert doc["summary"]["component_matches"]["transfers"] == 90
    assert len(doc["cases"]) == 90
    p.unlink()
    with pytest.raises(ValueError, match="exactly once"):
        reader.report(paired_inputs)


def test_failed_service_solve_stays_in_medians_and_denominators(paired_inputs):
    p = paired_inputs.candidate / "reduced-service-9-2-3-0.json"
    r = json.loads(p.read_bytes())
    r["identity"] = {
        "status": "NO_PLAN_WALL_LIMIT",
        "tiebreak_status": None,
        "tiebreak_completed": False,
        "objective_integer": None,
        "objective": None,
        "weeks": [],
        "tie_rank_sums": None,
    }
    r["cp"] = []
    r["pool"] = {"observed": False, "failure_type": "SolverWallTimeLimit"}
    p.write_text(json.dumps(r), encoding="utf-8")
    doc = reader.report(paired_inputs)
    assert doc["summary"]["refusals"] == 1 and doc["summary"]["pool_unobserved"] == 1
    assert doc["summary"]["identical"] == 89 and len(doc["cases"]) == 90
    assert "NO_PLAN_WALL_LIMIT" in reader.markdown(doc)


def test_native_fixed_witness_needs_original_backend_certificate():
    r = fixture_case((9, 1, 3, 0), trial=True)
    r["cp"][0]["phase"] = "certificate"
    r["backend"] = "highs-native"
    r["native"] = {"status": "Optimal"}
    r["native_window"] = {"selected": False}
    assert not reader.certificate(r)["proved"]
    c = deepcopy(r)
    c["native_window"]["selected"] = True
    assert reader.certificate(c)["proved"]


def test_local_control_must_match_its_published_week_digest(paired_inputs):
    p = paired_inputs.baseline / "baseline-service-9-2-3-0.json"
    row = json.loads(p.read_bytes())
    row["identity"]["weeks"][0]["vice"] = "fixture-other-vice"
    p.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="registered evidence"):
        reader.report(paired_inputs)

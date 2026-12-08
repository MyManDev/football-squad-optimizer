import json

import pytest
from experiments import service_window_pool_confirmation as confirmation


def _receipt(*, applied=True, proof=True, tie_value=18):
    return {
        "gameweek": 11,
        "window": 3,
        "member": 6,
        "seed": 0,
        "failure": None,
        "players": 10,
        "wall": 12.0,
        "proof": proof,
        "tie_value": tie_value,
        "identity": {
            "status": "OPTIMAL",
            "weeks": [{"gameweek": n} for n in (11, 12, 13)],
            "tie_rank_sums": [1, 2, 3],
        },
        "pool": {
            "before": 10,
            "after": 8 if applied else 10,
            "applied": applied,
            "eligible": applied,
        },
    }


def _certificate(row, *, tie=False):
    return {"proved": row["proof"] if tie else True, "integer": row["tie_value"] if tie else 100}


ORIGINAL = {
    "compare_decisions": lambda left, right: {"all_weekly_fields": left["weeks"] == right["weeks"]},
    "certificate": _certificate,
    "digest": lambda _: "hash",
}


def test_shared_unproved_tie_passes_at_exactly_half():
    full, reduced = _receipt(proof=False), _receipt(proof=False)
    reduced["wall"] = 6.0
    pair = confirmation.evaluate_pair(full, reduced, ORIGINAL)
    assert confirmation.summarize([pair])["passes"]
    assert pair["neither_proved_tie"]


def test_faster_plan_with_lost_proof_or_changed_tie_cannot_pass():
    full, reduced = _receipt(), _receipt(proof=False, tie_value=19)
    reduced["wall"] = 0.1
    pair = confirmation.evaluate_pair(full, reduced, ORIGINAL)
    assert pair["lost_proofs"] == ["tie"]
    assert not pair["fields_equal"]["tie_integer"]
    assert not confirmation.summarize([pair])["passes"]


def test_abstention_charged_at_control_time():
    full, reduced = _receipt(), _receipt(applied=False)
    reduced["wall"] = 0.1
    pair = confirmation.evaluate_pair(full, reduced, ORIGINAL)
    assert pair["charged_reduced_seconds"] == full["wall"]
    assert confirmation.summarize([pair])["abstained"] == 1
    assert not confirmation.summarize([pair])["passes"]


def test_partial_window_is_rejected():
    reduced = _receipt()
    reduced["identity"]["weeks"].pop()
    with pytest.raises(ValueError, match="Incomplete weekly decision"):
        confirmation.evaluate_pair(_receipt(), reduced, ORIGINAL)


def test_reject_wrong_handoff(tmp_path):
    captured, _ = confirmation.CAPTURES[11]
    root = tmp_path / "baseline"
    root.mkdir()
    (root / "baseline-service-gw11-m6-w3-s0.json").write_text(
        json.dumps(
            {
                **_receipt(),
                "capture": captured,
                "handoff": "wrong handoff",
                "revision": confirmation.CONTROL,
                "arm": "baseline",
                "cpu": 4,
            }
        )
    )
    with pytest.raises(ValueError, match="Invalid registered receipt"):
        confirmation.registered_receipt(tmp_path, "baseline", (11, 6, 3, 0))

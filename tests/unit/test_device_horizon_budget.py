"""The budget-row reading's declared order and its decision rule, without a solver."""

from __future__ import annotations

from collections import Counter
from typing import Any

from tests.unit.device_horizon_budget import cell_order, step0_tasks, timing_order
from tests.unit.device_horizon_budget_record import kept_samples, verdict
from tests.unit.device_horizon_stages import resumed_cells
from tests.unit.device_horizon_stages_record import committed_text


def test_every_cell_meets_both_arm_orders_and_every_seed() -> None:
    runs = timing_order()
    assert len(runs) == 20 * 2 * 3
    assert [run["run"] for run in runs] == list(range(len(runs)))
    pairs = [runs[index : index + 2] for index in range(0, len(runs), 2)]
    assert all(a["cell"] == b["cell"] and a["seed"] == b["seed"] for a, b in pairs)
    assert all({a["arm"], b["arm"]} == {"A", "T"} for a, b in pairs)
    firsts = Counter((a["cell"], a["arm"]) for a, _ in pairs)
    for cell in cell_order():
        assert firsts[cell, "A"] >= 1 and firsts[cell, "T"] >= 1


def test_step0_references_every_cell_in_both_arms_and_checks_plain_uniqueness() -> None:
    tasks = step0_tasks()
    assert Counter((task["cell"], task["arm"]) for task in tasks) == Counter(
        (cell, arm) for cell in cell_order() for arm in ("A", "T")
    )
    assert all(
        (task["uniqueness_cap_seconds"] is not None) == (task["arm"] == "A") for task in tasks
    )


def run(cell: str, seed: int, arm: str, seconds: float, complete: bool = True) -> dict[str, object]:
    return {
        "cell": cell,
        "seed": seed,
        "arm": arm,
        "total_seconds": seconds,
        "censored": not complete,
        "outcome": "complete" if complete else "refused",
    }


def test_the_lever_helps_only_when_the_upper_ends_say_so() -> None:
    index = {"c1": 0, "c2": 1}
    keys = [(i, seed) for i in (0, 1) for seed in (0, 17, 29)]
    fast = [run(c, s, "A", 10.0) for c in index for s in (0, 17, 29)] + [
        run(c, s, "T", 5.0) for c in index for s in (0, 17, 29)
    ]
    assert verdict(fast, index, keys)["verdict"] == "helps"
    # A censored plain run makes that pair's upper end the lever over the cap.
    censored = [run(c, s, "A", 300.0, complete=False) for c in index for s in (0, 17, 29)] + [
        run(c, s, "T", 30.0) for c in index for s in (0, 17, 29)
    ]
    assert verdict(censored, index, keys)["verdict"] == "helps"
    slow = [run(c, s, "A", 10.0) for c in index for s in (0, 17, 29)] + [
        run(c, s, "T", 13.0) for c in index for s in (0, 17, 29)
    ]
    assert verdict(slow, index, keys)["verdict"] == "hurts"
    fewer = [run(c, s, "A", 10.0) for c in index for s in (0, 17, 29)] + [
        run(c, s, "T", 5.0, complete=(c, s) != ("c1", 0)) for c in index for s in (0, 17, 29)
    ]
    assert verdict(fewer, index, keys)["verdict"] == "hurts"


def test_a_committed_record_leaves_out_counters_an_arm_does_not_record() -> None:
    record = {
        "runs": [{"stages": [{"stage": "primary", "nodes": None, "seconds": 1.5}], "four": None}]
    }
    assert (
        committed_text(record)
        == '{"runs":[{"four":null,"stages":[{"seconds":1.5,"stage":"primary"}]}]}'
    )


def test_a_resumed_sitting_runs_the_pairs_left_and_keeps_each_pairs_latest_full_set() -> None:
    runs = timing_order()
    pairs = [runs[index : index + 2] for index in range(0, len(runs), 2)]
    earlier: list[dict[str, Any]] = [
        {"event": "stage_sample", "label": {"run": run}, "repeat": False} for run in range(7)
    ]
    earlier.append({"event": "cell_void", "runs": [2, 3], "repeat": False})
    left, owed = resumed_cells(pairs, earlier)
    assert [pair[0]["run"] for pair in left] == list(range(6, len(runs), 2))
    assert [[run["run"] for run in pair] for pair in owed] == [[2, 3]]

    def row(run: int, sitting: int) -> dict[str, Any]:
        label = {"seed": 0, "cell": "gw13-member1-w3", "run": run}
        return {"event": "stage_sample", "label": label, "sitting": sitting} | {
            "load": {"p_other_busy_pct": 1.0}
        }

    kept, void = kept_samples([row(6, 0), row(6, 1), row(7, 1)])
    assert kept == [row(6, 1), row(7, 1)]
    assert void == []

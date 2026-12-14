"""The admission reading's declared order and step 0 tasks."""

from __future__ import annotations

from collections import Counter

from tests.unit.device_horizon_admission import (
    MEMBERS,
    SEEDS,
    cell_order,
    step0_tasks,
    timing_order,
)
from tests.unit.device_horizon_stages import resumed_cells


def test_every_cell_runs_once_per_seed_in_the_declared_order() -> None:
    runs = timing_order()
    assert len(runs) == 2 * MEMBERS * len(SEEDS) == 90
    assert [run["run"] for run in runs] == list(range(90))
    assert Counter(run["cell"] for run in runs) == {cell: 3 for cell in cell_order()}
    # Block 0, member 1: odd, so the member's own count runs first; member 2 starts at FT0.
    assert [run["cell"] for run in runs[:4]] == [
        "gw15-member1-own",
        "gw15-member1-ft0",
        "gw15-member2-ft0",
        "gw15-member2-own",
    ]
    # The next block flips each member's order.
    assert runs[30]["cell"] == "gw15-member1-ft0" and runs[30]["seed"] == 17


def test_step0_has_both_references_and_the_class_check() -> None:
    tasks = step0_tasks()
    purposes = Counter((task["purpose"], task["budget"]) for task in tasks)
    assert purposes == {
        ("reference", "plain"): 30,
        ("reference", "transport"): 30,
        ("class_check", "transport"): 75,
    }
    assert all(
        (task["uniqueness_cap_seconds"] is not None) == (task["budget"] == "plain")
        for task in tasks
        if task["purpose"] == "reference"
    )


def test_a_resumed_sitting_runs_the_runs_left_and_the_owed_repeats() -> None:
    singles = [[run] for run in timing_order()]
    earlier = [
        {"event": "stage_sample", "label": {"run": index}, "repeat": None} for index in range(10)
    ] + [{"event": "cell_void", "runs": [4], "repeat": None}]
    left, owed = resumed_cells(singles, earlier)
    assert [cell[0]["run"] for cell in left] == list(range(10, 90))
    assert [cell[0]["run"] for cell in owed] == [4]

"""The stage-start reading's resumed order and its record's sittings, without a solver."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tests.unit.device_horizon_stages import resumed_cells, timing_order
from tests.unit.device_horizon_stages_record import latest_complete, probe_medians, worker_files


def sample(run: int, repeat: bool = False) -> dict[str, Any]:
    return {"event": "stage_sample", "label": {"run": run}, "repeat": repeat}


def cells() -> list[list[dict[str, Any]]]:
    runs = timing_order()
    return [runs[index : index + 3] for index in range(0, len(runs), 3)]


def test_without_an_earlier_sitting_every_cell_runs_and_nothing_is_owed() -> None:
    assert resumed_cells(cells(), []) == (cells(), [])


def test_a_resumed_sitting_runs_the_cells_left_then_the_repeats_still_owed() -> None:
    stopped = [sample(run) for run in range(48)] + [
        {"event": "cell_void", "runs": [42, 43, 44], "repeat": False},
        {"event": "cell_void", "runs": [45, 46, 47], "repeat": False},
    ]
    left, owed = resumed_cells(cells(), stopped)
    assert [cell[0]["run"] for cell in left] == list(range(48, len(timing_order()), 3))
    assert [[run["run"] for run in cell] for cell in owed] == [[42, 43, 44], [45, 46, 47]]


def test_a_partly_reported_cell_runs_again_and_a_repeated_cell_is_owed_nothing() -> None:
    earlier = [sample(run) for run in range(46)] + [
        {"event": "cell_void", "runs": [42, 43, 44], "repeat": False},
        *(sample(run, repeat=True) for run in (42, 43, 44)),
    ]
    left, owed = resumed_cells(cells(), earlier)
    assert left[0][0]["run"] == 45
    assert owed == []


def test_a_record_keeps_a_rerun_cells_latest_sitting_and_flags_probes_per_sitting() -> None:
    partial = [{"sitting": 0, "label": {"run": 45}}]
    full = [{"sitting": 1, "label": {"run": run}} for run in (45, 46, 47)]
    assert latest_complete(partial + full, 3) == full
    assert latest_complete(full, 3) == full
    probes = [{"sitting": 0, "probe": {"milliseconds": ms}} for ms in (300.0, 310.0, 320.0)]
    assert probe_medians([*probes, {"sitting": 1, "probe": {"milliseconds": 400.0}}]) == {
        0: 310.0,
        1: 400.0,
    }


def test_the_record_says_whether_each_sittings_worker_files_match(tmp_path: Path) -> None:
    morning = tmp_path / "morning.sha256"
    morning.write_text("aa *./assets/stages.worker-X.js\nbb *./index.html\n", encoding="utf-8")
    evening = tmp_path / "evening.sha256"
    evening.write_text("bb  index.html\naa  assets/stages.worker-X.js\n", encoding="utf-8")
    other = tmp_path / "other.sha256"
    other.write_text("cc *./assets/stages.worker-Y.js\nbb *./index.html\n", encoding="utf-8")
    assert worker_files([]) is None
    same = worker_files([morning, evening])
    assert same is not None and same["match"]
    assert same["by_sitting"][0] == {"assets/stages.worker-X.js": "aa", "index.html": "bb"}
    changed = worker_files([morning, other])
    assert changed is not None and not changed["match"]

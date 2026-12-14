"""The admission reading's driver: its order, its step 0 and its refusals."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from tests.unit import device_horizon_admission as driver
from tests.unit.device_horizon_admission_record import DECLARATION, cell_order, timing_order
from tests.unit.device_horizon_stages import sha256
from tests.unit.test_device_horizon_admission_record import outcome, records, step0_log


def test_every_cell_runs_once_per_seed_in_the_declared_order() -> None:
    runs = timing_order()
    assert len(runs) == 90
    assert [run["run"] for run in runs] == list(range(90))
    assert Counter((run["cell"], run["seed"]) for run in runs) == {
        (cell, seed): 1 for cell in cell_order() for seed in (0, 17, 29)
    }
    assert [run["seed"] for run in runs] == [0] * 30 + [17] * 30 + [29] * 30
    # Block 0, member 1: odd, so the member's own count runs first; member 2 starts at FT0.
    assert [run["cell"] for run in runs[:4]] == [
        "gw15-member1-own",
        "gw15-member1-ft0",
        "gw15-member2-ft0",
        "gw15-member2-own",
    ]
    # Block 1 flips each member's order.
    assert runs[30]["cell"] == "gw15-member1-ft0" and runs[30]["seed"] == 17


def test_step0_has_both_references_and_the_class_check() -> None:
    tasks = driver.step0_tasks()
    purposes = Counter((task["purpose"], task["budget"]) for task in tasks)
    assert purposes == {
        ("reference", "plain"): 30,
        ("reference", "transport"): 30,
        ("class_check", "transport"): 75,
    }
    assert all(task["seed"] == 0 and task["cap_seconds"] == 900 for task in tasks)
    assert all(
        (task["uniqueness_cap_seconds"] is not None) == (task["budget"] == "plain")
        for task in tasks
        if task["purpose"] == "reference"
    )


def timing_log(directory: Path, name: str, sitting: int, *rows: dict[str, Any]) -> Path:
    protocol = {
        "event": "protocol",
        "plan": "timing",
        "declaration": DECLARATION,
        "sitting": sitting,
        "declaration_sha256": "d",
        "population_fingerprint": {"x": 1},
    }
    path = directory / name
    path.write_text("".join(json.dumps(row) + "\n" for row in (protocol, *rows)), "utf-8")
    return path


def test_a_sitting_must_name_every_earlier_sitting_in_order(tmp_path: Path) -> None:
    first = timing_log(tmp_path, "a.jsonl", 0, outcome("opening", "search"))
    second = timing_log(tmp_path, "b.jsonl", 1)
    (tmp_path / "empty.jsonl").write_text("", "utf-8")
    found = driver.logs_in(tmp_path, "timing")
    assert list(found) == [first.resolve(), second.resolve()]
    assert driver.resume_problems(found, [first, second], "d", {"x": 1}) == []
    assert driver.resume_problems(found, [first], "d", {"x": 1})
    assert driver.resume_problems(found, [second, first], "d", {"x": 1})
    assert driver.resume_problems(found, [first, second], "e", {"x": 1})
    assert driver.resume_problems(found, [first, second], "d", {"x": 2})
    assert driver.frozen_rate(list(found.values())) == 63
    assert driver.frozen_rate([[outcome("opening", "search", accepted=False)]]) is None
    assert driver.resume_problems({}, [], "d", {"x": 1}) == []


def test_four_sittings_end_the_reading(tmp_path: Path) -> None:
    paths = [timing_log(tmp_path, f"{index}.jsonl", index) for index in range(4)]
    found = driver.logs_in(tmp_path, "timing")
    assert driver.resume_problems(found, paths, "d", {"x": 1}) == [
        "4 sittings have run; the reading has ended"
    ]


def test_step0_must_leave_both_classes_open() -> None:
    log = step0_log()
    log[0] |= {"declaration_sha256": "d"}
    found = log[0]["population_fingerprint"]
    assert driver.step0_problems(log, "d", found) == []
    assert driver.step0_problems(log, "e", found)
    assert driver.step0_problems(log, "d", found | {"players": 1})
    slow = records("Time limit reached")
    unproved = step0_log(**{"gw15-member2-ft4": {"records": slow}})
    unproved[0] |= {"declaration_sha256": "d"}
    assert driver.step0_problems(unproved, "d", found)


def test_the_worker_files_are_hashed_by_path(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "w.js").write_bytes(b"x")
    (tmp_path / "index.html").write_bytes(b"y")
    files = driver.worker_files(tmp_path)
    assert list(files) == ["assets/w.js", "index.html"]
    assert files["assets/w.js"] == sha256(b"x")


def test_the_operator_stops_through_the_file(tmp_path: Path) -> None:
    stop_file = tmp_path / "STOP"
    driver.operator_stop(stop_file)
    stop_file.write_text("the owner needs the PC\n", "utf-8")
    with pytest.raises(driver.Stop) as stop:
        driver.operator_stop(stop_file)
    assert (stop.value.cause, stop.value.reason) == ("operator", "the owner needs the PC")

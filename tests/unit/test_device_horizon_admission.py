"""The admission reading's driver: its order, its step 0, its refusals and its stop rows."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from tests.unit import device_horizon_admission as driver
from tests.unit import device_horizon_admission_record as rules
from tests.unit.device_horizon_admission_record import DECLARATION, cell_order, timing_order
from tests.unit.device_horizon_stages import sha256
from tests.unit.test_device_horizon_admission_record import (
    FILES,
    REFERENCES,
    cut,
    light,
    outcome,
    records,
    sample,
    sitting,
    step0_log,
)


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


# The log directory and the refusals.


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
    found = rules.logs_in(tmp_path, "timing")
    assert list(found) == [first.resolve(), second.resolve()]
    assert driver.resume_problems(found, [first, second], "d", {"x": 1}) == []
    assert driver.resume_problems(found, [first], "d", {"x": 1})
    assert driver.resume_problems(found, [second, first], "d", {"x": 1})
    assert driver.resume_problems(found, [first, second], "e", {"x": 1})
    assert driver.resume_problems(found, [first, second], "d", {"x": 2})
    assert driver.frozen_rate(list(found.values())) == 63
    assert driver.frozen_rate([[outcome("opening", "search", accepted=False)]]) is None
    assert driver.resume_problems({}, [], "d", {"x": 1}) == []


def test_a_log_under_any_name_must_be_named(tmp_path: Path) -> None:
    first = timing_log(tmp_path, "a.jsonl", 0)
    hidden = timing_log(tmp_path, "sitting1.txt", 1)
    found = rules.logs_in(tmp_path, "timing")
    assert list(found) == [first.resolve(), hidden.resolve()]
    assert driver.resume_problems(found, [first], "d", {"x": 1})
    assert driver.resume_problems(found, [first, hidden], "d", {"x": 1}) == []


def test_only_a_file_with_no_complete_row_may_stand_beside_the_logs(tmp_path: Path) -> None:
    log = timing_log(tmp_path, "a.jsonl", 0)
    (tmp_path / "empty.jsonl").write_text("", "utf-8")
    (tmp_path / "cut.jsonl").write_text('{"event": "proto', "utf-8")
    (tmp_path / "notes.txt").write_text('{"event": "note"}\n', "utf-8")
    (tmp_path / "folder").mkdir()
    assert [rules.rowless(tmp_path / name) for name in ("empty.jsonl", "cut.jsonl")] == [True] * 2
    assert not rules.rowless(log) and not rules.rowless(tmp_path / "notes.txt")
    assert not rules.rowless(tmp_path / "folder")
    _, other = rules.reading_logs(tmp_path)
    assert sorted(path.name for path in other if not rules.rowless(path)) == [
        "folder",
        "notes.txt",
    ]


def test_four_sittings_leave_only_a_closing_only_invocation() -> None:
    owed_runs = [sample(run) for run in range(90)]
    logs = [sitting(k, [], opening=False, closing=None) for k in range(3)]
    logs.append(sitting(3, owed_runs, stop="operator", closing=None))
    assert driver.plan_problems("close", logs, [], REFERENCES) == []
    assert driver.plan_problems("timing", logs, [], REFERENCES) == [
        "4 sittings have run; only the closing-only invocation is left"
    ]
    closed = [outcome("closing", "check")]
    assert driver.plan_problems("close", logs, [closed], REFERENCES) == [
        "the reading has ended; build its record"
    ]
    assert driver.plan_problems("close", [], [], REFERENCES) == [
        "a closing-only invocation follows only a fourth sitting that was never closed"
    ]
    done = [sitting(0, owed_runs)]
    assert driver.plan_problems("timing", done, [], REFERENCES) == [
        "the reading has ended; build its record"
    ]


def test_step0_runs_once_more_only_after_an_outside_end() -> None:
    outside = step0_log()[:10]
    stopped = [*outside, {"event": "stop", "cause": "exception", "reason": "x"}]
    assert driver.step0_run_problems([]) == []
    assert driver.step0_run_problems([outside]) == []
    assert driver.step0_run_problems([stopped]) == [
        "step 0 stopped, or ended early twice; the reading has ended not determined"
    ]
    assert driver.step0_run_problems([outside, outside[:3]])
    assert driver.step0_run_problems([step0_log()]) == ["step 0 has finished; it runs once"]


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


def test_what_an_earlier_step0_log_found_stops_the_reading() -> None:
    log = step0_log()
    log[0] |= {"declaration_sha256": "d"}
    found = log[0]["population_fingerprint"]
    witness = {"gw15-member1-ft0/plain": {"uniqueness": {"verdict": "INVALID_WITNESS"}}}
    earlier = cut(step0_log(**witness), "gw15-member2-ft0")
    earlier[0] |= {"declaration_sha256": "d"}
    problems = driver.step0_problems(log, "d", found, [earlier])
    assert problems and all(problem.startswith("earlier step 0: ") for problem in problems)
    clean = cut(step0_log(), "gw15-member2-ft0")
    clean[0] |= {"declaration_sha256": "d"}
    assert driver.step0_problems(log, "d", found, [clean]) == []
    clean[0] |= {"declaration_sha256": "e"}
    assert driver.step0_problems(log, "d", found, [clean]) == [
        "a step 0 log ran under another text of the declaration"
    ]


def test_a_sitting_runs_only_the_code_step0_ran() -> None:
    code = {path: "a" * 64 for path in rules.CODE_FILES}
    step0 = {"code_sha256": code, "load_rule": {"script_sha256": "s"}}
    assert driver.code_problems(step0, code, "s") == []
    changed = code | {rules.CODE_FILES[2]: "b" * 64}
    assert driver.code_problems(step0, changed, "s") == [
        "the code differs from step 0's: tests/unit/device_horizon_admission.py"
    ]
    assert driver.code_problems(step0, code, "t") == ["the load script differs from step 0's"]
    assert driver.code_problems({}, code, "s")
    first = step0 | {"declaration_sha256": "d", "population_fingerprint": {"x": 1}}
    assert driver.same_reading(first, "d", {"x": 1}, code, "s") == []
    assert driver.same_reading(first, "e", {"x": 2}, changed, "s") == [
        "the first step 0 ran under another text of the declaration",
        "the first step 0 read another population",
        "the code differs from step 0's: tests/unit/device_horizon_admission.py",
    ]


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


# The machine.


EVENTS = (
    "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
    "<Provider Name='Microsoft-Windows-Kernel-Power' Guid='{0}'/><EventID>42</EventID>"
    "<TimeCreated SystemTime='2026-12-01T10:00:00.1234567Z'/></System></Event>"
    "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
    "<Provider Name='Microsoft-Windows-Power-Troubleshooter'/><EventID>1</EventID>"
    "<TimeCreated SystemTime='2026-12-01T11:00:00.0000000Z'/></System>"
    "<EventData><Data Name='SleepTime'>x</Data></EventData></Event>"
)


def test_the_system_logs_sleep_events_are_read_from_its_xml() -> None:
    assert driver.system_events(EVENTS) == [
        {
            "provider": "Microsoft-Windows-Kernel-Power",
            "id": 42,
            "time": "2026-12-01T10:00:00.1234567Z",
        },
        {
            "provider": "Microsoft-Windows-Power-Troubleshooter",
            "id": 1,
            "time": "2026-12-01T11:00:00.0000000Z",
        },
    ]
    assert driver.system_events("") == []
    assert driver.system_events("\r\n") == []


# The timed sitting's stop rows and its work, with the browser and the solves replaced.


class Browser:
    """A pinned browser that starts, or fails to start as a real one can."""

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails

    def __enter__(self) -> object:
        if self.fails:
            raise RuntimeError("Own runtime did not load")
        return object()

    def __exit__(self, *exc: object) -> None:
        return None


def sit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    calibration: Any,
    plan: str = "timing",
    frozen: int | None = None,
    browser: Browser | None = None,
) -> list[dict[str, Any]]:
    monkeypatch.setattr(driver, "pinned_browser", lambda *args: browser or Browser())
    monkeypatch.setattr(driver, "calibration", calibration)
    rows: list[dict[str, Any]] = [
        {"event": "protocol", "plan": plan, "sitting": 0},
        {"event": "worker_files", "files": FILES},
    ]
    script, stop_file = tmp_path / "load.ps1", tmp_path / "STOP"
    cells: dict[str, Any] = {cell: {} for cell in cell_order()}
    earlier: list[list[dict[str, Any]]] = []
    driver.timed_sitting(
        rows.append, rows, earlier, REFERENCES, cells, {}, frozen, script, stop_file, plan
    )
    return rows[2:]


def stops(rows: list[dict[str, Any]]) -> list[str]:
    return [row["cause"] for row in rows if row["event"] == "stop"]


def test_a_browser_that_fails_to_start_writes_a_stop_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows: list[dict[str, Any]] = []
    monkeypatch.setattr(driver, "pinned_browser", lambda *args: Browser(fails=True))
    cells: dict[str, Any] = {}
    with pytest.raises(RuntimeError, match="did not load"):
        driver.timed_sitting(
            rows.append, rows, [], {}, cells, {}, None, tmp_path, tmp_path / "STOP", "timing"
        )
    assert stops(rows) == ["exception"] and "did not load" in rows[-1]["reason"]


def test_a_stop_writes_one_stop_row_and_an_exception_is_raised_after_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def stopped(*args: Any) -> tuple[bool, int]:
        raise driver.Stop("operator", "the owner needs the PC")

    assert stops(sit(monkeypatch, tmp_path, stopped)) == ["operator"]

    def broken(*args: Any) -> tuple[bool, int]:
        raise RuntimeError("The kernel's checksums differ within a calibration pair")

    rows: list[dict[str, Any]] = []
    monkeypatch.setattr(driver, "calibration", broken)
    monkeypatch.setattr(driver, "pinned_browser", lambda *args: Browser())
    cells: dict[str, Any] = {}
    with pytest.raises(RuntimeError, match="checksums"):
        driver.timed_sitting(
            rows.append, rows, [], {}, cells, {}, None, tmp_path, tmp_path / "STOP", "timing"
        )
    assert stops(rows) == ["exception"]


def test_a_refused_opening_ends_the_sitting_before_its_first_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refused(controller: Any, emit: Any, *args: Any) -> tuple[bool, int | None]:
        emit(outcome("opening", "search", accepted=False))
        return False, None

    rows = sit(monkeypatch, tmp_path, refused)
    assert stops(rows) == ["calibration"]
    assert not any(row["event"] == "run_started" for row in rows)


def test_a_sitting_runs_the_owed_work_in_order_then_its_closing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[str, int | None]] = []

    def calibration(
        controller: Any, emit: Any, script: Path, stop_file: Path, purpose: str, frozen: Any
    ) -> tuple[bool, int]:
        calls.append((purpose, frozen))
        emit(outcome(purpose, "search" if frozen is None else "check"))
        return True, 63

    attempts: Counter[int] = Counter()

    def admission_run(
        controller: Any, emit: Any, cell: Any, run: Any, label: Any, rate: int, before: Any
    ) -> None:
        attempts[run["run"]] += 1
        emit({"event": "run_started", **label})
        first_light = run["run"] == 3 and attempts[3] == 1
        emit(light(run["run"]) if first_light else sample(run["run"]))

    monkeypatch.setattr(driver, "quiet", lambda *args: {})
    monkeypatch.setattr(driver, "admission_run", admission_run)
    rows = sit(monkeypatch, tmp_path, calibration)
    assert calls == [("opening", None), ("closing", 63)]
    started = [row["run"] for row in rows if row["event"] == "run_started"]
    assert started == [*range(90), 3]
    assert rows[-1] == {"event": "sitting_finished", "attempts": 91}
    assert stops(rows) == []


def test_the_closing_only_invocation_runs_the_check_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[str, int | None]] = []

    def calibration(
        controller: Any, emit: Any, script: Path, stop_file: Path, purpose: str, frozen: Any
    ) -> tuple[bool, int]:
        calls.append((purpose, frozen))
        return True, 63

    rows = sit(monkeypatch, tmp_path, calibration, plan="close", frozen=63)
    assert calls == [("closing", 63)] and rows == [{"event": "close_finished"}]

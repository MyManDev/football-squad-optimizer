"""The admission reading's driver: its order, its step 0, its refusals and its stop rows."""

from __future__ import annotations

import collections
import datetime
import json
import subprocess
import sys
import threading
import types
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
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


def test_a_sitting_runs_only_the_commit_and_code_step0_ran() -> None:
    code = {path: "a" * 64 for path in rules.CODE_FILES}
    step0 = {"head": "h", "code_sha256": code, "load_rule": {"script_sha256": "s"}}
    assert driver.code_problems(step0, code, "s", "h") == []
    assert driver.code_problems(step0, code, "s", "g") == [
        "the checkout is at g, not at step 0's commit h"
    ]
    changed = code | {rules.CODE_FILES[2]: "b" * 64}
    assert driver.code_problems(step0, changed, "s", "h") == [
        "the code differs from step 0's: tests/unit/device_horizon_admission.py"
    ]
    assert driver.code_problems(step0, code, "t", "h") == ["the load script differs from step 0's"]
    assert driver.code_problems({}, code, "s", "h")
    first = step0 | {"declaration_sha256": "d", "population_fingerprint": {"x": 1}}
    assert driver.same_reading(first, "d", {"x": 1}, code, "s", "h") == []
    assert driver.same_reading(first, "e", {"x": 2}, changed, "s", "g") == [
        "the first step 0 ran under another text of the declaration",
        "the first step 0 read another population",
        "the checkout is at g, not at step 0's commit h",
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


def test_a_stop_file_that_cannot_be_read_still_stops_the_work(tmp_path: Path) -> None:
    # A reason not written as UTF-8 is kept as far as it can be read.
    stop_file = tmp_path / "STOP"
    stop_file.write_bytes(b"caf\xe9")
    with pytest.raises(driver.Stop) as stop:
        driver.operator_stop(stop_file)
    assert (stop.value.cause, stop.value.reason) == ("operator", "caf\ufffd")
    # A name that cannot be opened as a file stops the work all the same, as a file that
    # Windows refuses to open while it is renamed into place does.
    folder = tmp_path / "folder" / "STOP"
    folder.mkdir(parents=True)
    with pytest.raises(driver.Stop) as stop:
        driver.operator_stop(folder)
    assert (stop.value.cause, stop.value.reason) == ("operator", "the stop file could not be read")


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


def wevtutil(monkeypatch: pytest.MonkeyPatch, result: Any) -> list[list[str]]:
    """Replace the System log query: return the result, or raise it."""
    calls: list[list[str]] = []

    def run(args: list[str], **kwargs: Any) -> Any:
        calls.append(args)
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(subprocess, "run", run)
    return calls


SINCE = datetime.datetime(2026, 12, 15, 10, 0, 0, 123456, tzinfo=datetime.UTC)


def test_the_system_log_check_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = wevtutil(monkeypatch, types.SimpleNamespace(returncode=0, stdout=EVENTS, stderr=""))
    found = driver.sleep_check(SINCE)
    assert found["from"] == "2026-12-15T10:00:00.123Z" and len(found["events"]) == 2
    assert calls[0][:3] == ["wevtutil", "qe", "System"]
    assert "TimeCreated[@SystemTime>='2026-12-15T10:00:00.123Z']" in calls[0][3]
    for result in (
        subprocess.TimeoutExpired(cmd="wevtutil", timeout=60),
        FileNotFoundError(2, "wevtutil"),
        types.SimpleNamespace(returncode=5, stdout="", stderr="Access is denied."),
        types.SimpleNamespace(returncode=0, stdout="<Event><bad", stderr=""),
        types.SimpleNamespace(returncode=0, stdout=EVENTS.replace(">42<", ">x<"), stderr=""),
    ):
        wevtutil(monkeypatch, result)
        unread = driver.sleep_check(SINCE)
        assert unread["events"] is None and unread["error"], result
        assert rules.instant(unread["to"]) is not None


# The attempt and the calibration pair, with the controller, the processor readings and the
# System log replaced.


Times = collections.namedtuple("Times", "user system idle")


def processors(monkeypatch: pytest.MonkeyPatch, other_busy: float = 0.0) -> None:
    """psutil, with the performance cores outside the timed set busy at the given percent
    from the attempt's start to its next reading of processor times."""
    readings = [[Times(0.0, 0.0, 0.0)] * 32]
    later = []
    for cpu in range(32):
        if cpu in driver.TIMED_CPUS:
            later.append(Times(10.0, 0.0, 0.0))
        elif cpu < 16:
            later.append(Times(other_busy / 10, 0.0, 10.0 - other_busy / 10))
        else:
            later.append(Times(0.0, 0.0, 10.0))
    readings.append(later)
    fake = types.ModuleType("psutil")
    fake.cpu_percent = lambda *args, **kwargs: [0.0] * 32  # type: ignore[attr-defined]
    fake.cpu_times = lambda *args, **kwargs: readings.pop(0)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psutil", fake)


class Job:
    def configure(self, rate: int) -> dict[str, Any]:
        return {"rate": rate}

    def verify(self, cpus: list[int]) -> dict[str, Any]:
        return {"cpus": cpus}


class FakeController:
    """Answers an admission run with its replies in turn; the report carries the run's label."""

    def __init__(self, *replies: dict[str, Any], broken: bool = False) -> None:
        self.job = Job()
        self.replies = list(replies)
        self.broken = broken
        self.sent: list[dict[str, Any]] = []

    def send(self, command: dict[str, Any]) -> None:
        if self.broken:
            raise BrokenPipeError(32, "The pipe is being closed")
        self.sent.append(command)

    def receive(self) -> dict[str, Any]:
        reply = self.replies.pop(0)
        if reply["event"] == "stage_probe":
            label = self.sent[-1]["label"]
            slowdown = 1.0 if label["rate"] == rules.FULL_RATE else 4.3
            row = {"milliseconds": 1000.0 * slowdown, "checksum": 7}
            return reply | {"repeats": [row] * 5}
        return reply | {"label": self.sent[-1]["label"]}


def report(**change: Any) -> dict[str, Any]:
    """The controller's report of run 0 (the driver adds its load and sleep check)."""
    row = sample(0, **change)
    for key in ("load", "sleep"):
        row.pop(key)
    return row


def attempt(controller: Any, rows: list[dict[str, Any]]) -> None:
    """Run 0's first attempt in sitting 0, its rows written after the sitting's opening."""
    run = timing_order()[0]
    label = run | {"class": "ft1-5", "reason": None, "sitting": 0, "rate": 63}
    driver.admission_run(controller, rows.append, {"document": {}, "entry": {}}, run, label, 63, {})


def raising_check(since: datetime.datetime) -> dict[str, Any]:
    raise subprocess.TimeoutExpired(cmd="wevtutil", timeout=60)


def clean_check(since: datetime.datetime) -> dict[str, Any]:
    return {"from": driver.check_start(since), "to": driver.now().isoformat(), "events": []}


def verdict_of(rows: list[dict[str, Any]], closed: bool = True) -> tuple[str, Any]:
    logs = [[*rows, outcome("closing", "check")]] if closed else [rows, sitting(1, [])]
    state = rules.run_verdicts(logs, REFERENCES, provisional_last=False)[0]
    return state["verdict"], state["owed_reason"]


def test_a_system_log_check_that_raises_still_writes_the_attempts_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processors(monkeypatch)
    monkeypatch.setattr(driver, "sleep_check", raising_check)
    rows = sitting(0, [], closing=None)
    with pytest.raises(RuntimeError, match="could not be read: TimeoutExpired"):
        attempt(FakeController({"event": "stage_sample"} | report()), rows)
    assert [row["event"] for row in rows[-2:]] == ["run_started", "stage_sample"]
    assert rows[-1]["sleep"]["events"] is None and "TimeoutExpired" in rows[-1]["sleep"]["error"]
    # The row voids nothing: the run passes on its timers once its sitting is closed.
    assert verdict_of(rows) == ("pass", None)


def test_unreadable_system_log_output_still_writes_the_attempts_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processors(monkeypatch)
    wevtutil(monkeypatch, types.SimpleNamespace(returncode=0, stdout="<Event><bad", stderr=""))
    rows = sitting(0, [], closing=None)
    with pytest.raises(RuntimeError, match="could not be read: ParseError"):
        attempt(FakeController({"event": "stage_sample"} | report()), rows)
    assert rows[-1]["event"] == "stage_sample" and rows[-1]["sleep"]["events"] is None
    assert verdict_of(rows) == ("pass", None)


def test_a_line_rows_unread_check_is_written_and_the_attempt_finishes_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processors(monkeypatch)
    clock = [SINCE + datetime.timedelta(seconds=30 * step) for step in range(10)]
    monkeypatch.setattr(driver, "now", lambda: clock.pop(0))
    calls: list[datetime.datetime] = []

    def check(since: datetime.datetime) -> dict[str, Any]:
        calls.append(since)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(cmd="wevtutil", timeout=60)
        return clean_check(since)

    monkeypatch.setattr(driver, "sleep_check", check)
    rows = sitting(0, [], closing=None)
    slow = report(elapsed_seconds=70.0, outer_elapsed_seconds=70.5)
    line = {"event": "line_crossed", "seconds": 60.0}
    with pytest.raises(RuntimeError, match="could not be read: TimeoutExpired"):
        attempt(FakeController(line, {"event": "stage_sample"} | slow), rows)
    assert [row["event"] for row in rows[-3:]] == ["run_started", "line_crossed", "stage_sample"]
    assert rows[-2]["sleep"]["events"] is None and rows[-1]["sleep"]["events"] == []
    # Both checks start at the attempt's start, the time taken before the request was sent.
    assert calls == [SINCE, SINCE]
    # The unread line-row check voids nothing: the attempt is judged at the line.
    assert verdict_of(rows) == ("fail", None)


def test_the_cap_and_baselines_come_first_then_started_send_and_run_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    processors(monkeypatch)
    fake = sys.modules["psutil"]
    cpu_percent, cpu_times = fake.cpu_percent, fake.cpu_times

    def percent(*args: Any, **kwargs: Any) -> Any:
        order.append("cpu_percent")
        return cpu_percent(*args, **kwargs)

    def times(*args: Any, **kwargs: Any) -> Any:
        order.append("cpu_times")
        return cpu_times(*args, **kwargs)

    monkeypatch.setattr(fake, "cpu_percent", percent)
    monkeypatch.setattr(fake, "cpu_times", times)
    real_now = driver.now

    def now() -> datetime.datetime:
        order.append("now")
        return real_now()

    monkeypatch.setattr(driver, "now", now)
    monkeypatch.setattr(driver, "sleep_check", lambda since: {"from": "f", "to": "t", "events": []})

    class RecordingJob(Job):
        def configure(self, rate: int) -> dict[str, Any]:
            order.append("configure")
            return super().configure(rate)

    class Recording(FakeController):
        def send(self, command: dict[str, Any]) -> None:
            order.append("send")
            super().send(command)

    controller: Any = Recording({"event": "stage_sample"} | report())
    controller.job = RecordingJob()
    rows: list[dict[str, Any]] = []

    def emit(row: dict[str, Any]) -> None:
        if row["event"] == "run_started":
            order.append("run_started")
        rows.append(row)

    run = timing_order()[0]
    label = run | {"class": "ft1-5", "reason": None, "sitting": 0, "rate": 63}
    driver.admission_run(controller, emit, {"document": {}, "entry": {}}, run, label, 63, {})
    assert order[0] == "configure"
    assert sorted(order[1:3]) == ["cpu_percent", "cpu_times"]
    assert order[3:6] == ["now", "send", "run_started"]
    assert rows[-1]["cpu_rate"] == {"rate": 63}


def test_a_line_row_carries_the_load_up_to_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(driver, "sleep_check", clean_check)
    slow = report(elapsed_seconds=70.0, outer_elapsed_seconds=70.5)
    line = {"event": "line_crossed", "seconds": 60.0}
    for other_busy, settled in ((0.0, ("fail", None)), (50.0, ("owed", "void_load"))):
        processors(monkeypatch, other_busy)
        rows = sitting(0, [], closing=None)
        controller = FakeController(line, {"event": "stage_sample"} | slow)
        attempt(controller, rows)
        assert [row["event"] for row in rows[-3:]] == [
            "run_started",
            "line_crossed",
            "stage_sample",
        ]
        assert rows[-2]["load"]["p_other_busy_pct"] == other_busy
        assert rows[-2]["load"]["p_timed_busy_pct"] == 100.0 and rows[-2]["sleep"]["events"] == []
        assert controller.sent[0]["command"] == "admission-run"
        assert verdict_of(rows) == settled


def test_a_request_that_never_left_the_driver_is_no_attempt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    processors(monkeypatch)
    broken = FakeController(broken=True)
    monkeypatch.setattr(driver, "pinned_browser", lambda *args: ControllerBrowser(broken))
    monkeypatch.setattr(driver, "quiet", lambda *args: {})

    def calibration(controller: Any, emit: Any, *args: Any) -> tuple[bool, int]:
        emit(outcome("opening", "search"))
        return True, 63

    monkeypatch.setattr(driver, "calibration", calibration)
    rows = sitting(0, [], closing=None, opening=None)
    cells: dict[str, Any] = {cell: {"document": {}, "entry": {}} for cell in cell_order()}
    with pytest.raises(BrokenPipeError):
        driver.timed_sitting(
            rows.append,
            rows,
            [],
            REFERENCES,
            cells,
            {},
            None,
            tmp_path,
            tmp_path / "STOP",
            "timing",
        )
    assert [row["event"] for row in rows[2:]] == ["calibration_outcome", "stop"]
    assert verdict_of(rows, closed=False) == ("owed", None)


def test_a_calibration_pair_is_written_before_an_unread_system_log_ends_the_sitting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    processors(monkeypatch)
    monkeypatch.setattr(driver, "quiet", lambda *args: {})
    monkeypatch.setattr(driver, "sleep_check", raising_check)
    rows = sitting(0, [sample(0)], closing=None)
    label = {"purpose": "closing", "procedure": "check", "attempt": 0, "role": "first"}
    controller: Any = FakeController({"event": "stage_probe"}, {"event": "stage_probe"})
    with pytest.raises(RuntimeError, match="could not be read"):
        driver.calibration_pair(controller, rows.append, tmp_path, label, 63)
    assert rows[-1]["event"] == "calibration_pair" and rows[-1]["ratio"] == pytest.approx(4.3)
    assert rows[-1]["sleep"]["events"] is None
    # The logged pair outside the band fails the closing it began, so the sitting is void.
    assert verdict_of(rows, closed=False) == ("owed", "void_sitting")


def test_processor_times_give_each_processors_busy_percent() -> None:
    before = [Times(1.0, 1.0, 8.0), Times(0.0, 0.0, 0.0), Times(5.0, 0.0, 0.0)]
    after = [Times(2.0, 2.0, 16.0), Times(0.0, 0.0, 0.0), Times(4.0, 0.0, 1.0)]
    assert driver.busy_between(before, after) == [20.0, 0.0, 0.0]


def test_a_processor_time_that_goes_back_counts_as_zero() -> None:
    # 1.2 s of work in 10 s is 12 percent; adding the system time that went back would give
    # 0.2 s in 9 s.
    assert driver.busy_between([Times(100.0, 50.0, 800.0)], [Times(101.2, 49.0, 808.8)]) == [12.0]
    assert driver.busy_between([Times(5.0, 0.0, 0.0)], [Times(4.0, 0.0, 2.0)]) == [0.0]


def test_busy_percent_is_rounded_as_psutil_rounds_it() -> None:
    zero = [Times(0.0, 0.0, 0.0)]
    assert driver.busy_between(zero, [Times(1.0, 0.0, 2.0)]) == [33.3]
    # The share is taken before it is multiplied by 100: the other order gives 14.7 here.
    assert driver.busy_between(zero, [Times(0.059, 0.0, 0.341)]) == [14.8]
    # Each processor is rounded before the mean, so other performance cores at 10.04 percent
    # give 10.0, which is quiet.
    after = [
        Times(10.0, 0.0, 0.0)
        if cpu in driver.TIMED_CPUS
        else Times(1.004, 0.0, 8.996)
        if cpu < 16
        else Times(0.0, 0.0, 10.0)
        for cpu in range(32)
    ]
    load = driver.load_since(driver.busy_between(zero * 32, after), list(driver.TIMED_CPUS))
    assert load["p_other_busy_pct"] == 10.0
    assert not rules.loaded({"load": load})


# Step 0's stop file, with the Node and service work replaced.


def step0_with_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[list[dict[str, Any]], list[int], set[Path]]:
    """Step 0 with the operator's stop asked once the second Node task has started. The stop
    is held in memory, so no reading of a file still being written can race the work; the
    file's own reading has its own tests."""
    stop_file = tmp_path / "STOP"
    asked = threading.Event()
    read: set[Path] = set()
    rows: list[dict[str, Any]] = []
    started: list[int] = []

    def operator_stop(path: Path) -> None:
        read.add(path)
        if asked.is_set():
            raise driver.Stop("operator", "test")

    def node_worker(tasks: Any, emit: Any, build_name: Any = None, between: Any = None) -> None:
        for task in tasks:
            if between is not None:
                between()
            started.append(task["task"])
            emit({"event": "node_stage_sample", "label": {"task": task["task"]}})
            if len(started) == 2:
                asked.set()

    monkeypatch.setattr(driver, "operator_stop", operator_stop)
    monkeypatch.setattr(driver, "node_worker", node_worker)
    monkeypatch.setattr(driver, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(
        driver, "service_reference", lambda data, name: {"event": "service_reference", "cell": name}
    )
    cells: dict[str, Any] = {
        task["cell"]: {"document": {}, "entry": {}} for task in driver.step0_tasks()
    }
    driver.step0_work(tmp_path, cells, rows.append, stop_file, 1, 1)
    return rows, started, read


def test_a_step0_stop_writes_its_stop_row_and_starts_no_further_task(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows, started, read = step0_with_stop(monkeypatch, tmp_path)
    stops = [row for row in rows if row["event"] == "stop"]
    assert [row["cause"] for row in stops] == ["operator"]
    assert not any(row["event"] == "step0_finished" for row in rows)
    assert len(started) == 2 and read == {tmp_path / "STOP"}


# The driver's refusals before any work, with every side effect replaced.


class Reached(Exception):
    """A collaborator the test forbids was reached."""


def forbid(name: str) -> Any:
    def call(*args: Any, **kwargs: Any) -> Any:
        raise Reached(name)

    return call


def driver_main(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *argv: str) -> Path:
    logs = tmp_path / "logs"
    logs.mkdir(exist_ok=True)
    script = tmp_path / "pcore-load.ps1"
    script.write_bytes(b"s")
    monkeypatch.setitem(sys.modules, "psutil", types.ModuleType("psutil"))
    bench = types.ModuleType("tests.unit.device_horizon_benchmark")
    bench.cpu_topology = forbid("cpu_topology")  # type: ignore[attr-defined]
    bench.wasm_contract = forbid("wasm_contract")  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tests.unit.device_horizon_benchmark", bench)

    def check_output(args: list[str], **kwargs: Any) -> Any:
        if "status" in args:
            return ""
        if "rev-parse" in args:
            return "h\n"
        return b"x"

    monkeypatch.setattr(subprocess, "check_output", check_output)
    monkeypatch.setattr(subprocess, "run", forbid("build"))
    monkeypatch.setattr(driver, "LOG_DIR", logs)
    monkeypatch.setattr(driver, "STOP_FILE", logs / "STOP")
    monkeypatch.setattr(driver, "population", lambda data: ({}, {"members": []}, {"f": 1}))
    monkeypatch.setattr(driver, "population_problems", lambda fingerprint: [])
    monkeypatch.setattr(driver, "keep_awake", forbid("keep_awake"))
    monkeypatch.setattr(driver, "release_awake", lambda: None)
    monkeypatch.setattr(driver, "pinned_browser", forbid("pinned_browser"))
    base = ["--data", str(tmp_path), "--load-script", str(script)]
    monkeypatch.setattr(sys, "argv", ["driver", *base, *argv])
    return logs


def first_step0(**change: Any) -> dict[str, Any]:
    """The protocol of a first step 0 that ended from outside, at this test's commit."""
    x = sha256(b"x")
    return {
        "event": "protocol",
        "plan": "step0",
        "utc": "2026-12-15T00:00:00+00:00",
        "head": "h",
        "declaration": DECLARATION,
        "declaration_sha256": x,
        "population_fingerprint": {"f": 1},
        "code_sha256": {path: x for path in rules.CODE_FILES},
        "load_rule": {"script_sha256": sha256(b"s")},
        "build_sha256": {"worker_files": {}, "node_bundle": "other"},
    } | change


def test_the_driver_writes_only_jsonl_logs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    logs = driver_main(monkeypatch, tmp_path, "--plan", "step0")
    sys.argv += ["--output", str(logs / "step0.txt")]
    with pytest.raises(ValueError, match=r"are \.jsonl files in"):
        driver.main()


def test_the_driver_refuses_a_foreign_entry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    logs = driver_main(monkeypatch, tmp_path, "--plan", "step0")
    (logs / "notes.txt").write_text('{"event": "note"}\n', encoding="utf-8")
    (logs / "cut.jsonl").write_text('{"event": "proto', encoding="utf-8")
    sys.argv += ["--output", str(logs / "step0.jsonl")]
    with pytest.raises(ValueError, match=r"not logs of this reading: notes\.txt$"):
        driver.main()


def test_the_driver_refuses_another_commit_before_it_builds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    logs = driver_main(monkeypatch, tmp_path, "--plan", "step0")
    (logs / "first.jsonl").write_text(json.dumps(first_step0(head="g")) + "\n", encoding="utf-8")
    sys.argv += ["--output", str(logs / "second.jsonl")]
    with pytest.raises(ValueError, match="the checkout is at h, not at step 0's commit g"):
        driver.main()


@pytest.mark.parametrize("plan", ["timing", "close"])
def test_a_sitting_at_another_commit_is_refused_before_it_builds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, plan: str
) -> None:
    logs = driver_main(monkeypatch, tmp_path, "--plan", plan)
    step0 = step0_log()
    step0[0] = step0[0] | first_step0(head="g")
    path = logs / "step0.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in step0), encoding="utf-8")
    sys.argv += ["--output", str(logs / "sitting0.jsonl"), "--step0", str(path)]
    with pytest.raises(ValueError, match="the checkout is at h, not at step 0's commit g"):
        driver.main()


def test_the_driver_refuses_another_build(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    logs = driver_main(monkeypatch, tmp_path, "--plan", "step0")
    # A first step 0 that ended from outside may run once more, on the same build.
    (logs / "first.jsonl").write_text(json.dumps(first_step0()) + "\n", encoding="utf-8")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "stages.worker.js").write_bytes(b"w")
    bundle = tmp_path / "node.mjs"
    bundle.write_bytes(b"n")
    line = json.dumps({"browserDist": str(dist), "nodeBundle": str(bundle)})
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=line + "\n")
    )
    sys.argv += ["--output", str(logs / "second.jsonl")]
    with pytest.raises(ValueError, match="build differs"):
        driver.main()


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


class ControllerBrowser(Browser):
    """A pinned browser that hands over the given controller."""

    def __init__(self, controller: object) -> None:
        super().__init__()
        self.controller = controller

    def __enter__(self) -> object:
        return self.controller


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

"""Opt-in admission reading of three-week device plans with the budget rows; writes no capture.

Declared in docs/research/device_window_admission_w3_prereg.md. The declared rules live in
tests/unit/device_horizon_admission_record.py, which this driver uses to choose each
sitting's work and the record builder uses to judge the logs. The plans share the stage
driver's controller, built into their own directories:

- ``order``: print the declared timed order;
- ``step0``: untimed Node references with and without the rows, uniqueness checks, the
  free-transfer class check and the unchanged service planner's references;
- ``timing``: one sitting through one pinned Chromium dedicated worker inside the
  driver's own CPU job, capped at the 4-times worker profile, with the declared
  calibrations, stops and resume;
- ``close``: after a fourth sitting that ran an attempt and was never closed, the check of
  the frozen rate alone, which closes it.

The population is every ordinary-league member of the GW15 decision capture, as
tests/unit/device_horizon_captured.py builds them from the main checkout's ``data/``,
each at its own free transfers and at none. Every log of the reading goes to one
directory of the checkout it runs in, which holds nothing but those logs and the stop
file, and every invocation reads every file there.
"""

from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
import json
import statistics
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    wait,
)
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from tests.unit.device_horizon_admission_record import (
    ADMISSION_LINE_SECONDS,
    BAND,
    CALIBRATION_REPEATS,
    CALIBRATION_TRIES,
    CLASS_NAMES,
    CLASSES,
    CODE_FILES,
    DECLARATION,
    FIRST_RATE,
    FREE_TRANSFER_COUNTS,
    FULL_RATE,
    KERNEL,
    LIGHT_FLOOR,
    MAX_SITTINGS,
    MEMBERS,
    QUIET_PCORE_PCT,
    RATE_ATTEMPTS,
    SEARCH_BAND,
    SEEDS,
    SLEEP_EVENTS,
    STOP_NAME,
    TIMING_CAP_SECONDS,
    WEEK,
    WINDOW,
    cell_class,
    cell_order,
    check,
    class_conditions,
    code_sha256,
    full_rate_ms,
    next_plan,
    owed_work,
    pair_void,
    population_fingerprint,
    population_problems,
    protocol_of,
    reading_logs,
    rowless,
    search,
    step0_state,
    step0_summary,
    timing_order,
)
from tests.unit.device_horizon_captured import CAPTURES, captured_problem
from tests.unit.device_horizon_stages import (
    CONTROLLER,
    E_CORES,
    P_CORES,
    REFERENCE_CAP_SECONDS,
    ROOT,
    UNIQUENESS_CAP_SECONDS,
    Controller,
    build_arguments,
    busy,
    load_line,
    node_worker,
    pinned_browser,
    sha256,
)

BUILD_NAME = "admission"
LOG_DIR = ROOT / ".codex-tmp" / "device-admission-w3"
STOP_FILE = LOG_DIR / STOP_NAME
# One thread on each of four performance cores; nothing else is pinned to them.
TIMED_CPUS = (0, 2, 6, 10)
LOAD_WAIT_CHECKS = 60  # a minute apart: an hour at most
# A per-thread request that keeps the system out of sleep while the driver works.
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class Stop(Exception):
    """An end of the invocation that the declaration provides for, with its cause."""

    def __init__(self, cause: str, reason: str) -> None:
        super().__init__(f"{cause}: {reason}")
        self.cause = cause
        self.reason = reason


def utc() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


# The population and the step 0 work.


def population(data: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The GW15 cells, the provenance and the values the declaration fixes for them."""
    from scripts._prospective_price_inputs import captured_members

    problem, provenance = captured_problem(data, WEEK, MEMBERS)
    league = len(captured_members(data, CAPTURES[WEEK]))
    cells: dict[str, Any] = {}
    for member in problem["members"]:
        for name in CLASSES:
            entry = dict(member["entry"])
            if name == "ft0":
                entry["free_transfers"] = 0
            cells[f"{member['member']}-{name}"] = {
                "member": member["member"],
                "document": problem["document"],
                "entry": entry,
            }
        for count in FREE_TRANSFER_COUNTS:
            cells[f"{member['member']}-ft{count}"] = {
                "member": member["member"],
                "document": problem["document"],
                "entry": dict(member["entry"]) | {"free_transfers": count},
            }
    return cells, provenance, population_fingerprint(provenance, league)


@functools.cache
def cached_population(data: str) -> dict[str, Any]:
    """One build per service process: the capture and handoff never change mid-reading."""
    return population(Path(data))[0]


def step0_tasks() -> list[dict[str, Any]]:
    """Plain references with uniqueness, row references, then the free-transfer checks."""
    tasks: list[dict[str, Any]] = [
        {"purpose": "reference", "cell": cell, "budget": budget, "seed": 0}
        | {"output_flag": budget == "plain", "cap_seconds": REFERENCE_CAP_SECONDS}
        | {"uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS if budget == "plain" else None}
        for cell in cell_order()
        for budget in ("plain", "transport")
    ]
    tasks += [
        {"purpose": "class_check", "cell": f"gw{WEEK}-member{ordinal}-ft{count}"}
        | {"budget": "transport", "seed": 0, "output_flag": True}
        | {"cap_seconds": REFERENCE_CAP_SECONDS, "uniqueness_cap_seconds": None}
        for ordinal in range(1, MEMBERS + 1)
        for count in FREE_TRANSFER_COUNTS
    ]
    for index, task in enumerate(tasks):
        task["task"] = index
    return tasks


def request(cell: dict[str, Any], run_id: int) -> dict[str, Any]:
    return {"id": run_id, "document": cell["document"], "entry": cell["entry"], "window": WINDOW}


def service_reference(data: str, name: str) -> dict[str, Any]:  # pragma: no cover - opt-in
    """The unchanged service planner's answer for one cell, in its own process."""
    from tests.unit.device_horizon_pool_parity import rank_sums
    from tests.unit.device_horizon_reference import solve_reference

    from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata
    from squadopt.live.rules import read_season_rules

    cell = cached_population(data)[name]
    capture = Path(data) / "snapshots" / CAPTURES[WEEK]
    meta = json.loads((capture / "metadata.json").read_bytes())
    payloads = {
        "bootstrap-static.json": (capture / "payloads" / "bootstrap-static.json").read_bytes()
    }
    snapshot = CapturedSnapshot(SnapshotMetadata(**meta), payloads)
    rules = read_season_rules(snapshot, season="2026-27")
    reference = solve_reference(cell["document"], cell["entry"], rules, WINDOW)
    tiers = (
        rank_sums({"plan_weeks": reference["weeks"]}, cell["document"])
        if reference["status"] == "OPTIMAL"
        else None
    )
    return {"event": "service_reference", "cell": name, "tiers": tiers, **reference}


# The logs of this declaration, and the refusals before any work.


def frozen_rate(logs: list[list[dict[str, Any]]]) -> int | None:
    """The rate the first accepted opening search froze, if a sitting accepted one."""
    for log in logs:
        for row in log:
            if (
                row["event"] == "calibration_outcome"
                and row["procedure"] == "search"
                and row["accepted"]
            ):
                return int(row["rate"])
    return None


def resume_problems(
    found: dict[Path, list[dict[str, Any]]],
    named: list[Path],
    declaration_sha256: str,
    fingerprint: dict[str, Any],
) -> list[str]:
    """Why a sitting may not start: every earlier timing log of this declaration must be
    named, in sitting order, under the same text and population."""
    problems = []
    if [path.resolve() for path in named] != sorted(
        found, key=lambda path: protocol_of(found[path])["sitting"]
    ):
        problems.append("--resume-from must name every earlier timing log, in sitting order")
    for index, path in enumerate(named):
        rows = found.get(path.resolve())
        if rows is None:
            problems.append(f"{path.name} is not a timing log of this declaration")
            continue
        protocol = protocol_of(rows)
        if protocol["sitting"] != index:
            problems.append(f"{path.name} is sitting {protocol['sitting']}, named {index}")
        if protocol["declaration_sha256"] != declaration_sha256:
            problems.append(f"{path.name} ran under another text of the declaration")
        if protocol["population_fingerprint"] != fingerprint:
            problems.append(f"{path.name} read another population")
    return problems


def plan_problems(
    plan: str,
    timing: list[list[dict[str, Any]]],
    closes: list[list[dict[str, Any]]],
    references: dict[str, Any],
) -> list[str]:
    """Why this plan is not the reading's next one."""
    wanted = next_plan(timing, closes, references)
    if plan == wanted:
        return []
    if wanted is None:
        return ["the reading has ended; build its record"]
    if wanted == "close":
        return [f"{MAX_SITTINGS} sittings have run; only the closing-only invocation is left"]
    return ["a closing-only invocation follows only a fourth sitting that was never closed"]


def step0_run_problems(logs: list[list[dict[str, Any]]]) -> list[str]:
    """Step 0 runs once, and once more only after it ended from outside (no stop row)."""
    state, _, _ = step0_state(logs)
    if state == "finished":
        return ["step 0 has finished; it runs once"]
    if state == "ended":
        return ["step 0 stopped, or ended early twice; the reading has ended not determined"]
    return []


def step0_problems(
    rows: list[dict[str, Any]],
    declaration_sha256: str,
    fingerprint: dict[str, Any],
    earlier: list[list[dict[str, Any]]] | None = None,
) -> list[str]:
    """Why step 0 does not allow a timed sitting: a stop condition, or a class that no
    timed result could make pass, in the finished log or found in an earlier one."""
    others = list(earlier or [])
    problems = []
    for log in [*others, rows]:
        protocol = protocol_of(log)
        if protocol["declaration_sha256"] != declaration_sha256:
            problems.append("a step 0 log ran under another text of the declaration")
        if protocol["population_fingerprint"] != fingerprint:
            problems.append("a step 0 log read another population")
    own_free = {
        member["member"]: int(member["free_transfers"])
        for member in protocol_of(rows)["population"]["members"]
    }
    found = [step0_summary(log, found_only=True) for log in others]
    conditions = class_conditions(step0_summary(rows), own_free, found)
    problems.extend(item for name in CLASS_NAMES for item in conditions[name])
    return list(dict.fromkeys(problems))


def code_problems(
    step0: dict[str, Any], code: dict[str, str], script_sha256: str, head: str
) -> list[str]:
    """Why this invocation would run other code than step 0 ran: another commit (which also
    holds the service planner and src/squadopt), other code files or another load script."""
    problems = []
    if step0.get("head") != head:
        problems.append(f"the checkout is at {head}, not at step 0's commit {step0.get('head')}")
    theirs = step0.get("code_sha256") or {}
    changed = [path for path in CODE_FILES if theirs.get(path) != code.get(path)]
    if changed:
        problems.append("the code differs from step 0's: " + ", ".join(changed))
    if (step0.get("load_rule") or {}).get("script_sha256") != script_sha256:
        problems.append("the load script differs from step 0's")
    return problems


def same_reading(
    first: dict[str, Any],
    declaration_sha256: str,
    fingerprint: dict[str, Any],
    code: dict[str, str],
    script_sha256: str,
    head: str,
) -> list[str]:
    """Why a second step 0 would not repeat the first one's text, population, commit and code."""
    problems = []
    if first["declaration_sha256"] != declaration_sha256:
        problems.append("the first step 0 ran under another text of the declaration")
    if first["population_fingerprint"] != fingerprint:
        problems.append("the first step 0 read another population")
    return problems + code_problems(first, code, script_sha256, head)


def worker_files(directory: Path) -> dict[str, str]:
    """The SHA-256 of every file the timed worker loads, by its path in the build."""
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def operator_stop(path: Path) -> None:
    """The operator's stop; the file's text is the reason. The file stops the work even when
    it cannot be read at that moment, as when Windows refuses to open a file that is still
    being renamed into place."""
    if path.exists():
        try:
            reason = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            reason = "the stop file could not be read"
        raise Stop("operator", reason or "no reason given")


# The machine: sleep, and the System log.


def keep_awake() -> int:  # pragma: no cover - opt-in Windows reading
    """Ask Windows to keep the system out of sleep while this thread works; this changes
    no power setting and ends when the thread resets it or ends."""
    import ctypes

    api = ctypes.WinDLL("kernel32").SetThreadExecutionState
    api.argtypes, api.restype = [ctypes.c_uint32], ctypes.c_uint32
    previous = int(api(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))
    if not previous:
        raise OSError("SetThreadExecutionState refused the request")
    return previous


def release_awake() -> None:  # pragma: no cover - opt-in Windows reading
    import ctypes

    api = ctypes.WinDLL("kernel32").SetThreadExecutionState
    api.argtypes, api.restype = [ctypes.c_uint32], ctypes.c_uint32
    api(ES_CONTINUOUS)


def system_events(text: str) -> list[dict[str, Any]]:
    """The provider, id and time of each event in wevtutil's XML output."""
    space = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}
    out = []
    for event in ElementTree.fromstring(f"<Events>{text}</Events>").findall("e:Event", space):
        system = event.find("e:System", space)
        if system is None:
            continue
        provider = system.find("e:Provider", space)
        number = system.find("e:EventID", space)
        created = system.find("e:TimeCreated", space)
        out.append(
            {
                "provider": None if provider is None else provider.get("Name"),
                "id": None if number is None or number.text is None else int(number.text),
                "time": None if created is None else created.get("SystemTime"),
            }
        )
    return out


def check_start(since: datetime.datetime) -> str:
    return since.strftime("%Y-%m-%dT%H:%M:%S.") + f"{since.microsecond // 1000:03d}Z"


def unread(since: datetime.datetime, error: BaseException) -> dict[str, Any]:
    """A check that could not read the System log: it found nothing, so it voids nothing."""
    end = now().isoformat(timespec="milliseconds")
    return {"from": check_start(since), "to": end, "events": None, "error": repr(error)}


def sleep_check(since: datetime.datetime) -> dict[str, Any]:
    """Read-only: the System log's sleep and resume events from `since` until now. It never
    raises: a log that cannot be read, or output that cannot be parsed, gives a check with no
    events and the error."""
    start = check_start(since)
    providers = " or ".join(
        f"(Provider[@Name='{name}'] and EventID={number})" for name, number in SLEEP_EVENTS
    )
    query = f"*[System[({providers}) and TimeCreated[@SystemTime>='{start}']]]"
    try:
        out = subprocess.run(
            ["wevtutil", "qe", "System", f"/q:{query}", "/f:xml"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if out.returncode != 0:
            raise OSError(out.stderr.strip()[-500:] or f"wevtutil returned {out.returncode}")
        events = system_events(out.stdout)
    except (OSError, subprocess.SubprocessError, ElementTree.ParseError, ValueError) as error:
        return unread(since, error)
    return {"from": start, "to": now().isoformat(timespec="milliseconds"), "events": events}


def read_sleep(since: datetime.datetime) -> dict[str, Any]:
    """The check an attempt, a line row or a calibration pair stores. A check that fails in
    any way is stored as one that read nothing, so the row is written before the invocation
    ends with the error."""
    try:
        return sleep_check(since)
    except Exception as error:
        return unread(since, error)


# The timed sitting.


def quiet(
    script: Path, emit: Callable[[Any], None], label: dict[str, Any], stop_file: Path | None
) -> dict[str, Any]:  # pragma: no cover - opt-in Windows reading
    """Wait, a minute at a time for at most an hour, until the performance cores are quiet;
    between runs the stop file is read at every check."""
    for attempt in range(LOAD_WAIT_CHECKS):
        if stop_file is not None:
            operator_stop(stop_file)
        load = load_line(script)
        emit({"event": "load_check", **label, "attempt": attempt} | load)
        if load["pcore_busy_pct"] <= QUIET_PCORE_PCT:
            return load
        time.sleep(60)
    raise Stop("load_limit", "the performance cores did not become quiet within an hour")


def load_since(per_cpu: list[float], cpus: list[int]) -> dict[str, float]:
    others = [cpu for cpu in P_CORES if cpu not in cpus]
    return {
        "p_other_busy_pct": busy(per_cpu, others),
        "p_timed_busy_pct": busy(per_cpu, cpus),
        "e_busy_pct": busy(per_cpu, E_CORES),
    }


def busy_between(before: list[Any], after: list[Any]) -> list[float]:
    """Each processor's busy percent between two `psutil.cpu_times(percpu=True)` readings
    on Windows, as `psutil.cpu_percent` computes it from its own readings: a field that went
    back counts as zero, the time not idle is divided by all the time, and the percent is
    rounded to one place."""
    out = []
    for first, second in zip(before, after, strict=True):
        delta = {
            name: max(0.0, getattr(second, name) - getattr(first, name)) for name in second._fields
        }
        total = sum(delta.values())
        working = total - delta["idle"]
        out.append(round((working / total) * 100, 1) if total > 0 else 0.0)
    return out


def kernel_repeats(
    controller: Controller, label: dict[str, Any]
) -> list[dict[str, Any]]:  # pragma: no cover - opt-in Windows reading
    controller.send(
        {"command": "stage-probe", "label": label, **KERNEL, "repeats": CALIBRATION_REPEATS}
    )
    result = controller.receive()
    if result.get("event") != "stage_probe":
        raise RuntimeError(f"Unexpected probe reply: {result.get('event')}")
    return list(result["repeats"])


def calibration_pair(
    controller: Controller,
    emit: Callable[[Any], None],
    script: Path,
    label: dict[str, Any],
    rate: int,
) -> dict[str, Any]:  # pragma: no cover - opt-in Windows reading
    """The kernel's median at the full rate, then under the cap, on a quiet machine; a pair
    that saw load outside the timed set or a sleep is run again, three tries at most."""
    import psutil  # type: ignore[import-untyped]

    cpus = list(TIMED_CPUS)
    for attempt in range(CALIBRATION_TRIES):
        before = quiet(script, emit, {"calibration": label, "try": attempt}, None)
        started = now()
        psutil.cpu_percent(None, percpu=True)
        controller.job.configure(FULL_RATE)
        base = kernel_repeats(controller, label | {"rate": FULL_RATE})
        controller.job.configure(rate)
        capped = kernel_repeats(controller, label | {"rate": rate})
        load = load_since(psutil.cpu_percent(None, percpu=True), cpus)
        sleep = read_sleep(started)
        checksums = sorted({row["checksum"] for row in base + capped})
        if len(checksums) != 1:
            raise RuntimeError("The kernel's checksums differ within a calibration pair")
        base_ms = [float(row["milliseconds"]) for row in base]
        capped_ms = [float(row["milliseconds"]) for row in capped]
        row = {
            "event": "calibration_pair",
            **label,
            "try": attempt,
            "rate": rate,
            "base_repeats_ms": base_ms,
            "capped_repeats_ms": capped_ms,
            "checksum": checksums[0],
            "base_ms": statistics.median(base_ms),
            "capped_ms": statistics.median(capped_ms),
            "ratio": statistics.median(capped_ms) / statistics.median(base_ms),
            "load": load,
            "load_before": before,
            "sleep": sleep,
            "owned_membership": controller.job.verify(cpus),
        }
        emit(row)
        if sleep["events"] is None:
            raise RuntimeError("The System log could not be read: " + sleep["error"])
        if not pair_void(row):
            return row
    raise Stop("calibration_void", "three tries of a calibration pair were void")


def calibration(
    controller: Controller,
    emit: Callable[[Any], None],
    script: Path,
    stop_file: Path,
    purpose: str,
    frozen: int | None,
) -> tuple[bool, int | None]:  # pragma: no cover - opt-in Windows reading
    """A first sitting's opening searches from rate 63; every other calibration checks the
    frozen rate. The stop file is read before a calibration begins, never between its pairs."""
    operator_stop(stop_file)
    procedure = "search" if frozen is None else "check"

    def measure(rate: int, role: str, attempt: int) -> dict[str, Any]:
        label = {"purpose": purpose, "procedure": procedure, "attempt": attempt, "role": role}
        return calibration_pair(controller, emit, script, label, rate)

    if frozen is None:
        rate, pairs = search(measure)
        accepted = rate is not None
    else:
        accepted, pairs = check(measure, frozen)
        rate = frozen
    emit(
        {
            "event": "calibration_outcome",
            "purpose": purpose,
            "procedure": procedure,
            "rate": rate,
            "accepted": accepted,
            "ratios": [pair["ratio"] for pair in pairs],
            "full_rate_ms": full_rate_ms(pairs) if pairs else None,
        }
    )
    return accepted, rate


def admission_run(
    controller: Controller,
    emit: Callable[[Any], None],
    cell: dict[str, Any],
    run: dict[str, Any],
    label: dict[str, Any],
    rate: int,
    before: dict[str, Any],
) -> None:
    """One scored request, the first solve of a fresh worker, then the kernel probe.

    The cap is set and read back and the load baselines are taken before the request is
    sent; run_started is written once it has been sent, as a request that never left the
    driver is no attempt. The controller writes a line row when its own outer clock reaches
    the admission line, and the driver adds the load from the attempt's start to that row,
    from processor times, so the attempt's own load figure is unchanged. Every row is
    written before a System log that could not be read ends the invocation.
    """
    import psutil

    cpus = list(TIMED_CPUS)
    readback = controller.job.configure(rate)
    psutil.cpu_percent(None, percpu=True)
    times = psutil.cpu_times(percpu=True)
    started = now()
    controller.send(
        {
            "command": "admission-run",
            "label": label,
            "probe": KERNEL,
            "line_seconds": ADMISSION_LINE_SECONDS,
            "run": {
                "request": request(cell, run["run"] + 1),
                "arm": "A",
                "budget": "transport",
                "seed": run["seed"],
                "cap_seconds": TIMING_CAP_SECONDS,
            },
        }
    )
    emit({"event": "run_started", **label})
    checks = []
    result = controller.receive()
    while result.get("event") == "line_crossed":
        line_load = load_since(busy_between(times, psutil.cpu_times(percpu=True)), cpus)
        checks.append(read_sleep(started))
        emit(result | {"load": line_load, "sleep": checks[-1]})
        result = controller.receive()
    load = load_since(psutil.cpu_percent(None, percpu=True), cpus)
    if result.get("event") != "stage_sample":
        raise RuntimeError(f"Unexpected stage reply: {result.get('event')}")
    checks.append(read_sleep(started))
    emit(result | {"load": load, "load_before": before, "cpu_rate": readback, "sleep": checks[-1]})
    # A System log that could not be read voids nothing; the sitting ends after the row.
    failed = [check for check in checks if check["events"] is None]
    if failed:
        raise RuntimeError("The System log could not be read: " + failed[0]["error"])


def timed_sitting(
    emit: Callable[[Any], None],
    rows: list[dict[str, Any]],
    earlier: list[list[dict[str, Any]]],
    references: dict[str, Any],
    cells: dict[str, Any],
    own_free: dict[str, int],
    frozen: int | None,
    script: Path,
    stop_file: Path,
    plan: str,
) -> None:  # pragma: no cover - opt-in Windows reading
    """The opening calibration, the owed work in the declared order, the closing check; or,
    for the closing-only plan, the check alone.

    Every end the driver sees writes a stop row, a failure to start the browser included;
    an exception is recorded and raised.
    """
    order = timing_order()
    sitting = len(earlier)
    written: list[str] = []

    def stop_row(cause: str, reason: str) -> None:
        if not written:
            written.append(cause)
            emit({"event": "stop", "cause": cause, "reason": reason})

    try:
        with pinned_browser(list(TIMED_CPUS), emit, BUILD_NAME) as controller:
            try:
                if plan == "close":
                    calibration(controller, emit, script, stop_file, "closing", frozen)
                    emit({"event": "close_finished"})
                    return
                accepted, rate = calibration(controller, emit, script, stop_file, "opening", frozen)
                if not accepted or rate is None:
                    raise Stop("calibration", "the opening calibration did not accept the rate")
                tries: Counter[int] = Counter()
                while work := owed_work([*earlier, rows], references):
                    item = work[0]
                    tries[item["run"]] += 1
                    if tries[item["run"]] > 2:
                        raise RuntimeError(
                            f"Run {item['run']} was owed a third time in one sitting"
                        )
                    run = order[item["run"]]
                    label = run | {
                        "class": cell_class(run["cell"], own_free),
                        "reason": item["reason"],
                        "sitting": sitting,
                        "rate": rate,
                    }
                    before = quiet(script, emit, {"run": run["run"]}, stop_file)
                    admission_run(controller, emit, cells[run["cell"]], run, label, rate, before)
                if tries:
                    calibration(controller, emit, script, stop_file, "closing", rate)
                emit({"event": "sitting_finished", "attempts": sum(tries.values())})
            except Stop as stop:
                stop_row(stop.cause, stop.reason)
            except BaseException as error:
                stop_row("exception", repr(error))
                raise
    except BaseException as error:
        stop_row("exception", repr(error))
        raise


def step0_work(
    data: Path,
    cells: dict[str, Any],
    emit: Callable[[Any], None],
    stop_file: Path,
    processes: int,
    service_processes: int,
) -> None:  # pragma: no cover - opt-in Windows reading
    """Every step 0 task, the stop file read between tasks. A stop or an exception writes
    its stop row at once, and no further task starts; Node tasks already running finish
    and are logged."""
    tasks = step0_tasks()
    for task in tasks:
        cell = cells[task["cell"]]
        task["command"] = {
            "command": "node-stages",
            "label": {k: task[k] for k in ("task", "purpose", "cell", "budget")},
            "run": {
                "request": request(cell, task["task"] + 1),
                "arm": "A",
                "budget": task["budget"],
                "seed": task["seed"],
                "cap_seconds": task["cap_seconds"],
                "output_flag": task["output_flag"],
            },
            "uniqueness_cap_seconds": task["uniqueness_cap_seconds"],
        }
    shares: list[list[dict[str, Any]]] = [[] for _ in range(processes)]
    for index, task in enumerate(tasks):
        shares[index % processes].append(task)
    ended = threading.Event()

    def between() -> None:
        if ended.is_set():
            raise Stop("ended", "step 0 has ended")
        operator_stop(stop_file)

    threads = ThreadPoolExecutor(processes)
    services = ProcessPoolExecutor(service_processes)
    try:
        node_jobs = [
            threads.submit(node_worker, share, emit, BUILD_NAME, between) for share in shares
        ]
        service_jobs = {
            services.submit(service_reference, str(data), name) for name in cell_order()
        }
        waiting: set[Future[Any]] = {*node_jobs, *service_jobs}
        while waiting:
            done, waiting = wait(waiting, timeout=10, return_when=FIRST_COMPLETED)
            for job in done:
                result = job.result()
                if job in service_jobs:
                    emit(result)
            if waiting:
                operator_stop(stop_file)
        emit({"event": "step0_finished"})
    except Stop as stop:
        emit({"event": "stop", "cause": stop.cause, "reason": stop.reason})
    except BaseException as error:
        emit({"event": "stop", "cause": "exception", "reason": repr(error)})
        raise
    finally:
        ended.set()
        services.shutdown(wait=True, cancel_futures=True)
        threads.shutdown(wait=True)


def main() -> None:  # pragma: no cover - opt-in Windows reading
    # psutil and the benchmark helpers load here, so the order helpers import without psutil.
    import psutil
    from tests.unit.device_horizon_benchmark import cpu_topology, wasm_contract

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", choices=["step0", "timing", "close", "order"], required=True)
    parser.add_argument("--data", type=Path, help="the main checkout's data directory")
    parser.add_argument("--processes", type=int, default=4)
    parser.add_argument("--service-processes", type=int, default=2)
    parser.add_argument("--output", type=Path, help=f"a new .jsonl file in {LOG_DIR}")
    parser.add_argument("--load-script", type=Path, help="pcore-load.ps1; hashed by every plan")
    parser.add_argument("--step0", type=Path, help="the finished step 0 log; timing and close")
    parser.add_argument("--rate", type=int, help="the frozen rate, once a sitting accepted one")
    parser.add_argument(
        "--resume-from",
        type=Path,
        action="append",
        default=[],
        help="every earlier timing log of this declaration, in sitting order",
    )
    args = parser.parse_args()
    if args.plan == "order":
        for run in timing_order():
            print(json.dumps(run))
        return
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
        raise ValueError("Freeze a clean source head before a declared run starts")
    if args.data is None or args.output is None or args.load_script is None:
        raise ValueError("Step 0, timing and close need --data, --output and --load-script")
    if args.output.resolve().parent != LOG_DIR.resolve() or args.output.suffix != ".jsonl":
        raise ValueError(f"Logs of this reading are .jsonl files in {LOG_DIR}")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    # The declaration and the code as committed, so line endings in a checkout change no hash.
    declaration_sha256 = sha256(
        subprocess.check_output(["git", "show", f"HEAD:{DECLARATION}"], cwd=ROOT)
    )
    code = code_sha256(ROOT)
    script_sha256 = sha256(args.load_script.read_bytes())
    cells, provenance, fingerprint = population(args.data)
    problems = population_problems(fingerprint)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    found, other = reading_logs(LOG_DIR)
    foreign = [path for path in other if not rowless(path)]
    if foreign:
        names = ", ".join(path.name for path in foreign)
        problems.append(f"{LOG_DIR} holds entries that are not logs of this reading: {names}")
    if STOP_FILE.exists():
        problems.append(f"Remove {STOP_FILE} before an invocation starts")
    by_plan: dict[str, dict[Path, list[dict[str, Any]]]] = {}
    for path, log_rows in found.items():
        by_plan.setdefault(protocol_of(log_rows)["plan"], {})[path] = log_rows
    step0_logs = list(by_plan.get("step0", {}).values())
    earlier_paths: list[Path] = []
    earlier: list[list[dict[str, Any]]] = []
    step0_rows: list[dict[str, Any]] = []
    # The protocol of the step 0 log that fixed the text, the code and the build.
    fixed: dict[str, Any] | None = None
    frozen = None
    if args.plan == "step0":
        problems += step0_run_problems(step0_logs)
        if step0_logs:
            fixed = protocol_of(step0_logs[0])
            problems += same_reading(
                fixed, declaration_sha256, fingerprint, code, script_sha256, head
            )
    else:
        if args.step0 is None:
            raise ValueError("Timing and close need the finished step 0 log")
        state, read, others = step0_state(step0_logs)
        if state != "finished" or read is None or read is not found.get(args.step0.resolve()):
            problems.append("--step0 must be the finished step 0 log of this reading")
        else:
            step0_rows = read
            fixed = protocol_of(read)
            problems += step0_problems(read, declaration_sha256, fingerprint, others)
            problems += code_problems(fixed, code, script_sha256, head)
        timing_found = by_plan.get("timing", {})
        problems += resume_problems(timing_found, args.resume_from, declaration_sha256, fingerprint)
        earlier_paths = [path.resolve() for path in args.resume_from]
        earlier = [timing_found[path] for path in earlier_paths if path in timing_found]
        closes = list(by_plan.get("close", {}).values())
        if step0_rows:
            references = step0_summary(step0_rows)["references"]
            problems += plan_problems(args.plan, earlier, closes, references)
        frozen = frozen_rate(earlier)
        if frozen != args.rate:
            problems.append(
                f"--rate must be the frozen rate {frozen}"
                if frozen is not None
                else "no sitting has accepted a rate, so this sitting searches without --rate"
            )
    if problems:
        raise ValueError("The reading refuses to start:\n- " + "\n- ".join(problems))
    build = subprocess.run(
        ["node", str(CONTROLLER), "build", *build_arguments(BUILD_NAME)],
        cwd=ROOT / "web",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    built = json.loads(build.stdout.strip().splitlines()[-1])
    files = worker_files(Path(built["browserDist"]))
    build_sha256 = {
        "worker_files": files,
        "node_bundle": sha256(Path(built["nodeBundle"]).read_bytes()),
    }
    if fixed is not None and build_sha256 != fixed.get("build_sha256"):
        raise ValueError("The build differs from step 0's; nothing was run")
    own_free = {member["member"]: int(member["free_transfers"]) for member in provenance["members"]}
    cpus = list(TIMED_CPUS)
    timed = args.plan in ("timing", "close")
    topology = [row for row in cpu_topology() if row["group"] == 0 and row["logical"] in cpus]
    lock = threading.Lock()
    rows: list[dict[str, Any]] = []
    previous_state = keep_awake()
    try:
        # The protocol row is whole before the log is created, so it is the log's first write.
        protocol = {
            "event": "protocol",
            "plan": args.plan,
            "sitting": len(earlier) if args.plan == "timing" else None,
            "head": head,
            "declaration": DECLARATION,
            "declaration_sha256": declaration_sha256,
            "code_sha256": code,
            "build_sha256": build_sha256,
            "population": provenance,
            "population_fingerprint": fingerprint,
            "budget": "transport",
            "window": WINDOW,
            "seeds": SEEDS,
            "cells": cell_order(),
            "timing_cap_seconds": TIMING_CAP_SECONDS,
            "admission_line_seconds": ADMISSION_LINE_SECONDS,
            "reference_cap_seconds": REFERENCE_CAP_SECONDS,
            "uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS,
            "kernel": KERNEL,
            "calibration": {
                "repeats": CALIBRATION_REPEATS,
                "band": BAND,
                "search_band": SEARCH_BAND,
                "light_floor": LIGHT_FLOOR,
                "first_rate": FIRST_RATE,
                "rate_attempts": RATE_ATTEMPTS,
                "full_rate": FULL_RATE,
                "tries": CALIBRATION_TRIES,
            },
            "frozen_rate": frozen,
            "max_sittings": MAX_SITTINGS,
            "load_rule": {
                "script": str(args.load_script),
                "script_sha256": script_sha256,
                "quiet_pcore_pct": QUIET_PCORE_PCT,
                "unit": "one run, and each calibration pair",
            },
            "keep_awake": {
                "call": "SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)",
                "previous_state": previous_state,
            },
            "sleep_events": SLEEP_EVENTS,
            "log_directory": str(LOG_DIR.resolve()),
            "stop_file": str(STOP_FILE),
            "driver_cpu_affinity": psutil.Process().cpu_affinity(),
            "logical_cpu_affinity": cpus if timed else None,
            "selected_cpu_topology": topology if timed else None,
            "logical_cpus": psutil.cpu_count(),
            "physical_cpus": psutil.cpu_count(logical=False),
            "solver_threading": wasm_contract(),
            "step0_log": {"file": args.step0.name, "sha256": sha256(args.step0.read_bytes())}
            if timed
            else None,
            "resumed_from": [
                {"file": path.name, "sha256": sha256(path.read_bytes())} for path in earlier_paths
            ],
        }
        with args.output.open("x", encoding="utf-8") as log:

            def emit(value: Any) -> None:
                row = {"utc": utc(), **value}
                text = json.dumps(row, allow_nan=False)
                with lock:
                    rows.append(row)
                    log.write(text + "\n")
                    log.flush()

            emit(protocol)
            emit(built)
            emit(
                {
                    "event": "worker_files",
                    "files": files,
                    "node_bundle_sha256": build_sha256["node_bundle"],
                }
            )
            if args.plan == "step0":
                step0_work(
                    args.data, cells, emit, STOP_FILE, args.processes, args.service_processes
                )
                return
            timed_sitting(
                emit,
                rows,
                earlier,
                step0_summary(step0_rows)["references"],
                cells,
                own_free,
                frozen,
                args.load_script,
                STOP_FILE,
                args.plan,
            )
    finally:
        release_awake()


if __name__ == "__main__":
    main()

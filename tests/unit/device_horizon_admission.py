"""Opt-in admission reading of three-week device plans with the budget rows; writes no capture.

Declared in docs/research/device_window_admission_w3_prereg.md. The declared rules live in
tests/unit/device_horizon_admission_record.py, which this driver uses to choose each
sitting's work and the record builder uses to judge the logs. Three plans share the stage
driver's controller, built into their own directories:

- ``order``: print the declared timed order;
- ``step0``: untimed Node references with and without the rows, uniqueness checks, the
  free-transfer class check and the unchanged service planner's references;
- ``timing``: one sitting through one pinned Chromium dedicated worker inside the
  driver's own CPU job, capped at the 4-times worker profile, with the declared
  calibrations, stops and resume.

The population is every ordinary-league member of the GW15 decision capture, as
tests/unit/device_horizon_captured.py builds them from the main checkout's ``data/``,
each at its own free transfers and at none. Every log goes to one directory, so a
sitting can see every earlier sitting of this declaration.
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
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from tests.unit.device_horizon_admission_record import (
    ADMISSION_LINE_SECONDS,
    BAND,
    CALIBRATION_LOAD_TRIES,
    CALIBRATION_REPEATS,
    CLASS_NAMES,
    CLASSES,
    DECLARATION,
    FIRST_RATE,
    FREE_TRANSFER_COUNTS,
    FULL_RATE,
    KERNEL,
    MAX_SITTINGS,
    MEMBERS,
    QUIET_PCORE_PCT,
    RATE_ATTEMPTS,
    SEEDS,
    TIMING_CAP_SECONDS,
    WEEK,
    WINDOW,
    cell_class,
    cell_order,
    check,
    class_conditions,
    full_rate_ms,
    owed_work,
    population_fingerprint,
    population_problems,
    read_log,
    search,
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
STOP_FILE = LOG_DIR / "STOP"
# One thread on each of four performance cores; nothing else is pinned to them.
TIMED_CPUS = (0, 2, 6, 10)
LOAD_WAIT_CHECKS = 60  # a minute apart: an hour at most


class Stop(Exception):
    """An end of the sitting that the declaration provides for, with its cause."""

    def __init__(self, cause: str, reason: str) -> None:
        super().__init__(f"{cause}: {reason}")
        self.cause = cause
        self.reason = reason


def utc() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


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


def logs_in(directory: Path, plan: str) -> dict[Path, list[dict[str, Any]]]:
    """Every log of this declaration and plan in the directory, read whole."""
    found = {}
    for path in sorted(directory.glob("*.jsonl")):
        rows, _ = read_log(path)
        protocol = next((row for row in rows if row["event"] == "protocol"), None)
        if protocol and protocol["plan"] == plan and protocol["declaration"] == DECLARATION:
            found[path.resolve()] = rows
    return found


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
    named, in sitting order, under the same text and population, and four at most."""
    problems = []
    if [path.resolve() for path in named] != sorted(
        found, key=lambda path: next(r for r in found[path] if r["event"] == "protocol")["sitting"]
    ):
        problems.append("--resume-from must name every earlier timing log, in sitting order")
    for index, path in enumerate(named):
        rows = found.get(path.resolve())
        if rows is None:
            problems.append(f"{path.name} is not a timing log of this declaration")
            continue
        protocol = next(row for row in rows if row["event"] == "protocol")
        if protocol["sitting"] != index:
            problems.append(f"{path.name} is sitting {protocol['sitting']}, named {index}")
        if protocol["declaration_sha256"] != declaration_sha256:
            problems.append(f"{path.name} ran under another text of the declaration")
        if protocol["population_fingerprint"] != fingerprint:
            problems.append(f"{path.name} read another population")
    if len(named) >= MAX_SITTINGS:
        problems.append(f"{MAX_SITTINGS} sittings have run; the reading has ended")
    return problems


def step0_problems(
    rows: list[dict[str, Any]], declaration_sha256: str, fingerprint: dict[str, Any]
) -> list[str]:
    """Why step 0 does not allow a timed sitting: a stop condition, or a class that no
    timed result could make pass."""
    protocol = next(row for row in rows if row["event"] == "protocol")
    problems = []
    if protocol["declaration_sha256"] != declaration_sha256:
        problems.append("step 0 ran under another text of the declaration")
    if protocol["population_fingerprint"] != fingerprint:
        problems.append("step 0 read another population")
    own_free = {
        member["member"]: int(member["free_transfers"])
        for member in protocol["population"]["members"]
    }
    conditions = class_conditions(step0_summary(rows), own_free)
    problems.extend(dict.fromkeys(item for name in CLASS_NAMES for item in conditions[name]))
    return problems


def worker_files(directory: Path) -> dict[str, str]:
    """The SHA-256 of every file the timed worker loads, by its path in the build."""
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


# The timed sitting.


def operator_stop(path: Path) -> None:
    """The operator's stop, read only between runs; the file's text is the reason."""
    if path.exists():
        raise Stop("operator", path.read_text(encoding="utf-8").strip() or "no reason given")


def quiet(
    script: Path, emit: Callable[[Any], None], stop_file: Path, label: dict[str, Any]
) -> dict[str, Any]:  # pragma: no cover - opt-in Windows reading
    """Wait, a minute at a time for at most an hour, until the performance cores are quiet."""
    for attempt in range(LOAD_WAIT_CHECKS):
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
    stop_file: Path,
    label: dict[str, Any],
    rate: int,
) -> dict[str, Any]:  # pragma: no cover - opt-in Windows reading
    """The kernel's median at the full rate, then under the cap, on a quiet machine; a pair
    that saw load outside the timed set is run again, three tries at most."""
    import psutil  # type: ignore[import-untyped]

    cpus = list(TIMED_CPUS)
    for attempt in range(CALIBRATION_LOAD_TRIES):
        before = quiet(script, emit, stop_file, {"calibration": label, "try": attempt})
        psutil.cpu_percent(None, percpu=True)
        controller.job.configure(FULL_RATE)
        base = kernel_repeats(controller, label | {"rate": FULL_RATE})
        controller.job.configure(rate)
        capped = kernel_repeats(controller, label | {"rate": rate})
        load = load_since(psutil.cpu_percent(None, percpu=True), cpus)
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
            "owned_membership": controller.job.verify(cpus),
        }
        emit(row)
        if load["p_other_busy_pct"] <= QUIET_PCORE_PCT:
            return row
    raise Stop("calibration_load", "three tries of a calibration pair saw load")


def calibration(
    controller: Controller,
    emit: Callable[[Any], None],
    script: Path,
    stop_file: Path,
    purpose: str,
    frozen: int | None,
) -> tuple[bool, int | None]:  # pragma: no cover - opt-in Windows reading
    """A first sitting's opening searches from rate 63; every other calibration checks the
    frozen rate with a pair and a confirming pair."""
    procedure = "search" if frozen is None else "check"

    def measure(rate: int, role: str, attempt: int) -> dict[str, Any]:
        label = {"purpose": purpose, "procedure": procedure, "attempt": attempt, "role": role}
        return calibration_pair(controller, emit, script, stop_file, label, rate)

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
) -> None:  # pragma: no cover - opt-in Windows reading
    """One scored request, the first solve of a fresh worker, then the kernel probe."""
    import psutil

    emit({"event": "run_started", **label})
    readback = controller.job.configure(rate)
    psutil.cpu_percent(None, percpu=True)
    controller.send(
        {
            "command": "admission-run",
            "label": label,
            "probe": KERNEL,
            "run": {
                "request": request(cell, run["run"] + 1),
                "arm": "A",
                "budget": "transport",
                "seed": run["seed"],
                "cap_seconds": TIMING_CAP_SECONDS,
            },
        }
    )
    result = controller.receive()
    load = load_since(psutil.cpu_percent(None, percpu=True), list(TIMED_CPUS))
    if result.get("event") != "stage_sample":
        raise RuntimeError(f"Unexpected stage reply: {result.get('event')}")
    emit(result | {"load": load, "load_before": before, "cpu_rate": readback})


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
) -> None:  # pragma: no cover - opt-in Windows reading
    """The opening calibration, the owed work in the declared order, the closing check.

    Every end the driver sees writes a stop row; an exception is recorded and raised.
    """
    order = timing_order()
    sitting = len(earlier)
    with pinned_browser(list(TIMED_CPUS), emit, BUILD_NAME) as controller:
        try:
            accepted, rate = calibration(controller, emit, script, stop_file, "opening", frozen)
            if not accepted or rate is None:
                raise Stop("calibration", "the opening calibration did not accept the rate")
            tries: Counter[int] = Counter()
            while work := owed_work([*earlier, rows], references):
                item = work[0]
                tries[item["run"]] += 1
                if tries[item["run"]] > 2:
                    raise RuntimeError(f"Run {item['run']} was owed a third time in one sitting")
                run = order[item["run"]]
                label = run | {
                    "class": cell_class(run["cell"], own_free),
                    "reason": item["reason"],
                    "sitting": sitting,
                    "rate": rate,
                }
                before = quiet(script, emit, stop_file, {"run": run["run"]})
                admission_run(controller, emit, cells[run["cell"]], run, label, rate, before)
            if tries:
                operator_stop(stop_file)
                calibration(controller, emit, script, stop_file, "closing", rate)
            emit({"event": "sitting_finished", "attempts": sum(tries.values())})
        except Stop as stop:
            emit({"event": "stop", "cause": stop.cause, "reason": stop.reason})
        except BaseException as error:
            emit({"event": "stop", "cause": "exception", "reason": repr(error)})
            raise


def main() -> None:  # pragma: no cover - opt-in Windows reading
    # psutil and the benchmark helpers load here, so the order helpers import without psutil.
    import psutil
    from tests.unit.device_horizon_benchmark import cpu_topology, wasm_contract

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", choices=["step0", "timing", "order"], required=True)
    parser.add_argument("--data", type=Path, help="the main checkout's data directory")
    parser.add_argument("--processes", type=int, default=4)
    parser.add_argument("--service-processes", type=int, default=2)
    parser.add_argument("--output", type=Path, help=f"a new file in {LOG_DIR}")
    parser.add_argument("--load-script", type=Path, help="pcore-load.ps1; required for timing")
    parser.add_argument("--step0", type=Path, help="the finished step 0 log; required for timing")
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
    if args.data is None or args.output is None:
        raise ValueError("Step 0 and timing need --data and --output")
    if args.output.resolve().parent != LOG_DIR.resolve():
        raise ValueError(f"Logs of this reading go to {LOG_DIR}")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    # The declaration as committed, so line endings in a checkout do not change its hash.
    declaration_sha256 = sha256(
        subprocess.check_output(["git", "show", f"HEAD:{DECLARATION}"], cwd=ROOT)
    )
    cells, provenance, fingerprint = population(args.data)
    problems = population_problems(fingerprint)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    earlier_paths: list[Path] = []
    earlier: list[list[dict[str, Any]]] = []
    step0_rows: list[dict[str, Any]] = []
    frozen = None
    if args.plan == "step0":
        found = logs_in(LOG_DIR, "step0")
        if len(found) >= 2 or any(
            any(row["event"] == "step0_finished" for row in rows) for rows in found.values()
        ):
            problems.append("step 0 has run; it runs once, or once more after an outside end")
    else:
        if args.load_script is None or args.step0 is None:
            raise ValueError("Timed runs need the P-core load script and the step 0 log")
        finished = [
            path
            for path, rows in logs_in(LOG_DIR, "step0").items()
            if any(row["event"] == "step0_finished" for row in rows)
        ]
        if finished != [args.step0.resolve()]:
            problems.append("--step0 must be the one finished step 0 log of this reading")
        else:
            step0_rows = read_log(args.step0)[0]
            problems += step0_problems(step0_rows, declaration_sha256, fingerprint)
        found = logs_in(LOG_DIR, "timing")
        problems += resume_problems(found, args.resume_from, declaration_sha256, fingerprint)
        earlier_paths = [path.resolve() for path in args.resume_from]
        earlier = [found[path] for path in earlier_paths if path in found]
        frozen = frozen_rate(earlier)
        if frozen != args.rate:
            problems.append(
                f"--rate must be the frozen rate {frozen}"
                if frozen is not None
                else "no sitting has accepted a rate, so this sitting searches without --rate"
            )
        if STOP_FILE.exists():
            problems.append(f"Remove {STOP_FILE} before a sitting starts")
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
    first_files = next(
        (row["files"] for log in earlier for row in log if row["event"] == "worker_files"),
        None,
    )
    if first_files is not None and files != first_files:
        raise ValueError("The worker files differ from the first sitting's; nothing was run")
    own_free = {member["member"]: int(member["free_transfers"]) for member in provenance["members"]}
    cpus = list(TIMED_CPUS)
    topology = [row for row in cpu_topology() if row["group"] == 0 and row["logical"] in cpus]
    lock = threading.Lock()
    rows: list[dict[str, Any]] = []
    with args.output.open("x", encoding="utf-8") as log:

        def emit(value: Any) -> None:
            row = {"utc": utc(), **value}
            text = json.dumps(row, allow_nan=False)
            with lock:
                rows.append(row)
                log.write(text + "\n")
                log.flush()

        emit(
            {
                "event": "protocol",
                "plan": args.plan,
                "sitting": len(earlier) if args.plan == "timing" else None,
                "head": head,
                "declaration": DECLARATION,
                "declaration_sha256": declaration_sha256,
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
                    "first_rate": FIRST_RATE,
                    "rate_attempts": RATE_ATTEMPTS,
                    "full_rate": FULL_RATE,
                    "load_tries": CALIBRATION_LOAD_TRIES,
                },
                "frozen_rate": frozen,
                "max_sittings": MAX_SITTINGS,
                "load_rule": {
                    "script": str(args.load_script) if args.load_script else None,
                    "script_sha256": sha256(args.load_script.read_bytes())
                    if args.load_script
                    else None,
                    "quiet_pcore_pct": QUIET_PCORE_PCT,
                    "unit": "one run, and each calibration pair",
                },
                "stop_file": str(STOP_FILE),
                "driver_cpu_affinity": psutil.Process().cpu_affinity(),
                "logical_cpu_affinity": cpus if args.plan == "timing" else None,
                "selected_cpu_topology": topology if args.plan == "timing" else None,
                "logical_cpus": psutil.cpu_count(),
                "physical_cpus": psutil.cpu_count(logical=False),
                "solver_threading": wasm_contract(),
                "step0_log": {
                    "file": args.step0.name,
                    "sha256": sha256(args.step0.read_bytes()),
                }
                if args.plan == "timing"
                else None,
                "resumed_from": [
                    {"file": path.name, "sha256": sha256(path.read_bytes())}
                    for path in earlier_paths
                ],
            }
        )
        emit(built)
        emit(
            {
                "event": "worker_files",
                "files": files,
                "node_bundle_sha256": sha256(Path(built["nodeBundle"]).read_bytes()),
            }
        )
        if args.plan == "step0":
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
            shares: list[list[dict[str, Any]]] = [[] for _ in range(args.processes)]
            for index, task in enumerate(tasks):
                shares[index % args.processes].append(task)
            with (
                ThreadPoolExecutor(args.processes) as threads,
                ProcessPoolExecutor(args.service_processes) as processes,
            ):
                node_jobs = [
                    threads.submit(node_worker, share, emit, BUILD_NAME) for share in shares
                ]
                service_jobs = [
                    processes.submit(service_reference, str(args.data), name)
                    for name in cell_order()
                ]
                for service_job in service_jobs:
                    emit(service_job.result())
                for node_job in node_jobs:
                    node_job.result()
            emit({"event": "step0_finished"})
            return
        references = step0_summary(step0_rows)["references"]
        timed_sitting(
            emit,
            rows,
            earlier,
            references,
            cells,
            own_free,
            frozen,
            args.load_script,
            STOP_FILE,
        )


if __name__ == "__main__":
    main()

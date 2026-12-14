"""Opt-in admission reading of three-week device plans with the budget rows; writes no capture.

Declared in docs/research/device_window_admission_w3_prereg.md. Three plans share the
stage driver's controller, built into their own directories:

- ``order``: print the declared timed order;
- ``step0``: untimed Node references with and without the rows, uniqueness checks, the
  free-transfer class check and the unchanged service planner's references;
- ``timing``: the declared order through one pinned Chromium dedicated worker inside the
  driver's own CPU job, capped at a rate calibrated to 3.90 to 4.10 times before the first
  run and checked again after the last.

The population is every ordinary-league member of the GW15 decision capture, as
tests/unit/device_horizon_captured.py builds them from the main checkout's ``data/``,
each at its own free transfers and at none.
"""

from __future__ import annotations

import argparse
import functools
import json
import statistics
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from tests.unit.device_horizon_captured import CAPTURES, captured_problem
from tests.unit.device_horizon_stages import (
    CONTROLLER,
    E_CORES,
    FIXTURE,
    P_CORES,
    PROBE,
    QUIET_PCORE_PCT,
    REFERENCE_CAP_SECONDS,
    ROOT,
    UNIQUENESS_CAP_SECONDS,
    Controller,
    build_arguments,
    busy,
    earlier_rows,
    node_worker,
    pinned_browser,
    quiet_start,
    resumed_cells,
    sha256,
)

DECLARATION = "docs/research/device_window_admission_w3_prereg.md"
BUILD_NAME = "admission"
WEEK = 15
MEMBERS = 15
WINDOW = 3
SEEDS = (0, 17, 29)
CLASSES = ("ft0", "own")
# The device's production ceiling for the whole request; the page stops 15 s later.
TIMING_CAP_SECONDS = 120
ADMISSION_LINE_SECONDS = 60
# Reported only, never a gate: 60 x 4 / 5.8, the line a run on a 4-times profile would
# have to clear to stay under 60 s at the 7 December relation of 5.8 times.
DESCRIPTIVE_LINE_SECONDS = 41.4
# The worker calibration: the data-free kernel, accepted within the band and confirmed.
CALIBRATION = {"count": 1_200_000_000, "warmup": 50_000_000, "repeats": 5}
BAND = (3.90, 4.10)
FIRST_RATE = 63  # the rate the 7 December profile accepted at 3.946 times
RATE_ATTEMPTS = 6
FULL_RATE = 10000
LIGHT_PROBE = 0.85  # a probe more than 15 percent faster than the sitting's median


def population(data: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """The GW15 document and each member at its own free transfers and at none."""
    problem, provenance = captured_problem(data, WEEK, MEMBERS)
    cells: dict[str, Any] = {}
    for member in problem["members"]:
        for name in CLASSES:
            entry = dict(member["entry"])
            if name == "ft0":
                entry["free_transfers"] = 0
            cells[f"{member['member']}-{name}"] = {
                "member": member["member"],
                "class": "ft0" if entry["free_transfers"] == 0 else "ft1-5",
                "document": problem["document"],
                "entry": entry,
            }
        for count in range(1, 6):
            entry = dict(member["entry"]) | {"free_transfers": count}
            cells[f"{member['member']}-ft{count}"] = {
                "member": member["member"],
                "class": "check",
                "document": problem["document"],
                "entry": entry,
            }
    return cells, provenance


@functools.cache
def cached_population(data: str) -> dict[str, Any]:
    """One build per service process: the capture and handoff never change mid-reading."""
    return population(Path(data))[0]


def cell_order() -> list[str]:
    """Member by member, each member's two cells, FT0 first."""
    return [
        f"gw{WEEK}-member{ordinal}-{name}" for ordinal in range(1, MEMBERS + 1) for name in CLASSES
    ]


def timing_order() -> list[dict[str, Any]]:
    """Three blocks, one per seed; a member's two cells in a row, the order alternating."""
    runs: list[dict[str, Any]] = []
    for block, seed in enumerate(SEEDS):
        for ordinal in range(1, MEMBERS + 1):
            names = CLASSES if (ordinal + block) % 2 == 0 else CLASSES[::-1]
            for name in names:
                runs.append({"seed": seed, "cell": f"gw{WEEK}-member{ordinal}-{name}"})
    for index, run in enumerate(runs):
        run["run"] = index
    return runs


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
        for count in range(1, 6)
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


def kernel_median(controller: Controller, label: dict[str, Any]) -> float:  # pragma: no cover
    controller.send({"command": "stage-probe", "label": label, **CALIBRATION})
    result = controller.receive()
    if result.get("event") != "stage_probe":
        raise RuntimeError(f"Unexpected probe reply: {result.get('event')}")
    return float(statistics.median(row["milliseconds"] for row in result["repeats"]))


def calibrate(
    controller: Controller, emit: Callable[[Any], None], phase: str, rate: int | None
) -> int | None:  # pragma: no cover - opt-in Windows reading
    """The worker's slowdown under the cap. Opening: search and confirm a rate within the
    band; closing: measure the frozen rate once. Returns the accepted rate or None."""
    job = controller.job
    candidate = rate or FIRST_RATE
    for attempt in range(1 if phase == "closing" else RATE_ATTEMPTS):
        job.configure(FULL_RATE)
        base = kernel_median(controller, {"phase": phase, "attempt": attempt, "rate": FULL_RATE})
        job.configure(candidate)
        capped = kernel_median(controller, {"phase": phase, "attempt": attempt, "rate": candidate})
        ratio = capped / base
        accepted = BAND[0] <= ratio <= BAND[1]
        if accepted and phase == "opening":
            job.configure(FULL_RATE)
            again_base = kernel_median(controller, {"phase": "confirmation", "rate": FULL_RATE})
            job.configure(candidate)
            again = kernel_median(controller, {"phase": "confirmation", "rate": candidate})
            confirmed = BAND[0] <= again / again_base <= BAND[1]
            emit(
                {
                    "event": "calibration_confirmation",
                    "rate": candidate,
                    "ratio": again / again_base,
                    "accepted": confirmed,
                }
            )
            accepted = confirmed
        emit(
            {
                "event": "calibration_result",
                "phase": phase,
                "attempt": attempt,
                "rate": candidate,
                "base_ms": base,
                "capped_ms": capped,
                "ratio": ratio,
                "accepted": accepted,
            }
        )
        if accepted:
            return candidate
        # A larger share of the CPU lowers the slowdown in proportion.
        candidate = max(1, min(FULL_RATE, round(candidate * ratio / 4.0)))
    job.configure(FULL_RATE)
    return None


def main() -> None:  # pragma: no cover - opt-in Windows reading
    # psutil and the benchmark helpers load here, so the order helpers import without psutil.
    import psutil  # type: ignore[import-untyped]
    from tests.unit.device_horizon_benchmark import cpu_topology, wasm_contract

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", choices=["step0", "timing", "order"], required=True)
    parser.add_argument("--data", type=Path, help="the main checkout's data directory")
    parser.add_argument("--cpus", default="0,2,6,10")
    parser.add_argument("--processes", type=int, default=4)
    parser.add_argument("--service-processes", type=int, default=2)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--load-script", type=Path, help="pcore-load.ps1; required for timing")
    parser.add_argument(
        "--resume-from",
        type=Path,
        action="append",
        default=[],
        help="an earlier sitting's timing log; its reported cells are not run again",
    )
    args = parser.parse_args()
    if args.plan == "order":
        for run in timing_order():
            print(json.dumps(run))
        return
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
        raise ValueError("Freeze a clean source head before a declared run starts")
    if args.plan == "timing" and args.load_script is None:
        raise ValueError("Timed runs need the P-core load script")
    assert args.data is not None and args.output is not None
    cpus = sorted({int(value) for value in args.cpus.split(",")})
    topology = [row for row in cpu_topology() if row["group"] == 0 and row["logical"] in cpus]
    fixture = json.loads(FIXTURE.read_bytes())
    cells, provenance = population(args.data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    with args.output.open("x", encoding="utf-8") as log:

        def emit(value: Any) -> None:
            row = json.dumps(value, allow_nan=False)
            with lock:
                log.write(row + "\n")
                log.flush()

        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        emit(
            {
                "event": "protocol",
                "plan": args.plan,
                "head": head,
                "declaration": DECLARATION,
                "declaration_sha256": sha256((ROOT / DECLARATION).read_bytes()),
                "budget": "transport",
                "window": WINDOW,
                "seeds": SEEDS,
                "cells": cell_order(),
                "timing_cap_seconds": TIMING_CAP_SECONDS,
                "admission_line_seconds": ADMISSION_LINE_SECONDS,
                "descriptive_line_seconds": DESCRIPTIVE_LINE_SECONDS,
                "reference_cap_seconds": REFERENCE_CAP_SECONDS,
                "uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS,
                "probe": PROBE,
                "calibration": CALIBRATION | {"band": BAND, "first_rate": FIRST_RATE},
                "load_rule": {
                    "script": str(args.load_script) if args.load_script else None,
                    "script_sha256": sha256(args.load_script.read_bytes())
                    if args.load_script
                    else None,
                    "quiet_pcore_pct": QUIET_PCORE_PCT,
                    "unit": "cell (one run)",
                },
                "logical_cpu_affinity": cpus if args.plan == "timing" else None,
                "selected_cpu_topology": topology if args.plan == "timing" else None,
                "logical_cpus": psutil.cpu_count(),
                "physical_cpus": psutil.cpu_count(logical=False),
                "solver_threading": wasm_contract(),
                "population": provenance,
                "resumed_from": [
                    {"file": path.name, "bytes": len(raw), "sha256": sha256(raw)}
                    for path in args.resume_from
                    for raw in [path.read_bytes()]
                ],
            }
        )
        build = subprocess.run(
            ["node", str(CONTROLLER), "build", *build_arguments(BUILD_NAME)],
            cwd=ROOT / "web",
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        emit(json.loads(build.stdout.strip().splitlines()[-1]))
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
        warmup = {
            "request": {
                "id": 0,
                "document": fixture["document"],
                "entry": fixture["members"][1]["entry"],
                "window": 3,
            },
            "arm": "A",
            "seed": 0,
            "cap_seconds": 60,
        }
        runs = timing_order()
        others = [cpu for cpu in P_CORES if cpu not in cpus]
        with pinned_browser(cpus, emit, BUILD_NAME) as controller:
            rate = calibrate(controller, emit, "opening", None)
            if rate is None:
                emit({"event": "calibration_failed", "phase": "opening"})
                return
            probes: dict[int, float] = {}

            def run_cell(cell_runs: list[dict[str, Any]], repeat: str | None) -> bool:
                """One run; True when it is void under the load rule."""
                before = quiet_start(args.load_script, emit, [run["run"] for run in cell_runs])
                void = False
                for run in cell_runs:
                    cell = cells[run["cell"]]
                    controller.job.configure(rate)
                    psutil.cpu_percent(None, percpu=True)
                    controller.send(
                        {
                            "command": "stage-run",
                            "label": run | {"class": cell["class"], "rate": rate},
                            "warmup": warmup,
                            "probe": PROBE,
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
                    per_cpu = psutil.cpu_percent(None, percpu=True)
                    if result.get("event") != "stage_sample":
                        raise RuntimeError(f"Unexpected stage reply: {result.get('event')}")
                    load = {
                        "p_other_busy_pct": busy(per_cpu, others),
                        "p_timed_busy_pct": busy(per_cpu, cpus),
                        "e_busy_pct": busy(per_cpu, E_CORES),
                    }
                    void = void or load["p_other_busy_pct"] > QUIET_PCORE_PCT
                    probes[run["run"]] = float(result["probe"]["milliseconds"])
                    emit(result | {"load": load, "load_before": before, "repeat": repeat})
                if void:
                    emit(
                        {
                            "event": "cell_void",
                            "runs": [r["run"] for r in cell_runs],
                            "repeat": repeat,
                        }
                    )
                return void

            singles = [[run] for run in runs]
            left, owed = resumed_cells(singles, earlier_rows(args.resume_from))
            void_cells = [cell for cell in left if run_cell(cell, repeat=None)]
            for cell in sorted(owed + void_cells, key=lambda c: c[0]["run"]):
                run_cell(cell, repeat="void")
            # A run on a lighter profile than the sitting's own is run once more.
            median = statistics.median(probes.values()) if probes else 0.0
            light = [[run] for run in runs if probes.get(run["run"], median) < LIGHT_PROBE * median]
            emit(
                {
                    "event": "light_probe_runs",
                    "median_ms": median,
                    "runs": [c[0]["run"] for c in light],
                }
            )
            for cell in light:
                run_cell(cell, repeat="light_probe")
            closing = calibrate(controller, emit, "closing", rate)
            emit(
                {"event": "timing_finished", "rate": rate, "closing_accepted": closing is not None}
            )
            controller.job.configure(FULL_RATE)


if __name__ == "__main__":
    main()

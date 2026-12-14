"""Opt-in reading of the device horizon's budget rows on captured members; writes no capture.

Declared in docs/research/device_budget_rows_prereg.md. Three plans share the stage
driver's controller, built into its own directories so that it can run beside another
reading:

- ``order``: print the declared timed order;
- ``step0``: untimed Node references in both arms, uniqueness checks of the plain
  references, and the unchanged service planner's references, on the declared population;
- ``timing``: the declared run order through one pinned, unthrottled Chromium dedicated
  worker, one fresh stage worker per run.

The population is the first five ordinary-league members of the GW13 and GW14 captures,
as tests/unit/device_horizon_captured.py builds them from the main checkout's ``data/``.
"""

from __future__ import annotations

import argparse
import functools
import json
import subprocess
import threading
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
    TIMING_CAP_SECONDS,
    UNIQUENESS_CAP_SECONDS,
    build_arguments,
    busy,
    earlier_rows,
    node_worker,
    pinned_browser,
    quiet_start,
    resumed_cells,
    sha256,
)

DECLARATION = "docs/research/device_budget_rows_prereg.md"
BUILD_NAME = "budget"
# "A" is the product's legacy solve on the plain model; "T" is the same solve with the
# budget rows, the one lever of this reading.
ARMS = {"A": "plain", "T": "transport"}
ARM_ORDERS = (("A", "T"), ("T", "A"))
SEEDS = (0, 17, 29)
WEEKS = (13, 14)
WINDOWS = (3, 5)
MEMBERS = 5


def population(data: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Both captured weeks' documents and members, keyed by cell."""
    cells: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    for week in WEEKS:
        problem, prov = captured_problem(data, week, MEMBERS)
        provenance[f"gw{week}"] = prov
        for member in problem["members"]:
            for window in WINDOWS:
                cells[f"{member['member']}-w{window}"] = {
                    "member": member["member"],
                    "week": week,
                    "window": window,
                    "document": problem["document"],
                    "entry": member["entry"],
                }
    return cells, provenance


@functools.cache
def cached_population(data: str) -> dict[str, Any]:
    """One build per service process: the captures and handoffs never change mid-reading."""
    return population(Path(data))[0]


def cell_order() -> list[str]:
    """Week by week, member by member, three weeks before five."""
    return [
        f"gw{week}-member{ordinal}-w{window}"
        for week in WEEKS
        for ordinal in range(1, MEMBERS + 1)
        for window in WINDOWS
    ]


def timing_order() -> list[dict[str, Any]]:
    """Three blocks, one per seed; each cell's two arms in a row, the order alternating."""
    runs: list[dict[str, Any]] = []
    for block, seed in enumerate(SEEDS):
        for position, cell in enumerate(cell_order()):
            for arm in ARM_ORDERS[(position + block) % 2]:
                runs.append({"seed": seed, "cell": cell, "arm": arm})
    for index, run in enumerate(runs):
        run["run"] = index
    return runs


def step0_tasks() -> list[dict[str, Any]]:
    """Each cell's plain reference with its uniqueness check, then its lever reference."""
    tasks: list[dict[str, Any]] = [
        {"purpose": "reference", "cell": cell, "arm": arm, "seed": 0}
        | {"output_flag": arm == "A", "cap_seconds": REFERENCE_CAP_SECONDS}
        | {"uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS if arm == "A" else None}
        for cell in cell_order()
        for arm in ARMS
    ]
    # Five-week cells first, so the parallel Node processes finish close together.
    tasks.sort(key=lambda task: (not task["cell"].endswith("w5"), task["arm"]))
    for index, task in enumerate(tasks):
        task["task"] = index
    return tasks


def request(cell: dict[str, Any], run_id: int) -> dict[str, Any]:
    return {
        "id": run_id,
        "document": cell["document"],
        "entry": cell["entry"],
        "window": cell["window"],
    }


def service_reference(data: str, name: str) -> dict[str, Any]:  # pragma: no cover - opt-in
    """The unchanged service planner's answer for one captured cell, in its own process."""
    from tests.unit.device_horizon_pool_parity import rank_sums
    from tests.unit.device_horizon_reference import solve_reference

    from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata
    from squadopt.live.rules import read_season_rules

    cell = cached_population(data)[name]
    capture = Path(data) / "snapshots" / CAPTURES[cell["week"]]
    meta = json.loads((capture / "metadata.json").read_bytes())
    payloads = {
        "bootstrap-static.json": (capture / "payloads" / "bootstrap-static.json").read_bytes()
    }
    snapshot = CapturedSnapshot(SnapshotMetadata(**meta), payloads)
    rules = read_season_rules(snapshot, season="2026-27")
    reference = solve_reference(cell["document"], cell["entry"], rules, cell["window"])
    tiers = (
        rank_sums({"plan_weeks": reference["weeks"]}, cell["document"])
        if reference["status"] == "OPTIMAL"
        else None
    )
    return {"event": "service_reference", "cell": name, "tiers": tiers, **reference}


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
                "arms": ARMS,
                "seeds": SEEDS,
                "cells": cell_order(),
                "timing_cap_seconds": TIMING_CAP_SECONDS,
                "reference_cap_seconds": REFERENCE_CAP_SECONDS,
                "uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS,
                "probe": PROBE,
                "load_rule": {
                    "script": str(args.load_script) if args.load_script else None,
                    "script_sha256": sha256(args.load_script.read_bytes())
                    if args.load_script
                    else None,
                    "quiet_pcore_pct": QUIET_PCORE_PCT,
                    "unit": "cell (two arm runs in a row)",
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
                    "label": {k: task[k] for k in ("task", "purpose", "cell", "arm")},
                    "run": {
                        "request": request(cell, task["task"] + 1),
                        "arm": "A",
                        "budget": ARMS[task["arm"]],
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

            def run_cell(pair: list[dict[str, Any]], repeat: bool) -> bool:
                """One cell's two arms in a row; True when the cell is void."""
                before = quiet_start(args.load_script, emit, [run["run"] for run in pair])
                void = False
                for run in pair:
                    cell = cells[run["cell"]]
                    psutil.cpu_percent(None, percpu=True)
                    controller.send(
                        {
                            "command": "stage-run",
                            "label": run | {"window": cell["window"], "week": cell["week"]},
                            "warmup": warmup,
                            "probe": PROBE,
                            "run": {
                                "request": request(cell, run["run"] + 1),
                                "arm": "A",
                                "budget": ARMS[run["arm"]],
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
                    emit(result | {"load": load, "load_before": before, "repeat": repeat})
                if void:
                    emit({"event": "cell_void", "runs": [r["run"] for r in pair], "repeat": repeat})
                return void

            pairs = [runs[index : index + 2] for index in range(0, len(runs), 2)]
            left, owed = resumed_cells(pairs, earlier_rows(args.resume_from))
            void_cells = [pair for pair in left if run_cell(pair, repeat=False)]
            for pair in sorted(owed + void_cells, key=lambda cell: cell[0]["run"]):
                run_cell(pair, repeat=True)
            emit({"event": "timing_finished"})


if __name__ == "__main__":
    main()

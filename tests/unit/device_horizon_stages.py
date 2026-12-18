"""Opt-in stage-split reading of the plain device horizon; never writes a capture.

Declared in docs/research/device_window_start_prereg.md. Three plans share the
benchmark controller:

- ``smoke``: the parity-24 fixture through the dedicated worker in every arm, to
  check the harness before any declared run;
- ``step0``: untimed Node references, uniqueness checks and instrument checks, plus
  the unchanged service planner's references, on the declared population;
- ``timing``: the declared run order through one pinned, unthrottled Chromium
  dedicated worker, one fresh stage worker per run.

Set SQUADOPT_HORIZON_REPLAY_DIR to the offline GW12 directory, as for the
benchmark controller.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

# psutil and the benchmark helpers (which import psutil) load inside the functions that
# measure, so the order and resume helpers import where psutil is not installed.
ROOT = Path(__file__).resolve().parents[2]
CONTROLLER = ROOT / "web/src/features/league/device/benchmark/controller.mjs"

ARMS = ("A", "B0", "B")
# Each arm takes each position equally often across a block of three cells.
ARM_ORDERS = (("A", "B0", "B"), ("B0", "B", "A"), ("B", "A", "B0"))
SEEDS = (0, 17, 29)
GROUPS = ((0, 3), (1, 3), (0, 5), (1, 5))
HARD_SHAPES = (4, 5)
CONTROL_SHAPES = (1, 2, 3)
TIMING_CAP_SECONDS = 300
REFERENCE_CAP_SECONDS = 900
UNIQUENESS_CAP_SECONDS = 300
PROBE = {"count": 300_000_000, "warmup": 50_000_000}
FIXTURE = ROOT / "web/src/fixtures/device-plan/horizons.json"
# The machine's performance cores are logical processors 0 to 15, its efficiency cores 16 to 31.
P_CORES = tuple(range(16))
E_CORES = tuple(range(16, 32))
QUIET_PCORE_PCT = 10.0


def members_by_free_transfers(problem: dict[str, Any], free: int) -> list[dict[str, Any]]:
    """The five fixed shapes with another free-transfer count; the squads never change."""
    return [
        {
            "member": member["member"].replace("-ft0-", f"-ft{free}-"),
            "entry": {**member["entry"], "free_transfers": free},
        }
        for member in problem["members"]
    ]


def shape_of(member: dict[str, Any]) -> int:
    return int(member["member"].rsplit("shape", 1)[1])


def timing_order() -> list[dict[str, Any]]:
    """The declared order: three hard blocks, one per seed, then the controls at seed 0."""
    runs: list[dict[str, Any]] = []
    for block, seed in enumerate(SEEDS):
        # Each hard cell meets each arm order once across the three seeds.
        cell = 0
        for free, window in GROUPS:
            for shape in HARD_SHAPES:
                for arm in ARM_ORDERS[(cell + block) % 3]:
                    runs.append(
                        {"kind": "hard", "seed": seed, "free_transfers": free, "window": window}
                        | {"shape": shape, "arm": arm}
                    )
                cell += 1
    for free, window in GROUPS:
        for shape in CONTROL_SHAPES:
            for arm in ARM_ORDERS[cell % 3]:
                runs.append(
                    {"kind": "control", "seed": 0, "free_transfers": free, "window": window}
                    | {"shape": shape, "arm": arm}
                )
            cell += 1
    for index, run in enumerate(runs):
        run["run"] = index
    return runs


def resumed_cells(
    cells: list[list[dict[str, Any]]], earlier: list[dict[str, Any]]
) -> tuple[list[list[dict[str, Any]]], list[list[dict[str, Any]]]]:
    """The cells earlier sittings left to run, and their void cells still owed one repeat.

    A cell counts as run when an earlier sitting reported every one of its runs; a cell with
    fewer rows runs again in full. Both lists keep the declared order.
    """
    reported = {
        row["label"]["run"]
        for row in earlier
        if row["event"] == "stage_sample" and not row.get("repeat")
    }
    repeated = {
        row["label"]["run"]
        for row in earlier
        if row["event"] == "stage_sample" and row.get("repeat")
    }
    void = {
        tuple(row["runs"]) for row in earlier if row["event"] == "cell_void" and not row["repeat"]
    }
    left = [cell for cell in cells if not all(run["run"] in reported for run in cell)]
    owed = [
        cell
        for cell in cells
        if tuple(run["run"] for run in cell) in void
        and not all(run["run"] in repeated for run in cell)
    ]
    return left, owed


def earlier_rows(paths: list[Path]) -> list[dict[str, Any]]:
    """Every complete row of earlier sittings' logs."""
    out = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def step0_tasks() -> list[dict[str, Any]]:
    """References for every shape, window and free-transfer count; checks where declared."""
    tasks: list[dict[str, Any]] = []
    for free in range(6):
        for window in (3, 5):
            for shape in (*CONTROL_SHAPES, *HARD_SHAPES):
                tasks.append(
                    {"purpose": "reference", "free_transfers": free, "window": window}
                    | {"shape": shape, "arm": "A", "seed": 0, "output_flag": True}
                    | {"cap_seconds": REFERENCE_CAP_SECONDS}
                    | {"uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS if free <= 1 else None}
                )
    for free in (0, 1):
        for shape in (*CONTROL_SHAPES, *HARD_SHAPES):
            tasks.append(
                {"purpose": "instrument", "free_transfers": free, "window": 3, "shape": shape}
                | {"arm": "B0", "seed": 0, "output_flag": False}
                | {"cap_seconds": REFERENCE_CAP_SECONDS, "uniqueness_cap_seconds": None}
            )
    # Longest first, so the parallel Node processes finish close together.
    tasks.sort(key=lambda task: (-task["window"], -task["shape"], task["free_transfers"]))
    for index, task in enumerate(tasks):
        task["task"] = index
    return tasks


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def build_arguments(build_name: str | None) -> list[str]:
    """A reading that runs beside another builds the controller into its own directories."""
    return [f"--build-name={build_name}"] if build_name else []


class Controller:
    """One benchmark controller process, spoken to by JSON lines."""

    # The owned CPU job while a pinned browser runs, so a reading can set its CPU cap.
    job: Any = None

    def __init__(self, runtime: str, build_name: str | None = None) -> None:
        self.proc = subprocess.Popen(
            ["node", str(CONTROLLER), runtime, *build_arguments(build_name)],
            cwd=ROOT / "web",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.stderr: list[str] = []
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr.append(line)

    def send(self, value: Any) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(value, allow_nan=False) + "\n")
        self.proc.stdin.flush()

    def receive(self) -> dict[str, Any]:
        assert self.proc.stdout is not None
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("Own launcher exited: " + "".join(self.stderr)[-3000:])
        result: dict[str, Any] = json.loads(line)
        return result

    def finish(self) -> int:
        if self.proc.poll() is None:
            try:
                self.send({"command": "finish"})
                self.proc.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
                self.proc.wait(timeout=10)
        return self.proc.returncode


@contextmanager
def pinned_browser(
    cpus: list[int], emit: Callable[[Any], None], build_name: str | None = None
) -> Iterator[Controller]:
    """The unthrottled dedicated-worker runtime inside an owned job on the declared CPUs."""
    import psutil  # type: ignore[import-untyped]
    from tests.unit.device_horizon_benchmark import OwnedCpuJob

    controller = Controller("browser", build_name)
    job = None
    owned: list[psutil.Process] = []
    errors: list[str] = []
    try:
        boot = controller.receive()
        if boot != {"event": "boot", "pid": controller.proc.pid, "pool_mode": "reduced"}:
            raise RuntimeError("Own launcher PID handshake mismatch")
        job = OwnedCpuJob(controller.proc)
        controller.job = job
        emit({"event": "cpu_full_rate", **job.configure(10000)})
        owned = [job.node]
        if not set(cpus).issubset(job.node.cpu_affinity()):
            raise ValueError("A declared CPU is outside this process's allowed affinity")
        job.node.cpu_affinity(cpus)
        controller.send({"command": "go"})
        ready = controller.receive()
        if ready.get("event") != "ready":
            raise RuntimeError("Own runtime did not load")
        owned += job.node.children(recursive=True)
        for child in owned:
            if child.name() != "conhost.exe":
                child.cpu_affinity(cpus)
        emit({**ready, "owned_membership": job.verify(cpus)})

        original = controller.receive

        def receive() -> dict[str, Any]:
            nonlocal owned
            while True:
                result = original()
                if result["event"] != "runtime_restarted":
                    return result
                assert job is not None
                known = {(child.pid, child.create_time()) for child in owned}
                for child in job.node.children(recursive=True):
                    if (child.pid, child.create_time()) not in known:
                        owned.append(child)
                    if child.name() != "conhost.exe":
                        child.cpu_affinity(cpus)
                emit({**result, "owned_membership": job.verify(cpus)})
                controller.send({"command": "resume"})

        controller.receive = receive  # type: ignore[method-assign]
        yield controller
    finally:
        if job is not None:
            try:
                emit({"event": "cpu_restored", **job.configure(10000)})
            except OSError as error:
                errors.append(f"restore:{error.winerror}")
        code = controller.finish()
        if job is not None:
            job.kernel.CloseHandle(job.handle)
        _, alive = psutil.wait_procs(owned, timeout=10)
        for child in alive:
            if child.is_running():
                child.terminate()
        emit(
            {
                "event": "cleanup",
                "owned_processes_remaining": sum(child.is_running() for child in owned),
                "node_exit": code,
                "errors": errors,
            }
        )


def started_node(build_name: str | None = None) -> Controller:
    controller = Controller("node", build_name)
    if controller.receive().get("event") != "boot":
        raise RuntimeError("Node controller did not boot")
    controller.send({"command": "go"})
    if controller.receive().get("event") != "ready":
        raise RuntimeError("Node controller did not load")
    return controller


def node_worker(
    tasks: list[dict[str, Any]],
    emit: Callable[[Any], None],
    build_name: str | None = None,
    between: Callable[[], None] | None = None,
) -> None:
    """One untimed Node controller working through its share of step 0, in order.

    A solver abort leaves that wasm instance unusable, so the process is replaced and
    the task is tried once more; every attempt is recorded. ``between`` runs before each
    task and may raise to end the share there.
    """
    controller = started_node(build_name)
    try:
        for task in tasks:
            if between is not None:
                between()
            for attempt in (0, 1):
                controller.send(task["command"])
                result = controller.receive()
                if result.get("event") != "node_stage_sample":
                    raise RuntimeError(f"Unexpected Node reply: {result.get('event')}")
                emit(result | {"attempt": attempt})
                if result["reply"]["kind"] != "failed":
                    break
                if controller.finish():
                    emit({"event": "node_exit", "stderr": "".join(controller.stderr)[-3000:]})
                controller = started_node(build_name)
    finally:
        if controller.finish():
            emit({"event": "node_exit", "stderr": "".join(controller.stderr)[-3000:]})


def service_reference(
    bootstrap: str, member: dict[str, Any], window: int
) -> dict[str, Any]:  # pragma: no cover - opt-in Windows reading
    """The unchanged service planner's answer for one cell, in its own process."""
    from tests.unit.device_horizon_benchmark import live_problem
    from tests.unit.device_horizon_pool_parity import rank_sums
    from tests.unit.device_horizon_reference import solve_reference

    from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata
    from squadopt.live.rules import read_season_rules

    path = Path(bootstrap)
    problem, _ = live_problem(path, 0)
    meta = json.loads((path.parent.parent / "metadata.json").read_bytes())
    payloads = {"bootstrap-static.json": path.read_bytes()}
    snapshot = CapturedSnapshot(SnapshotMetadata(**meta), payloads)
    rules = read_season_rules(snapshot, season="2026-27")
    reference = solve_reference(problem["document"], member["entry"], rules, window)
    tiers = (
        rank_sums({"plan_weeks": reference["weeks"]}, problem["document"])
        if reference["status"] == "OPTIMAL"
        else None
    )
    return {
        "event": "service_reference",
        "member": member["member"],
        "window": window,
        "tiers": tiers,
        **reference,
    }


def load_line(script: Path) -> dict[str, Any]:
    """The coordinator's P-core and E-core busy reading, five one-second samples."""
    out = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).stdout.strip()
    line = out.splitlines()[-1]
    values = dict(part.split("=", 1) for part in line.split(" ", 2))
    return {
        "line": line,
        "pcore_busy_pct": float(values["pcore_busy_pct"].replace(",", ".")),
        "ecore_busy_pct": float(values["ecore_busy_pct"].replace(",", ".")),
    }


def quiet_start(script: Path, emit: Callable[[Any], None], cell: list[int]) -> dict[str, Any]:
    """Wait, a minute at a time for at most an hour, until the P-cores are quiet."""
    for attempt in range(60):
        load = load_line(script)
        emit({"event": "load_check", "cell_runs": cell, "attempt": attempt} | load)
        if load["pcore_busy_pct"] <= QUIET_PCORE_PCT:
            return load
        time.sleep(60)
    raise RuntimeError("The performance cores did not become quiet within an hour")


def busy(per_cpu: list[float], cpus: Iterator[int] | tuple[int, ...] | list[int]) -> float:
    values = [per_cpu[i] for i in cpus]
    return round(sum(values) / len(values), 2)


def main() -> None:  # pragma: no cover - opt-in Windows reading
    import psutil
    from tests.unit.device_horizon_benchmark import cpu_topology, live_problem, wasm_contract

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", choices=["smoke", "step0", "timing", "order"], required=True)
    parser.add_argument("--rule-bootstrap", type=Path)
    parser.add_argument("--cpus", default="0,2,6,10")
    parser.add_argument("--processes", type=int, default=5)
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
    cpus = sorted({int(value) for value in args.cpus.split(",")})
    topology = [row for row in cpu_topology() if row["group"] == 0 and row["logical"] in cpus]
    fixture = json.loads(FIXTURE.read_bytes())
    if args.plan == "smoke":
        document, provenance = fixture["document"], {"pool": "parity-24", "smoke_only": True}
        cells = {
            (member["entry"]["free_transfers"], window, index + 1): {
                "member": f"parity-{index + 1}",
                "entry": member["entry"],
            }
            for index, member in enumerate(fixture["members"])
            for window in (3, 5)
        }
    else:
        problem, provenance = live_problem(args.rule_bootstrap, 0)
        document = problem["document"]
        cells = {
            (free, window, shape_of(member)): member
            for free in range(6)
            for member in members_by_free_transfers(problem, free)
            for window in (3, 5)
        }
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
    assert args.output is not None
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
                "declaration": "docs/research/device_window_start_prereg.md",
                "declaration_sha256": sha256(
                    (ROOT / "docs/research/device_window_start_prereg.md").read_bytes()
                )
                if args.plan != "smoke"
                else None,
                "arms": ARMS,
                "seeds": SEEDS,
                "groups": GROUPS,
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
                    "unit": "cell (three arm runs in a row)",
                },
                "logical_cpu_affinity": cpus if args.plan != "step0" else None,
                "selected_cpu_topology": topology if args.plan != "step0" else None,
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
            ["node", str(CONTROLLER), "build"],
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
                member = cells[task["free_transfers"], task["window"], task["shape"]]
                label = {k: task[k] for k in ("task", "purpose", "free_transfers", "window")}
                task["command"] = {
                    "command": "node-stages",
                    "label": label | {"shape": task["shape"], "member": member["member"]},
                    "run": {
                        "request": {
                            "id": task["task"] + 1,
                            "document": document,
                            "entry": member["entry"],
                            "window": task["window"],
                        },
                        "arm": task["arm"],
                        "seed": task["seed"],
                        "cap_seconds": task["cap_seconds"],
                        "output_flag": task["output_flag"],
                    },
                    "uniqueness_cap_seconds": task["uniqueness_cap_seconds"],
                }
            shares: list[list[dict[str, Any]]] = [[] for _ in range(args.processes)]
            for index, task in enumerate(tasks):
                shares[index % args.processes].append(task)
            service_cells = [
                (cells[free, window, shape], window)
                for free in (0, 1)
                for window in (3, 5)
                for shape in (*CONTROL_SHAPES, *HARD_SHAPES)
            ]
            with (
                ThreadPoolExecutor(args.processes) as threads,
                ProcessPoolExecutor(args.service_processes) as processes,
            ):
                node_jobs = [threads.submit(node_worker, share, emit) for share in shares]
                service_jobs = [
                    processes.submit(service_reference, str(args.rule_bootstrap), member, window)
                    for member, window in service_cells
                ]
                for service_job in service_jobs:
                    emit(service_job.result())
                for node_job in node_jobs:
                    node_job.result()
            emit({"event": "step0_finished"})
            return
        runs = (
            [
                {"run": index, "kind": "smoke", "seed": 0, "free_transfers": free}
                | {"window": window, "shape": shape, "arm": arm}
                for index, ((free, window, shape), arm) in enumerate(
                    (cell, arm) for cell in sorted(cells) for arm in ARMS
                )
            ]
            if args.plan == "smoke"
            else timing_order()
        )
        if args.plan == "timing" and args.load_script is None:
            raise ValueError("Timed runs need the P-core load script")
        others = [cpu for cpu in P_CORES if cpu not in cpus]
        with pinned_browser(cpus, emit) as controller:

            def run_cell(triple: list[dict[str, Any]], repeat: bool) -> bool:
                """One cell's three arms in a row; True when the cell is void."""
                before = (
                    quiet_start(args.load_script, emit, [run["run"] for run in triple])
                    if args.plan == "timing"
                    else None
                )
                void = False
                for run in triple:
                    member = cells[run["free_transfers"], run["window"], run["shape"]]
                    psutil.cpu_percent(None, percpu=True)
                    controller.send(
                        {
                            "command": "stage-run",
                            "label": run | {"member": member["member"]},
                            "warmup": warmup,
                            "probe": PROBE,
                            "run": {
                                "request": {
                                    "id": run["run"] + 1,
                                    "document": document,
                                    "entry": member["entry"],
                                    "window": run["window"],
                                },
                                "arm": run["arm"],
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
                    emit(
                        {"event": "cell_void", "runs": [r["run"] for r in triple], "repeat": repeat}
                    )
                return void

            triples = [runs[index : index + 3] for index in range(0, len(runs), 3)]
            left, owed = resumed_cells(triples, earlier_rows(args.resume_from))
            void_cells = [triple for triple in left if run_cell(triple, repeat=False)]
            for triple in sorted(owed + void_cells, key=lambda cell: cell[0]["run"]):
                run_cell(triple, repeat=True)
            emit({"event": f"{args.plan}_finished"})


if __name__ == "__main__":
    main()

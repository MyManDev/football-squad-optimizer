"""Time the ordinary member service's three- and five-week solves on fixed real inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import mmap
import os
import platform
import re
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from scripts._prospective_price_inputs import _Captures, captured_members
from scripts._provenance import _git_revision

from squadopt.application import advice
from squadopt.application.capture_entries import CapturePicksProvider
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.contracts.players import sort_players_by_id
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import read_inputs
from squadopt.live.rules import read_season_rules
from squadopt.optimization import OptimizationConfig
from squadopt.optimization.cpsat import raw_status_name, solve
from squadopt.planning import optimizer
from squadopt.planning.native_highs import native_window_executor
from squadopt.platform import native_windows

SEASON = "2026-27"
CAPTURES = {
    9: "fpl-live-20261030T070058Z-8b2a93c0babe",
    10: "fpl-live-20261106T083154Z-8b1a248398c6",
    12: "fpl-live-20261127T103417Z-2907c387f11f",
}
SEEDS = (0, 17, 29)
REFERENCE_ORDINAL = 2


def _season_history(path: Path, checksum: str) -> bytes:
    """Pass only the two current-season arrays used by the captured-picks provider."""
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("Captured entry history differs from its manifest.")
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as source:
            fields = {}
            for field in (b"current", b"chips"):
                # Both public fields are arrays of flat records. Copy only the requested
                # field; earlier season summaries never enter a JSON document or parser.
                match = re.search(
                    rb'"' + field + rb'"\s*:\s*(\[(?:[^\[\]"]|"(?:\\.|[^"\\])*")*\])', source
                )
                if not match:
                    raise ValueError("The captured current-season history has an unexpected shape.")
                fields[field.decode()] = json.loads(match[1])
    return json.dumps(fields).encode()


def inputs_for(data: Path, week: int) -> tuple[Any, ...]:
    capture = CAPTURES[week]
    files = _Captures(data)
    entries = sorted(captured_members(data, capture))[:5]
    if len(entries) != 5:
        raise ValueError("The registered ordinary league cohort is missing.")
    meta = files.metadata(capture)
    prefixes = tuple(f"entry-{entry}-" for entry in entries)
    names = {"bootstrap-static.json", "fixtures.json", *(f"entry-{e}.json" for e in entries)}
    payloads = {}
    for k, checksum in meta.checksums.items():
        if k in names or k.startswith(prefixes) or re.fullmatch(r"event-gw\d+-live\.json", k):
            payloads[k] = (
                _season_history(data / "snapshots" / capture / "payloads" / k, checksum)
                if k.endswith("-history.json")
                else files.payload(capture, k)
            )
    snapshot = CapturedSnapshot(meta, payloads)
    inputs = read_inputs(snapshot, season=SEASON, gameweek=week)
    handoff = read_projection_handoff(handoff_path_for(data / "handoffs", SEASON, week))
    if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (capture, SEASON, week):
        raise ValueError("The published projection belongs to a different decision.")
    horizon_for = advice.member_horizon_builder(snapshot, season=SEASON, in_season=handoff)
    horizons = {n: advice.window_horizon(inputs, n, horizon_for) for n in (3, 5)}
    provider = CapturePicksProvider(snapshot, capture)
    picks = [provider.picks(entry, SEASON, week - 1) for entry in entries]
    return inputs, read_season_rules(snapshot, season=SEASON), picks, horizons, handoff.fingerprint


class Trace:
    def __init__(self) -> None:
        self.build = 0.0
        self.calls: list[dict[str, Any]] = []
        self.native: dict[str, Any] = {}
        self.build_model = optimizer._build_model
        self.solve = solve

    def model(self, *args: Any, **kwargs: Any) -> Any:
        start = perf_counter()
        artifacts = self.build_model(*args, **kwargs)
        self.build += perf_counter() - start
        return artifacts

    def cp(self, model: Any, solver: Any) -> int:
        started = perf_counter()
        search = last = None

        def log(line: str) -> None:
            nonlocal search, last
            if line.startswith("Starting search at"):
                search = perf_counter() - started
            elif re.match(r"^#\d+\s", line):
                last = perf_counter() - started

        solver.parameters.log_search_progress = True
        solver.parameters.log_to_stdout = False
        solver.log_callback = log
        status = self.solve(model, solver)
        wall = perf_counter() - started
        name = raw_status_name(status)
        stage = "hold" if not self.calls else "primary"
        if model.proto.objective.scaling_factor > 0:
            stage = "tie"
        elif self.native and solver.parameters.max_deterministic_time <= 1:
            stage = "certificate"
        onset = wall if search is None else search
        split = max(onset, last if last is not None else onset)
        self.calls.append(
            {
                "phase": stage,
                "wall": wall,
                "presolve": onset,
                "search_until_last_incumbent": split - onset,
                "after_last_incumbent": wall - split,
                "status": name,
                "objective": float(solver.objective_value)
                if name in {"OPTIMAL", "FEASIBLE"}
                else None,
                "best_bound": float(solver.best_objective_bound),
                "deterministic_time": float(solver.response_proto.deterministic_time),
            }
        )
        return status

    def native_solve(self, packet: Any, seconds: float) -> Any:
        start = perf_counter()
        original = subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "times.json"

            def run(command: list[str], **kwargs: Any) -> Any:
                driver = Path(__file__).with_name("_service_window_native_trace.py")
                return original([command[0], str(driver), command[1], str(trace)], **kwargs)

            with patch.object(
                native_windows,
                "subprocess",
                SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired),
            ):
                try:
                    result = native_windows.execute_native_window(packet, seconds)
                finally:
                    self.native = json.loads(trace.read_bytes()) if trace.exists() else {}
                    self.native["wall"] = perf_counter() - start
            self.native["status"] = result.get("status")
            self.native["version"] = result.get("version")
            return result

    @contextmanager
    def measure(self, seed: int, service: bool) -> Iterator[None]:
        def config(
            *, solver_time_limit_seconds: float, solver_deterministic_time_limit: float
        ) -> OptimizationConfig:
            return OptimizationConfig(
                solver_time_limit_seconds=solver_time_limit_seconds,
                solver_deterministic_time_limit=solver_deterministic_time_limit,
                deterministic_seed=seed,
            )

        with (
            patch.object(advice, "OptimizationConfig", config),
            patch.object(optimizer, "_build_model", self.model),
            patch.object(optimizer, "_solve", self.cp),
            native_window_executor(self.native_solve) if service else nullcontext(),
        ):
            yield


def identity(plan: Any, horizon: Any, trace: Trace) -> dict[str, Any]:
    first = horizon.table.loc[horizon.table.gameweek == plan.weeks[0].gameweek]
    order = {int(code): i for i, code in enumerate(sort_players_by_id(first).player_id)}
    sums = [0, 0, 0]
    weeks = []
    for i, w in enumerate(plan.weeks):
        roles: dict[str, Any] = lineup_decision_fields(w)
        squad = sorted(map(int, w.selected_squad.player_id))
        xi = sorted(map(int, w.starting_xi.player_id))
        captain = int(w.captain.player_id)
        for index, ids in enumerate((squad, xi, [captain])):
            sums[index] += sum(i * len(order) + order[code] for code in ids)
        weeks.append(
            {
                "gameweek": w.gameweek,
                "squad": squad,
                "xi": xi,
                "captain": captain,
                "vice": roles["vice_captain"]["player_id"],
                "bench": [p["player_id"] for p in roles["bench"]],
                "in": sorted(map(int, w.transfers_in.player_id)),
                "out": sorted(map(int, w.transfers_out.player_id)),
                "bank_after": w.bank_after_tenths,
                "free_before": w.free_transfers_before,
                "free_after": w.free_transfers_for_next_gameweek,
                "hits": w.transfer_hit_points,
                "chip": w.chip,
            }
        )
    primary = next(
        (
            p
            for p in reversed(trace.calls)
            if p["phase"] in {"primary", "certificate"} and p["objective"] is not None
        ),
        None,
    )
    return {
        "objective": plan.objective_value,
        "objective_integer": int(primary["objective"]) if primary else None,
        "tie_rank_sums": sums,
        "weeks": weeks,
        "status": plan.solver_status.value,
        "tiebreak_completed": plan.diagnostics.get("tiebreak_completed", False),
        "tiebreak_status": plan.diagnostics.get("tiebreak_status"),
    }


def reduction_evidence(plan: Any, players: int) -> dict[str, Any]:
    """Require explicit instrumentation from the candidate service before labeling a case."""
    d = plan.diagnostics
    before = d.get("pool_before")
    after = d.get("pool_after")
    applied = d.get("pool_reduction_applied")
    eligible = d.get("pool_reduction_eligible")
    if (
        type(before) is not int
        or before != players
        or type(after) is not int
        or not 0 < after <= before
        or type(applied) is not bool
        or type(eligible) is not bool
        or applied != (after < before)
        or (applied and not eligible)
    ):
        raise ValueError("The reduced arm needs explicit service eligibility and player counts.")
    return {"eligible": eligible, "applied": applied, "before": before, "after": after}


def main() -> None:
    import psutil  # type: ignore[import-untyped]

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--output-directory", type=Path, required=True)
    ap.add_argument("--arm", choices=("baseline", "reduced"), required=True)
    ap.add_argument("--cpu", type=int, required=True)
    args = ap.parse_args()
    process = psutil.Process()
    process.cpu_affinity([args.cpu])
    if process.cpu_affinity() != [args.cpu]:
        raise RuntimeError("Single-core affinity did not take effect.")
    revision, dirty = _git_revision()
    benchmark_sha = hashlib.sha256(
        Path(__file__).read_bytes()
        + Path(__file__).with_name("_service_window_native_trace.py").read_bytes()
    ).hexdigest()
    meta = {
        "revision": revision,
        "dirty": dirty,
        "arm": args.arm,
        "cpu": args.cpu,
        "machine": platform.platform(),
        "python": platform.python_version(),
        "ortools": version("ortools"),
        "highspy": version("highspy"),
        "benchmark_sha256": benchmark_sha,
    }
    args.output_directory.mkdir(exist_ok=True, parents=True)
    for gw, capture in CAPTURES.items():
        inputs, rules, picks, horizons, fingerprint = inputs_for(args.data_root, gw)
        cases = [(True, i, n, seed) for seed in SEEDS for i in range(5) for n in (3, 5)]
        if gw == 9 and args.arm == "baseline":
            ref_index = REFERENCE_ORDINAL - 1
            cases = [(False, ref_index, n, 0) for n in (3, 5)] + cases
        for service, member, n, seed in cases:
            mode = "service" if service else "reference"
            key = f"{args.arm}-{mode}-gw{gw:02d}-m{member + 1}-w{n}-s{seed}"
            path = args.output_directory / f"{key}.json"
            if path.exists():
                previous = json.loads(path.read_bytes())
                if previous["meta"] != meta or previous["handoff"] != fingerprint:
                    raise ValueError("Resume window does not match the saved measurement.")
                continue
            trace = Trace()
            with trace.measure(seed, service):
                start = perf_counter()
                plan = advice.solve_window_plan(picks[member], inputs, rules, horizons[n], window=n)
                wall = perf_counter() - start
            row = {
                "meta": meta,
                "mode": mode,
                "gameweek": gw,
                "capture": capture,
                "handoff": fingerprint,
                "member": member + 1,
                "window": n,
                "seed": seed,
                "players": len(horizons[n].table) // n,
                "wall": wall,
                "model_build": trace.build,
                "cp": trace.calls,
                "native": trace.native,
                "backend": plan.diagnostics.get("solver_backend"),
                "native_window": plan.diagnostics.get("native_window"),
                "identity": identity(plan, horizons[n], trace),
            }
            if args.arm == "reduced":
                row["pool"] = reduction_evidence(plan, len(horizons[n].table) // n)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(row, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            os.replace(tmp, path)
            print(f"{key} {wall:.2f}s {plan.solver_status.value}", flush=True)


if __name__ == "__main__":
    main()

"""Bind a pinned service experiment to the published and otherwise unchanged timing harness."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from scripts import _provenance
from scripts import measure_service_window_speed as producer

from squadopt.application import advice
from squadopt.optimization import SolverWallTimeLimit
from squadopt.planning import optimizer

BASELINE = "4f79912e29e1b1f359054f71b32ccc67bffe0a6f"


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial-revision", required=True)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output-directory", required=True, type=Path)
    parser.add_argument("--cpu", required=True, type=int)
    args = parser.parse_args()
    trial_root = Path.cwd().resolve()
    lab = Path(producer.__file__).resolve().parents[1]
    if (
        args.cpu != 4
        or git(trial_root, "rev-parse", "HEAD") != args.trial_revision
        or git(trial_root, "status", "--porcelain")
        or git(lab, "rev-parse", "HEAD") != BASELINE
        or git(lab, "status", "--porcelain")
        or trial_root != _provenance.REPOSITORY_ROOT
        or any(
            not Path(mod.__file__).resolve().is_relative_to(trial_root / "src")
            for mod in (advice, optimizer)
        )
        or lab == trial_root
    ):
        raise ValueError("The pinned trial, published harness and single CPU must match.")
    reducer = optimizer.reduced_player_indices
    enable = advice.service_window_pool_trial
    service = advice.solve_window_plan
    evidence = producer.reduction_evidence
    identity = producer.identity
    seen: dict[str, Any] = {}
    manifest = {
        "trial_commit": args.trial_revision,
        "baseline_commit": BASELINE,
        "cpu": args.cpu,
        "adapter_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "baseline_public_record_sha256": hashlib.sha256(
            (lab / "docs/research/service_window_speed_baseline.json").read_bytes()
        ).hexdigest(),
    }
    args.output_directory.mkdir(exist_ok=True, parents=True)
    manifest_path = args.output_directory / "trial_run_manifest.json"
    if manifest_path.exists():
        if json.loads(manifest_path.read_bytes()) != manifest:
            raise ValueError("Existing trial receipts belong to a different run.")
    else:
        manifest_path.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")

    def trace_reduction(markets: Any, *rest: Any, **kwargs: Any) -> Any:
        before = len(markets[0])
        seen.update(before=before)
        start = perf_counter()
        try:
            indices = reducer(markets, *rest, **kwargs)
        finally:
            seen["seconds"] = perf_counter() - start
        after = len(indices) if indices is not None else before
        seen.update(eligible=indices is not None, applied=after < before, after=after)
        return indices

    def run_service(*args: Any, **kwargs: Any) -> Any:
        seen.clear()
        with enable():
            try:
                return service(*args, **kwargs)
            except Exception as exc:
                # The binding and revision were checked before any capture was read.
                # Per-case service failures lose the decision and remain in the paired gate.
                status = (
                    "NO_PLAN_WALL_LIMIT"
                    if isinstance(exc, SolverWallTimeLimit)
                    else "NO_PLAN_ERROR"
                )
                return SimpleNamespace(
                    solver_status=SimpleNamespace(value=status),
                    weeks=(),
                    diagnostics={},
                    failure_type=type(exc).__name__,
                )

    def decision(plan: Any, horizon: Any, trace: Any) -> dict[str, Any]:
        if plan.weeks:
            return identity(plan, horizon, trace)
        return {
            "status": plan.solver_status.value,
            "objective": None,
            "objective_integer": None,
            "tie_rank_sums": None,
            "tiebreak_completed": False,
            "tiebreak_status": None,
            "weeks": [],
        }

    def pool(plan: Any, count: int) -> dict[str, Any]:
        if hasattr(plan, "failure_type"):
            return {**seen, "observed": bool(seen), "failure_type": plan.failure_type}
        actual = evidence(plan, count)
        if seen:
            if any(seen.get(k) != actual[k] for k in ("before", "after", "eligible", "applied")):
                raise ValueError("The candidate pool differs from the reduction actually executed.")
        elif actual["eligible"] or actual["applied"]:
            raise ValueError("A claimed reduction was never executed.")
        return {
            **actual,
            "observed": True,
            "seconds": plan.diagnostics["pool_reduction_seconds"],
            "observer_seconds": seen.get("seconds", 0.0),
        }

    with (
        patch.object(advice, "solve_window_plan", run_service),
        patch.object(optimizer, "reduced_player_indices", trace_reduction),
        patch.object(producer, "identity", decision),
        patch.object(producer, "reduction_evidence", pool),
        patch.object(
            sys,
            "argv",
            [
                str(Path(producer.__file__)),
                "--arm",
                "reduced",
                "--cpu",
                str(args.cpu),
                "--data-root",
                str(args.data_root),
                "--output-directory",
                str(args.output_directory),
            ],
        ),
    ):
        producer.main()


if __name__ == "__main__":
    run()

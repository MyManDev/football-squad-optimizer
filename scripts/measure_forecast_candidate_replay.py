"""Replay forecast candidates on the settled weeks of league 352490, GW4 to GW14 of 2026-27.

    python -m scripts.measure_forecast_candidate_replay prepare \
        --data DATA --tree LEAGUE_TREE --archive ARCHIVE --work WORK
    python -m scripts.measure_forecast_candidate_replay check \
        --data DATA --tree LEAGUE_TREE --work WORK
    python -m scripts.measure_forecast_candidate_replay solve --data DATA --work WORK --workers 10
    python -m scripts.measure_forecast_candidate_replay report --work WORK \
        --json-output docs/research/forecast_candidate_replay.json \
        --markdown-output docs/research/forecast_candidate_replay.md

Every arm is decided from the retained bare base of the week's published decision capture,
for every member from their recorded starting state: the one-week plan with transfers the
live card makes, and the fixed fifteen. The control and the five candidates go through
today's recipe; the pre-repair reference and the hindsight arms are built as their
descriptions say. Both decisions are scored with the official scorer on the week's settled
outcomes. The record is descriptive: these weeks were already read by the regret
decomposition, the eleven-loss study, the price replay and the level repair, so a ranking
here is a reason to register a candidate on unplayed weeks and never evidence of its own.

prepare, check and solve each refuse a dirty tree and leave a stamp naming their commit in
the work directory; the report refuses a work directory solved at more than one commit.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import pickle
from functools import cache
from pathlib import Path
from typing import Any

from scripts._forecast_replay_checks import check, file_digest, input_digests, week_digests
from scripts._forecast_replay_prepare import ARMS, CANDIDATES, prepare
from scripts._forecast_replay_solve import (
    KINDS,
    SOLVER_SEEDS,
    fixed_decision,
    scoring_week,
    transfer_decision,
)
from scripts._forecast_replay_weeks import REPLAY_WEEKS, SEASON
from scripts._provenance import _git_revision

from squadopt.application.entries import EntryPicks
from squadopt.data.atomic import write_document_once
from squadopt.data.snapshots import read_snapshot
from squadopt.live.recommendation import Projection, read_inputs
from squadopt.live.rules import read_season_rules
from squadopt.optimization import SolverExecutionError


@cache
def _week(work: str, gameweek: int) -> tuple[dict[str, Any], str]:
    path = Path(work) / f"week-{gameweek:02d}.pkl"
    document: dict[str, Any] = pickle.loads(path.read_bytes())
    return document, file_digest(path)


@cache
def _capture(data: str, capture: str, gameweek: int) -> tuple[Any, Any]:
    snapshot = read_snapshot(Path(data) / "snapshots", capture)
    return (
        read_inputs(snapshot, season=SEASON, gameweek=gameweek),
        read_season_rules(snapshot, season=SEASON),
    )


def _picks(row: dict[str, Any]) -> EntryPicks:
    values = dict(row)
    values["squad"] = tuple(values["squad"])
    values["starting_xi"] = tuple(values["starting_xi"])
    values["chips_used"] = {k: tuple(v) for k, v in values["chips_used"].items()}
    values["purchase_prices"] = {int(k): int(v) for k, v in values["purchase_prices"].items()}
    return EntryPicks(**values)


def _solve(task: tuple[str, str, int, str, int, str]) -> str:
    data, work, gameweek, arm, seed, kind = task
    output = Path(work) / "results" / f"gw{gameweek:02d}-{arm}-s{seed}-{kind}.json"
    week, digest = _week(work, gameweek)
    if output.exists():
        solved_from = json.loads(output.read_bytes()).get("week_sha256")
        if solved_from is not None and solved_from != digest:
            raise ValueError(f"{output.name} was solved from another week file; remove it.")
        return f"{output.name} kept"
    inputs, rules = _capture(data, week["capture"], gameweek)
    table = week["tables"][arm]
    projection = Projection(table=table, unavailable_players=(), diagnostics={})
    scorer = scoring_week(table, week["outcomes"])
    rows = []
    for member in week["members"]:
        picks = _picks(member["picks"])
        if kind == "transfers":
            decision = transfer_decision(inputs, projection, picks, rules, seed=seed)
        else:
            decision = fixed_decision(table, picks.squad, gameweek, seed=seed)
        rows.append(
            {
                "member": member["member"],
                "points": scorer.official(decision.plan),
                "hit": decision.plan.hit,
                "xi": list(decision.plan.xi),
                "bench": list(decision.plan.bench),
                "captain": decision.plan.captain,
                "vice": decision.plan.vice,
                "bought": list(decision.bought),
                "sold": list(decision.sold),
                "proved": decision.proved,
                "status": decision.status,
                "model_objective": decision.model_objective,
                "budget": decision.budget,
                "seed": decision.seed,
                "search_workers": decision.search_workers,
            }
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_document_once(
        {
            "gameweek": gameweek,
            "arm": arm,
            "seed": seed,
            "kind": kind,
            "week_sha256": digest,
            "rows": rows,
        },
        output,
    )
    return f"{output.name} written"


def tasks(data: Path, work: Path) -> list[tuple[str, str, int, str, int, str]]:
    planned = []
    for gameweek in REPLAY_WEEKS:
        for arm in ARMS:
            seeds = SOLVER_SEEDS if arm in CANDIDATES else (SOLVER_SEEDS[0],)
            for seed in seeds:
                for kind in KINDS:
                    planned.append((str(data), str(work), gameweek, arm, seed, kind))
    return planned


def _clean_revision(stage: str) -> str:
    revision, dirty = _git_revision()
    if dirty:
        raise SystemExit(f"Run {stage} from a clean tree, so the record can name its commit.")
    return revision


def prepare_stamped(data: Path, tree: Path, archive: Path, work: Path) -> None:
    """Prepare the weeks, then stamp the commit and the digests of what prepare left."""

    revision = _clean_revision("prepare")
    stamp = work / f"prepared-at-{revision[:12]}.json"
    if stamp.exists():
        raise SystemExit(f"{stamp.name} exists: this commit has already prepared {work}.")
    prepare(data, tree, archive, work, REPLAY_WEEKS)
    write_document_once(
        {
            "repository_commit": revision,
            "week_files": week_digests(work, REPLAY_WEEKS),
            "inputs": input_digests(work),
        },
        stamp,
    )


def check_stamped(data: Path, tree: Path, work: Path) -> None:
    """Measure what prepare checked for every week and stamp it with the commit."""

    revision = _clean_revision("check")
    stamp = work / f"checked-at-{revision[:12]}.json"
    if stamp.exists():
        raise SystemExit(f"{stamp.name} exists: this commit has already checked {work}.")
    write_document_once(
        {"repository_commit": revision, **check(data, tree, work, REPLAY_WEEKS)}, stamp
    )


def solve(data: Path, work: Path, workers: int) -> None:
    planned = tasks(data, work)
    revision = _clean_revision("solve")
    (work / "results").mkdir(parents=True, exist_ok=True)
    write_document_once({"repository_commit": revision}, work / f"solved-at-{revision[:12]}.json")
    # One solver thread per process; the pool supplies the parallelism.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    failed = 0
    with multiprocessing.get_context("spawn").Pool(workers) as pool:
        for done, message in enumerate(pool.imap_unordered(_attempt, planned), 1):
            failed += "failed" in message
            print(f"[{done}/{len(planned)}] {message}", flush=True)
    if failed:
        raise SystemExit(f"{failed} solve tasks failed; rerun to retry them.")


def _attempt(task: tuple[str, str, int, str, int, str]) -> str:
    """Solve one task, once more after a solver crash, and report rather than raise.

    A crash inside the solver under a full machine returns no decision at all, so a second
    attempt can only produce the decision the first would have; a limit or an unproved
    solve is a result, never retried.
    """

    for attempt in (1, 2):
        try:
            message = _solve(task)
        except SolverExecutionError as error:
            if attempt == 2:
                return f"{task[2:]} failed: {type(error).__name__}: {error}"
            continue
        except Exception as error:  # One failed task must not stop the others.
            return f"{task[2:]} failed: {type(error).__name__}: {error}"
        return message if attempt == 1 else f"{message} on a second attempt"
    raise AssertionError("unreachable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("prepare")
    first.add_argument("--data", type=Path, required=True)
    first.add_argument("--tree", type=Path, required=True)
    first.add_argument("--archive", type=Path, required=True)
    first.add_argument("--work", type=Path, required=True)
    checking = commands.add_parser("check")
    checking.add_argument("--data", type=Path, required=True)
    checking.add_argument("--tree", type=Path, required=True)
    checking.add_argument("--work", type=Path, required=True)
    second = commands.add_parser("solve")
    second.add_argument("--data", type=Path, required=True)
    second.add_argument("--work", type=Path, required=True)
    second.add_argument("--workers", type=int, default=8)
    third = commands.add_parser("report")
    third.add_argument("--work", type=Path, required=True)
    third.add_argument("--json-output", type=Path, required=True)
    third.add_argument("--markdown-output", type=Path, required=True)
    third.add_argument(
        "--earlier-run",
        type=Path,
        help="a work directory of an earlier solve run whose tasks are compared one by one",
    )
    args = parser.parse_args()
    if args.command == "prepare":
        prepare_stamped(args.data, args.tree, args.archive, args.work)
    elif args.command == "check":
        check_stamped(args.data, args.tree, args.work)
    elif args.command == "solve":
        solve(args.data, args.work, args.workers)
    else:
        from scripts._forecast_replay_report import report

        report(args.work, args.json_output, args.markdown_output, args.earlier_run)
    print(json.dumps({"command": args.command}))


if __name__ == "__main__":
    main()

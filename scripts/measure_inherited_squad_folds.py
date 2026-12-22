"""Reproduce two four-season control walks and their inherited-state solver noise."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Any

import pandas as pd
from experiments.inherited_chains import decision_record, free_chain, ledger, paired_mode
from experiments.inherited_noise import NoiseWeek, position_spread, summarize_noise
from experiments.inherited_planning import replay_member_week
from scripts._advice_fixed_lineup import SOLVER_SEEDS
from scripts._advice_regret_folds import SEASONS
from scripts._experiment_cli import measurement_optimization_config
from scripts._provenance import REPOSITORY_ROOT, _git_revision
from scripts.measure_advice_position_levels import FACTORS
from scripts.measure_advice_position_levels import handoffs as position_handoffs

from squadopt.application.advice import TRACKED_MEMBER_LINEARIZATION_LEVEL
from squadopt.experiments.inherited_inputs import (
    FOLD_INPUTS_SHA256,
    OPENING_PLANS_SHA256,
    OPENING_SCORES_SHA256,
    load_inherited_folds,
)
from squadopt.live.transfers import MEMBER_PLANNING_POLICY_ID

Row = dict[str, Any]


def _write(path: Path, document: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def _digest(document: object) -> str:
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def measure_season(paths: tuple[Path, Path, Path], season: str, destination: Path) -> None:
    start = perf_counter()
    folds = load_inherited_folds(*paths, season=season)
    loaded = perf_counter()
    chain = free_chain(folds, seed=SOLVER_SEEDS[0])
    walked = perf_counter()
    print(f"{season} complete free chain ({len(chain)} weeks)", flush=True)
    paired = {}
    durations: dict[str, float] = {}
    for seed in SOLVER_SEEDS:
        started = perf_counter()
        paired[str(seed)] = paired_mode(folds, chain, seed=seed)
        durations[str(seed)] = perf_counter() - started
        print(f"{season} complete paired control seed {seed}", flush=True)
    control = paired[str(SOLVER_SEEDS[0])]
    for item, week in zip(control, chain[1:], strict=True):
        if any(week.record[k] != v for k, v in item["full"].items()):
            raise ValueError(
                f"Paired control differs from its free chain in {season} GW{week.gameweek}"
            )
    replay: Row | None = None
    if season == SEASONS[0]:
        fold, reference = folds[1], chain[1]
        assert reference.incoming is not None
        member, after = replay_member_week(
            fold.market, reference.incoming, season=season, gameweek=fold.gameweek, seed=0
        )
        recorded = decision_record(member, fold.outcomes)
        comparable = {
            k: v for k, v in recorded.items() if k not in ("solver_status", "tiebreak_completed")
        }
        actual_ledger = ledger(after)
        if (
            any(reference.record[k] != v for k, v in comparable.items())
            or actual_ledger != reference.record["leaving"]
        ):
            raise ValueError("The member entry point returned a different weekly plan or ledger.")
        replay = {
            "season": season,
            "gameweek": fold.gameweek,
            "plan": recorded,
            "leaving": actual_ledger,
            "same_decision_and_ledger": True,
        }
    data = {
        "season": season,
        "free_chain": [week.record for week in chain],
        "paired": paired,
        "member_week_replay": replay,
    }
    _write(
        destination / f"{season}.json",
        {
            "data": data,
            "seconds": {
                "input": loaded - start,
                "free_chain": walked - loaded,
                "paired_seeds": durations,
            },
        },
    )


def summarize_season(document: Row) -> Row:
    chain = document["free_chain"]
    net = sum(w["net"] for w in chain)
    fresh = sum(w["fresh_draft_points"] for w in chain)
    return {
        "weeks": len(chain),
        "opening_gameweek": chain[0]["gameweek"],
        "opening_points": chain[0]["net"],
        "chain_net": net,
        "fresh_draft": fresh,
        "chain_minus_fresh": net - fresh,
        "transfers": sum(len(w["transfers_in"]) for w in chain),
        "hits": sum(w["hit"] for w in chain),
        "opening_first_prices": len(chain[0]["first_observation_prices"]),
        "transfer_first_prices": sum(len(w["first_observation_prices"]) for w in chain[1:]),
        "held_missing_player_weeks": sum(len(w["missing_held"]) for w in chain),
        "primary_proofs": sum(
            str(w.get("solver_status", "")).lower() == "optimal" for w in chain[1:]
        ),
        "tie_proofs": sum(w["tiebreak_completed"] for w in chain[1:]),
    }


def noise_rows(seasons: Sequence[Row]) -> list[NoiseWeek]:
    output = []
    for season in seasons:
        chain = season["free_chain"]
        op = chain[0]
        opening = dict.fromkeys(SOLVER_SEEDS, op["net"])
        output.append(NoiseWeek(season["season"], op["gameweek"], True, opening, opening, opening))
        by_seed = [season["paired"][str(s)] for s in SOLVER_SEEDS]
        for ref, peers in zip(chain[1:], zip(*by_seed, strict=True), strict=True):
            if any(p["gameweek"] != ref["gameweek"] for p in peers):
                raise ValueError("Mismatched paired gameweek.")
            scores = {s: p for s, p in zip(SOLVER_SEEDS, peers, strict=True)}
            output.append(
                NoiseWeek(
                    season["season"],
                    ref["gameweek"],
                    False,
                    {s: p["transfer"] for s, p in scores.items()},
                    {s: p["eleven_bench"] for s, p in scores.items()},
                    {s: p["full"]["net"] for s, p in scores.items()},
                )
            )
    return output


def run_pass(paths: tuple[Path, Path, Path], directory: Path, workers: int) -> float:
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as executor:
        jobs = [executor.submit(measure_season, paths, season, directory) for season in SEASONS]
        for job in jobs:
            job.result()
    return perf_counter() - start


def position_forecast(season: str, gameweek: int, market: pd.DataFrame) -> pd.Series:
    """Replay the frozen positional adjustment through its original production projection."""
    # No historical availability flag was captured. Appearance probabilities do
    # not alter the issued points in this case. The original handoff recomputes
    # both arms; the identity check ensures it retains this fold's exact control.
    arms = position_handoffs(market, season, gameweek, chances={})
    original = market.player_id.map(arms["control"].set_index("player_id").expected_points)
    if not original.equals(market.expected_points):
        raise ValueError("Position replay differs from the inherited fold's control forecast.")
    return market.player_id.map(arms["candidate"].set_index("player_id").expected_points)


def position_differences(
    paths: tuple[Path, Path, Path], archived: Row, digest: str
) -> tuple[list[tuple[str, int, int, int, int]], int]:
    season = archived["season"]
    if _digest(archived) != digest:
        raise ValueError(f"Archived control record differs from the two original runs in {season}.")
    folds = load_inherited_folds(*paths, season=season)
    seed = SOLVER_SEEDS[0]
    control = free_chain(folds, seed=seed)
    if [week.record for week in control] != archived["free_chain"]:
        raise ValueError(f"Control states differ from the original readings in {season}.")
    adjusted = paired_mode(folds, control, seed=seed, arm=position_forecast)
    differences = []
    changed = 0
    for base, alt in zip(archived["paired"][str(seed)], adjusted, strict=True):
        if (season, base["gameweek"], seed) != (alt["season"], alt["gameweek"], alt["seed"]):
            raise ValueError("Mismatched decisions in the position spread reading.")
        # Count actions before settlement, including changes that score the same.
        before, after = base["full"], alt["full"]
        if set(before["starting_xi"]) != set(after["starting_xi"]) or any(
            before[key] != after[key]
            for key in ("transfers_in", "transfers_out", "bench", "captain", "vice")
        ):
            changed += 1
        differences.append(
            (
                season,
                base["gameweek"],
                alt["transfer"] - base["transfer"],
                alt["eleven_bench"] - base["eleven_bench"],
                alt["full"]["net"] - base["full"]["net"],
            )
        )
    return differences, changed


def combine(directory: Path, code: str, workers: int, wall: list[float]) -> Row:
    seasons, timings, hashes = [], {}, {}
    for season in SEASONS:
        passes = [
            json.loads((directory / f"run-{i}" / f"{season}.json").read_bytes()) for i in (1, 2)
        ]
        first, second = passes
        if first["data"] != second["data"]:
            raise ValueError(f"Two complete runs differ in {season}.")
        hashes[season] = _digest(first["data"])
        timings[season] = [r["seconds"] for r in passes]
        seasons.append(first["data"])
    effort = measurement_optimization_config()
    return {
        "input_sha256": {
            "decision_tables": FOLD_INPUTS_SHA256,
            "opening_budget_roles": OPENING_PLANS_SHA256,
            "opening_budget_scores_by_season": OPENING_SCORES_SHA256,
        },
        "member_policy": MEMBER_PLANNING_POLICY_ID,
        "solver": {
            "deterministic_units": effort.solver_deterministic_time_limit,
            "wall_seconds_ceiling": effort.solver_time_limit_seconds,
            "linearization_level": TRACKED_MEMBER_LINEARIZATION_LEVEL,
        },
        "contract": "inherited_squad_folds_v1",
        "repository_commit": code,
        "seeds": list(SOLVER_SEEDS),
        "per_season": {s["season"]: summarize_season(s) for s in seasons},
        "noise": summarize_noise(noise_rows(seasons)),
        "seasons": seasons,
        "repeated_data_sha256": hashes,
        "timings": {"parallel_seasons": workers, "pass_wall_seconds": wall, "per_season": timings},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development", type=Path, required=True, help="Four-season frozen component CSV directory"
    )
    parser.add_argument(
        "--plans",
        type=Path,
        default=REPOSITORY_ROOT / "docs/research/advice_eleven_loss.json",
        help="Pinned opening-budget witnesses",
    )
    parser.add_argument("--archive", type=Path, required=True, help="Vaastav FPL archive root")
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=REPOSITORY_ROOT / "docs/research")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    parser.add_argument(
        "--position-spread",
        action="store_true",
        help="Add the closed position rule's paired spread to the existing control record.",
    )
    args = parser.parse_args()
    paths = args.development, args.plans, args.archive
    commit, dirty = _git_revision()
    if dirty:
        parser.error("Commit the experiment code before producing a research record.")
    if args.position_spread:
        result = json.loads((args.output / "inherited_squad_folds.json").read_bytes())
        started = perf_counter()
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            jobs = [
                executor.submit(
                    position_differences, paths, s, result["repeated_data_sha256"][s["season"]]
                )
                for s in result["seasons"]
            ]
            by_season = [job.result() for job in jobs]
        differences = sorted(row for rows, _ in by_season for row in rows)
        spread = position_spread(
            differences, changed_decisions=sum(count for _, count in by_season)
        )
        spread.update(
            repository_commit=commit,
            elapsed_seconds=perf_counter() - started,
            workers=args.workers,
            factors=dict(FACTORS),
            factors_source="#1606",
            differences_sha256=_digest(differences),
        )
        result["closed_position_spread"] = spread
        _write(args.scratch / "closed-position-differences.json", differences)
    else:
        wall = [run_pass(paths, args.scratch / f"run-{i}", args.workers) for i in (1, 2)]
        result = combine(args.scratch, commit, args.workers, wall)
    _write(args.output / "inherited_squad_folds.json", result)
    from experiments.inherited_report import markdown

    (args.output / "inherited_squad_folds.md").write_text(
        markdown(result), encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()

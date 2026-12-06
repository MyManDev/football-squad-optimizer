"""Compare two role selections on each fixed fifteen using the registered price rule."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scripts._advice_regret import Plan
from scripts._advice_regret_folds import SEASONS
from scripts._fixed_eleven_live import fixed_live_week
from scripts._provenance import _git_revision

PREREG = "docs/research/advice_fixed_eleven_price_prereg.md"
NOISE_SHA256_LF = "4a1b36205a463836a4f0dbc3b87c6a624f6daff76815c3df0329186e60786d89"
Row = dict[str, Any]


def price_adjusted(market: pd.DataFrame) -> pd.DataFrame:
    """Assign sorted XP slots to eligible market price ranks; split tied slots equally."""
    if not market.player_id.is_unique:
        raise ValueError("The decision market has duplicate player IDs.")
    result = market.copy()
    frame = result.reset_index(drop=True)
    xp = pd.to_numeric(frame.expected_points, errors="raise")
    cost = pd.to_numeric(frame.price_tenths, errors="raise")
    eligible = (
        frame.price_known.eq(True)
        & frame.position.isin(("GK", "DEF", "MID", "FWD"))
        & np.isfinite(xp)
        & xp.gt(0)
        & np.isfinite(cost)
        & cost.gt(0)
    )
    adjusted = xp.to_numpy(dtype=float, copy=True, na_value=np.nan)
    for _, group in frame.loc[eligible].groupby("position", sort=False):
        ordered = cost.loc[group.index].sort_values(kind="stable")
        slots = pd.Series(np.sort(xp.loc[group.index].to_numpy(dtype=float)), index=ordered.index)
        anchors = slots.groupby(ordered).transform("mean")
        adjusted[ordered.index] = 0.75 * xp.loc[ordered.index] + 0.25 * anchors
    result["expected_points"] = adjusted
    return result


def minimum_gain(noise_bound: float) -> float:
    if not np.isfinite(noise_bound) or noise_bound < 0:
        raise ValueError("Expected a finite nonnegative bound from the control-only measurement.")
    hundredth = Decimal("0.01")
    return float(
        max(Decimal("0.10"), Decimal(str(noise_bound)).quantize(hundredth, rounding=ROUND_CEILING))
    )


def _plan(plan: Plan, score: int) -> Row:
    if plan.hit != 0 or plan.chip is not None:
        raise ValueError("A fixed-squad role comparison executes no transfers or chips.")
    return {
        "xi": list(plan.xi),
        "bench": list(plan.bench),
        "captain": plan.captain,
        "vice": plan.vice,
        "score": score,
    }


@dataclass
class FixedWeek:
    season: str
    gameweek: int
    market: pd.DataFrame
    outcomes: pd.DataFrame
    held: tuple[tuple[int | None, tuple[int, ...]], ...]
    seeds: tuple[int, ...]
    source: str | None = None


def measure_week(week: FixedWeek) -> list[Row]:
    from scripts._advice_fixed_lineup import fixed_plan, realized_score

    candidate = price_adjusted(week.market)
    results = []
    for member, squad in week.held:
        if len(squad) != 15 or len(set(squad)) != 15:
            raise ValueError("Expected a full, distinct, held fifteen.")
        for seed in week.seeds:
            arms = {}
            for name, frame in (("control", week.market), ("candidate", candidate)):
                plan = fixed_plan(frame, squad, week.season, week.gameweek, seed)
                if set(plan.squad) != set(squad):
                    raise ValueError("A fixed role solve changed the held fifteen.")
                arms[name] = _plan(plan, realized_score(week.market, week.outcomes, plan))
            results.append(
                {
                    "season": week.season,
                    "gameweek": week.gameweek,
                    "member": member,
                    "seed": seed,
                    "held": list(squad),
                    "source_snapshot_id": week.source,
                    **arms,
                    "difference": arms["candidate"]["score"] - arms["control"]["score"],
                }
            )
    return results


def _totals(rows: list[Row]) -> Row:
    total = sum(r["difference"] for r in rows)
    changed: Counter[str] = Counter()
    for r in rows:
        old, new = r["control"], r["candidate"]
        for key, different in (
            ("xi", set(old["xi"]) != set(new["xi"])),
            ("bench", old["bench"] != new["bench"]),
            ("captain", old["captain"] != new["captain"]),
            ("vice", old["vice"] != new["vice"]),
        ):
            changed[key] += int(different)
    return {
        "decisions": len(rows),
        "control_points": sum(r["control"]["score"] for r in rows),
        "candidate_points": sum(r["candidate"]["score"] for r in rows),
        "difference": total,
        "mean": total / len(rows),
        "role_changes": dict(changed),
    }


def _summarize_rows(rows: list[Row]) -> Row:
    from scripts._advice_fixed_lineup import paired_interval

    differences = [(r["season"], r["gameweek"], r["difference"]) for r in rows]
    return {**_totals(rows), "interval_90": list(paired_interval(differences))}


def summarize(rows: list[Row], noise_bound: float, seeds: tuple[int, ...]) -> Row:
    expected_dev = {(s, gw) for s in SEASONS for gw in range(2, 39) if (s, gw) != ("2022-23", 7)}
    expected_live = {(gw, member) for gw in range(4, 14) for member in range(1, 16)}
    if len(seeds) != 3 or len(set(seeds)) != 3:
        raise ValueError("Expected the three registered, distinct paired solver seeds.")
    cutoff = minimum_gain(noise_bound)
    development = {}
    for seed in seeds:
        subset = [r for r in rows if r["season"] in SEASONS and r["seed"] == seed]
        if (
            len(subset) != len(expected_dev)
            or {(r["season"], r["gameweek"]) for r in subset} != expected_dev
        ):
            raise ValueError("Incomplete development fold population.")
        if any(r["member"] is not None for r in subset):
            raise ValueError("Development folds do not name a league member.")
        summary = _summarize_rows(subset)
        summary["by_season"] = {
            s: _totals([r for r in subset if r["season"] == s]) for s in SEASONS
        }
        summary["passes"] = summary["mean"] >= cutoff and summary["interval_90"][0] > 0
        development[str(seed)] = summary
    live = [r for r in rows if r["season"] == "2026-27" and r["seed"] == seeds[0]]
    if (
        len(live) != len(expected_live)
        or {(r["gameweek"], r["member"]) for r in live} != expected_live
    ):
        raise ValueError("Incomplete descriptive live population.")
    if len(rows) != len(expected_dev) * len(seeds) + len(expected_live):
        raise ValueError("Unexpected rows outside the registered paired populations.")
    passed = all(s["passes"] for s in development.values())
    return {
        "noise_bound": noise_bound,
        "minimum_gain": cutoff,
        "verdict": "passes" if passed else "fails",
        "development": development,
        "live": {
            **_summarize_rows(live),
            "by_gameweek": {
                str(gw): _totals([r for r in live if r["gameweek"] == gw]) for gw in range(4, 14)
            },
        },
    }


def _preregistration(commit: str, result_file: Path) -> Row:
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected the full published preregistration commit hash.")
    root = Path(__file__).resolve().parents[1]
    protocol = subprocess.check_output(["git", "show", f"{commit}:{PREREG}"], cwd=root)
    if json.loads(result_file.read_bytes()).get("preregistration", {}).get("commit") != commit:
        raise ValueError(
            "The result did not record this protocol commit before candidate measurement."
        )
    return {"commit": commit, "file": PREREG, "sha256": hashlib.sha256(protocol).hexdigest()}


def _weeks(args: argparse.Namespace, seeds: tuple[int, ...]) -> Iterable[FixedWeek]:
    from scripts._advice_fixed_lineup import development_folds

    for fold in development_folds(args.development_dir, args.observed_record, args.archive):
        yield FixedWeek(
            fold.season,
            fold.gameweek,
            fold.market,
            fold.outcomes,
            ((None, tuple(fold.held)),),
            seeds,
        )
    for gameweek in range(4, 14):
        live = fixed_live_week(args.data, args.tree, gameweek)
        yield FixedWeek(
            "2026-27",
            gameweek,
            live.market.assign(price_known=True),
            live.outcomes,
            tuple((m.member, m.held) for m in live.members),
            (seeds[0],),
            live.capture,
        )


def markdown(document: Row) -> str:
    summary = document["summary"]
    lines = [
        "# Price ranks and role selections on a held fifteen",
        "",
        f"The candidate **{summary['verdict']}** its registered gate. The minimum paired mean is "
        f"{summary['minimum_gain']:.2f} points per decision. Each solver seed also requires "
        "a strictly positive lower endpoint of its central 90% interval.",
        "",
        "| Population | Seed | Decisions | Control | Candidate | Mean gain | 90% interval |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    groups = [("Development", seed, group) for seed, group in summary["development"].items()]
    groups.append(("Live, descriptive", str(document["solver_seeds"][0]), summary["live"]))
    for label, seed, group in groups:
        lo, hi = group["interval_90"]
        lines.append(
            f"| {label} | {seed} | {group['decisions']} | {group['control_points']} | "
            f"{group['candidate_points']} | {group['mean']:+.3f} | [{lo:+.3f}, {hi:+.3f}] |"
        )
    lines += [
        "",
        "## Points and changed decisions",
        "",
        "| Population | Seed | N | Control | Candidate | Gain | XI | Bench | Captain | Vice |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    breakdowns = [
        (season, seed, group)
        for seed, dev in summary["development"].items()
        for season, group in dev["by_season"].items()
    ]
    breakdowns.extend(
        (f"Live GW{gw}", str(document["solver_seeds"][0]), group)
        for gw, group in summary["live"]["by_gameweek"].items()
    )
    for label, seed, g in breakdowns:
        changed = g["role_changes"]
        lines.append(
            f"| {label} | {seed} | {g['decisions']} | {g['control_points']} | "
            f"{g['candidate_points']} | "
            f"{g['difference']:+d} | {changed['xi']} | {changed['bench']} | "
            f"{changed['captain']} | {changed['vice']} |"
        )
    lines += [
        "",
        "Each development fold holds the served fifteen. The live decisions use the "
        "members' inherited squads. Both arms use the same official scoring, with zero hits "
        "and no chip. Intervals resample whole gameweeks within each season.",
        "",
        "The XI column counts decisions where a different player starts. Bench compares all four "
        "ordered slots. Captain and vice compare the named player. The "
        "[paired decisions](advice_fixed_eleven_price.json) contain each held fifteen, both sets "
        "of roles and both scores.",
        "",
        f"Frozen protocol commit `{document['preregistration']['commit']}`. The control-only "
        f"noise bound was {summary['noise_bound']:.4f} points per decision.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    from scripts._advice_fixed_lineup import SOLVER_SEEDS

    parser = argparse.ArgumentParser(description=__doc__)
    for flag in (
        "development-dir",
        "observed-record",
        "archive",
        "data",
        "tree",
        "noise",
        "json",
        "markdown",
    ):
        parser.add_argument(f"--{flag}", required=True, type=Path)
    parser.add_argument("--prereg-commit", required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    registration = _preregistration(args.prereg_commit, args.json)
    noise_bytes = args.noise.read_bytes().replace(b"\r\n", b"\n")
    noise_digest = hashlib.sha256(noise_bytes).hexdigest()
    if noise_digest != NOISE_SHA256_LF:
        raise ValueError("The control-only noise file differs from the registered measurement.")
    seeds = tuple(SOLVER_SEEDS)
    noise = json.loads(noise_bytes)
    bound = float(noise["noise_envelope"])
    if (
        tuple(noise["seeds"]) != seeds
        or noise["bootstrap"]["seed"] != 20261206
        or noise["bootstrap"]["draws"] != 10000
        or float(noise["minimum_mean"]) != minimum_gain(bound)
    ):
        raise ValueError("Control-only noise uses a different estimator or registered threshold.")
    weeks = _weeks(args, seeds)
    if args.workers == 1:
        rows = [row for week in weeks for row in measure_week(week)]
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            rows = [row for group in pool.map(measure_week, weeks) for row in group]
    frozen = {
        (fold["season"], fold["gameweek"], int(seed)): score
        for fold in noise["folds"]
        for seed, score in fold["scores"].items()
    }
    replay = {
        (r["season"], r["gameweek"], r["seed"]): r["control"]["score"]
        for r in rows
        if r["season"] in SEASONS
    }
    if frozen != replay:
        raise ValueError("A paired control score differs from its control-only noise run.")
    revision, dirty = _git_revision()
    document = {
        "repository_commit": revision,
        "repository_dirty": dirty,
        "preregistration": registration,
        "noise_sha256_lf": noise_digest,
        "fold_inputs_sha256": noise["input_sha256"],
        "original_squads_and_roles_sha256": noise["original_fifteens_and_roles_sha256"],
        "solver_seeds": list(seeds),
        "bootstrap": {
            "draws": 10000,
            "seed": 20261206,
            "unit": "whole gameweek within season",
            "interval": "central 90%",
        },
        "summary": summarize(rows, bound, seeds),
        "rows": rows,
    }
    args.json.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    args.markdown.write_text(markdown(document), encoding="utf-8")


if __name__ == "__main__":
    main()

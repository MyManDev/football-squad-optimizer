"""Paired control-seed score noise on decisions with an inherited squad."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import stdev
from typing import Any

from scripts._advice_fixed_lineup import (
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    SOLVER_SEEDS,
    paired_interval,
)
from scripts._advice_regret_folds import SEASONS

from squadopt.experiments.inherited_inputs import FOLDS


@dataclass(frozen=True)
class NoiseWeek:
    """Three seeded score readings from the same pre-deadline control state.

    Transfer scores use the seed's post-transfer fifteen and hit under the same
    control lineup policy. Eleven-and-bench scores use the seed's roles on the
    control fifteen, excluding the captain bonus. Full plans include both.
    """

    season: str
    gameweek: int
    opening: bool
    transfer: Mapping[int, int]
    eleven_bench: Mapping[int, int]
    full_plan: Mapping[int, int]


def _bootstrap(contrast: str) -> dict[str, Any]:
    return {
        "unit": "whole gameweek within season",
        "draws": BOOTSTRAP_DRAWS,
        "seed": BOOTSTRAP_SEED,
        "quantiles": [0.05, 0.95],
        "method": "linear",
        "contrast": contrast,
    }


def position_spread(
    differences: Sequence[tuple[str, int, int, int, int]], *, changed_decisions: int
) -> dict[str, Any]:
    """Report only dispersion, once per inherited deadline, for the closed position rule."""
    population = [(season, gw) for season, gw in FOLDS if gw != 2]
    ordered = sorted(differences)
    if [(row[0], row[1]) for row in ordered] != population:
        raise ValueError("The position calibration needs every inherited development week once.")
    if not 0 < changed_decisions <= len(population):
        raise ValueError(f"Expected between 1 and {len(population)} changed decisions.")
    if not any(transfer or eleven or full for _, _, transfer, eleven, full in ordered):
        raise ValueError("The position calibration produced no score differences.")
    summaries = {}
    for reading, scores in (
        ("transfer", [r[2] for r in ordered]),
        ("eleven_bench", [r[3] for r in ordered]),
        ("full_plan", [r[4] for r in ordered]),
    ):
        rows = [(s, gw, d) for (s, gw), d in zip(population, scores, strict=True)]
        low, high = paired_interval(rows)
        summaries[reading] = {
            "nonzero_weeks": sum(d != 0 for d in scores),
            "weekly_difference_sample_sd": stdev(scores),
            "mean_interval_half_width_90": (high - low) / 2,
        }
    return {
        "decisions": len(population),
        "changed_decisions": changed_decisions,
        "solver_seed": SOLVER_SEEDS[0],
        "bootstrap": _bootstrap("position adjustment minus control"),
        "readings": summaries,
    }


def _scope(rows: Sequence[NoiseWeek]) -> dict[str, Any]:
    result: dict[str, Any] = {"weeks": len(rows)}
    for channel in ("transfer", "eleven_bench", "full_plan"):
        pairs = []
        envelope = 0.0
        for first, second in combinations(SOLVER_SEEDS, 2):
            differences = [
                (r.season, r.gameweek, getattr(r, channel)[second] - getattr(r, channel)[first])
                for r in rows
            ]
            low, high = paired_interval(differences)
            pairs.append(
                {
                    "seeds": [first, second],
                    "mean": sum(d for _, _, d in differences) / len(rows),
                    "interval_90": [low, high],
                    "nonzero_weeks": sum(d != 0 for _, _, d in differences),
                }
            )
            envelope = max(envelope, abs(low), abs(high))
        # Scores are integer points. Preserve a strict comparison at integer
        # endpoints even if multiplying their float representation rounds down.
        total = math.floor(envelope * len(rows))
        if total / len(rows) <= envelope:
            total += 1
        result[channel] = {
            "pairwise": pairs,
            "noise_envelope_90": envelope,
            "smallest_mean_above_noise": total / len(rows),
        }
    return result


def summarize_noise(rows: Sequence[NoiseWeek]) -> dict[str, Any]:
    """Use one observation per inherited decision, weighting weeks equally."""
    groups: dict[str, dict[int, NoiseWeek]] = {season: {} for season in SEASONS}
    for row in rows:
        if row.season not in groups or not 1 <= row.gameweek <= 38:
            raise ValueError("Expected a development season and gameweek.")
        if row.gameweek in groups[row.season]:
            raise ValueError("Duplicate season and gameweek.")
        if not row.opening:
            for scores in (row.transfer, row.eleven_bench, row.full_plan):
                if set(scores) != set(SOLVER_SEEDS) or any(
                    type(value) is not int for value in scores.values()
                ):
                    raise ValueError("Each inherited decision needs all three integer seed scores.")
        groups[row.season][row.gameweek] = row

    inherited = {}
    openings = {}
    for season, by_week in groups.items():
        weeks = [by_week[gw] for gw in sorted(by_week)]
        if len(weeks) < 2 or not weeks[0].opening or any(w.opening for w in weeks[1:]):
            raise ValueError("Every season needs one opening followed by inherited decisions.")
        openings[season] = weeks[0].gameweek
        inherited[season] = weeks[1:]

    return {
        "seeds": list(SOLVER_SEEDS),
        "bootstrap": _bootstrap("second seed minus first seed"),
        "openings_excluded": openings,
        "pooled": _scope([w for weeks in inherited.values() for w in weeks]),
        "by_season": {s: _scope(weeks) for s, weeks in inherited.items()},
    }

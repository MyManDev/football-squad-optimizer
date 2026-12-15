"""A sharper defensive contribution term: the declared arithmetic with an estimated prior.

The served term shrinks each player's award rate per fixture appearance toward the
position's rate with a fixed weight of twenty appearances. This arm estimates that weight
for each position and week from the spread of the season's own player rates before the
deadline (the method of moments for a beta-binomial), bounded between one appearance and
the declared twenty, so a player whose history shows a real difference keeps more of it.
Everything else is the declared term: the same settled weeks, the same fixtures, the
base's own appearance chance once per fixture and the captured award points.

The term at the declared weight must give back the served term for every player, which is
checked every week before the sharper term is used.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from squadopt.application.defcon_component import _component
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.live.recommendation import InSeasonProjection
from squadopt.live.rules import read_season_rules
from squadopt.prediction.defcon_component import (
    DEFCON_DECLARATION_SHA256,
    DEFCON_PRIOR_APPEARANCES,
    DEFCON_SERVED_VERSIONS,
    DefconRates,
)

MINIMUM_APPEARANCES = 3
"""A player enters the spread only after this many fixture appearances this season."""
MINIMUM_PLAYERS = 10
WEIGHT_BOUNDS = (1.0, float(DEFCON_PRIOR_APPEARANCES))
SERVED_TOLERANCE = 1e-9


@dataclass(frozen=True)
class SharpTerm:
    expected_points: dict[int, float]
    weights: dict[str, float]
    largest_served_difference: float


def prior_weight(rates: DefconRates, positions: Mapping[int, str], position: str) -> float:
    """The beta-binomial prior weight, in appearances, the season's spread supports."""

    appearances = rates.position_appearances.get(position, 0)
    if appearances <= 0:
        return WEIGHT_BOUNDS[1]
    mean = rates.position_awards.get(position, 0) / appearances
    codes = [
        code
        for code, count in rates.player_appearances.items()
        if positions.get(code) == position and count >= MINIMUM_APPEARANCES
    ]
    if len(codes) < MINIMUM_PLAYERS or not 0.0 < mean < 1.0:
        return WEIGHT_BOUNDS[1]
    counts = np.array([rates.player_appearances[code] for code in codes], dtype="float64")
    awards = np.array([rates.player_awards.get(code, 0) for code in codes], dtype="float64")
    observed = float(np.var(awards / counts, ddof=1))
    sampling = float(np.mean(mean * (1.0 - mean) / counts))
    between = observed - sampling
    if between <= 0.0:
        return WEIGHT_BOUNDS[1]
    weight = mean * (1.0 - mean) / between - 1.0
    return float(min(max(weight, WEIGHT_BOUNDS[0]), WEIGHT_BOUNDS[1]))


def _rate(rates: DefconRates, code: int, position: str, weight: float) -> float:
    prior = rates.position_awards.get(position, 0) / rates.position_appearances[position]
    return (rates.player_awards.get(code, 0) + weight * prior) / (
        rates.player_appearances.get(code, 0) + weight
    )


def sharp_term(
    snapshot: CapturedSnapshot, base: InSeasonProjection, served: InSeasonProjection
) -> SharpTerm:
    """The base plus the sharper term, after checking the declared weight reproduces
    the served term."""

    component = _component(
        snapshot,
        base,
        declaration_sha256=DEFCON_DECLARATION_SHA256,
        versions=DEFCON_SERVED_VERSIONS,
        leave_out_unsettled=True,
    )
    rules = read_season_rules(snapshot, season=base.season)
    awards = {
        ("GK" if position == "GKP" else position): int(points)
        for position, points in rules.scoring.defensive_contribution.items()
    }
    chances = dict(base.appearance_probability or {})
    weights = {
        position: prior_weight(component.rates, component.positions, position)
        for position in ("DEF", "MID", "FWD")
    }

    def term(code: int, weight_of: Mapping[str, float]) -> float:
        position = component.positions[code]
        chance = chances.get(code)
        if position == "GK" or not component.counts[code] or chance is None:
            return 0.0
        rate = _rate(component.rates, code, position, weight_of[position])
        return component.counts[code] * chance * rate * awards[position]

    declared = dict.fromkeys(weights, float(DEFCON_PRIOR_APPEARANCES))
    largest = max(
        abs(base.expected_points[code] + term(code, declared) - served.expected_points[code])
        for code in base.expected_points
    )
    if largest > SERVED_TOLERANCE:
        raise ValueError(f"The declared weight misses the served term by {largest:.3g}.")
    return SharpTerm(
        expected_points={
            code: float(base.expected_points[code]) + term(code, weights)
            for code in base.expected_points
        },
        weights=weights,
        largest_served_difference=float(largest),
    )

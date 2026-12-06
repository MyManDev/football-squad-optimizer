"""The prospective price prior, exact fixed-fifteen decision and paired week bootstrap."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TypedDict, cast

import numpy as np
import pandas as pd
from scripts._advice_regret import Plan
from scripts._experiment_cli import measurement_optimization_config

from squadopt.application.advice import TRACKED_MEMBER_LINEARIZATION_LEVEL
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision
from squadopt.experiments.component_banked_transfer_value import (
    SEASON_RULES,
    member_transfer_config,
)
from squadopt.optimization import SolverStatus
from squadopt.planning import InitialSquadState, PlanningHorizon, optimize_transfer_plan

SOLVER_SEED = 0
BOOTSTRAP_SEED = 20261206
BOOTSTRAP_DRAWS = 10_000


class ScoredMember(TypedDict):
    gameweek: int
    member: int
    control: int
    candidate: int
    xi_changed: bool
    roles_changed: bool


class Reading(TypedDict):
    gameweeks: int
    decisions: int
    control_points: int
    candidate_points: int
    difference: int
    mean: float
    interval_90: list[float]
    changed_elevens: int
    changed_decisions: int


class _PublishedRoles(TypedDict):
    starting_xi: list[dict[str, int]]
    bench: list[dict[str, int]]
    captain: dict[str, int]
    vice_captain: dict[str, int]


def price_adjusted(market: pd.DataFrame) -> pd.DataFrame:
    """Blend captured XP with its position's full-market, price-ranked XP distribution."""
    if not market.player_id.is_unique:
        raise ValueError("The pre-deadline market contains duplicate players.")
    # Positional indices keep the result aligned even when a caller uses a player-ID index.
    frame = market.reset_index(drop=True)
    xp = pd.to_numeric(frame.expected_points, errors="raise")
    price = pd.to_numeric(frame.price_tenths, errors="raise")
    eligible = (
        frame.position.isin(("GK", "DEF", "MID", "FWD"))
        & np.isfinite(xp)
        & xp.gt(0)
        & np.isfinite(price)
        & price.gt(0)
    )
    if "price_known" in frame:
        eligible &= frame.price_known.eq(True)
    adjusted = xp.to_numpy(dtype=float, copy=True, na_value=np.nan)
    for _, group in frame.loc[eligible].groupby("position", sort=False):
        costs = price.loc[group.index].sort_values(kind="stable")
        slots = pd.Series(np.sort(xp.loc[group.index].to_numpy(dtype=float)), index=costs.index)
        price_implied = slots.groupby(costs).transform("mean")
        adjusted[costs.index] = 0.75 * xp.loc[costs.index] + 0.25 * price_implied
    return market.assign(expected_points=adjusted)


def _fixed_plan(market: pd.DataFrame, squad: tuple[int, ...], gameweek: int) -> Plan:
    columns = ["player_id", "name", "team_id", "position", "price_tenths", "expected_points"]
    held = market.loc[market.player_id.isin(squad), columns].copy()
    if len(squad) != 15 or len(set(squad)) != 15 or len(held) != 15:
        raise ValueError("The captured market must contain the member's fifteen distinct players.")
    held["expected_points"] = held.expected_points.astype("float64")
    horizon = PlanningHorizon(
        held.assign(
            gameweek=gameweek,
            buy_price_tenths=held.price_tenths,
            sell_price_tenths=held.price_tenths,
        )
    )
    result = optimize_transfer_plan(
        horizon,
        InitialSquadState(squad_player_ids=squad, bank_tenths=0, free_transfers=1),
        replace(measurement_optimization_config(), deterministic_seed=SOLVER_SEED),
        member_transfer_config("2026-27", SEASON_RULES, 0),
        fixed_week_squads={gameweek: squad},
        linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
    )
    if result.solver_status is not SolverStatus.OPTIMAL or not result.diagnostics.get(
        "tiebreak_completed"
    ):
        raise ValueError(f"GW{gameweek} needs proved primary and tie-breaking objectives.")
    (week,) = result.weeks
    if (
        week.chip is not None
        or week.transfer_count
        or week.transfer_hit_points
        or set(week.selected_squad.player_id) != set(squad)
    ):
        raise ValueError("The ordinary fixed-squad planner changed the starting state.")
    fields = cast(_PublishedRoles, lineup_decision_fields(week))
    return Plan(
        tuple(p["player_id"] for p in fields["starting_xi"]),
        tuple(p["player_id"] for p in fields["bench"]),
        fields["captain"]["player_id"],
        fields["vice_captain"]["player_id"],
    )


def score_week(
    market: pd.DataFrame,
    outcomes: pd.DataFrame,
    held_squads: Mapping[int, tuple[int, ...]],
    gameweek: int,
) -> list[ScoredMember]:
    """Choose both plans from the capture and score them on settled observations."""
    candidate_market = price_adjusted(market)
    rows: list[ScoredMember] = []
    for member, squad in sorted(held_squads.items()):
        control = _fixed_plan(market, squad, gameweek)
        candidate = _fixed_plan(candidate_market, squad, gameweek)
        roster = market.loc[market.player_id.isin(squad), ["player_id", "position"]]
        scores = []
        for plan in (control, candidate):
            decision = FrozenSquadDecision(roster, plan.xi, plan.bench, plan.captain, plan.vice)
            score = score_frozen_squad_decision(decision, outcomes).total_points
            if not score.is_integer():
                raise ValueError("Official FPL outcomes must give an integer squad score.")
            scores.append(int(score))
        xi_changed = set(control.xi) != set(candidate.xi)
        rows.append(
            ScoredMember(
                gameweek=gameweek,
                member=member,
                control=scores[0],
                candidate=scores[1],
                xi_changed=xi_changed,
                roles_changed=(
                    xi_changed
                    or control.bench != candidate.bench
                    or control.captain != candidate.captain
                    or control.vice != candidate.vice
                ),
            )
        )
    return rows


def reading(rows: Sequence[ScoredMember]) -> Reading:
    """Take a paired member-week mean; redraw whole weeks, preserving all pairs in each draw."""
    if not rows:
        raise ValueError("A reading requires paired member-weeks.")
    if len({(r["gameweek"], r["member"]) for r in rows}) != len(rows):
        raise ValueError("Duplicate member-week in paired reading.")
    by_week: dict[int, list[int]] = defaultdict(list)
    for row in rows:
        by_week[row["gameweek"]].append(row["candidate"] - row["control"])
    weeks = [pairs for _, pairs in sorted(by_week.items())]
    totals = np.array([sum(pairs) for pairs in weeks])
    counts = np.array([len(pairs) for pairs in weeks])
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draw = rng.integers(0, len(weeks), size=(BOOTSTRAP_DRAWS, len(weeks)))
    means = totals[draw].sum(axis=1) / counts[draw].sum(axis=1)
    lo, hi = np.quantile(means, (0.05, 0.95))
    total = int(totals.sum())
    return Reading(
        gameweeks=len(weeks),
        decisions=len(rows),
        control_points=sum(r["control"] for r in rows),
        candidate_points=sum(r["candidate"] for r in rows),
        difference=total,
        mean=total / len(rows),
        interval_90=[float(lo), float(hi)],
        changed_elevens=sum(r["xi_changed"] for r in rows),
        changed_decisions=sum(r["roles_changed"] for r in rows),
    )

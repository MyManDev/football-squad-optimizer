"""Decide and score one member-week under one forecast, the way the live one-week card does.

Two decisions per member-week, both from the member's recorded starting state:

- the one-week plan with transfers: the live planner (``plan_transfers``) under today's
  member planning policy, from the recorded squad, bank, free transfers and sale prices,
  with no chip, at the tracked linearization level;
- the fixed fifteen: the same planner with the recorded squad held, choosing only the
  eleven, the bench order, the captain and the vice (the registered price reading's
  decision).

Both run under the measurement limits (deterministic work, a wall clock far above it) and
must prove the primary objective and the tie-break; an unproved solve is reported and
never scored as if it were proved. A plan is scored with the official scorer: automatic
substitutions, captain succession and card participation, less the game's charge for the
transfers it pays for.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import cast

import pandas as pd
from scripts._advice_regret import Plan, Week
from scripts._experiment_cli import measurement_optimization_config

from squadopt.application.advice import TRACKED_MEMBER_LINEARIZATION_LEVEL
from squadopt.application.entries import EntryPicks, held_squad_from_picks
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.experiments.component_banked_transfer_value import (
    SEASON_RULES,
    member_transfer_config,
)
from squadopt.live.recommendation import Projection, RecommendationInputs
from squadopt.live.rules import SeasonRules
from squadopt.live.transfers import plan_transfers
from squadopt.optimization import SolverStatus
from squadopt.planning import InitialSquadState, PlanningHorizon, optimize_transfer_plan

SOLVER_SEEDS = (0, 17, 29)
KINDS = ("transfers", "fixed")
"""The two decisions of a member-week: the plan with transfers and the fixed fifteen."""


@dataclass(frozen=True)
class Decision:
    plan: Plan
    bought: tuple[int, ...]
    sold: tuple[int, ...]
    proved: bool
    status: str
    model_objective: float | None
    budget: str = "recorded"
    seed: int | None = None
    search_workers: int | None = None


def _budgeted(picks: EntryPicks, prices: dict[int, int]) -> tuple[EntryPicks, str]:
    """The member's state with a budget the planner accepts.

    The GW4 records state neither purchase prices nor a squad selling value: they were
    written before either was captured, and that week's advice planned on the capture's
    prices. The replay plans those states the same way, every player sold at the market
    price, for every arm alike, and marks the decision so; every later state is planned
    on what it records.
    """

    if picks.purchase_prices_known or picks.squad_sell_value_tenths is not None:
        return picks, "recorded"
    market = {player: prices[player] for player in picks.squad}
    return replace(picks, purchase_prices=market, purchase_prices_known=True), "market_prices"


def _ran_with(diagnostics: Mapping[str, object]) -> tuple[int | None, int | None]:
    """The seed and the search worker count the solver was configured with, as it reports
    them, so a result row carries what ran rather than what was asked for."""

    values = []
    for key in ("deterministic_seed", "num_search_workers"):
        value = diagnostics.get(key)
        values.append(None if value is None else int(cast(int, value)))
    return values[0], values[1]


def _roles(week: object) -> tuple[tuple[int, ...], tuple[int, ...], int, int]:
    fields = lineup_decision_fields(week)  # type: ignore[arg-type]
    xi = cast(list[dict[str, int]], fields["starting_xi"])
    bench = cast(list[dict[str, int]], fields["bench"])
    captain = cast(dict[str, int], fields["captain"])
    vice = cast(dict[str, int], fields["vice_captain"])
    return (
        tuple(int(p["player_id"]) for p in xi),
        tuple(int(p["player_id"]) for p in bench),
        int(captain["player_id"]),
        int(vice["player_id"]),
    )


def transfer_decision(
    inputs: RecommendationInputs,
    projection: Projection,
    picks: EntryPicks,
    rules: SeasonRules,
    *,
    seed: int,
) -> Decision:
    """The one-week plan with transfers from the member's recorded state."""

    prices = {
        int(player): int(price)
        for player, price in zip(
            inputs.players["player_id"].tolist(),
            inputs.players["price_tenths"].tolist(),
            strict=True,
        )
    }
    picks, budget = _budgeted(picks, prices)
    held = held_squad_from_picks(picks, current_prices=prices)
    plan, decision, _ = plan_transfers(
        inputs,
        projection,
        held,
        rules,
        optimization=replace(measurement_optimization_config(), deterministic_seed=seed),
        linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
    )
    (week,) = plan.weeks
    if week.chip is not None:
        raise ValueError("The one-week card plays no chip.")
    xi, bench, captain, vice = _roles(week)
    squad = set(xi + bench)
    before = set(picks.squad)
    proved = plan.solver_status is SolverStatus.OPTIMAL and bool(
        plan.diagnostics.get("tiebreak_completed")
    )
    objective = plan.diagnostics.get("scaled_model_objective_value")
    ran_seed, workers = _ran_with(plan.diagnostics)
    del decision
    return Decision(
        plan=Plan(xi, bench, captain, vice, round(float(week.transfer_hit_points))),
        bought=tuple(sorted(squad - before)),
        sold=tuple(sorted(before - squad)),
        proved=proved,
        status=plan.solver_status.name,
        model_objective=None if objective is None else float(cast(float, objective)),
        budget=budget,
        seed=ran_seed,
        search_workers=workers,
    )


def fixed_decision(
    table: pd.DataFrame, squad: tuple[int, ...], gameweek: int, *, seed: int
) -> Decision:
    """The held fifteen: eleven, bench order, captain and vice, no transfer, no chip."""

    columns = ["player_id", "name", "team_id", "position", "price_tenths", "expected_points"]
    held = table.loc[table.player_id.isin(squad), columns].copy()
    if len(squad) != 15 or len(set(squad)) != 15 or len(held) != 15:
        raise ValueError("The market must contain the member's fifteen distinct players.")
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
        replace(measurement_optimization_config(), deterministic_seed=seed),
        member_transfer_config("2026-27", SEASON_RULES, 0),
        fixed_week_squads={gameweek: squad},
        linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
    )
    (week,) = result.weeks
    if (
        week.chip is not None
        or week.transfer_count
        or week.transfer_hit_points
        or set(week.selected_squad.player_id) != set(squad)
    ):
        raise ValueError("The fixed-squad planner changed the starting state.")
    xi, bench, captain, vice = _roles(week)
    objective = result.diagnostics.get("scaled_model_objective_value")
    ran_seed, workers = _ran_with(result.diagnostics)
    return Decision(
        plan=Plan(xi, bench, captain, vice, 0),
        bought=(),
        sold=(),
        proved=result.solver_status is SolverStatus.OPTIMAL
        and bool(result.diagnostics.get("tiebreak_completed")),
        status=result.solver_status.name,
        model_objective=None if objective is None else float(cast(float, objective)),
        seed=ran_seed,
        search_workers=workers,
    )


def scoring_week(market: pd.DataFrame, outcomes: pd.DataFrame) -> Week:
    """The official scorer's view of one week: the captured market joined to its outcomes.

    A player the outcome capture does not list scored nothing and played no minutes. The
    join is checked one to one, so a duplicated player stops the reading.
    """

    rows = market[["player_id", "position", "team_id", "price_tenths", "expected_points"]].merge(
        outcomes[["player_id", "total_points", "minutes", "card_participation"]],
        on="player_id",
        how="left",
        validate="one_to_one",
    )
    rows["total_points"] = rows["total_points"].fillna(0).astype("int64")
    rows["minutes"] = rows["minutes"].fillna(0).astype("int64")
    rows["card_participation"] = rows["card_participation"].fillna(False).astype(bool)
    return Week(rows)

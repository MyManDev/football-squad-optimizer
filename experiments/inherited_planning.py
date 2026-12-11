"""Historical one-week decisions using the member planner, publication roles and official scorer.

The caller supplies the predeadline market after applying the captured availability rule.
Only the scoring function accepts outcomes. No chip is named for a synthetic manager.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, cast

import pandas as pd
from scripts._advice_fixed_lineup import fixed_plan
from scripts._advice_regret_folds import SEASONS
from scripts._experiment_cli import measurement_optimization_config
from scripts.measure_window_solver_highs import SELL_ON_FEE

from squadopt.application.advice import TRACKED_MEMBER_LINEARIZATION_LEVEL, solve_member_control
from squadopt.application.entries import EntryPicks, held_squad_from_picks
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.data.sources.fpl_live import GameweekDeadline
from squadopt.evaluation import (
    FrozenSquadDecision,
    score_frozen_squad_decision,
)
from squadopt.evaluation.models import RealizedSquadScore
from squadopt.experiments.component_banked_transfer_value import CURRENT_FREE_TRANSFER_CAP
from squadopt.live.recommendation import Projection, RecommendationInputs
from squadopt.live.rules import SeasonRules
from squadopt.live.transfers import (
    FREE_TRANSFERS_AFTER_OPENING,
    HeldSquad,
    TransferDecision,
    plan_transfers,
)
from squadopt.optimization import OptimizationConfig, wall_clock_stopped_the_search
from squadopt.planning import TransferPlanningConfig, TransferPlanResult

MARKET = ["player_id", "name", "position", "team_id", "price_tenths", "expected_points"]


@dataclass(frozen=True)
class InheritedState:
    held: HeldSquad
    retained: pd.DataFrame
    previous: FrozenSquadDecision


@dataclass(frozen=True)
class InheritedDecision:
    frozen: FrozenSquadDecision
    hit: int
    transfers_in: tuple[int, ...]
    transfers_out: tuple[int, ...]
    solver_status: str
    tiebreak_completed: bool
    seed: int
    missing_held: tuple[int, ...]


@dataclass(frozen=True)
class _TransferRules:
    # The product reads these two captured settings for a chipless solve. Both
    # published protocol values were independently checked against the game's rules.
    max_free_transfers: int = CURRENT_FREE_TRANSFER_CAP
    sell_on_fee: float = SELL_ON_FEE


@dataclass(frozen=True)
class _Rules:
    transfers: _TransferRules = _TransferRules()


def _check_week(season: str, gameweek: int) -> None:
    if season not in SEASONS or not 1 <= gameweek <= 38:
        raise ValueError("An inherited decision requires a named development season and gameweek.")


def opening_state(
    market: pd.DataFrame,
    opening: FrozenSquadDecision,
    *,
    season: str,
    gameweek: int,
) -> InheritedState:
    """Record purchases at the opening deadline and grant the game's first free transfer."""
    _check_week(season, gameweek)
    ids = tuple(int(str(i)) for i in opening.starting_xi + opening.bench)
    retained = market.loc[market.player_id.isin(ids), MARKET].copy()
    prices = dict(
        zip(retained.player_id.astype(int), retained.price_tenths.astype(int), strict=True)
    )
    if (
        set(prices) != set(ids)
        or len(ids) != OptimizationConfig().squad_size
        or len(retained) != len(ids)
    ):
        raise ValueError("Opening draft does not match the market.")
    held = HeldSquad(
        season,
        gameweek,
        ids,
        prices,
        OptimizationConfig().budget_tenths - sum(prices.values()),
        FREE_TRANSFERS_AFTER_OPENING,
        {},
    )
    return InheritedState(held, retained, opening)


def _market_with_holdings(
    market: pd.DataFrame, state: InheritedState
) -> tuple[pd.DataFrame, tuple[int, ...]]:
    if not market.player_id.is_unique:
        raise ValueError("Duplicate deadline-market ID.")
    absent = state.retained.loc[~state.retained.player_id.isin(market.player_id), MARKET].copy()
    if absent.empty:
        return market[MARKET], ()
    # These owned lots are sellable at the last observable price. They are absent
    # from everyone else's buying universe and disappear permanently on sale.
    absent["expected_points"] = 0.0
    return pd.concat([market[MARKET], absent], ignore_index=True), tuple(
        sorted(map(int, absent.player_id))
    )


def deadline_holdings(state: InheritedState, *, season: str, gameweek: int) -> HeldSquad:
    """Carry the last decision and any intervening blank gameweeks to this deadline."""
    _check_week(season, gameweek)
    held = state.held
    if season != held.season or gameweek <= held.decided_gameweek:
        raise ValueError("This state must come from an earlier deadline of the same season.")
    skipped = gameweek - held.decided_gameweek - 1
    if skipped:
        # With no decision or transfers during a missing gameweek the free transfer
        # accrues, up to the current cap. Opening drafts already granted their first FT.
        free = min(
            CURRENT_FREE_TRANSFER_CAP,
            held.free_transfers + skipped * TransferPlanningConfig().free_transfer_accrual,
        )
        return replace(held, decided_gameweek=gameweek - 1, free_transfers=free)
    return held


def _inputs(
    market: pd.DataFrame,
    state: InheritedState,
    season: str,
    gameweek: int,
) -> tuple[RecommendationInputs, Projection, HeldSquad, SeasonRules, tuple[int, ...]]:
    held = deadline_holdings(state, season=season, gameweek=gameweek)
    rows, missing = _market_with_holdings(market, state)
    inputs = RecommendationInputs(
        f"{season}-gw{gameweek}",
        "",
        season,
        GameweekDeadline(gameweek, "", False),
        rows.drop(columns="expected_points"),
        pd.DataFrame(),
    )
    # The market builder used live.project. Values after availability are already
    # decided; do not apply it a second time. The planner only reads the week number.
    projection = Projection(rows, (), {})
    return inputs, projection, held, cast(SeasonRules, _Rules()), missing


def _finish(
    inputs: RecommendationInputs,
    projection: Projection,
    plan: TransferPlanResult,
    moves: TransferDecision,
    seed: int,
    missing: tuple[int, ...],
) -> tuple[InheritedDecision, InheritedState]:
    if not plan.has_solution or wall_clock_stopped_the_search(plan.solver_status, plan.diagnostics):
        raise ValueError(f"Non-reproducible inherited solve at {inputs.snapshot_id}.")
    if plan.diagnostics["deterministic_seed"] != seed or moves.chip is not None:
        raise ValueError("Inherited solve does not match the requested seed or chip policy.")
    week = plan.weeks[0]
    roles = cast(dict[str, Any], lineup_decision_fields(week))
    xi = tuple(int(p["player_id"]) for p in roles["starting_xi"])
    bench = tuple(int(p["player_id"]) for p in roles["bench"])
    order = xi + bench
    retained = projection.table.loc[projection.table.player_id.isin(order), MARKET].copy()
    frozen = FrozenSquadDecision(
        retained, xi, bench, roles["captain"]["player_id"], roles["vice_captain"]["player_id"]
    )
    held = HeldSquad(
        inputs.season,
        inputs.deadline.gameweek,
        order,
        moves.purchase_prices_after,
        moves.bank_after_tenths,
        moves.free_transfers_after,
        {},
    )
    result = InheritedDecision(
        frozen,
        int(moves.transfer_hit_points),
        moves.transfers_in_ids,
        moves.transfers_out_ids,
        plan.solver_status.value,
        bool(plan.diagnostics["tiebreak_completed"]),
        seed,
        missing,
    )
    return result, InheritedState(held, retained, frozen)


def decide(
    market: pd.DataFrame,
    state: InheritedState,
    *,
    season: str,
    gameweek: int,
    seed: int,
) -> tuple[InheritedDecision, InheritedState]:
    inputs, projection, held, rules, missing = _inputs(market, state, season, gameweek)
    plan, moves, _ = plan_transfers(
        inputs,
        projection,
        held,
        rules,
        optimization=replace(measurement_optimization_config(), deterministic_seed=seed),
        linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
    )
    return _finish(inputs, projection, plan, moves, seed, missing)


def replay_member_week(
    market: pd.DataFrame,
    state: InheritedState,
    *,
    season: str,
    gameweek: int,
    seed: int,
    measurement_effort: bool = False,
) -> tuple[InheritedDecision, InheritedState]:
    """Replay the member entry point, or the same reconstructed picks at measurement effort."""
    if not measurement_effort and seed != OptimizationConfig().deterministic_seed:
        raise ValueError("The member entry point uses its production seed.")
    inputs, projection, held, rules, missing = _inputs(market, state, season, gameweek)
    previous = state.previous
    picks = EntryPicks(
        entry_id=1,
        season=season,
        gameweek=gameweek - 1,
        squad=held.squad_player_ids,
        starting_xi=tuple(int(str(i)) for i in previous.starting_xi),
        captain=int(str(previous.captain_id)),
        vice_captain=int(str(previous.vice_captain_id)),
        bank_tenths=held.bank_tenths,
        free_transfers=held.free_transfers,
        free_transfers_known=True,
        purchase_prices=held.purchase_prices,
        purchase_prices_known=True,
    )
    if measurement_effort:
        prices = dict(zip(inputs.players.player_id, inputs.players.price_tenths, strict=True))
        reconstructed = held_squad_from_picks(picks, current_prices=prices)
        plan, moves, _ = plan_transfers(
            inputs,
            projection,
            reconstructed,
            rules,
            optimization=replace(measurement_optimization_config(), deterministic_seed=seed),
            linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
        )
        return _finish(inputs, projection, plan, moves, seed, missing)
    control = solve_member_control(picks, inputs, projection, rules)
    return _finish(inputs, projection, control.plan, control.decision, seed, missing)


def fixed_decision(
    market: pd.DataFrame,
    state: InheritedState,
    *,
    season: str,
    gameweek: int,
    seed: int,
) -> InheritedDecision:
    """Scoreable roles on this week's post-transfer control fifteen; no further moves or hits."""
    _check_week(season, gameweek)
    if state.held.season != season or state.held.decided_gameweek != gameweek:
        raise ValueError("The fixed-fifteen reading requires this week's post-transfer state.")
    rows, missing = _market_with_holdings(market, state)
    roles = fixed_plan(rows, state.held.squad_player_ids, season, gameweek, seed)
    squad = rows.loc[rows.player_id.isin(roles.squad)].copy()
    frozen = FrozenSquadDecision(squad, roles.xi, roles.bench, roles.captain, roles.vice)
    # fixed_plan checks both the primary and tie-break proof before returning roles.
    return InheritedDecision(frozen, 0, (), (), "OPTIMAL", True, seed, missing)


def score(
    decision: InheritedDecision | FrozenSquadDecision, outcomes: pd.DataFrame
) -> RealizedSquadScore:
    """Official gross, captain succession and substitutions; pay the decision's actual hit once."""
    frozen = decision.frozen if isinstance(decision, InheritedDecision) else decision
    return score_frozen_squad_decision(frozen, outcomes)

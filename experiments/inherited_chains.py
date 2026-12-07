"""Walk an arm's own squad, or apply its decisions once to the control's incoming states."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from experiments.inherited_planning import (
    InheritedDecision,
    InheritedState,
    deadline_holdings,
    decide,
    fixed_decision,
    opening_state,
    score,
)

from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision
from squadopt.experiments.inherited_inputs import InheritedFold

# An arm sees only decision-time market rows. Outcomes and the control decision stay outside.
Forecast = Callable[[str, int, pd.DataFrame], pd.Series]
Row = dict[str, Any]


def forecast_market(fold: InheritedFold, arm: Forecast | None) -> pd.DataFrame:
    if arm is None:
        return fold.market
    market = fold.market.copy(deep=True)
    points = arm(fold.season, fold.gameweek, market.copy(deep=True))
    if not points.index.equals(market.index) or not np.isfinite(points.to_numpy(dtype=float)).all():
        raise ValueError("A forecast must cover the unchanged market in its original order.")
    return market.assign(expected_points=points)


def roles(frozen: FrozenSquadDecision) -> Row:
    return {
        "starting_xi": [int(str(player)) for player in frozen.starting_xi],
        "bench": [int(str(player)) for player in frozen.bench],
        "captain": int(str(frozen.captain_id)),
        "vice": int(str(frozen.vice_captain_id)),
    }


def ledger(state: InheritedState) -> Row:
    held = state.held
    return {
        "decided_gameweek": held.decided_gameweek,
        "bank_tenths": held.bank_tenths,
        "free_transfers": held.free_transfers,
        "purchases": {str(i): held.purchase_prices[i] for i in sorted(held.squad_player_ids)},
    }


def decision_record(decision: InheritedDecision, outcomes: pd.DataFrame) -> Row:
    scored = score(decision, outcomes)
    return {
        **roles(decision.frozen),
        "transfers_in": sorted(decision.transfers_in),
        "transfers_out": sorted(decision.transfers_out),
        "missing_held": sorted(decision.missing_held),
        "hit": decision.hit,
        "net": int(scored.total_points) - decision.hit,
        "captain_bonus": int(scored.captain_bonus_points),
        "autosubs": [[int(str(a)), int(str(b))] for a, b in scored.autosubs],
        "solver_status": decision.solver_status,
        "tiebreak_completed": decision.tiebreak_completed,
    }


@dataclass
class ChainWeek:
    season: str
    gameweek: int
    incoming: InheritedState | None
    outgoing: InheritedState
    record: Row


def free_chain(
    folds: Sequence[InheritedFold], *, seed: int, arm: Forecast | None = None
) -> list[ChainWeek]:
    """Run a single season. Each arm pays for and inherits its own decisions."""
    if not folds or any(f.season != folds[0].season for f in folds):
        raise ValueError("A free chain requires one nonempty season.")
    weeks = [f.gameweek for f in folds]
    if weeks != sorted(set(weeks)):
        raise ValueError("Gameweeks must be in strictly increasing order.")
    chain: list[ChainWeek] = []
    for fold in folds:
        incoming = chain[-1].outgoing if chain else None
        if incoming is None:
            opening = fold.opening
            outgoing = opening_state(
                fold.market, opening, season=fold.season, gameweek=fold.gameweek
            )
            scored = score_frozen_squad_decision(opening, fold.outcomes)
            net = int(scored.total_points)
            if net != fold.opening_score:
                raise ValueError("The season opener did not reproduce its opening-budget score.")
            record = {
                **roles(opening),
                "net": net,
                "hit": 0,
                "transfers_in": [],
                "transfers_out": [],
                "missing_held": [],
                "captain_bonus": int(scored.captain_bonus_points),
                "autosubs": [[int(str(a)), int(str(b))] for a, b in scored.autosubs],
            }
        else:
            market = forecast_market(fold, arm)
            decision, outgoing = decide(
                market, incoming, season=fold.season, gameweek=fold.gameweek, seed=seed
            )
            record = decision_record(decision, fold.outcomes)
        record.update(
            season=fold.season,
            gameweek=fold.gameweek,
            fresh_draft_points=fold.opening_score,
            entering=ledger(incoming) if incoming is not None else None,
            available_free_transfers=(
                deadline_holdings(
                    incoming, season=fold.season, gameweek=fold.gameweek
                ).free_transfers
                if incoming is not None
                else None
            ),
            first_observation_prices=sorted(
                int(p)
                for p in fold.market.loc[~fold.market.price_known, "player_id"]
                if p
                in (
                    record["transfers_in"]
                    if incoming is not None
                    else outgoing.held.squad_player_ids
                )
            ),
            leaving=ledger(outgoing),
        )
        chain.append(ChainWeek(fold.season, fold.gameweek, incoming, outgoing, record))
    return chain


def paired_mode(
    folds: Sequence[InheritedFold],
    control: Sequence[ChainWeek],
    *,
    seed: int,
    arm: Forecast | None = None,
) -> list[Row]:
    """Score each arm's one-week decision, then discard the arm's new state."""
    rows: list[Row] = []
    for fold, reference in zip(folds, control, strict=True):
        if (fold.season, fold.gameweek) != (reference.season, reference.gameweek):
            raise ValueError("A paired fold and its control reference describe different weeks.")
        if reference.incoming is None:
            continue
        market = forecast_market(fold, arm)
        week = {"season": fold.season, "gameweek": fold.gameweek}
        decision, acquired = decide(
            market, reference.incoming, season=fold.season, gameweek=fold.gameweek, seed=seed
        )
        full = decision_record(decision, fold.outcomes)
        # Both transfer choices receive the identical seed-zero CONTROL role-selection policy.
        fixed_transfer = fixed_decision(
            fold.market, acquired, season=fold.season, gameweek=fold.gameweek, seed=0
        )
        transfer_score = score(fixed_transfer, fold.outcomes)
        # Every arm's XI/bench is picked from the same control post-transfer squad.
        # The extra captain point stream is removed from this channel only.
        same_squad = set(acquired.held.squad_player_ids) == set(
            reference.outgoing.held.squad_player_ids
        )
        if arm is None and seed == 0 and same_squad:
            fixed_eleven, lineup_score = fixed_transfer, transfer_score
        else:
            fixed_eleven = fixed_decision(
                market, reference.outgoing, season=fold.season, gameweek=fold.gameweek, seed=seed
            )
            lineup_score = score(fixed_eleven, fold.outcomes)
        rows.append(
            {
                **week,
                "seed": seed,
                "full": full,
                "transfer": int(transfer_score.total_points) - decision.hit,
                "transfer_roles": roles(fixed_transfer.frozen),
                "eleven_bench": int(lineup_score.total_points - lineup_score.captain_bonus_points),
                "fixed_roles": roles(fixed_eleven.frozen),
            }
        )
    return rows

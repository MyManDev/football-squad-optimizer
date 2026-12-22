"""Synthetic purchase lots, missing players, week gaps and official scoring."""

import pandas as pd
import pytest
from experiments import inherited_planning as replay
from scripts._experiment_cli import measurement_optimization_config

from squadopt.evaluation import FrozenSquadDecision, complete_optimization_decision
from squadopt.evaluation.models import EvaluationValidationError
from squadopt.live.transfers import FREE_TRANSFERS_AFTER_OPENING
from squadopt.optimization import OptimizationConfig, optimize_squad
from squadopt.planning import TransferPlanningConfig
from squadopt.planning import optimizer as transfer_optimizer

SEASON = "2021-22"


def market() -> pd.DataFrame:
    positions = ["GK"] * 3 + ["DEF"] * 8 + ["MID"] * 8 + ["FWD"] * 5
    return pd.DataFrame(
        {
            "player_id": range(1, len(positions) + 1),
            "name": [f"Player {i}" for i in range(1, len(positions) + 1)],
            "position": positions,
            "team_id": [i % 7 for i in range(len(positions))],
            "expected_points": [4.0 + (i * 83 % 113) / 37 for i in range(len(positions))],
            "price_tenths": 50,
        }
    )


def opening_draft(frame: pd.DataFrame) -> FrozenSquadDecision:
    return complete_optimization_decision(optimize_squad(frame, measurement_optimization_config()))


def test_live_member_replay_and_moving_purchase_lots() -> None:
    frame = market()
    opening = opening_draft(frame)
    inherited = replay.opening_state(frame, opening, season=SEASON, gameweek=2)
    held = inherited.held
    assert held.bank_tenths == OptimizationConfig().budget_tenths - 50 * len(held.squad_player_ids)
    assert held.free_transfers == FREE_TRANSFERS_AFTER_OPENING
    frame["price_tenths"] += 3
    new_player = frame.loc[~frame.player_id.isin(held.squad_player_ids)].iloc[0].player_id
    frame.loc[frame.player_id == new_player, "expected_points"] = 100.0
    decision, after = replay.decide(frame, inherited, season=SEASON, gameweek=3, seed=0)
    direct, direct_after = replay.replay_member_week(
        frame, inherited, season=SEASON, gameweek=3, seed=0
    )
    assert decision.transfers_in == direct.transfers_in
    assert decision.transfers_out == direct.transfers_out
    assert new_player in decision.transfers_in
    assert after.held == direct_after.held
    assert after.held.purchase_prices[int(new_player)] == 53
    assert all(
        after.held.purchase_prices[player] == 50
        for player in set(held.squad_player_ids) & set(after.held.squad_player_ids)
    )
    # A 3-tenth rise on an original 50-tenth lot realizes 51 tenths when sold.
    assert after.held.bank_tenths == held.bank_tenths - 2 * len(decision.transfers_in)
    assert (
        decision.frozen.starting_xi,
        decision.frozen.bench,
        decision.frozen.captain_id,
        decision.frozen.vice_captain_id,
    ) == (
        direct.frozen.starting_xi,
        direct.frozen.bench,
        direct.frozen.captain_id,
        direct.frozen.vice_captain_id,
    )
    assert decision.hit == direct.hit
    assert decision.seed == 0


def test_inactive_held_lots_and_blank_week_carry() -> None:
    frame = market()
    opening = opening_draft(frame)
    held = replay.opening_state(frame, opening, season=SEASON, gameweek=6)
    # Restrict the market to the original squad, so the omitted lot cannot be sold.
    absent = int(opening.bench[-1])
    entering = replay.deadline_holdings(held, season=SEASON, gameweek=8)
    assert entering.decided_gameweek == 7 and held.held.decided_gameweek == 6
    assert (
        entering.free_transfers
        == held.held.free_transfers + TransferPlanningConfig().free_transfer_accrual
    )
    available = frame.loc[
        frame.player_id.isin(held.held.squad_player_ids) & frame.player_id.ne(absent)
    ]
    decision, after = replay.decide(available, held, season=SEASON, gameweek=8, seed=17)
    assert decision.missing_held == (absent,)
    assert not decision.transfers_in and not decision.transfers_out
    assert decision.seed == 17
    assert (
        after.held.free_transfers
        == held.held.free_transfers + 2 * TransferPlanningConfig().free_transfer_accrual
    )
    assert after.held.purchase_prices == held.held.purchase_prices
    carried = after.retained.set_index("player_id").loc[absent]
    assert carried.expected_points == 0 and carried.price_tenths == 50
    roles = replay.fixed_decision(available, after, season=SEASON, gameweek=8, seed=29)
    assert set(roles.frozen.squad.player_id) == set(held.held.squad_player_ids)
    assert roles.hit == 0 and roles.seed == 29
    points = pd.DataFrame(
        {
            "player_id": list(held.held.squad_player_ids),
            "total_points": 2,
            "minutes": 90,
            "card_participation": False,
        }
    )
    points.loc[points.player_id == roles.frozen.captain_id, ["minutes", "total_points"]] = 0
    official = replay.score(roles, points)
    assert official.captain_bonus_player_id == roles.frozen.vice_captain_id
    assert official.autosubs and official.captain_bonus_points == 2
    with pytest.raises(EvaluationValidationError, match="cover every"):
        replay.score(roles, points.loc[points.player_id.ne(absent)])


def test_requested_seeds_reach_transfer_and_fixed_solver(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = market()
    opening = opening_draft(frame)
    held = replay.opening_state(frame, opening, season=SEASON, gameweek=2)
    seeds = []
    solve = transfer_optimizer._solve

    def observed(model, solver):
        seeds.append(solver.parameters.random_seed)
        return solve(model, solver)

    monkeypatch.setattr(transfer_optimizer, "_solve", observed)
    arm, after = replay.decide(frame, held, season=SEASON, gameweek=3, seed=17)
    assert set(seeds) == {17}
    seeds.clear()
    manual, manual_after = replay.replay_member_week(
        frame, held, season=SEASON, gameweek=3, seed=17, measurement_effort=True
    )
    assert set(seeds) == {17}
    assert arm.frozen.starting_xi == manual.frozen.starting_xi
    assert arm.frozen.bench == manual.frozen.bench and after.held == manual_after.held
    seeds.clear()
    replay.fixed_decision(frame, after, season=SEASON, gameweek=3, seed=29)
    assert set(seeds) == {29}

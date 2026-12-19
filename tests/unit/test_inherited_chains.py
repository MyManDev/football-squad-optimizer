"""Synthetic season walks with visibly different actions and post-transfer ledgers."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest
from experiments import inherited_chains as chains
from experiments.inherited_planning import InheritedDecision, InheritedState
from scripts import measure_inherited_squad_folds as runner
from scripts._advice_regret_folds import SEASONS

from squadopt.evaluation import FrozenSquadDecision
from squadopt.experiments.inherited_inputs import InheritedFold
from squadopt.live.transfers import HeldSquad


def roles(captain):
    ids = tuple(range(captain, captain + 15))
    return FrozenSquadDecision(pd.DataFrame({"player_id": ids}), ids[:11], ids[11:], *ids[:2])


def test_spread_replays_the_frozen_position_factors_on_the_same_forecasts():
    market = pd.DataFrame(
        {
            "player_id": [41, 32, 23, 14],
            "name": ["A", "B", "C", "D"],
            "position": ["FWD", "MID", "DEF", "GK"],
            "team_id": [1, 2, 3, 4],
            "price_tenths": [52, 50, 48, 46],
            "expected_points": [10.0, 5.0, 0.0, 10.0],
        },
        index=[3, 1, 4, 2],
    )
    points = runner.position_forecast(SEASONS[0], 5, market)
    assert points.index.tolist() == market.index.tolist()
    assert points.tolist() == pytest.approx([10.91, 5.0, 0.0, 10.33])


def state(season, gw, captain):
    frozen = roles(captain)
    ids = frozen.starting_xi + frozen.bench
    held = HeldSquad(season, gw, ids, dict.fromkeys(ids, 50), captain, 1, {})
    return InheritedState(held, frozen.squad, frozen)


def decision(frozen, seed, hit):
    return InheritedDecision(frozen, hit, (), (), "optimal", True, seed, ())


@pytest.fixture()
def season_walk(monkeypatch):
    def settled(frozen, outcomes):
        assert list(outcomes) == ["settled"]
        captain = frozen.captain_id
        return SimpleNamespace(
            total_points=10 + 2 * captain, captain_bonus_points=captain, autosubs=()
        )

    def decide(market, incoming, *, season, gameweek, seed):
        move = int(market.expected_points.iloc[0])
        outgoing = state(season, gameweek, incoming.held.bank_tenths * 3 + move)
        return decision(outgoing.previous, seed, 4), outgoing

    def fixed(market, acquired, *, season, gameweek, seed):
        role = acquired.held.bank_tenths + 10 * int(market.expected_points.iloc[0]) + seed
        return decision(roles(role), seed, 0)

    monkeypatch.setattr(chains, "score_frozen_squad_decision", settled)
    monkeypatch.setattr(chains, "score", lambda d, o: settled(d.frozen, o))
    monkeypatch.setattr(chains, "decide", decide)
    monkeypatch.setattr(chains, "fixed_decision", fixed)
    monkeypatch.setattr(
        chains,
        "opening_state",
        lambda m, opening, *, season, gameweek: state(season, gameweek, opening.captain_id),
    )
    return [
        InheritedFold(
            SEASONS[0],
            gw,
            pd.DataFrame(
                {
                    "player_id": [1],
                    "price_tenths": [50],
                    "price_known": [True],
                    "expected_points": [1.0],
                }
            ),
            pd.DataFrame({"settled": [3000 + gw]}),
            roles(1),
            12,
        )
        for gw in (5, 6, 8)
    ]


def alternate(season, gameweek, market):
    assert season == SEASONS[0]
    assert set(market) == {"player_id", "price_tenths", "price_known", "expected_points"}
    market.loc[:, "price_tenths"] = 0
    return market.expected_points * 2


def test_free_persists_own_purchases_but_paired_always_enters_on_control(season_walk):
    folds = season_walk
    control = chains.free_chain(folds, seed=0)
    other = chains.free_chain(folds, seed=17, arm=alternate)
    paired = chains.paired_mode(folds, control, seed=17, arm=alternate)
    assert other[0].record == control[0].record
    assert [w.record["leaving"]["bank_tenths"] for w in control] == [1, 4, 13]
    assert [w.record["leaving"]["bank_tenths"] for w in other] == [1, 5, 17]
    assert other[2].incoming is other[1].outgoing
    assert other[2].record["entering"]["decided_gameweek"] == 6
    assert other[2].record["entering"]["free_transfers"] == 1
    assert other[2].record["available_free_transfers"] == 2
    assert [(p["gameweek"], p["full"]["captain"]) for p in paired] == [(6, 5), (8, 14)]
    assert all(f.market.price_tenths.tolist() == [50] for f in folds)

    # In GW8 the control buys to 13 and the paired alternate buys to 14.
    # Transfer reading uses the alternate holding, control forecast and seed 0, then its hit.
    # XI/bench uses the control holding, alternate forecast and seed 17, then drops the bonus.
    last = paired[-1]
    assert last["transfer_roles"]["captain"] == 14 + 10
    assert last["transfer"] == 10 + 2 * (14 + 10) - 4
    assert last["fixed_roles"]["captain"] == 13 + 20 + 17
    assert last["eleven_bench"] == 10 + 13 + 20 + 17
    assert last["full"]["net"] == 10 + 2 * 14 - 4


def test_forecast_rejects_wrong_player_order_and_nonfinite_scores(season_walk):
    fold = season_walk[0]
    for series in (
        pd.Series([2.0], index=[3]),
        pd.Series([float("inf")]),
        pd.Series([float("nan")]),
    ):
        with pytest.raises(ValueError):
            chains.forecast_market(fold, lambda s, g, m, values=series: values)


def test_chain_rejects_mismatched_opening_scores_seasons_and_week_keys(season_walk):
    first, second, third = season_walk
    with pytest.raises(ValueError):
        chains.free_chain([replace(first, opening_score=100)], seed=0)
    with pytest.raises(ValueError):
        chains.free_chain([first, replace(second, season=SEASONS[1])], seed=0)
    with pytest.raises(ValueError):
        chains.free_chain([second, first], seed=0)
    reference = chains.free_chain(season_walk, seed=0)
    with pytest.raises(ValueError):
        chains.paired_mode([first, third, second], reference, seed=0)
    with pytest.raises(ValueError):
        chains.paired_mode([first, second], reference, seed=0)


def test_runner_rejects_a_replay_with_different_same_week_resources(
    season_walk, tmp_path, monkeypatch
):
    monkeypatch.setattr(runner, "load_inherited_folds", lambda *args, **kwargs: season_walk)
    monkeypatch.setattr(runner, "replay_member_week", chains.decide)
    runner.measure_season((tmp_path,) * 3, SEASONS[0], tmp_path)
    artifact = json.loads((tmp_path / f"{SEASONS[0]}.json").read_bytes())
    assert artifact["data"]["member_week_replay"]

    def incorrect(market, incoming, *, season, gameweek, seed):
        result, outgoing = chains.decide(
            market, incoming, season=season, gameweek=gameweek, seed=seed
        )
        changed = replace(outgoing.held, bank_tenths=outgoing.held.bank_tenths + 1)
        return result, replace(outgoing, held=changed)

    monkeypatch.setattr(runner, "replay_member_week", incorrect)
    with pytest.raises(ValueError):
        runner.measure_season((tmp_path,) * 3, SEASONS[0], tmp_path)


def test_spread_runner_applies_the_position_arm_and_preserves_signed_channels(
    season_walk, tmp_path, monkeypatch
):
    def quadratic_score(plan, outcomes):
        captain = plan.frozen.captain_id
        return SimpleNamespace(total_points=captain**2, captain_bonus_points=captain, autosubs=())

    def position_arm(season, gameweek, market):
        return market.expected_points * {6: 2, 8: 0}[gameweek]

    monkeypatch.setattr(runner, "load_inherited_folds", lambda *args, **kwargs: season_walk)
    monkeypatch.setattr(runner, "replay_member_week", chains.decide)
    monkeypatch.setattr(chains, "score", quadratic_score)
    monkeypatch.setattr(runner, "position_forecast", position_arm)
    paths = (tmp_path,) * 3
    runner.measure_season(paths, SEASONS[0], tmp_path)
    control = json.loads((tmp_path / f"{SEASONS[0]}.json").read_bytes())["data"]
    rows, changed = runner.position_differences(paths, control, runner._digest(control))
    # GW6 captains move from 14 to 15 (transfer), 14 to 24 (fixed) and 4 to 5 (full).
    # The fixed comparison removes the bonus. GW8 uses the original incoming ledger.
    assert rows == [(SEASONS[0], 6, 29, 370, 9), (SEASONS[0], 8, -45, -350, -25)]
    assert changed == 2
    with pytest.raises(ValueError, match="Archived control"):
        runner.position_differences(paths, control, "corrupt")


def test_full_run_comparison_ignores_only_timings(season_walk, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "replay_member_week", chains.decide)
    for season in SEASONS:
        folds = [replace(f, season=season) for f in season_walk]
        monkeypatch.setattr(runner, "load_inherited_folds", lambda *a, rows=folds, **k: rows)
        runner.measure_season((tmp_path,) * 3, season, tmp_path / "run-1")
        path = tmp_path / "run-1" / f"{season}.json"
        document = json.loads(path.read_bytes())
        document["seconds"]["free_chain"] += 1
        runner._write(tmp_path / "run-2" / path.name, document)
    combined = runner.combine(tmp_path, "abcdef0", 1, [1.0, 2.0])
    assert set(combined["repeated_data_sha256"]) == set(SEASONS)
    assert combined["noise"]["pooled"]["weeks"] == 8
    path = tmp_path / "run-2" / f"{SEASONS[-1]}.json"
    changed = json.loads(path.read_bytes())
    changed["data"]["paired"]["29"][0]["fixed_roles"]["bench"].reverse()
    runner._write(path, changed)
    with pytest.raises(ValueError, match="differ"):
        runner.combine(tmp_path, "abcdef0", 1, [1.0, 2.0])

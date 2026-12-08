import math

import pandas as pd
import pytest
from scripts._forecast_replay_arms import REPLAY_VERSION, compose, conditional_points
from scripts._forecast_replay_defcon import MINIMUM_PLAYERS, WEIGHT_BOUNDS, prior_weight
from scripts._forecast_replay_prepare import POSITION_LEVEL_PRIOR_POINTS, _position_factors
from scripts._forecast_replay_report import (
    PROSPECTIVE_WEEKS,
    Z_ONE_SIDED,
    Z_POWER_80,
    _qualifies,
    reading,
    seed_invariance,
)
from scripts._forecast_replay_solve import SOLVER_SEEDS, _budgeted
from scripts._forecast_replay_weeks import REPLAY_WEEKS

from squadopt.application.entries import EntryPicks
from squadopt.live.recommendation import (
    APPEARANCE_RETURN_MODEL_VERSIONS,
    IN_SEASON_CONTROL_MODEL_VERSIONS,
    InSeasonProjection,
)
from squadopt.prediction.component_dataset import FEATURE_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS, DefconRates


def base(points=None, chances=None):
    return InSeasonProjection(
        season="2026-27",
        gameweek=10,
        source_snapshot_id="capture",
        model_name="components",
        model_version=COMPONENT_MODEL_VERSION,
        feature_contract_version=FEATURE_CONTRACT_VERSION,
        expected_points=points or {1: 2.0, 2: 3.0, 3: 1.5},
        appearance_probability=chances or {1: 0.5, 2: 0.75},
    )


def picks(**changes):
    values = {
        "entry_id": 1,
        "season": "2026-27",
        "gameweek": 3,
        "squad": tuple(range(1, 16)),
        "starting_xi": tuple(range(1, 12)),
        "captain": 1,
        "vice_captain": 2,
        "bank_tenths": 5,
        "free_transfers": 1,
        "chips_used": {},
        "purchase_prices": {},
        "purchase_prices_known": False,
        "squad_sell_value_tenths": None,
        "source_snapshot_id": "capture",
    }
    values.update(changes)
    return EntryPicks(**values)


def test_the_replay_label_is_never_a_served_version():
    assert REPLAY_VERSION not in DEFCON_SERVED_VERSIONS
    assert REPLAY_VERSION not in IN_SEASON_CONTROL_MODEL_VERSIONS
    assert REPLAY_VERSION not in APPEARANCE_RETURN_MODEL_VERSIONS


def test_the_conditional_mean_comes_back_from_the_served_numbers():
    projection = base()
    recovered = conditional_points(projection)
    assert recovered == {1: 4.0, 2: 4.0}
    numbers = compose(projection, dict(projection.appearance_probability or {}), recovered)
    assert numbers.expected_points == {1: 2.0, 2: 3.0, 3: 1.5}


def test_an_arm_keeps_direct_control_rows_and_floors_negative_points():
    numbers = compose(base(), {1: 1.0, 2: 0.2}, {1: -1.0, 2: 10.0})
    assert numbers.expected_points[1] == 0.0
    assert numbers.expected_points[2] == pytest.approx(2.0)
    assert numbers.expected_points[3] == 1.5
    assert numbers.appearance_probability == {1: 1.0, 2: 0.2}


def test_an_arm_must_model_the_same_players_with_a_probability():
    with pytest.raises(ValueError, match="exactly the players"):
        compose(base(), {1: 0.5}, {1: 4.0})
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        compose(base(), {1: 1.5, 2: 0.5}, {1: 4.0, 2: 4.0})


def test_a_state_without_prices_or_value_is_planned_on_market_prices():
    prices = {player: 40 + player for player in range(1, 16)}
    planned, budget = _budgeted(picks(), prices)
    assert budget == "market_prices"
    assert planned.purchase_prices_known
    assert dict(planned.purchase_prices) == prices
    recorded = picks(squad_sell_value_tenths=990)
    assert _budgeted(recorded, prices) == (recorded, "recorded")


def test_the_walk_forward_level_starts_at_one_and_carries_its_prior():
    assert set(_position_factors([]).values()) == {1.0}
    history = pd.DataFrame(
        {
            "position": ["GK", "GK", "MID"],
            "expected_points": [10.0, 10.0, 50.0],
            "total_points": [30, 10, 30],
        }
    )
    factors = _position_factors([history])
    prior = POSITION_LEVEL_PRIOR_POINTS
    assert factors["GK"] == pytest.approx((40 + prior) / (20 + prior))
    assert factors["MID"] == pytest.approx((30 + prior) / (50 + prior))
    assert factors["DEF"] == 1.0


def rows(differences_by_week):
    return [
        {
            "gameweek": gameweek,
            "member": member,
            "candidate": 50 + difference,
            "control": 50,
            "squad_changed": difference != 0,
            "decision_changed": difference != 0,
            "captain_changed": False,
            "proved": True,
        }
        for gameweek, differences in differences_by_week.items()
        for member, difference in enumerate(differences, 1)
    ]


def test_the_reading_is_a_ratio_of_sums_over_whole_weeks():
    result = reading(rows({4: [2, 0, 0], 5: [0, -1, 0], 6: [3, 0, 0]}))
    assert result["difference"] == 4
    assert result["mean"] == pytest.approx(4 / 9)
    assert (result["wins"], result["ties"], result["losses"]) == (2, 6, 1)
    assert result["weekly_difference"] == {"4": 2, "5": -1, "6": 3}
    low, high = result["interval_90"]
    assert -1 / 3 <= low <= result["mean"] <= high <= 1.0
    spread = pd.Series([2 / 3, -1 / 3, 1.0]).std(ddof=1)
    error = spread / math.sqrt(PROSPECTIVE_WEEKS)
    for level, z in Z_ONE_SIDED.items():
        assert result["minimum_detectable_gain_10_weeks"][level] == pytest.approx(
            (z + Z_POWER_80) * error
        )


def test_a_reading_refuses_a_repeated_member_week():
    doubled = rows({4: [1]}) * 2
    with pytest.raises(ValueError, match="Duplicate"):
        reading(doubled)


def result_row(captain, points):
    return {
        "points": points,
        "xi": [1, 2],
        "bench": [3],
        "captain": captain,
        "vice": 2,
        "bought": [],
        "sold": [],
    }


def test_seed_invariance_counts_member_weeks_not_seeds():
    results = {
        (gameweek, "arm", seed, "fixed"): {1: result_row(1, 10), 2: result_row(1, 8)}
        for gameweek in REPLAY_WEEKS
        for seed in SOLVER_SEEDS
    }
    results[(REPLAY_WEEKS[0], "arm", SOLVER_SEEDS[-1], "fixed")][2] = result_row(2, 8)
    assert seed_invariance(results, "arm", "fixed") == {
        "decisions_differing": 1,
        "points_differing": 0,
    }


def test_qualification_needs_every_seed_and_seed_free_decisions():
    passing = {"mean": 0.12, "interval_90": [0.01, 0.3]}
    short = {"mean": 0.09, "interval_90": [0.01, 0.3]}
    steady = {"decisions_differing": 0}
    assert _qualifies({"0": passing, "17": passing, "29": passing}, steady)
    assert not _qualifies({"0": passing, "17": short, "29": passing}, steady)
    assert not _qualifies({"0": passing, "17": passing, "29": passing}, {"decisions_differing": 1})


def rates_with(awards_by_player, appearances=10):
    players = {code: appearances for code in awards_by_player}
    return DefconRates(
        player_appearances=players,
        player_awards=dict(awards_by_player),
        position_appearances={"DEF": appearances * len(players)},
        position_awards={"DEF": sum(awards_by_player.values())},
    )


def test_identical_players_keep_the_declared_weight():
    rates = rates_with({code: 3 for code in range(1, 21)})
    positions = dict.fromkeys(range(1, 21), "DEF")
    assert prior_weight(rates, positions, "DEF") == WEIGHT_BOUNDS[1]


def test_a_real_spread_of_rates_lightens_the_prior_within_its_bounds():
    awards = {code: (0 if code % 2 else 8) for code in range(1, 21)}
    rates = rates_with(awards)
    positions = dict.fromkeys(range(1, 21), "DEF")
    weight = prior_weight(rates, positions, "DEF")
    assert WEIGHT_BOUNDS[0] <= weight < WEIGHT_BOUNDS[1]
    mean = 0.4
    between = (pd.Series([a / 10 for a in awards.values()]).var(ddof=1)) - mean * (1 - mean) / 10
    assert weight == pytest.approx(max(WEIGHT_BOUNDS[0], mean * (1 - mean) / between - 1))


def test_too_few_players_keep_the_declared_weight():
    awards = {code: (0 if code % 2 else 8) for code in range(1, MINIMUM_PLAYERS)}
    rates = rates_with(awards)
    positions = dict.fromkeys(awards, "DEF")
    assert prior_weight(rates, positions, "DEF") == WEIGHT_BOUNDS[1]


def test_an_unproved_pair_is_set_aside_and_counted():
    paired_rows = rows({4: [2, 0], 5: [1, 1]})
    paired_rows[0]["proved"] = False
    result = reading(paired_rows)
    assert result["unproved_pairs_set_aside"] == 1
    assert result["decisions"] == 3
    assert result["difference"] == 2

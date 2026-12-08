import numpy as np
import pandas as pd
import pytest
from scripts._advice_regret_folds import SEASONS
from scripts.measure_advice_fixed_eleven_price import minimum_gain, price_adjusted, summarize


def test_uses_all_eligible_players_and_splits_tied_price_slots():
    # The first two players are held; two players outside that holding set help define the rank.
    market = pd.DataFrame(
        {
            "player_id": range(9),
            "position": ["DEF"] * 8 + ["FWD"],
            "price_tenths": [40, 65, 65, 90, 85, 50, 65, np.nan, 60],
            "expected_points": [8.0, 2, 4, 6, 0, -3, 40, 30, 3],
            "price_known": [True] * 6 + [False, True, True],
            "appearance_probability": [0.9] * 9,
        },
        index=[42, 5, 29, 3, 10, 0, 12, 2, 19],
    )
    changed = price_adjusted(market)
    # Eligible sorted XP = [2, 4, 6, 8]; both 65 prices get an anchor of (4+6)/2.
    assert changed.expected_points.tolist() == [6.5, 2.75, 4.25, 6.5, 0, -3, 40, 30, 3]
    pd.testing.assert_frame_equal(
        changed.drop(columns="expected_points"), market.drop(columns="expected_points")
    )
    assert market.expected_points.tolist() == [8.0, 2, 4, 6, 0, -3, 40, 30, 3]
    permuted = price_adjusted(market.sample(frac=1, random_state=4))
    pd.testing.assert_frame_equal(permuted.sort_index(), changed.sort_index())


def test_missing_xp_is_neither_an_anchor_nor_a_zero_point_forecast():
    market = pd.DataFrame(
        {
            "player_id": [1, 2, 3],
            "position": ["MID"] * 3,
            "price_tenths": [70, 45, 80],
            "price_known": True,
            "expected_points": [2.0, 4, np.nan],
        }
    )
    values = price_adjusted(market).expected_points
    assert values.iloc[:2].tolist() == [2.5, 3.5]
    assert pd.isna(values.iloc[-1])


@pytest.mark.parametrize(
    ("noise", "result"), [(0.0, 0.10), (0.10, 0.10), (0.101, 0.11), (0.3, 0.3)]
)
def test_each_seed_uses_the_practical_floor_and_rounds_noise_up(noise, result):
    assert minimum_gain(noise) == result


def test_summary_rejects_missing_gameweeks():
    with pytest.raises(ValueError, match="Incomplete development"):
        summarize([], 0.0, (0, 17, 29))


def test_live_cannot_rescue_a_failed_development_seed():
    seeds = (0, 17, 29)
    roles = {"xi": list(range(11)), "bench": list(range(11, 15)), "captain": 0, "vice": 1}

    def fixture(season, week, member, seed, gain):
        return {
            "season": season,
            "gameweek": week,
            "member": member,
            "seed": seed,
            "control": {**roles, "score": 10},
            "candidate": {**roles, "score": 10 + gain},
            "difference": gain,
        }

    rows = [
        fixture(season, week, None, seed, int(seed != 29))
        for season in SEASONS
        for week in range(2, 39)
        if (season, week) != ("2022-23", 7)
        for seed in seeds
    ]
    rows.extend(
        fixture("2026-27", week, member, 0, 2) for week in range(4, 14) for member in range(1, 16)
    )
    summary = summarize(rows, 0, seeds)
    assert summary["verdict"] == "fails"
    assert [r["passes"] for r in summary["development"].values()] == [True, True, False]
    assert summary["development"]["29"]["interval_90"] == [0.0, 0.0]
    assert summary["development"]["0"]["by_season"]["2022-23"]["difference"] == 36
    assert summary["live"]["by_gameweek"]["13"]["candidate_points"] == 180
    assert summary["live"]["role_changes"] == {"xi": 0, "bench": 0, "captain": 0, "vice": 0}

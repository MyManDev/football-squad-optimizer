import numpy as np
import pandas as pd
import pytest
from scripts._prospective_price_score import ScoredMember, price_adjusted, reading, score_week


def test_price_ranks_include_unheld_players_and_share_the_slots_tied_on_price():
    market = pd.DataFrame(
        {
            "player_id": range(10),
            "position": ["DEF"] * 9 + ["FWD"],
            "expected_points": [8.0, 2, 4, 6, 0, -3, 40, 10, 30, 9],
            "price_tenths": [40, 65, 65, 90, 100, 42, 65, 0, np.nan, 70],
            "price_known": [True] * 6 + [False, True, True, True],
            "availability": "a",
        },
        index=[29, 3, 12, 4, 6, 2, 5, 7, 0, 1],
    )
    adjusted = price_adjusted(market)
    # Eligible DEF XP slots are 2, 4, 6, 8. Both 65 prices get the anchor (4 + 6)/2.
    assert adjusted.expected_points.tolist() == [6.5, 2.75, 4.25, 6.5, 0, -3, 40, 10, 30, 9]
    pd.testing.assert_frame_equal(
        adjusted.drop(columns="expected_points"), market.drop(columns="expected_points")
    )
    permuted = price_adjusted(market.sample(frac=1, random_state=29))
    pd.testing.assert_frame_equal(permuted.sort_index(), adjusted.sort_index())


@pytest.mark.parametrize(
    "changed_club", [False, True], ids=["ordinary", "inherited-four-at-one-club"]
)
def test_exact_fixed_fifteen_uses_the_full_market_and_official_autosubs_and_vice(changed_club):
    # Only the first fifteen are held. The other two midfielders put the ninth player
    # above the eighth on candidate XP, changing the armband.
    market = pd.DataFrame(
        {
            "player_id": range(1, 18),
            "name": [f"P{i}" for i in range(1, 18)],
            "team_id": [(i - 1) // 3 + 1 for i in range(1, 18)],
            "position": ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3 + ["MID"] * 2,
            "price_tenths": [50] * 7 + [40, 100, 70, 70, 70] + [50] * 3 + [65, 60],
            "expected_points": [
                4,
                1,
                3.9,
                3.8,
                3.7,
                3.6,
                3.5,
                8,
                7,
                3,
                2.9,
                2.7,
                2.6,
                2.5,
                2.4,
                20,
                0.3,
            ],
        }
    )
    outcomes = pd.DataFrame(
        {
            "player_id": range(1, 16),
            "total_points": [0, 5, 1, 1, 1, 1, 1, -2, 9, 1, 1, 1, 1, 1, 1],
            "minutes": [0] + [90] * 6 + [0] + [90] * 7,
            "card_participation": [False] * 7 + [True] + [False] * 7,
        }
    )
    if changed_club:
        # A real-world club move leaves four teammates in this already-held squad.
        market.loc[market.player_id == 4, "team_id"] = 1
        assert (market.loc[market.player_id <= 15, "team_id"] == 1).sum() == 4
    held = {1: tuple(range(1, 16))}
    (row,) = score_week(market, outcomes, held, 4)
    # GK2 comes in for GK1. A zero-minute card keeps the control captain on the pitch,
    # while his vice inherits the double. The candidate captains the vice directly.
    assert row == {
        "member": 1,
        "gameweek": 4,
        "control": 29,
        "candidate": 29,
        "xi_changed": False,
        "roles_changed": True,
    }
    outcomes.loc[outcomes.player_id == 8, ["minutes", "total_points"]] = [90, 3]
    (changed,) = score_week(market, outcomes, held, 4)
    assert (changed["control"], changed["candidate"]) == (28, 34)
    assert changed["roles_changed"] == row["roles_changed"]


def test_bootstrap_resamples_entire_weeks_and_weights_by_member_weeks():
    def row(gw, member, gain):
        return ScoredMember(
            gameweek=gw,
            member=member,
            control=12,
            candidate=12 + gain,
            xi_changed=gain == 9,
            roles_changed=gain != 0,
        )

    # First week has three members with opposite outcomes; its whole-week difference is zero.
    rows = [row(4, 1, 9), row(4, 2, -9), row(4, 3, 0), row(5, 1, 4)]
    assert reading(rows) == {
        "decisions": 4,
        "gameweeks": 2,
        "control_points": 48,
        "candidate_points": 52,
        "difference": 4,
        "mean": 1.0,
        "interval_90": [0.0, 4.0],
        "changed_elevens": 1,
        "changed_decisions": 3,
    }
    assert reading(rows[::-1]) == reading(rows)
    with pytest.raises(ValueError, match="Duplicate member-week"):
        reading([*rows, rows[0]])


def test_percentiles_use_member_counts_in_each_week_draw():
    rows = [
        ScoredMember(
            gameweek=gw,
            member=member,
            control=10,
            candidate=10 + (2 if gw == 13 else 0),
            roles_changed=False,
            xi_changed=False,
        )
        for gw in range(4, 14)
        for member in range(9 if gw == 13 else 1)
    ]
    result = reading(rows)
    # At the 95th percentile the nine-member gameweek is drawn three times, plus
    # seven one-member weeks. Each of its nine pairs gains two points.
    assert result["mean"] == 1
    assert result["interval_90"] == [0, 54 / 34]

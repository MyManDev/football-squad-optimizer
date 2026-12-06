"""A nested fixed-armband loss split, its official witnesses and one counterfactual at a time."""

from dataclasses import replace

import pytest
from scripts._advice_eleven_split import split
from scripts._advice_regret import Week
from tests.unit.test_advice_regret_decomposition import example


def test_bench_gain_uses_the_best_legal_automatic_sub_and_keeps_both_armbands() -> None:
    week, plan = example()
    frame = week.frame.reset_index(drop=True)
    frame.loc[frame.player_id == 6, "total_points"] = 8
    week = Week(frame)
    result = split(week, plan, hit=4)
    assert result["bench_order"] == 6
    assert result["zero_minute_starter"] == 0
    assert result["played_starter"] == 2
    assert result["observed"] == 20
    assert result["loss"] == 8
    assert result["zero_minute_starters"] == [12]
    assert result["card_only_ids"] == []
    assert result["eleven_only"] == week.lineup_readings(replace(plan, hit=4))[1]
    for witness in result["witnesses"].values():
        assert witness["captain"] == plan.captain
        assert witness["vice_captain"] == plan.vice
        assert witness["captain_bonus_player"] == plan.vice
        assert witness["hit"] == 4
    assert result["witnesses"]["bench_order"]["autosubs"] == [[12, 6]]
    assert result["played_stage_change"]["armband_points"] == 0
    assert result["played_stage_change"]["direct_played_swap"] == {"player_out": 0, "player_in": 1}


def test_card_only_starter_can_be_dropped_but_is_not_automatically_replaced() -> None:
    week, plan = example()
    frame = week.frame.reset_index(drop=True)
    frame.loc[frame.player_id == 7, ["minutes", "total_points", "card_participation"]] = [
        0,
        -1,
        True,
    ]
    week = Week(frame)
    result = split(week, plan)
    assert result["card_only_ids"] == [7]
    assert result["zero_minute_starters"] == [7, 12]
    assert 7 in result["witnesses"]["bench_order"]["final_xi"]
    assert 7 not in result["witnesses"]["zero_minute_starter"]["starting_xi"]
    assert result["zero_minute_starter"] == 3
    change = result["played_stage_change"]
    assert (
        sum(p["points"] for p in change["entered_counted"])
        - sum(p["points"] for p in change["left_counted"])
        == result["played_starter"]
    )
    assert result["eleven_only"] == week.lineup_readings(plan)[1]


def test_zero_minute_swap_and_bench_priority_can_recover_the_same_points() -> None:
    week, plan = example()
    frame = week.frame.reset_index(drop=True)
    frame.loc[frame.player_id == 7, ["minutes", "total_points"]] = [0, 0]
    frame.loc[frame.player_id == 12, ["minutes", "total_points"]] = [90, 2]
    frame.loc[frame.player_id == 6, "total_points"] = 8
    result = split(Week(frame), plan)
    assert result["bench_order"] == result["zero_minute_replacements_gain"] == 6
    assert result["zero_minute_starter"] == 0
    assert result["bench_order_overlap"] == 6
    assert result["zero_minute_swaps"] == [{"player_out": 7, "player_in": 6}]
    alone = result["witnesses"]["zero_minute_replacements_only"]
    assert alone["starting_xi"][plan.xi.index(7)] == 6
    assert alone["bench"] == [1, 5, 7, 11]
    assert alone["net"] == result["observed"] + 6


@pytest.mark.parametrize("chip", ["bboost", "3xc"])
def test_keeps_the_chip_and_the_charge_in_each_official_score(chip: str) -> None:
    week, plan = example()
    plan = replace(plan, chip=chip, hit=8)
    result = split(week, plan, hit=8)
    assert result["observed"] == week.official(plan)
    assert result["eleven_only"] == week.lineup_readings(plan)[1]
    assert result["loss"] == sum(
        result[k] for k in ("bench_order", "zero_minute_starter", "played_starter")
    )
    if chip == "bboost":
        assert result["loss"] == 0
    else:
        assert result["witnesses"]["played_starter"]["captain_bonus_points"] == 4

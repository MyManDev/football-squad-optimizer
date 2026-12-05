"""Tests for returning a club's removed appearances to its fit players."""

from typing import Any

import pandas as pd
import pytest

from squadopt.prediction.appearance_return import (
    APPEARANCE_RETURN_CONTRACT_VERSION,
    return_removed_appearances,
)
from squadopt.prediction.config import PredictionConfigurationError


def _rows(rows: list[tuple[int, int, str, float | None, float, float]]) -> tuple[Any, Any, Any]:
    """(player, club, position, stated chance, points if appearing, multiplier) per row."""

    stated = pd.DataFrame(
        [
            {
                "player_id": player,
                "team_id": club,
                "position": position,
                "appearance_probability": chance,
                "expected_points": (1.0 if chance is None else chance) * worth,
            }
            for player, club, position, chance, worth, _ in rows
        ]
    )
    multiplier = pd.Series([row[5] for row in rows], dtype="float64")
    decided = stated.copy(deep=True)
    decided["expected_points"] = stated["expected_points"] * multiplier
    decided["appearance_probability"] = stated["appearance_probability"] * multiplier
    return stated, decided, multiplier


def _chance(table: pd.DataFrame, player: int) -> float:
    return float(table.loc[table["player_id"].eq(player), "appearance_probability"].iloc[0])


def _points(table: pd.DataFrame, player: int) -> float:
    return float(table.loc[table["player_id"].eq(player), "expected_points"].iloc[0])


def test_a_club_with_no_flagged_player_is_untouched() -> None:
    stated, decided, multiplier = _rows(
        [(1, 1, "DEF", 0.9, 3.0, 1.0), (2, 1, "MID", 0.4, 2.0, 1.0)]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    pd.testing.assert_frame_equal(result.table, decided)
    assert result.raised == {}
    assert result.diagnostics["appearance_return_removed"] == 0.0
    assert result.diagnostics["appearance_return_contract_version"] == (
        APPEARANCE_RETURN_CONTRACT_VERSION
    )


def test_what_the_rule_removed_is_returned_inside_the_club() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "DEF", 0.9, 3.0, 0.0),
            (2, 1, "DEF", 0.9, 3.0, 1.0),
            (3, 1, "MID", 0.5, 2.0, 1.0),
            (4, 1, "FWD", 0.1, 2.0, 1.0),
            (5, 2, "MID", 0.5, 2.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    fit = [2, 3, 4]
    before = sum(_chance(decided, player) for player in fit)
    after = sum(_chance(result.table, player) for player in fit)
    assert after - before == pytest.approx(0.9, abs=1e-9)
    assert result.diagnostics["appearance_return_removed"] == pytest.approx(0.9)
    assert result.diagnostics["appearance_return_returned"] == pytest.approx(0.9, abs=1e-9)
    # The flagged player and the other club keep exactly what the rule decided.
    assert _chance(result.table, 1) == 0.0
    assert _chance(result.table, 5) == 0.5
    assert set(result.raised) == set(fit)


def test_a_chance_of_one_half_moves_more_than_one_near_the_ends() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "MID", 0.8, 3.0, 0.0),
            (2, 1, "DEF", 0.95, 3.0, 1.0),
            (3, 1, "MID", 0.5, 2.0, 1.0),
            (4, 1, "FWD", 0.05, 2.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    moved = {
        player: _chance(result.table, player) - _chance(decided, player) for player in (2, 3, 4)
    }
    assert moved[3] > moved[2] > 0.0
    assert moved[3] > moved[4] > 0.0
    assert all(0.0 < _chance(result.table, player) < 1.0 for player in (2, 3, 4))


def test_points_move_with_the_chance_and_keep_the_points_of_an_appearance() -> None:
    stated, decided, multiplier = _rows(
        [(1, 1, "MID", 0.6, 4.0, 0.25), (2, 1, "MID", 0.5, 2.0, 1.0)]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    assert _points(result.table, 2) / _chance(result.table, 2) == pytest.approx(2.0)
    assert _chance(result.table, 2) == pytest.approx(0.5 + 0.6 * 0.75, abs=1e-9)
    assert result.raised[2] == pytest.approx(_chance(result.table, 2) / 0.5)
    # A doubtful player keeps the scaled chance and points the rule gave.
    assert _chance(result.table, 1) == pytest.approx(0.15)
    assert _points(result.table, 1) == pytest.approx(0.6)


def test_a_keeper_place_goes_to_a_keeper_and_to_nobody_else() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "GK", 0.95, 3.5, 0.0),
            (2, 1, "GK", 0.03, 3.0, 1.0),
            (3, 1, "DEF", 0.5, 2.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    assert _chance(result.table, 2) == pytest.approx(0.98, abs=1e-9)
    assert _chance(result.table, 3) == 0.5
    assert set(result.raised) == {2}


def test_an_outfield_place_never_goes_to_a_keeper() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "DEF", 0.9, 3.0, 0.0),
            (2, 1, "GK", 0.03, 3.0, 1.0),
            (3, 1, "MID", 0.5, 2.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    assert _chance(result.table, 2) == 0.03
    assert _chance(result.table, 3) > 0.5


def test_a_group_that_cannot_hold_everything_keeps_what_it_can() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "GK", 0.9, 3.5, 0.0),
            (2, 1, "GK", 0.8, 3.5, 0.0),
            (3, 1, "GK", 0.4, 3.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    assert _chance(result.table, 3) == pytest.approx(1.0)
    assert result.diagnostics["appearance_return_removed"] == pytest.approx(1.7)
    assert result.diagnostics["appearance_return_returned"] == pytest.approx(0.6)


def test_a_player_nobody_modelled_gives_nothing_and_receives_nothing() -> None:
    stated, decided, multiplier = _rows(
        [
            (1, 1, "DEF", None, 3.0, 0.0),
            (2, 1, "DEF", None, 2.5, 1.0),
            (3, 1, "MID", 0.5, 2.0, 1.0),
        ]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    pd.testing.assert_frame_equal(result.table, decided)
    assert result.raised == {}


def test_a_blank_gameweek_club_is_untouched() -> None:
    stated, decided, multiplier = _rows(
        [(1, 1, "DEF", 0.0, 0.0, 0.0), (2, 1, "MID", 0.0, 0.0, 1.0)]
    )

    result = return_removed_appearances(stated, decided, multiplier)

    pd.testing.assert_frame_equal(result.table, decided)


def test_the_inputs_are_never_modified() -> None:
    stated, decided, multiplier = _rows(
        [(1, 1, "DEF", 0.9, 3.0, 0.0), (2, 1, "MID", 0.5, 2.0, 1.0)]
    )
    kept = decided.copy(deep=True)

    return_removed_appearances(stated, decided, multiplier)

    pd.testing.assert_frame_equal(decided, kept)


def test_rows_that_do_not_line_up_are_refused() -> None:
    stated, decided, multiplier = _rows(
        [(1, 1, "DEF", 0.9, 3.0, 0.0), (2, 1, "MID", 0.5, 2.0, 1.0)]
    )

    with pytest.raises(PredictionConfigurationError, match="same players"):
        return_removed_appearances(stated.iloc[::-1].reset_index(drop=True), decided, multiplier)
    with pytest.raises(PredictionConfigurationError, match="same rows"):
        return_removed_appearances(stated, decided, multiplier.iloc[:1])
    with pytest.raises(PredictionConfigurationError, match="missing columns"):
        return_removed_appearances(stated.drop(columns="team_id"), decided, multiplier)

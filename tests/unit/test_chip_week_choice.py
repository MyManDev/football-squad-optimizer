"""The chip week choice reading, on hand-built folds and planted effects.

Protocol: `docs/research/chip_week_choice_prereg.md`. Nothing here reads the archive.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from squadopt.evaluation.promotion import (
    ExperimentConfigurationError,
    ExperimentExecutionError,
    PromotionPolicy,
)
from squadopt.experiments.chip_week_choice import (
    CHIPS,
    DEVELOPMENT_SEASONS,
    MATCH_MULTIPLIER_FLOOR,
    OPPONENT,
    POSITIONS,
    VENUE,
    FoldInputs,
    Match,
    best_calendars,
    best_lineup,
    best_weeks,
    calendar_points,
    chip_table,
    club_signals,
    compare_calendars,
    fold_from_record,
    fold_lineups,
    fold_record,
    left_out_slopes,
    level_rating,
    mean_reading,
    neutral_values,
    regression_sums,
    relative_values,
    require_development_seasons,
    served_values,
    slope_reading,
    slopes,
    verdict,
    within_player_sums,
)
from squadopt.experiments.team_rating import TeamRating

CLUBS = (1, 2, 3, 4, 5)
SQUAD_POSITIONS = ("GK",) * 2 + ("DEF",) * 5 + ("MID",) * 5 + ("FWD",) * 3
FEW_DRAWS = PromotionPolicy(
    min_mean_improvement=0.0, bootstrap_resamples=200, moving_block_length=4
)


def rating(attack: dict[int, float] | None = None, defence: dict[int, float] | None = None):
    return TeamRating(
        as_of=pd.Timestamp("2023-10-01", tz="UTC"),
        attack=attack or {1: 0.5, 2: 0.2, 3: 0.0, 4: -0.1, 5: -0.4},
        defence=defence or {1: 0.4, 2: 0.1, 3: 0.0, 4: -0.2, 5: -0.3},
        home_advantage=0.25,
        rho=0.0,
        matches_used=40,
        promoted_attack_prior=0.0,
        promoted_defence_prior=0.0,
    )


def fold(
    calendar: dict[int, Sequence[Sequence[Match]]],
    *,
    season: str = "2022-23",
    gameweek: int = 10,
    forecast: Sequence[float] | None = None,
    clubs: Sequence[int] | None = None,
    club_rating: TeamRating | None = None,
) -> FoldInputs:
    """Two whole squads of fifteen; the second is the free hit squad of every week."""

    weeks = len(next(iter(calendar.values())))
    size = 2 * len(SQUAD_POSITIONS)
    values = club_signals(club_rating or rating(), CLUBS)
    level = club_signals(level_rating(club_rating or rating(), CLUBS), CLUBS)
    ids = tuple(range(1, size + 1))
    own, hit = ids[:15], ids[15:]
    return FoldInputs(
        season=season,
        gameweek=gameweek,
        weeks=tuple(range(gameweek, gameweek + weeks)),
        player_ids=ids,
        positions=SQUAD_POSITIONS * 2,
        clubs=tuple(clubs or [CLUBS[index % len(CLUBS)] for index in range(size)]),
        forecast=tuple(forecast or [2.0 + 0.1 * index for index in range(size)]),
        match_counts={club: tuple(len(week) for week in calendar[club]) for club in CLUBS},
        signals={
            arm: {
                club: tuple(
                    tuple(table[(club, opponent, home)] for opponent, home in week)
                    for week in calendar[club]
                )
                for club in CLUBS
            }
            for arm, table in ((OPPONENT, values), (VENUE, level))
        },
        squads=(own,),
        free_hits=(hit,) * weeks,
    )


def single_calendar(weeks: int = 4) -> dict[int, list[list[Match]]]:
    """One match a club a week, a different opponent each week, home and away in turn."""

    calendar: dict[int, list[list[Match]]] = {}
    for index, club in enumerate(CLUBS):
        others = [other for other in CLUBS if other != club]
        calendar[club] = [
            [(others[(index + step) % len(others)], step % 2 == 0)] for step in range(weeks)
        ]
    return calendar


# --- the population -------------------------------------------------------------------


def test_the_locked_season_and_any_other_population_are_refused() -> None:
    assert require_development_seasons(DEVELOPMENT_SEASONS) == DEVELOPMENT_SEASONS
    with pytest.raises(ExperimentConfigurationError, match="locked holdout"):
        require_development_seasons((*DEVELOPMENT_SEASONS, "2025-26"))
    with pytest.raises(ExperimentConfigurationError, match="exactly"):
        require_development_seasons(DEVELOPMENT_SEASONS[:3])


# --- signals --------------------------------------------------------------------------


def test_a_clubs_own_strength_does_not_enter_its_attack_signal() -> None:
    weak = club_signals(rating(), CLUBS)
    strong = club_signals(rating(attack={1: 1.5, 2: 0.2, 3: 0.0, 4: -0.1, 5: -0.4}), CLUBS)
    for opponent in CLUBS[1:]:
        for home in (True, False):
            assert strong[(1, opponent, home)][0] == pytest.approx(weak[(1, opponent, home)][0])


def test_both_signals_average_to_zero_over_opponents_and_venues() -> None:
    signals = club_signals(rating(), CLUBS)
    for club in CLUBS:
        rows = [value for (own, _, _), value in signals.items() if own == club]
        assert len(rows) == 2 * (len(CLUBS) - 1)
        assert sum(attack for attack, _ in rows) == pytest.approx(0.0, abs=1e-12)
        assert sum(defence for _, defence in rows) == pytest.approx(0.0, abs=1e-12)


def test_a_weaker_opponent_and_the_own_ground_raise_both_signals() -> None:
    signals = club_signals(rating(), CLUBS)
    assert signals[(3, 5, True)][0] > signals[(3, 1, True)][0]
    assert signals[(3, 5, True)][1] > signals[(3, 1, True)][1]
    assert signals[(3, 5, True)][0] > signals[(3, 5, False)][0]
    assert signals[(3, 5, True)][1] > signals[(3, 5, False)][1]


def test_the_level_rating_leaves_only_the_venue() -> None:
    signals = club_signals(level_rating(rating(), CLUBS), CLUBS)
    at_home = {value for (_, _, home), value in signals.items() if home}
    away = {value for (_, _, home), value in signals.items() if not home}
    assert max(a for a, _ in at_home) - min(a for a, _ in at_home) < 1e-12
    assert min(a for a, _ in at_home) > 0.0 > max(a for a, _ in away)


# --- what a week is worth ----------------------------------------------------------------


def test_the_served_rule_scales_by_match_count_relative_to_the_decision_week() -> None:
    calendar = single_calendar()
    calendar[1] = [[(2, True)], [(3, True), (4, False)], [], [(5, True)]]
    calendar[2] = [[(1, False), (3, True)], [(4, True)], [(5, False)], [(1, True)]]
    calendar[3] = [[], [(1, False)], [(2, True)], [(4, True)]]
    inputs = fold(calendar, forecast=[4.0] * 30)
    values = served_values(inputs)
    row = {club: list(values[inputs.clubs.index(club)]) for club in CLUBS}
    assert row[1] == [4.0, 8.0, 0.0, 4.0]
    assert row[2] == [4.0, 2.0, 2.0, 2.0]
    assert row[3] == [0.0, 4.0, 4.0, 4.0]


def test_the_opponent_arm_keeps_this_weeks_forecast_and_scales_the_later_weeks() -> None:
    slope = dict.fromkeys(POSITIONS, 0.8)
    inputs = fold(single_calendar())
    relative = relative_values(inputs, OPPONENT, slope)
    neutral = neutral_values(inputs, OPPONENT, slope)
    forecast = np.asarray(inputs.forecast)
    assert relative[:, 0] == pytest.approx(forecast)
    assert not np.allclose(neutral[:, 0], forecast)
    # One player's weeks come in the same order on both scales.
    assert (np.argsort(relative, axis=1) == np.argsort(neutral, axis=1)).all()
    assert relative == pytest.approx(neutral / neutral[:, [0]] * forecast[:, None])


def test_a_club_blank_in_the_decision_week_stays_at_zero_in_every_arm() -> None:
    calendar = single_calendar()
    calendar[4] = [[], [(1, True)], [(2, True), (3, False)], [(5, True)]]
    forecast = [0.0 if CLUBS[index % 5] == 4 else 3.0 for index in range(30)]
    inputs = fold(calendar, forecast=forecast)
    slope = dict.fromkeys(POSITIONS, 0.8)
    rows = [index for index, club in enumerate(inputs.clubs) if club == 4]
    for values in (
        served_values(inputs),
        relative_values(inputs, OPPONENT, slope),
        neutral_values(inputs, OPPONENT, slope),
    ):
        assert (values[rows] == 0.0).all()


def test_one_match_is_never_worth_less_than_the_floor() -> None:
    inputs = fold(single_calendar())
    values = neutral_values(inputs, OPPONENT, dict.fromkeys(POSITIONS, 1000.0))
    forecast = np.asarray(inputs.forecast)
    shares = values / forecast[:, None]
    assert shares.min() == pytest.approx(MATCH_MULTIPLIER_FLOOR)


# --- coefficients ---------------------------------------------------------------------


def planted(slope: dict[str, float], season: str, seed: int) -> tuple[FoldInputs, np.ndarray]:
    """A fold whose realized points move with the signal at the planted slopes."""

    inputs = fold(single_calendar(), season=season)
    served = served_values(inputs)
    realized = served.copy()
    for index, (club, position) in enumerate(zip(inputs.clubs, inputs.positions, strict=True)):
        kind = 0 if position in ("MID", "FWD") else 1
        for week in range(4):
            signal = sum(value[kind] for value in inputs.signals[OPPONENT][club][week])
            realized[index, week] += inputs.forecast[index] * slope[position] * signal
    noise = np.random.default_rng(seed).normal(0.0, 1e-6, realized.shape)
    return inputs, realized + noise


def test_the_fit_recovers_planted_slopes_by_position() -> None:
    truth = {"GK": 1.2, "DEF": 0.9, "MID": 0.5, "FWD": -0.3}
    inputs, realized = planted(truth, "2021-22", 1)
    fitted = slopes([regression_sums(inputs, realized, OPPONENT)])
    assert fitted == pytest.approx(truth, abs=1e-3)


def test_a_season_never_enters_its_own_coefficient() -> None:
    plain = {position: 0.5 for position in POSITIONS}
    other = {position: 5.0 for position in POSITIONS}
    sums = []
    for season in DEVELOPMENT_SEASONS:
        inputs, realized = planted(plain if season != "2023-24" else other, season, 3)
        sums.append(regression_sums(inputs, realized, OPPONENT))
    left_out = left_out_slopes(DEVELOPMENT_SEASONS, sums)
    assert left_out["2023-24"] == pytest.approx(plain, abs=1e-3)
    assert all(value > 1.0 for value in left_out["2021-22"].values())


# --- lineups -----------------------------------------------------------------------------


def test_the_eleven_is_the_best_legal_one_and_ties_go_to_the_lower_ids() -> None:
    values = np.asarray([1.0, 9.0] + [5.0] * 5 + [1.0] * 5 + [7.0, 6.0, 2.0])
    lineup = best_lineup(range(15), values, SQUAD_POSITIONS, range(100, 115))
    chosen = [SQUAD_POSITIONS[row] for row in lineup.starters]
    assert [chosen.count(position) for position in POSITIONS] == [1, 5, 2, 3]
    assert lineup.captain == 1
    # The two midfielders of equal value with the lower ids start.
    assert [row for row in lineup.starters if SQUAD_POSITIONS[row] == "MID"] == [7, 8]
    assert set(lineup.starters) | set(lineup.bench) == set(range(15))
    assert len(lineup.bench) == 4


def test_the_opponent_never_chooses_a_player() -> None:
    inputs = fold(single_calendar())
    flipped = replace(
        inputs,
        signals={arm: inputs.signals[VENUE] for arm in (OPPONENT, VENUE)},
    )
    assert fold_lineups(inputs) == fold_lineups(flipped)


def test_the_chips_are_the_captain_the_bench_and_the_free_hit_difference() -> None:
    inputs = fold(single_calendar())
    lineups = fold_lineups(inputs)
    points = np.arange(30 * 4, dtype="float64").reshape(30, 4)
    table = chip_table(lineups, points)
    own, hit = lineups.own[0][2], lineups.free_hit[2]
    assert table[0, 0, 2] == points[own.captain, 2]
    assert table[0, 1, 2] == sum(points[row, 2] for row in own.bench)
    assert table[0, 2, 2] == pytest.approx(
        sum(points[row, 2] for row in hit.starters)
        + points[hit.captain, 2]
        - sum(points[row, 2] for row in own.starters)
        - points[own.captain, 2]
    )


# --- calendars -----------------------------------------------------------------------------


def test_the_calendar_takes_the_largest_sum_over_different_weeks() -> None:
    chips = np.asarray([[9.0, 8.0, 0.0, 0.0], [9.0, 1.0, 0.0, 0.0], [5.0, 0.0, 4.0, 0.0]])
    # Every chip prefers the first week; the sum gives it to the second chip.
    assert best_calendars(chips) == ((1, 0, 2),)
    assert calendar_points(((1, 0, 2),), chips) == 21.0


def test_equal_weeks_tie_over_every_assignment_and_score_their_mean() -> None:
    calendars = best_calendars(np.ones((3, 4)))
    assert len(calendars) == 24
    realized = np.asarray([[0.0, 4.0, 8.0, 12.0], [1.0, 1.0, 1.0, 1.0], [0.0, 0.0, 0.0, 10.0]])
    assert calendar_points(calendars, realized) == pytest.approx(6.0 + 1.0 + 2.5)
    assert best_weeks(np.asarray([2.0, 2.0 - 1e-12, 1.0])) == (0, 1)


def test_a_calendar_needs_a_week_for_each_chip() -> None:
    with pytest.raises(ExperimentExecutionError, match="one week for each chip"):
        best_calendars(np.ones((3, 2)))


def test_the_comparison_scores_ties_as_means_and_states_the_promise() -> None:
    served = np.ones((1, 3, 4))
    arm = np.ones((1, 3, 4))
    arm[0, 0, 3] = 2.0
    realized = np.zeros((1, 3, 4))
    realized[0, 0] = [0.0, 0.0, 0.0, 8.0]
    reading = compare_calendars(served, arm, realized, length=4)
    assert reading.realized_gain == pytest.approx(8.0 - 2.0)
    assert reading.promised_gain == pytest.approx(1.0 - 0.25)
    assert reading.alone == pytest.approx({CHIPS[0]: 6.0, CHIPS[1]: 0.0, CHIPS[2]: 0.0})
    assert reading.changed_calendars == 1.0
    same = compare_calendars(served, served, realized, length=4)
    assert (same.realized_gain, same.promised_gain, same.changed_calendars) == (0.0, 0.0, 0.0)


# --- readings ---------------------------------------------------------------------------------


def test_the_signal_population_is_single_match_windows_of_forecast_players() -> None:
    calendar = single_calendar()
    calendar[2] = [[(1, True)], [(3, True), (4, True)], [(5, True)], [(1, False)]]
    forecast = [1.9 if index < 5 else 3.0 for index in range(30)]
    inputs = fold(calendar, forecast=forecast)
    values = relative_values(inputs, OPPONENT, dict.fromkeys(POSITIONS, 0.5))
    realized = 2.0 * values + 7.0
    cross, square, players = within_player_sums(inputs, values, realized)
    assert players == sum(
        1 for index, club in enumerate(inputs.clubs) if club != 2 and forecast[index] >= 2.0
    )
    assert cross / square == pytest.approx(2.0)


def test_readings_count_positive_seasons_and_bracket_their_mean() -> None:
    seasons = [season for season in DEVELOPMENT_SEASONS for _ in range(6)]
    values = [
        (-1.0 if season == "2021-22" else 1.0) + 0.01 * step for step, season in enumerate(seasons)
    ]
    reading = mean_reading(seasons, values, policy=FEW_DRAWS)
    low, high = reading["interval"]
    assert low <= reading["mean"] <= high
    assert reading["positive_seasons"] == 3
    assert reading["detectable_effect"] > 0.0
    slope = slope_reading(seasons, [(value, 2.0) for value in values], policy=FEW_DRAWS)
    assert slope["slope"] == pytest.approx(sum(values) / (2.0 * len(values)))
    assert slope["positive_seasons"] == 3


@pytest.mark.parametrize(
    ("low", "signal_seasons", "mean", "calendar_seasons", "expected"),
    [
        (0.01, 3, 0.4, 3, (True, True, True)),
        (-0.01, 4, 0.4, 4, (False, True, False)),
        (0.01, 2, 0.4, 4, (False, True, False)),
        (0.01, 4, 0.4, 2, (True, False, False)),
        (0.01, 4, -0.1, 3, (True, False, False)),
    ],
)
def test_the_rule_needs_both_gates(
    low: float,
    signal_seasons: int,
    mean: float,
    calendar_seasons: int,
    expected: tuple[bool, bool, bool],
) -> None:
    result = verdict(
        {"interval": [low, 1.0], "positive_seasons": signal_seasons},
        {"mean": mean, "positive_seasons": calendar_seasons},
    )
    assert tuple(result.values()) == expected


# --- storage ----------------------------------------------------------------------------------


def test_a_fold_survives_its_stored_form() -> None:
    inputs = fold(single_calendar(5))
    stored = json.loads(json.dumps(fold_record(inputs)))
    assert fold_from_record(stored) == inputs


def test_a_fold_refuses_a_squad_outside_its_players_and_a_missing_week() -> None:
    inputs = fold(single_calendar())
    with pytest.raises(ExperimentExecutionError, match="fifteen of the fold's players"):
        replace(inputs, squads=((*range(1, 15), 99),))
    with pytest.raises(ExperimentExecutionError, match="one free hit squad a week"):
        replace(inputs, free_hits=inputs.free_hits[:3])

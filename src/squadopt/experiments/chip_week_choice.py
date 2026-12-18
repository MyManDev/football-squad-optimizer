"""Does the opponent name a better week for a chip than the match count does?

The served forecast of a later gameweek is this week's number scaled by the club's match
count, so in a stretch without a double or a blank every week looks the same and a chip
calendar has no reason to prefer one. This module values the same squad's chips week by week
under arms that differ only in how a week is valued: the served rule, the same rule with the
opponent and the venue relative to the decision week, the same on a neutral scale, and the
venue alone.

The protocol is `docs/research/chip_week_choice_prereg.md` and every rule here is a sentence
there. Two separations carry the design. The opponent never chooses a player: squads, elevens,
captains and free hit squads come from the served forecast in every arm. And a signal is read
against the club's own average over all opponents and both venues, so the club's own strength,
which the forecast already holds, cannot enter twice.

Decision-time inputs (`FoldInputs`) and realized points are handled by separate functions on
purpose, so the inputs can be built and checked without an outcome.

Measurement only. Nothing here moves a default, and the locked 2025-26 season is refused
before a file is opened.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import fmean, pstdev
from typing import Final

import numpy as np
import numpy.typing as npt

from squadopt.evaluation.live_series import detectable_effect
from squadopt.evaluation.promotion import (
    ExperimentConfigurationError,
    ExperimentExecutionError,
    PromotionPolicy,
)
from squadopt.evaluation.statistics import season_aware_moving_block_indices
from squadopt.experiments.team_rating import TeamRating

CHIP_WEEK_CHOICE_CONTRACT_VERSION: Final = "chip_week_choice_v1"
PROTOCOL: Final = "docs/research/chip_week_choice_prereg.md"
DEVELOPMENT_SEASONS: Final = ("2021-22", "2022-23", "2023-24", "2024-25")
HISTORY_SEASON: Final = "2020-21"
LOCKED_HOLDOUT_SEASON: Final = "2025-26"

POSITIONS: Final = ("GK", "DEF", "MID", "FWD")
ATTACKING_POSITIONS: Final = ("MID", "FWD")

SERVED: Final = "served"
OPPONENT: Final = "opponent"
NEUTRAL: Final = "neutral"
VENUE: Final = "venue"
#: The arms that read signals of their own; the neutral arm reads the opponent arm's.
SIGNAL_ARMS: Final = (OPPONENT, VENUE)
#: No single match is worth less than this share of an average one.
MATCH_MULTIPLIER_FLOOR: Final = 0.25

TRIPLE_CAPTAIN: Final = "3xc"
BENCH_BOOST: Final = "bboost"
FREE_HIT: Final = "freehit"
CHIPS: Final = (TRIPLE_CAPTAIN, BENCH_BOOST, FREE_HIT)

FIRST_DECISION_GAMEWEEK: Final = 8
LAST_DECISION_GAMEWEEK: Final = 35
PRIMARY_WEEKS: Final = 4
REPORTED_WEEKS: Final = 5
LAST_GAMEWEEK: Final = 38

PERTURBATION_SIGMA: Final = 0.25
PERTURBATION_SEEDS: Final = tuple(range(1, 11))
SIGNAL_POPULATION_MINIMUM_FORECAST: Final = 2.0
TIE_TOLERANCE: Final = 1e-9

BOOTSTRAP_POLICY: Final = PromotionPolicy(
    min_mean_improvement=0.0,
    confidence_level=0.90,
    bootstrap_resamples=2_000,
    moving_block_length=4,
    deterministic_seed=0,
)
MINIMUM_POSITIVE_SEASONS: Final = 3

FloatArray = npt.NDArray[np.float64]
#: A club's match seen from its own side, as the opponent's code and whether it is at home.
Match = tuple[int, bool]
#: One match's attack and defence signal, each against the club's own average.
Signal = tuple[float, float]


def require_development_seasons(seasons: Sequence[str]) -> tuple[str, ...]:
    """The four seasons of the protocol, or a refusal before any file is opened."""

    requested = tuple(str(season).strip() for season in seasons)
    if LOCKED_HOLDOUT_SEASON in requested:
        raise ExperimentConfigurationError(
            f"{LOCKED_HOLDOUT_SEASON} is the locked holdout and may not be read."
        )
    if requested != DEVELOPMENT_SEASONS:
        raise ExperimentConfigurationError(
            f"The population is exactly {list(DEVELOPMENT_SEASONS)!r}; got {list(requested)!r}."
        )
    return requested


# --- signals ------------------------------------------------------------------


def club_signals(rating: TeamRating, clubs: Sequence[int]) -> dict[tuple[int, int, bool], Signal]:
    """Every club's signal against every opponent at both venues, under one rating.

    Attack is the club's expected goals over its own average, minus one; its own attack
    parameter divides out. Defence is its clean sheet probability minus its own average.
    """

    listed = sorted({int(club) for club in clubs})
    if len(listed) < 2:
        raise ExperimentConfigurationError("A signal needs at least two clubs.")
    signals: dict[tuple[int, int, bool], Signal] = {}
    for club in listed:
        rates: dict[Match, float] = {}
        sheets: dict[Match, float] = {}
        for opponent in listed:
            if opponent == club:
                continue
            for is_home in (True, False):
                home, away = (
                    rating.expected_goals(club, opponent)
                    if is_home
                    else rating.expected_goals(opponent, club)
                )
                rates[(opponent, is_home)] = home if is_home else away
                sheets[(opponent, is_home)] = rating.clean_sheet_probability(
                    club, opponent, is_home=is_home
                )
        mean_rate = fmean(rates.values())
        mean_sheet = fmean(sheets.values())
        for (opponent, is_home), rate in rates.items():
            signals[(club, opponent, is_home)] = (
                rate / mean_rate - 1.0,
                sheets[(opponent, is_home)] - mean_sheet,
            )
    return signals


def level_rating(rating: TeamRating, clubs: Sequence[int]) -> TeamRating:
    """The rating with every club at the clubs' mean, which leaves the venue alone."""

    listed = sorted({int(club) for club in clubs})
    attack = fmean(rating.attack_of(club) for club in listed)
    defence = fmean(rating.defence_of(club) for club in listed)
    return replace(
        rating,
        attack={club: attack for club in listed},
        defence={club: defence for club in listed},
    )


# --- one fold's decision-time inputs ------------------------------------------


@dataclass(frozen=True, slots=True)
class FoldInputs:
    """Everything one decision needs, with no realized point in it.

    ``signals`` holds, per arm and club, one tuple of match signals for each week of
    ``weeks``; a blank week holds an empty tuple. ``free_hits`` holds one squad a week.
    """

    season: str
    gameweek: int
    weeks: tuple[int, ...]
    player_ids: tuple[int, ...]
    positions: tuple[str, ...]
    clubs: tuple[int, ...]
    forecast: tuple[float, ...]
    match_counts: Mapping[int, tuple[int, ...]]
    signals: Mapping[str, Mapping[int, tuple[tuple[Signal, ...], ...]]]
    squads: tuple[tuple[int, ...], ...]
    free_hits: tuple[tuple[int, ...], ...]

    def __post_init__(self) -> None:
        size = len(self.player_ids)
        if size == 0 or len(set(self.player_ids)) != size:
            raise ExperimentExecutionError("A fold lists each of its players once.")
        if not len(self.positions) == len(self.clubs) == len(self.forecast) == size:
            raise ExperimentExecutionError("A fold's player columns differ in length.")
        if list(self.player_ids) != sorted(self.player_ids):
            raise ExperimentExecutionError("A fold's players are in player id order.")
        if self.weeks != tuple(range(self.gameweek, self.gameweek + len(self.weeks))):
            raise ExperimentExecutionError("A fold's weeks run on from its decision gameweek.")
        if len(self.free_hits) != len(self.weeks):
            raise ExperimentExecutionError("A fold holds one free hit squad a week.")
        known = set(self.player_ids)
        for squad in (*self.squads, *self.free_hits):
            if len(set(squad)) != 15 or not set(squad) <= known:
                raise ExperimentExecutionError("A squad is fifteen of the fold's players.")
        for club in set(self.clubs):
            if len(self.match_counts.get(club, ())) != len(self.weeks):
                raise ExperimentExecutionError(f"Club {club} has no match count for every week.")

    @property
    def fold_id(self) -> str:
        return f"{self.season}-gw{self.gameweek:02d}"

    def window(self, length: int) -> int | None:
        """The number of weeks of a window of ``length``, or None when the season ends first."""

        return length if len(self.weeks) >= length else None

    def every_club_once(self, length: int) -> bool:
        """Whether every club has exactly one match in each of the window's weeks."""

        return all(count == 1 for row in self.match_counts.values() for count in row[:length])


def _divisor(fold: FoldInputs) -> FloatArray:
    return np.asarray([max(fold.match_counts[club][0], 1) for club in fold.clubs], dtype="float64")


def served_values(fold: FoldInputs) -> FloatArray:
    """The served rule: the forecast times the week's matches over the decision week's."""

    counts = np.asarray([fold.match_counts[club] for club in fold.clubs], dtype="float64")
    forecast = np.asarray(fold.forecast, dtype="float64")
    return np.asarray(forecast[:, None] * counts / _divisor(fold)[:, None], dtype="float64")


def _kind(position: str) -> int:
    return 0 if position in ATTACKING_POSITIONS else 1


def signal_regressor(fold: FoldInputs, arm: str) -> FloatArray:
    """The forecast times the week's summed signal, the column a position's slope is fitted on."""

    weeks = len(fold.weeks)
    table = np.zeros((len(fold.player_ids), weeks), dtype="float64")
    rows = fold.signals[arm]
    divisor = _divisor(fold)
    for index, (club, position) in enumerate(zip(fold.clubs, fold.positions, strict=True)):
        kind = _kind(position)
        for week in range(weeks):
            table[index, week] = sum(signal[kind] for signal in rows[club][week])
    forecast = np.asarray(fold.forecast, dtype="float64")
    return np.asarray(forecast[:, None] * table / divisor[:, None], dtype="float64")


def week_multipliers(fold: FoldInputs, arm: str, coefficients: Mapping[str, float]) -> FloatArray:
    """M(t): the week's summed match multipliers for each player, zero in a blank week."""

    weeks = len(fold.weeks)
    rows = fold.signals[arm]
    table = np.zeros((len(fold.player_ids), weeks), dtype="float64")
    for index, (club, position) in enumerate(zip(fold.clubs, fold.positions, strict=True)):
        kind = _kind(position)
        slope = float(coefficients[position])
        for week in range(weeks):
            table[index, week] = sum(
                max(MATCH_MULTIPLIER_FLOOR, 1.0 + slope * signal[kind])
                for signal in rows[club][week]
            )
    return table


def neutral_values(fold: FoldInputs, arm: str, coefficients: Mapping[str, float]) -> FloatArray:
    """Every week by its own opponent, the decision week included."""

    forecast = np.asarray(fold.forecast, dtype="float64")
    table = week_multipliers(fold, arm, coefficients)
    return np.asarray(forecast[:, None] * table / _divisor(fold)[:, None], dtype="float64")


def relative_values(fold: FoldInputs, arm: str, coefficients: Mapping[str, float]) -> FloatArray:
    """The site's rule: this week's forecast as it stands, later weeks relative to it.

    A club without a match in the decision week has no base to rescale and stays at zero.
    """

    forecast = np.asarray(fold.forecast, dtype="float64")
    table = week_multipliers(fold, arm, coefficients)
    first = table[:, 0]
    plays = first > 0.0
    values = np.zeros_like(table)
    values[plays] = forecast[plays, None] * table[plays] / first[plays, None]
    values[plays, 0] = forecast[plays]
    return values


# --- coefficients -------------------------------------------------------------


Sums = tuple[float, float]


def regression_sums(
    fold: FoldInputs, realized: FloatArray, arm: str, *, length: int = PRIMARY_WEEKS
) -> dict[str, Sums]:
    """Per position, the cross product and the square sum of one fold's regression rows."""

    if realized.shape != (len(fold.player_ids), len(fold.weeks)):
        raise ExperimentExecutionError("Realized points must cover the fold's players and weeks.")
    regressor = signal_regressor(fold, arm)[:, :length]
    residual = (realized - served_values(fold))[:, :length]
    positions = np.asarray(fold.positions)
    sums: dict[str, Sums] = {}
    for position in POSITIONS:
        mask = positions == position
        column = regressor[mask]
        sums[position] = (
            float(np.sum(column * residual[mask])),
            float(np.sum(column * column)),
        )
    return sums


def slopes(sums: Sequence[Mapping[str, Sums]]) -> dict[str, float]:
    """The pooled least squares slope through the origin of each position."""

    result: dict[str, float] = {}
    for position in POSITIONS:
        cross = math.fsum(row[position][0] for row in sums)
        square = math.fsum(row[position][1] for row in sums)
        result[position] = cross / square if square > 0.0 else 0.0
    return result


def left_out_slopes(
    seasons: Sequence[str], sums: Sequence[Mapping[str, Sums]]
) -> dict[str, dict[str, float]]:
    """Each season's coefficients, fitted on the folds of every other season only."""

    if len(seasons) != len(sums):
        raise ExperimentExecutionError("Every fold's sums carry its season.")
    return {
        season: slopes([row for label, row in zip(seasons, sums, strict=True) if label != season])
        for season in sorted(set(seasons))
    }


# --- lineups and chips ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Lineup:
    """One squad in one week: row numbers of the starters, the captain and the bench."""

    starters: tuple[int, ...]
    captain: int
    bench: tuple[int, ...]


FORMATIONS: Final = tuple(
    (defenders, midfielders, forwards)
    for defenders in range(3, 6)
    for midfielders in range(2, 6)
    for forwards in range(1, 4)
    if defenders + midfielders + forwards == 10
)


def best_lineup(
    rows: Sequence[int], values: FloatArray, positions: Sequence[str], player_ids: Sequence[int]
) -> Lineup:
    """The legal eleven with the largest value; a tie goes to the lower player ids."""

    ranked = {
        position: sorted(
            (row for row in rows if positions[row] == position),
            key=lambda row: (-float(values[row]), player_ids[row]),
        )
        for position in POSITIONS
    }
    if [len(ranked[position]) for position in POSITIONS] != [2, 5, 5, 3]:
        raise ExperimentExecutionError("A squad is two, five, five and three by position.")
    best: tuple[float, tuple[int, ...], tuple[int, ...]] | None = None
    for defenders, midfielders, forwards in FORMATIONS:
        starters = (
            ranked["GK"][0],
            *ranked["DEF"][:defenders],
            *ranked["MID"][:midfielders],
            *ranked["FWD"][:forwards],
        )
        total = math.fsum(float(values[row]) for row in starters)
        identity = tuple(sorted(player_ids[row] for row in starters))
        if best is None or (-total, identity) < (-best[0], best[1]):
            best = (total, identity, starters)
    assert best is not None
    chosen = best[2]
    captain = min(chosen, key=lambda row: (-float(values[row]), player_ids[row]))
    return Lineup(
        starters=tuple(sorted(chosen)),
        captain=captain,
        bench=tuple(sorted(row for row in rows if row not in chosen)),
    )


@dataclass(frozen=True, slots=True)
class FoldLineups:
    """Per squad and week the own lineup, and per week the free hit squad's."""

    own: tuple[tuple[Lineup, ...], ...]
    free_hit: tuple[Lineup, ...]


def fold_lineups(fold: FoldInputs) -> FoldLineups:
    """Every eleven, captain and bench, from the served values in every arm."""

    served = served_values(fold)
    row_of = {player: row for row, player in enumerate(fold.player_ids)}
    weeks = range(len(fold.weeks))

    def lineup(squad: Sequence[int], week: int) -> Lineup:
        return best_lineup(
            [row_of[player] for player in squad],
            served[:, week],
            fold.positions,
            fold.player_ids,
        )

    return FoldLineups(
        own=tuple(tuple(lineup(squad, week) for week in weeks) for squad in fold.squads),
        free_hit=tuple(lineup(fold.free_hits[week], week) for week in weeks),
    )


def _eleven_points(lineup: Lineup, points: FloatArray) -> float:
    return float(points[list(lineup.starters)].sum() + points[lineup.captain])


def chip_table(lineups: FoldLineups, points: FloatArray) -> FloatArray:
    """Squads by chips by weeks: what each chip is worth in each week under ``points``.

    ``points`` is a players by weeks table: an arm's values, or the realized points.
    """

    weeks = len(lineups.free_hit)
    table = np.zeros((len(lineups.own), len(CHIPS), weeks), dtype="float64")
    for week in range(weeks):
        column = points[:, week]
        replacement = _eleven_points(lineups.free_hit[week], column)
        for squad, rows in enumerate(lineups.own):
            own = rows[week]
            table[squad, 0, week] = float(column[own.captain])
            table[squad, 1, week] = float(column[list(own.bench)].sum())
            table[squad, 2, week] = replacement - _eleven_points(own, column)
    return table


# --- calendars ------------------------------------------------------------------


def best_calendars(chips: FloatArray) -> tuple[tuple[int, ...], ...]:
    """Every assignment of the chips to different weeks within the tolerance of the best sum.

    ``chips`` is a chips by weeks table. The week numbers are offsets into the window.
    """

    count, weeks = chips.shape
    if weeks < count:
        raise ExperimentExecutionError("A calendar needs at least one week for each chip.")
    scored = [
        (math.fsum(float(chips[chip, week]) for chip, week in enumerate(order)), order)
        for order in itertools.permutations(range(weeks), count)
    ]
    top = max(total for total, _ in scored)
    return tuple(order for total, order in scored if total >= top - TIE_TOLERANCE)


def calendar_points(calendars: Sequence[Sequence[int]], points: FloatArray) -> float:
    """The mean, over tied calendars, of what the chips bring in their weeks."""

    return fmean(
        math.fsum(float(points[chip, week]) for chip, week in enumerate(order))
        for order in calendars
    )


def best_weeks(values: FloatArray) -> tuple[int, ...]:
    """The weeks within the tolerance of one chip's best value."""

    top = float(values.max())
    return tuple(week for week in range(len(values)) if float(values[week]) >= top - TIE_TOLERANCE)


@dataclass(frozen=True, slots=True)
class CalendarReading:
    """One fold and arm against the served calendar, averaged over the fold's squads."""

    realized_gain: float
    promised_gain: float
    alone: Mapping[str, float]
    changed_calendars: float


def compare_calendars(
    served: FloatArray, arm: FloatArray, realized: FloatArray, *, length: int
) -> CalendarReading:
    """The arm's calendar minus the served one on realized points, and what the arm promised.

    All three tables are squads by chips by weeks. A tie is scored as the mean over it in
    both calendars.
    """

    gains: list[float] = []
    promises: list[float] = []
    changed: list[float] = []
    alone: dict[str, list[float]] = {chip: [] for chip in CHIPS}
    for squad in range(served.shape[0]):
        base = served[squad, :, :length]
        candidate = arm[squad, :, :length]
        outcome = realized[squad, :, :length]
        base_calendars = best_calendars(base)
        arm_calendars = best_calendars(candidate)
        gains.append(
            calendar_points(arm_calendars, outcome) - calendar_points(base_calendars, outcome)
        )
        promises.append(
            calendar_points(arm_calendars, candidate) - calendar_points(base_calendars, candidate)
        )
        changed.append(0.0 if set(arm_calendars) == set(base_calendars) else 1.0)
        for index, chip in enumerate(CHIPS):
            alone[chip].append(
                fmean(float(outcome[index, week]) for week in best_weeks(candidate[index]))
                - fmean(float(outcome[index, week]) for week in best_weeks(base[index]))
            )
    return CalendarReading(
        realized_gain=fmean(gains),
        promised_gain=fmean(promises),
        alone={chip: fmean(values) for chip, values in alone.items()},
        changed_calendars=fmean(changed),
    )


# --- readings ---------------------------------------------------------------------


def within_player_sums(
    fold: FoldInputs, values: FloatArray, realized: FloatArray, *, length: int = PRIMARY_WEEKS
) -> tuple[float, float, int]:
    """One fold's cross product, square sum and player count for the signal reading.

    The population is every player forecast at least two points whose club has exactly one
    match in each of the window's weeks. Both columns are read from their own mean over the
    player's window.
    """

    once = np.asarray(
        [all(count == 1 for count in fold.match_counts[club][:length]) for club in fold.clubs],
        dtype="bool",
    )
    strong = np.asarray(fold.forecast, dtype="float64") >= SIGNAL_POPULATION_MINIMUM_FORECAST
    mask = once & strong
    if not bool(mask.any()):
        return 0.0, 0.0, 0
    left = values[mask][:, :length]
    right = realized[mask][:, :length]
    left = left - left.mean(axis=1, keepdims=True)
    right = right - right.mean(axis=1, keepdims=True)
    return float(np.sum(left * right)), float(np.sum(left * left)), int(mask.sum())


def _quantile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(values)
    place = (len(ordered) - 1) * probability
    lower = int(place)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (place - lower) * (ordered[upper] - ordered[lower])


def _draws(seasons: Sequence[str], policy: PromotionPolicy) -> list[tuple[int, ...]]:
    return list(
        season_aware_moving_block_indices(
            list(seasons), policy=policy, candidate_id=CHIP_WEEK_CHOICE_CONTRACT_VERSION
        )
    )


def mean_reading(
    seasons: Sequence[str],
    values: Sequence[float],
    *,
    policy: PromotionPolicy = BOOTSTRAP_POLICY,
) -> dict[str, object]:
    """A fold mean with its block interval, its season means and its detectable effect.

    The detectable effect is the index's definition read at the bootstrap's own standard
    error, so the overlap of neighbouring windows is in it.
    """

    if not values or len(values) != len(seasons):
        raise ExperimentExecutionError("A reading needs one value for every fold.")
    means = [fmean(values[index] for index in draw) for draw in _draws(seasons, policy)]
    tail = (1.0 - policy.confidence_level) / 2.0
    by_season = {
        season: fmean(
            value for label, value in zip(seasons, values, strict=True) if label == season
        )
        for season in sorted(set(seasons))
    }
    return {
        "folds": len(values),
        "mean": fmean(values),
        "interval": [_quantile(means, tail), _quantile(means, 1.0 - tail)],
        "by_season": by_season,
        "positive_seasons": sum(1 for value in by_season.values() if value > 0.0),
        "detectable_effect": detectable_effect(pstdev(means), 1.0),
    }


def slope_reading(
    seasons: Sequence[str],
    sums: Sequence[tuple[float, float]],
    *,
    policy: PromotionPolicy = BOOTSTRAP_POLICY,
) -> dict[str, object]:
    """A pooled slope, the ratio of sums over folds, with its block interval by fold."""

    if not sums or len(sums) != len(seasons):
        raise ExperimentExecutionError("A slope needs one pair of sums for every fold.")

    def ratio(rows: Sequence[tuple[float, float]]) -> float:
        square = math.fsum(row[1] for row in rows)
        return math.fsum(row[0] for row in rows) / square if square > 0.0 else 0.0

    draws = [ratio([sums[index] for index in draw]) for draw in _draws(seasons, policy)]
    tail = (1.0 - policy.confidence_level) / 2.0
    by_season = {
        season: ratio([row for label, row in zip(seasons, sums, strict=True) if label == season])
        for season in sorted(set(seasons))
    }
    return {
        "folds": len(sums),
        "slope": ratio(sums),
        "interval": [_quantile(draws, tail), _quantile(draws, 1.0 - tail)],
        "by_season": by_season,
        "positive_seasons": sum(1 for value in by_season.values() if value > 0.0),
    }


def _number(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def verdict(signal: Mapping[str, object], calendar: Mapping[str, object]) -> dict[str, object]:
    """The two gates and the rule of the protocol, computed from the two readings."""

    interval = signal["interval"]
    assert isinstance(interval, Sequence)
    signal_passes = (
        _number(interval[0]) > 0.0
        and _number(signal["positive_seasons"]) >= MINIMUM_POSITIVE_SEASONS
    )
    calendar_passes = (
        _number(calendar["mean"]) > 0.0
        and _number(calendar["positive_seasons"]) >= MINIMUM_POSITIVE_SEASONS
    )
    return {
        "g1_signal_passes": signal_passes,
        "g2_calendar_passes": calendar_passes,
        "calendar_may_use_the_opponent": signal_passes and calendar_passes,
    }


# --- storage of the decision-time inputs -------------------------------------------


def fold_record(fold: FoldInputs) -> dict[str, object]:
    """A fold's inputs as plain JSON values."""

    return {
        "season": fold.season,
        "gameweek": fold.gameweek,
        "weeks": list(fold.weeks),
        "player_ids": list(fold.player_ids),
        "positions": list(fold.positions),
        "clubs": list(fold.clubs),
        "forecast": list(fold.forecast),
        "match_counts": {str(club): list(row) for club, row in fold.match_counts.items()},
        "signals": {
            arm: {
                str(club): [[list(signal) for signal in week] for week in weeks]
                for club, weeks in rows.items()
            }
            for arm, rows in fold.signals.items()
        },
        "squads": [list(squad) for squad in fold.squads],
        "free_hits": [list(squad) for squad in fold.free_hits],
    }


def fold_from_record(record: Mapping[str, object]) -> FoldInputs:
    """The inverse of `fold_record`, through the same checks as a new fold."""

    def rows(name: str) -> list[object]:
        value = record[name]
        assert isinstance(value, list)
        return value

    def mapping(value: object) -> dict[str, object]:
        assert isinstance(value, dict)
        return value

    def numbers(value: object) -> list[float]:
        assert isinstance(value, list)
        return [_number(item) for item in value]

    def signal(value: object) -> Signal:
        attack, defence = numbers(value)
        return attack, defence

    def weeks_of(value: object) -> tuple[tuple[Signal, ...], ...]:
        assert isinstance(value, list)
        result: list[tuple[Signal, ...]] = []
        for week in value:
            assert isinstance(week, list)
            result.append(tuple(signal(item) for item in week))
        return tuple(result)

    def squads(name: str) -> tuple[tuple[int, ...], ...]:
        return tuple(tuple(int(player) for player in numbers(squad)) for squad in rows(name))

    return FoldInputs(
        season=str(record["season"]),
        gameweek=int(_number(record["gameweek"])),
        weeks=tuple(int(week) for week in numbers(record["weeks"])),
        player_ids=tuple(int(player) for player in numbers(record["player_ids"])),
        positions=tuple(str(position) for position in rows("positions")),
        clubs=tuple(int(club) for club in numbers(record["clubs"])),
        forecast=tuple(numbers(record["forecast"])),
        match_counts={
            int(club): tuple(int(count) for count in numbers(row))
            for club, row in mapping(record["match_counts"]).items()
        },
        signals={
            arm: {int(club): weeks_of(weeks) for club, weeks in mapping(clubs).items()}
            for arm, clubs in mapping(record["signals"]).items()
        },
        squads=squads("squads"),
        free_hits=squads("free_hits"),
    )

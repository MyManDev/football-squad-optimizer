"""What each club's coming gameweeks are worth to its players, against an average match.

The site's chip calendar compares gameweeks. The forecast of a later week is this week's
number scaled by the club's match count, so between double and blank gameweeks every week
looks the same. This module adds who the opponent is and where the match is played.

For every match a club's expected goals and clean sheet chance, from a rating fitted on this
season's finished results, are set against the club's own average over every opponent at both
venues. The club's own strength cancels there: the forecast already holds it, and counting it
twice is what made the same rating lose points when it chose players. Here it never chooses a
player. It only says which of a club's weeks is better than another.

This week is weighed the same way as the ones after it. The forecast does not know the
opponent, so it stands for an average match of the club's. Scaling the other weeks by this
week's match instead names the same best week for one player, and is wrong in a sum over many:
whoever has a hard match now would look better in every later week. It is the record's neutral
arm. Its calendar won 0.94 points a window against the 0.75 of the relative one, and its slopes
are the ones that were fitted.

The slopes and the floor are the ones ``docs/research/chip_week_choice.md`` measured, on
decisions from gameweek 8 on, so an earlier week publishes nothing and the calendar falls back
to the match count.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from statistics import fmean
from typing import Final

import pandas as pd

from squadopt.application.fixtures_view import FixtureGameweekView, FixturesView
from squadopt.prediction.config import PredictionError
from squadopt.prediction.team_rating import TeamRating, fit_dixon_coles

_LOG: Final = logging.getLogger(__name__)

#: The first gameweek the rule was measured on.
FIRST_GAMEWEEK: Final = 8
#: How far a player's points move with his match, per position: the slope on the club's
#: expected goals over its average for midfielders and forwards, on its clean sheet chance
#: above its average for goalkeepers and defenders. The record's all-seasons column.
MATCH_SLOPES: Final[Mapping[str, float]] = {
    "GK": 0.997989,
    "DEF": 1.643904,
    "MID": 0.31813,
    "FWD": 0.368429,
}
ATTACKING_POSITIONS: Final = ("MID", "FWD")
#: No single match is worth less than this share of an average one.
MATCH_FLOOR: Final = 0.25


def _results(fixtures: FixturesView) -> pd.DataFrame:
    """The season's finished matches, as the rating reads them."""

    return pd.DataFrame(
        [
            {
                "kickoff": pd.Timestamp(match.kickoff_utc),
                "home_club": match.home.team_id,
                "away_club": match.away.team_id,
                "home_goals": match.home_score,
                "away_goals": match.away_score,
            }
            for week in fixtures.gameweeks
            for match in week.fixtures
            if match.finished and match.kickoff_utc is not None and match.home_score is not None
        ],
        columns=["kickoff", "home_club", "away_club", "home_goals", "away_goals"],
    )


def _expected(rating: TeamRating, club: int, opponent: int, *, home: bool) -> tuple[float, float]:
    """A club's expected goals and clean sheet chance in one match."""

    pair = rating.expected_goals(club, opponent) if home else rating.expected_goals(opponent, club)
    return pair[0 if home else 1], rating.clean_sheet_probability(club, opponent, is_home=home)


def _match_worth(position: str, match: tuple[float, float], average: tuple[float, float]) -> float:
    """What one match is worth to a position, where an average match of the club's is one."""

    signal = (
        match[0] / average[0] - 1.0 if position in ATTACKING_POSITIONS else match[1] - average[1]
    )
    return max(MATCH_FLOOR, 1.0 + MATCH_SLOPES[position] * signal)


def club_weeks(fixtures: FixturesView | None, *, gameweek: int) -> dict[str, object] | None:
    """Every club's coming weeks per position, in shares of its forecast; ``None`` without a basis.

    The forecast counts the club's matches this week, so one average match is a share of one
    for a club that plays once now and of a half for one that plays twice. A blank week is zero.
    A club that is blank now has no match in its forecast to share out, so its weeks are in
    shares of one match: what its players' next-match points
    (``next_match_expected_points``) are multiplied by.

    The weeks run to the season's last one: in its second half the calendar keeps a chip for a
    week past the ones it solves, and that week has its opponents too.

    The page compares weeks by match count where this is absent, so a season too young for a
    rating, or a rating that cannot be fitted, leaves it out and never stops a publication.
    """

    if fixtures is None or gameweek < FIRST_GAMEWEEK:
        return None
    weeks = [week for week in fixtures.gameweeks if week.gameweek >= gameweek]
    kickoffs = [
        match.kickoff_utc
        for week in weeks
        if week.gameweek == gameweek
        for match in week.fixtures
        if match.kickoff_utc is not None
    ]
    if not kickoffs:
        return None
    names = {
        side.team_id: side.name
        for week in fixtures.gameweeks
        for match in week.fixtures
        for side in (match.home, match.away)
    }
    try:
        # As of the week's first match, as the rule was measured: two captures of one week
        # between the same results then publish the same shares.
        rating = fit_dixon_coles(_results(fixtures), as_of=pd.Timestamp(min(kickoffs)))
    except PredictionError as error:
        _LOG.warning("No club weeks for gameweek %s: %s", gameweek, error)
        return None
    clubs = {name: _club_shares(rating, club, names, weeks) for club, name in sorted(names.items())}
    if not all(
        math.isfinite(share)
        for shares in clubs.values()
        for values in shares.values()
        for share in values
    ):
        _LOG.warning("No club weeks for gameweek %s: the rating is not finite.", gameweek)
        return None
    return {"gameweeks": [week.gameweek for week in weeks], "clubs": clubs}


def _club_shares(
    rating: TeamRating,
    club: int,
    names: Mapping[int, str],
    weeks: list[FixtureGameweekView],
) -> dict[str, list[float]]:
    """One club's weeks per position, each over the matches its forecast for this week counts.

    Over one match where it counts none: a club blank this week is read from its next match.
    """

    every = [
        _expected(rating, club, opponent, home=home)
        for opponent in names
        if opponent != club
        for home in (True, False)
    ]
    average = (fmean(goals for goals, _ in every), fmean(sheet for _, sheet in every))
    played = [
        [
            _expected(
                rating,
                club,
                (match.away if home else match.home).team_id,
                home=home,
            )
            for match in week.fixtures
            for home in (True, False)
            if (match.home if home else match.away).team_id == club
        ]
        for week in weeks
    ]
    forecast = len(played[0]) or 1
    return {
        position: [
            round(sum(_match_worth(position, match, average) for match in matches) / forecast, 4)
            for matches in played
        ]
        for position in MATCH_SLOPES
    }


__all__ = [
    "FIRST_GAMEWEEK",
    "MATCH_FLOOR",
    "MATCH_SLOPES",
    "club_weeks",
]

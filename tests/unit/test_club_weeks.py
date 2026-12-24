"""What a club's coming weeks are worth, on a small league whose calendar the test states.

Club 1 is the strongest and club 6 the weakest. Seven finished rounds give the rating its
goals; gameweek 8 is the week being decided, 9 to 12 the ones the chip calendar compares it with.
"""

import json
import logging
import shutil
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pandas as pd
import pytest
from tests.unit import test_publication_services as worlds

from squadopt.application import league_publication
from squadopt.application.club_weeks import (
    FIRST_GAMEWEEK,
    MATCH_FLOOR,
    MATCH_SLOPES,
    club_weeks,
)
from squadopt.application.fixtures_view import (
    FixtureGameweekView,
    FixturesView,
    FixtureTeamView,
    FixtureView,
)
from squadopt.experiments.chip_week_choice import (
    MATCH_MULTIPLIER_FLOOR,
    club_signals,
)
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS
from squadopt.prediction.team_rating import fit_dixon_coles

CLUBS = {number: FixtureTeamView(number, f"Club {number}", f"C{number}") for number in range(1, 7)}
ROUNDS = (
    ((1, 6), (2, 5), (3, 4)),
    ((6, 2), (5, 3), (4, 1)),
    ((1, 5), (6, 4), (2, 3)),
    ((3, 1), (4, 2), (5, 6)),
    ((1, 2), (3, 6), (4, 5)),
    ((6, 1), (5, 2), (4, 3)),
    ((2, 6), (3, 5), (1, 4)),
)
#: Gameweek 9 is a double for clubs 2 and 3 and a blank for clubs 4 and 5; 10 blanks club 1.
COMING = (
    ((1, 6), (2, 5), (3, 4)),
    ((6, 2), (2, 3), (3, 1)),
    ((2, 4), (6, 5), (5, 3)),
    ((2, 1), (4, 6), (5, 3)),
    ((6, 1), (3, 2), (5, 4)),
)


def _match(identifier: int, week: int, home: int, away: int, *, played: bool) -> FixtureView:
    """One match; a finished one ends by the gap in strength, a goal better at home."""

    kickoff = pd.Timestamp("2026-08-15T14:00:00Z") + pd.Timedelta(days=7 * (week - 1))
    return FixtureView(
        fixture_id=identifier,
        kickoff_utc=kickoff.isoformat(),
        home=CLUBS[home],
        away=CLUBS[away],
        finished=played,
        home_score=max(2 + (away - home) // 2, 0) if played else None,
        away_score=max(1 + (home - away) // 2, 0) if played else None,
    )


def _calendar() -> FixturesView:
    weeks = []
    for number, matches in enumerate((*ROUNDS, *COMING), start=1):
        weeks.append(
            FixtureGameweekView(
                gameweek=number,
                deadline_utc=f"gameweek {number}",
                fixtures=tuple(
                    _match(10 * number + place, number, home, away, played=number <= len(ROUNDS))
                    for place, (home, away) in enumerate(matches)
                ),
            )
        )
    return FixturesView(
        season="2026-27",
        source_snapshot_id="capture",
        captured_at_utc="2026-10-01T02:00:00Z",
        current_gameweek=8,
        unscheduled_count=0,
        gameweeks=tuple(weeks),
    )


def _shares(document: dict[str, object] | None) -> dict[str, dict[str, list[float]]]:
    assert document is not None
    clubs = document["clubs"]
    assert isinstance(clubs, dict)
    return clubs


def test_every_week_is_weighed_against_an_average_match_this_one_too() -> None:
    document = club_weeks(_calendar(), gameweek=8)
    shares = _shares(document)
    assert document is not None
    # To the last week of the list.
    assert document["gameweeks"] == [8, 9, 10, 11, 12]
    assert set(shares) == {club.name for club in CLUBS.values()}
    assert all(set(club) == set(MATCH_SLOPES) for club in shares.values())
    every = [values for club in shares.values() for values in club.values()]
    assert all(len(values) == 5 for values in every)
    # Club 1 meets the weakest side at home now, its best match of the season, and club 3 away
    # a week later.
    assert all(values[0] > 1.0 and values[0] > values[1] for values in shares["Club 1"].values())
    # Club 5 goes to club 2 now, a harder match than its average one.
    assert all(values[0] < 1.0 for values in shares["Club 5"].values())
    # Club 5 hosts club 3 in 11 and the weaker club 4 in 12.
    assert all(values[4] > values[3] for values in shares["Club 5"].values())


def test_this_week_s_match_says_nothing_about_the_later_ones() -> None:
    """Club 5's later weeks are worth the same whether it plays a hard match now or an easy one."""

    calendar = _calendar()
    week = calendar.gameweeks[7]
    # Club 5 hosts the weakest side now instead of going to club 2.
    easier = (_match(81, 8, 1, 2, played=False), _match(82, 8, 5, 6, played=False))
    other = replace(
        calendar,
        gameweeks=(
            *calendar.gameweeks[:7],
            replace(week, fixtures=(*easier, week.fixtures[2])),
            *calendar.gameweeks[8:],
        ),
    )
    hard, easy = (_shares(club_weeks(one, gameweek=8))["Club 5"] for one in (calendar, other))
    for position in MATCH_SLOPES:
        assert hard[position][0] < easy[position][0]
        assert hard[position][1:] == easy[position][1:]


def test_a_club_that_plays_twice_now_has_a_forecast_of_two_matches() -> None:
    calendar = _calendar()
    once = _shares(club_weeks(calendar, gameweek=8))["Club 2"]
    week = calendar.gameweeks[7]
    double = replace(
        calendar,
        gameweeks=(
            *calendar.gameweeks[:7],
            replace(week, fixtures=(*week.fixtures, _match(89, 8, 6, 2, played=False))),
            *calendar.gameweeks[8:],
        ),
    )
    twice = _shares(club_weeks(double, gameweek=8))["Club 2"]
    for position in MATCH_SLOPES:
        # His later single matches are worth half as much against a forecast of two.
        assert twice[position][2:] == pytest.approx(
            [share / 2 for share in once[position][2:]], abs=1e-4
        )


def test_a_blank_week_is_zero_and_a_double_counts_both_matches() -> None:
    shares = _shares(club_weeks(_calendar(), gameweek=8))
    for position in MATCH_SLOPES:
        assert shares["Club 1"][position][2] == 0.0
        assert shares["Club 4"][position][1] == shares["Club 5"][position][1] == 0.0
        assert shares["Club 2"][position][1] > max(
            shares["Club 2"][position][week] for week in (0, 2, 3, 4)
        )


def test_a_club_without_a_match_now_is_read_in_shares_of_one_match() -> None:
    """Its players' points this week are zero, so its weeks are in shares of one match, what
    their next-match points are multiplied by: the shares a club with one match now has."""

    calendar = _calendar()
    week = calendar.gameweeks[7]
    blank = replace(
        calendar,
        gameweeks=(
            *calendar.gameweeks[:7],
            replace(week, fixtures=week.fixtures[:2]),
            *calendar.gameweeks[8:],
        ),
    )
    idle = _shares(club_weeks(blank, gameweek=8))["Club 3"]
    once = _shares(club_weeks(calendar, gameweek=8))["Club 3"]
    for position in MATCH_SLOPES:
        assert idle[position][0] == 0.0
        assert idle[position][1:] == once[position][1:]
        assert all(share > 0.0 for share in idle[position][1:])


def test_a_club_without_a_match_now_or_later_has_nothing_to_share() -> None:
    """Club 4 is taken out of every week from the one being decided: no match is left to read
    its players from, and every share stays zero. Club 3, whose match now went with it, is read
    from its next one."""

    calendar = _calendar()
    weeks = tuple(
        replace(
            week,
            fixtures=tuple(
                match for match in week.fixtures if CLUBS[4] not in (match.home, match.away)
            ),
        )
        if week.gameweek >= 8
        else week
        for week in calendar.gameweeks
    )
    shares = _shares(club_weeks(replace(calendar, gameweeks=weeks), gameweek=8))
    for position in MATCH_SLOPES:
        assert shares["Club 4"][position] == [0.0] * 5
        assert shares["Club 3"][position][0] == 0.0
        assert all(share > 0.0 for share in shares["Club 3"][position][1:])


def test_the_weeks_are_the_measured_rule_s() -> None:
    """The laboratory's own signals on the same rating, put through the record's slopes."""

    record = json.loads(Path("docs/research/chip_week_choice.json").read_text(encoding="utf-8"))
    assert dict(MATCH_SLOPES) == record["coefficients"]["opponent"]["all_four_seasons"]
    assert MATCH_FLOOR == MATCH_MULTIPLIER_FLOOR
    assert record["verdict"]["calendar_may_use_the_opponent"] is True
    # The arm that weighs the decision week by its opponent too did no worse than the gated one.
    neutral, gated = record["reported"]["neutral_arm"], record["g2_calendar"]
    assert neutral["mean"] >= gated["mean"]
    assert neutral["positive_seasons"] >= 3

    calendar = _calendar()
    played = [match for week in calendar.gameweeks[: len(ROUNDS)] for match in week.fixtures]
    results = pd.DataFrame(
        {
            "kickoff": [pd.Timestamp(match.kickoff_utc) for match in played],
            "home_club": [match.home.team_id for match in played],
            "away_club": [match.away.team_id for match in played],
            "home_goals": [match.home_score for match in played],
            "away_goals": [match.away_score for match in played],
        }
    )
    first = calendar.gameweeks[7].fixtures[0].kickoff_utc
    signals = club_signals(fit_dixon_coles(results, as_of=pd.Timestamp(first)), list(CLUBS))
    shares = _shares(club_weeks(calendar, gameweek=8))
    for club, side in CLUBS.items():
        for position, slope in MATCH_SLOPES.items():
            worth = []
            for week in calendar.gameweeks[7:12]:
                total = 0.0
                for match in week.fixtures:
                    for home in (True, False):
                        own, other = (match.home, match.away) if home else (match.away, match.home)
                        if own.team_id != club:
                            continue
                        signal = signals[(club, other.team_id, home)][
                            0 if position in ("MID", "FWD") else 1
                        ]
                        total += max(MATCH_MULTIPLIER_FLOOR, 1.0 + slope * signal)
                worth.append(total)
            # Every club plays once now, so the forecast counts one match.
            assert shares[side.name][position] == pytest.approx(worth, abs=1e-4)


def test_two_captures_of_one_week_publish_the_same_weeks() -> None:
    calendar = _calendar()
    later = replace(calendar, captured_at_utc="2026-10-02T02:00:00Z")
    assert club_weeks(calendar, gameweek=8) == club_weeks(later, gameweek=8)


def test_no_weeks_are_published_where_the_rule_has_no_basis(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calendar = _calendar()
    assert club_weeks(None, gameweek=8) is None
    assert club_weeks(calendar, gameweek=FIRST_GAMEWEEK - 1) is None
    assert club_weeks(calendar, gameweek=13) is None
    # A season whose results the capture does not carry: a warning, never an error.
    unplayed = replace(
        calendar,
        gameweeks=tuple(
            replace(week, fixtures=tuple(replace(match, finished=False) for match in week.fixtures))
            for week in calendar.gameweeks
        ),
    )
    with caplog.at_level(logging.WARNING):
        assert club_weeks(unplayed, gameweek=8) is None
    assert "No club weeks for gameweek 8" in caplog.text


def test_the_calendar_the_test_states_is_a_possible_one() -> None:
    """Every pair meets at most twice, and no club plays itself."""

    pairs = [frozenset(match) for week in (*ROUNDS, *COMING) for match in week]
    assert all(len(pair) == 2 for pair in pairs)
    assert set(pairs) <= {frozenset(pair) for pair in combinations(CLUBS, 2)}


def test_the_publication_puts_the_weeks_in_both_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worlds, "SUPPORTED_SEASONS", ("2024-25",))
    request = replace(
        worlds.publication_world(tmp_path, complete_chip_calendar=True),
        menu="device",
        training_seasons=("2024-25", "2026-27"),
    )
    asked: list[int] = []
    weeks = {"gameweeks": [2], "clubs": {"Arsenal": {"GK": [1.0]}}}

    def stated(calendar: FixturesView | None, *, gameweek: int) -> dict[str, object]:
        assert calendar is not None and calendar.source_snapshot_id == request.snapshot_id
        asked.append(gameweek)
        return weeks

    def tables() -> list[dict[str, object]]:
        data = request.out_dir / "data"
        paths = (
            data / "device" / request.snapshot_id / "device-plan.json",
            data / "leagues" / str(request.league_id) / "device-plan.json",
        )
        return [json.loads(path.read_bytes())["payload"] for path in paths]

    # The world is in its second gameweek, too young for a rating: the tables say nothing.
    league_publication.publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    plain = tables()
    assert all("club_weeks" not in table for table in plain)

    monkeypatch.setattr(league_publication, "club_weeks", stated)
    shutil.rmtree(request.out_dir)
    league_publication.publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert asked == [2]
    for table, before in zip(tables(), plain, strict=True):
        assert table.pop("club_weeks") == weeks
        assert table == before

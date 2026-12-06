"""A week whose matches are over is scored before the game's check, from the named lineup.

Hand-built payloads, as in ``test_build_scoreboard``. The lineup is the one
``test_scoreboard_diagnostics`` scores: the captain, a midfielder, plays no minutes, the
first outfield player on the bench comes on, and the armband passes to the vice-captain.
A member's own history row is short by exactly that until the game finalises the week,
which is why these readers score the picks instead.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from squadopt.application.capture_entries import early_member_week, early_member_weeks
from squadopt.application.early_results import EARLY_SCORE_ERRORS, official_week_points
from squadopt.data.errors import DataError
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    entry_history_payload,
    entry_picks_payload,
    entry_week_lineup,
    gameweek_is_checked,
    gameweek_is_finalised,
    gameweek_is_over,
    gameweek_matches_are_over,
    live_event_outcomes,
    live_payload,
)

#: Player ``n`` is element ``n + 100`` with code ``n``: two goalkeepers, five defenders,
#: five midfielders, three forwards.
ELEMENT_TYPES = [1] * 2 + [2] * 5 + [3] * 5 + [4] * 3
STARTERS = [1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15]
BENCH = [2, 6, 7, 12]
CAPTAIN, VICE = 8, 9
#: Player 8 plays no minutes and scores nothing; every other player scores his own number.
#: The named eleven is 85 as it stands. With 6 on for 8 and the armband on 9 it is 100.
SHORT, OFFICIAL = 85, 100
EARLY_DEADLINES: Mapping[int, str] = {
    1: "2026-08-21T17:30:00Z",
    2: "2026-08-28T17:30:00Z",
    3: "2026-09-04T17:30:00Z",
    4: "2026-09-12T10:00:00Z",
    5: "2026-09-19T10:00:00Z",
}


def early_payloads(
    *,
    gameweek: int = 2,
    entry_ids: Sequence[int] = (11,),
    deadlines: Mapping[int, str] = EARLY_DEADLINES,
    event_finished: bool = False,
    checked: bool = False,
    matches_over: bool = True,
    automatic_subs: Sequence[Mapping[str, Any]] = (),
    chip: str | None = None,
    cost: int = 4,
    previous_total: int = 60,
    average: float = 55,
    without_picks: Sequence[int] = (),
) -> dict[str, bytes]:
    """One capture of ``gameweek`` with its matches over and every earlier week checked."""

    events = [
        {
            "id": week,
            "deadline_time": deadline,
            "finished": week < gameweek or (week == gameweek and event_finished),
            "data_checked": week < gameweek or (week == gameweek and checked),
            "average_entry_score": 50 if week < gameweek else average if week == gameweek else 0,
            "highest_score": 120 if week < gameweek else None,
        }
        for week, deadline in sorted(deadlines.items())
    ]
    elements = [
        {"id": player + 100, "code": player, "element_type": kind}
        for player, kind in enumerate(ELEMENT_TYPES, start=1)
    ]
    fixtures = [{"event": week, "finished": True} for week in range(1, gameweek)]
    fixtures += [
        {"event": gameweek, "finished": True},
        {"event": gameweek, "finished": matches_over},
        # A match postponed out of its week belongs to no week.
        {"event": None, "finished": False},
    ]
    live = {
        "elements": [
            {
                "id": player + 100,
                "stats": {
                    "minutes": 0 if player == CAPTAIN else 90,
                    "total_points": 0 if player == CAPTAIN else player,
                    "starts": 0 if player == CAPTAIN else 1,
                },
            }
            for player in range(1, 16)
        ]
    }
    payloads = {
        BOOTSTRAP_PAYLOAD: json.dumps({"events": events, "elements": elements}).encode(),
        FIXTURES_PAYLOAD: json.dumps(fixtures).encode(),
        live_payload(gameweek): json.dumps(live).encode(),
    }
    row = {
        "event": gameweek,
        "points": SHORT,
        "total_points": previous_total + SHORT - cost,
        "event_transfers_cost": cost,
    }
    earlier = [
        {
            "event": gameweek - 1,
            "points": 60,
            "total_points": previous_total,
            "event_transfers_cost": 0,
        }
    ]
    for entry_id in entry_ids:
        payloads[entry_history_payload(entry_id)] = json.dumps(
            {"chips": [], "current": [*(earlier if gameweek > 1 else []), row]}
        ).encode()
        if entry_id in without_picks:
            continue
        payloads[entry_picks_payload(entry_id, gameweek)] = json.dumps(
            {
                "active_chip": chip,
                "automatic_subs": list(automatic_subs),
                "entry_history": row,
                "picks": [
                    {
                        "element": player + 100,
                        "position": position,
                        "is_captain": player == CAPTAIN,
                        "is_vice_captain": player == VICE,
                        "multiplier": 2 if player == CAPTAIN else int(position <= 11),
                    }
                    for position, player in enumerate([*STARTERS, *BENCH], start=1)
                ],
            }
        ).encode()
    return payloads


def _lineup(payloads: Mapping[str, bytes], *, entry_id: int = 11, gameweek: int = 2) -> Any:
    return entry_week_lineup(
        payloads[entry_picks_payload(entry_id, gameweek)],
        payloads[BOOTSTRAP_PAYLOAD],
        entry_id=entry_id,
        gameweek=gameweek,
    )


def _outcomes(payloads: Mapping[str, bytes], gameweek: int = 2) -> Any:
    return live_event_outcomes(
        payloads[live_payload(gameweek)], payloads[BOOTSTRAP_PAYLOAD], gameweek=gameweek
    )


# --- when a week is over ---------------------------------------------------------------


def test_a_week_is_over_by_its_fixtures_before_the_game_checks_it() -> None:
    payloads = early_payloads()

    assert gameweek_is_checked(payloads, 1) and gameweek_is_over(payloads, 1)
    assert not gameweek_is_checked(payloads, 2)
    assert not gameweek_is_finalised(payloads, 2)
    assert gameweek_matches_are_over(payloads, 2) and gameweek_is_over(payloads, 2)
    assert not gameweek_is_over(payloads, 3), "no fixture of the week is in the list yet"


def test_a_week_with_a_match_still_to_finish_is_not_over() -> None:
    payloads = early_payloads(matches_over=False)

    assert not gameweek_matches_are_over(payloads, 2) and not gameweek_is_over(payloads, 2)


@pytest.mark.parametrize("fixtures", [None, b"not json", b'[{"event": 2}]'])
def test_a_capture_without_a_readable_fixture_list_waits_for_the_event(
    fixtures: bytes | None,
) -> None:
    payloads = early_payloads()
    if fixtures is None:
        del payloads[FIXTURES_PAYLOAD]
    else:
        payloads[FIXTURES_PAYLOAD] = fixtures

    assert not gameweek_matches_are_over(payloads, 2) and not gameweek_is_over(payloads, 2)
    assert gameweek_is_over(payloads, 1), "the checked week needs no fixture list"


def test_the_event_says_finished_before_it_says_checked() -> None:
    payloads = early_payloads(event_finished=True)

    assert gameweek_is_finalised(payloads, 2) and not gameweek_is_checked(payloads, 2)


# --- the named lineup ------------------------------------------------------------------


def test_the_lineup_is_read_by_code_in_the_games_order_with_its_cost() -> None:
    lineup = _lineup(early_payloads(chip="3xc", cost=8))

    assert lineup.squad == (*STARTERS, *BENCH)
    assert lineup.positions[:2] == ("GK", "DEF") and lineup.positions[-4:] == (
        "GK",
        "DEF",
        "DEF",
        "MID",
    )
    assert (lineup.captain, lineup.vice_captain) == (CAPTAIN, VICE)
    assert lineup.chip == "3xc" and lineup.transfer_cost == 8
    assert lineup.finalised is None


def test_listed_substitutions_mean_the_game_has_finalised_the_entry() -> None:
    substitution = {"entry": 11, "event": 2, "element_out": 108, "element_in": 106}
    lineup = _lineup(early_payloads(automatic_subs=[substitution]))

    assert lineup.finalised is not None
    assert lineup.finalised.points == SHORT and lineup.finalised.total_points == 60 + SHORT - 4
    assert lineup.finalised.transfer_cost == 4


def test_picks_of_another_week_or_of_an_unknown_player_are_refused() -> None:
    payloads = early_payloads()
    picks = json.loads(payloads[entry_picks_payload(11, 2)])
    picks["entry_history"]["event"] = 1
    with pytest.raises(DataError, match="entry_history"):
        entry_week_lineup(
            json.dumps(picks).encode(), payloads[BOOTSTRAP_PAYLOAD], entry_id=11, gameweek=2
        )
    bootstrap = json.loads(payloads[BOOTSTRAP_PAYLOAD])
    bootstrap["elements"] = [row for row in bootstrap["elements"] if row["id"] != 106]
    with pytest.raises(DataError, match="does not offer"):
        entry_week_lineup(
            payloads[entry_picks_payload(11, 2)],
            json.dumps(bootstrap).encode(),
            entry_id=11,
            gameweek=2,
        )


# --- the official score ----------------------------------------------------------------


def test_a_starter_without_minutes_is_replaced_and_the_vice_takes_the_armband() -> None:
    payloads = early_payloads()

    assert official_week_points(_lineup(payloads), _outcomes(payloads)) == OFFICIAL


@pytest.mark.parametrize(
    ("chip", "expected"),
    # The armband once more; all fifteen and the armband; a squad chip changes no score.
    [("3xc", 109), ("bboost", 121), ("wildcard", OFFICIAL), ("freehit", OFFICIAL)],
)
def test_a_chip_scores_as_the_game_scores_it(chip: str, expected: int) -> None:
    payloads = early_payloads(chip=chip)

    assert official_week_points(_lineup(payloads), _outcomes(payloads)) == expected


def test_an_unknown_chip_is_left_for_the_games_own_figure() -> None:
    payloads = early_payloads(chip="manager")

    with pytest.raises(DataError, match="unknown chip"):
        official_week_points(_lineup(payloads), _outcomes(payloads))


# --- a member's week from one capture --------------------------------------------------


def test_a_members_week_includes_the_substitution_and_builds_on_the_checked_total() -> None:
    week = early_member_week(early_payloads(), entry_id=11, gameweek=2)

    assert (week.points, week.transfer_cost) == (OFFICIAL, 4)
    assert week.total_points == 60 + OFFICIAL - 4
    assert week.points > SHORT, "the member's own history row is still short"


def test_a_member_who_joined_this_week_starts_from_nothing() -> None:
    payloads = early_payloads()
    payloads[entry_history_payload(11)] = json.dumps(
        {"chips": [], "current": [{"event": 2, "points": SHORT, "total_points": SHORT}]}
    ).encode()

    assert early_member_week(payloads, entry_id=11, gameweek=2).total_points == OFFICIAL - 4


def test_a_finalised_entry_keeps_the_games_own_figures() -> None:
    substitution = {"entry": 11, "event": 2, "element_out": 108, "element_in": 106}
    week = early_member_week(early_payloads(automatic_subs=[substitution]), entry_id=11, gameweek=2)

    assert week.points == SHORT and week.total_points == 60 + SHORT - 4


def test_no_total_is_carried_from_a_week_the_game_has_not_checked() -> None:
    payloads = early_payloads()
    bootstrap = json.loads(payloads[BOOTSTRAP_PAYLOAD])
    bootstrap["events"][0]["data_checked"] = False
    payloads[BOOTSTRAP_PAYLOAD] = json.dumps(bootstrap).encode()

    with pytest.raises(EARLY_SCORE_ERRORS, match="not checked"):
        early_member_week(payloads, entry_id=11, gameweek=2)


def test_every_member_is_scored_or_the_week_waits(capsys: pytest.CaptureFixture[str]) -> None:
    scored = early_member_weeks(early_payloads(entry_ids=(11, 22)), [11, 22], gameweek=2)
    assert scored is not None and {week.points for week in scored.values()} == {OFFICIAL}

    missing = early_payloads(entry_ids=(11, 22), without_picks=(22,))
    assert early_member_weeks(missing, [11, 22], gameweek=2) is None
    assert "member 22 cannot be scored from picks" in capsys.readouterr().out

    payloads = early_payloads()
    del payloads[live_payload(2)]
    assert early_member_weeks(payloads, [11], gameweek=2) is None
    assert "its live document does not read" in capsys.readouterr().out

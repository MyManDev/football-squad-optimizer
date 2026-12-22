"""The squad a member holds at the next deadline is the one they named, not the week's report.

FPL scores a week with its automatic substitutions applied and reports the picks that way:
a captain who did not play is moved to the bench slot of the substitute who replaced him,
and the vice-captain carries the multiplier. The parser keeps that report as it is (the
week's record must not be rewritten), but the game keeps the member's own selection for the
following week. Before this fix the capture provider handed the reported order on as the held
squad, so a member whose captain had sat out was planned and drawn from an eleven with no
captain in it, and the duel refused them.
"""

import json
from types import SimpleNamespace

import tests.unit.test_source_fpl_live as payload_module

from squadopt.application.capture_entries import CapturePicksProvider
from squadopt.data.member_picks import automatic_substitutions, named_lineup

ENTRY = 11
WEEK = 3
SNAPSHOT = "fpl-live-20260910T190430Z-369360398135"
SQUAD = list(range(101, 116))


def _reported(substitutions: list[tuple[int, int]], *, captain_position: int) -> bytes:
    """The week's picks as the platform reports them after ``substitutions``."""

    document = json.loads(
        payload_module._picks_payload(squad=SQUAD, captain_position=captain_position, bank=5)
    )
    document["automatic_subs"] = [
        {"entry": ENTRY, "event": WEEK, "element_in": element_in, "element_out": element_out}
        for element_in, element_out in substitutions
    ]
    return json.dumps(document).encode("utf-8")


def _provider(picks: bytes) -> CapturePicksProvider:
    bootstrap = json.dumps(
        {"elements": [{"id": element, "code": element + 1000} for element in SQUAD]}
    )
    history = payload_module._history_payload(
        chips=[],
        current=[
            {
                "event": event,
                "points": 50,
                "total_points": 50 * event,
                "event_transfers": 0,
                "event_transfers_cost": 0,
                "points_on_bench": 3,
                "bank": 5,
            }
            for event in range(1, WEEK + 1)
        ],
    )
    payloads = {
        "bootstrap-static.json": bootstrap.encode("utf-8"),
        f"entry-{ENTRY}-picks-gw{WEEK:02d}.json": picks,
        f"entry-{ENTRY}-history.json": history,
    }
    return CapturePicksProvider(SimpleNamespace(payloads=payloads), SNAPSHOT)


def test_one_substitution_is_undone_so_the_benched_captain_starts_again() -> None:
    # The captain named at position 5 (element 105) did not play: the platform reports him in
    # the first bench slot (12), where element 112 stood, and 112 in his place.
    reported = (101, 102, 103, 104, 112, 106, 107, 108, 109, 110, 111, 105, 113, 114, 115)
    assert named_lineup(reported, ((112, 105),)) == tuple(SQUAD)


def test_several_substitutions_are_undone_the_last_applied_first() -> None:
    # 112 came on for 105 (bench slot 12), then 113 for 110 (bench slot 13).
    reported = (101, 102, 103, 104, 112, 106, 107, 108, 109, 113, 111, 105, 110, 114, 115)
    assert named_lineup(reported, ((112, 105), (113, 110))) == tuple(SQUAD)


def test_a_pair_that_does_not_fit_is_left_as_reported() -> None:
    reported = tuple(SQUAD)
    # The substitute is already on the bench and the starter in the eleven: nothing to undo.
    assert named_lineup(reported, ((112, 105),)) == reported
    # A player the squad does not hold.
    assert named_lineup(reported, ((999, 105),)) == reported
    assert named_lineup(reported, ()) == reported


def test_only_this_entrys_well_formed_substitutions_in_this_week_are_read() -> None:
    document = json.loads(_reported([(112, 105)], captain_position=12))
    document["automatic_subs"] += [
        {"entry": ENTRY + 1, "event": WEEK, "element_in": 113, "element_out": 110},
        {"entry": ENTRY, "event": WEEK - 1, "element_in": 113, "element_out": 110},
        {"entry": ENTRY, "event": WEEK, "element_in": "113", "element_out": 110},
        "not a row",
    ]
    picks = json.dumps(document).encode("utf-8")
    assert automatic_substitutions(picks, entry_id=ENTRY, gameweek=WEEK) == ((112, 105),)
    assert automatic_substitutions(b"not json", entry_id=ENTRY, gameweek=WEEK) == ()


def test_the_held_squad_is_the_named_one_with_its_captain_in_the_eleven() -> None:
    # As reported: 105, the captain, benched in slot 12 and 112 in his place.
    reported = [101, 102, 103, 104, 112, 106, 107, 108, 109, 110, 111, 105, 113, 114, 115]
    document = json.loads(
        payload_module._picks_payload(squad=reported, captain_position=12, vice_position=2, bank=5)
    )
    for row in document["picks"]:
        row["multiplier"] = (
            0 if row["is_captain"] else (2 if row["is_vice_captain"] else row["multiplier"])
        )
    document["automatic_subs"] = [
        {"entry": ENTRY, "event": WEEK, "element_in": 112, "element_out": 105}
    ]
    picks = _provider(json.dumps(document).encode("utf-8")).picks(ENTRY, "2026-27", WEEK)
    codes = tuple(element + 1000 for element in SQUAD)
    assert picks.squad == codes
    assert picks.starting_xi == codes[:11]
    assert picks.captain == 105 + 1000
    assert picks.captain in picks.starting_xi
    assert picks.vice_captain == 102 + 1000


def test_a_week_with_no_substitutions_keeps_its_order() -> None:
    picks = _provider(payload_module._picks_payload(squad=SQUAD, bank=5)).picks(
        ENTRY, "2026-27", WEEK
    )
    assert picks.squad == tuple(element + 1000 for element in SQUAD)

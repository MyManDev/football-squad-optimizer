"""The half-time report on a made-up league of finished weeks, and the command that builds it."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from scripts import build_half_time_report as command

from squadopt.application.half_time_report import half_time_report
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    entry_history_payload,
    entry_picks_payload,
    entry_transfers_payload,
    league_standings_payload,
    live_payload,
)

LEAGUE = 77
EXAMPLE = Path(__file__).parents[2] / "web" / "src" / "fixtures" / "half-time.json"
#: Element ids by position. The fifteen every member starts with is 1 to 15; 21 to 24 can be
#: bought. A player is named P and his element id, and his persistent code is 1000 above it.
POSITION = {
    **dict.fromkeys((1, 2, 21), 1),
    **dict.fromkeys((3, 4, 5, 6, 7, 22), 2),
    **dict.fromkeys((8, 9, 10, 11, 12, 23), 3),
    **dict.fromkeys((13, 14, 15, 24), 4),
}
ELEVEN = (1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15)
BENCH = (2, 6, 7, 12)


@dataclass(frozen=True)
class Week:
    """A member's week as named at the deadline. ``subs`` pairs who came on with who went off."""

    eleven: tuple[int, ...] = ELEVEN
    bench: tuple[int, ...] = BENCH
    captain: int = 13
    vice: int = 8
    chip: str | None = None
    cost: int = 0
    subs: tuple[tuple[int, int], ...] = ()
    #: Sold and bought, in the order the moves were made.
    moves: tuple[tuple[int, int], ...] = ()


@dataclass
class World:
    """Each player's points by week, two unless stated, and who did not play."""

    points: dict[tuple[int, int], int] = field(default_factory=dict)
    absent: set[tuple[int, int]] = field(default_factory=set)
    unchecked: set[int] = field(default_factory=set)

    def of(self, player: int, week: int) -> int:
        return 0 if (player, week) in self.absent else self.points.get((player, week), 2)


def swapped(week: Week, out: int, into: int, **changes: Any) -> Week:
    """The same week with one player for another, whom the member has just bought."""

    of = lambda ids: tuple(into if player == out else player for player in ids)  # noqa: E731
    return Week(**{**week.__dict__, "eleven": of(week.eleven), "bench": of(week.bench), **changes})


def _document(value: object) -> bytes:
    return json.dumps(value).encode()


def league(world: World, *members: Sequence[Week], league_id: int = LEAGUE) -> dict[str, bytes]:
    """The payloads of a capture: what the game would answer about these members."""

    weeks = range(1, len(members[0]) + 1)
    payloads = {
        BOOTSTRAP_PAYLOAD: _document(
            {
                "events": [
                    {
                        "id": week,
                        "finished": True,
                        "data_checked": week not in world.unchecked,
                        "deadline_time": f"2026-09-{week:02d}T12:00:00Z",
                    }
                    for week in weeks
                ],
                "elements": [
                    {"id": each, "code": 1000 + each, "web_name": f"P{each}", "element_type": kind}
                    for each, kind in POSITION.items()
                ],
            }
        ),
        league_standings_payload(league_id): _document(
            {
                "league": {"id": league_id, "name": "Test League"},
                "standings": {
                    "has_next": False,
                    "results": [
                        {
                            "entry": entry,
                            "entry_name": f"Team {entry}",
                            "player_name": f"Manager {entry}",
                            "rank": entry,
                        }
                        for entry in range(1, len(members) + 1)
                    ],
                },
            }
        ),
    }
    for week in weeks:
        payloads[live_payload(week)] = _document(
            {
                "elements": [
                    {
                        "id": player,
                        "stats": {
                            "minutes": 0 if (player, week) in world.absent else 90,
                            "starts": 0 if (player, week) in world.absent else 1,
                            "total_points": world.of(player, week),
                        },
                    }
                    for player in POSITION
                ]
            }
        )
    for entry, season in enumerate(members, start=1):
        total, history, transfers = 0, [], []
        for number, week in enumerate(season, start=1):
            order, armband = [*week.eleven, *week.bench], week.captain
            if (week.captain, number) in world.absent:
                armband = week.vice
            for on, off in week.subs:
                into, out = order.index(on), order.index(off)
                order[into], order[out] = order[out], order[into]
            times = {
                player: int(place < 11 or week.chip == "bboost")
                for place, player in enumerate(order)
            }
            times[armband] = 3 if week.chip == "3xc" else 2
            score = sum(world.of(player, number) * count for player, count in times.items())
            total += score - week.cost
            facts = {
                "event": number,
                "points": score,
                "total_points": total,
                "event_transfers_cost": week.cost,
            }
            history.append(facts)
            payloads[entry_picks_payload(entry, number)] = _document(
                {
                    "active_chip": week.chip,
                    "automatic_subs": [
                        {"entry": entry, "event": number, "element_in": on, "element_out": off}
                        for on, off in week.subs
                    ],
                    "entry_history": facts,
                    "picks": [
                        {
                            "element": player,
                            "position": place,
                            "multiplier": times[player],
                            "is_captain": player == week.captain,
                            "is_vice_captain": player == week.vice,
                        }
                        for place, player in enumerate(order, start=1)
                    ],
                }
            )
            transfers += [
                {
                    "entry": entry,
                    "event": number,
                    "element_out": sold,
                    "element_out_cost": 50,
                    "element_in": bought,
                    "element_in_cost": 50,
                    "time": f"2026-09-{number:02d}T10:{minute:02d}:00Z",
                }
                for minute, (sold, bought) in enumerate(week.moves)
            ]
        payloads[entry_history_payload(entry)] = _document({"current": history, "chips": []})
        payloads[entry_transfers_payload(entry)] = _document(transfers)
    return payloads


def report(world: World, *members: Sequence[Week]) -> dict[str, Any]:
    document = half_time_report(
        league(world, *members),
        league_id=LEAGUE,
        season="2026-27",
        last_gameweek=len(members[0]),
        generated_at_utc="2027-01-04T08:00:00Z",
    )
    assert document["contract_version"] == "provisional_league_ui_v1"
    payload = document["payload"]
    assert isinstance(payload, dict)
    assert payload["contract_version"] == "half_time_report_v1"
    assert (payload["season"], payload["league_id"]) == ("2026-27", LEAGUE)
    return payload


def member(payload: Mapping[str, Any], entry: int) -> dict[str, Any]:
    (found,) = [each for each in payload["members"] if each["entry_id"] == entry]
    return dict(found)


def award(payload: Mapping[str, Any], name: str) -> list[dict[str, Any]] | None:
    return next((each["holders"] for each in payload["awards"] if each["award"] == name), None)


PLAIN = (Week(),) * 4


def test_the_road_and_the_weeks_are_read_from_the_net_points() -> None:
    # Player 13 is the first member's captain and nobody else's; 9 is the second's.
    world = World(points={(13, 1): 10, (9, 2): 12, (9, 3): 12})
    first = PLAIN
    second = tuple(Week(captain=9) for _ in range(4))
    third = (Week(), Week(cost=8), Week(), Week())
    payload = report(world, first, second, third)

    assert payload["league_name"] == "Test League"
    assert payload["gameweeks"] == [1, 2, 3, 4]
    # Eleven at two points and the armband: 24 a week, and more where somebody scored.
    assert member(payload, 1)["points"] == [40, 34, 34, 24]
    assert member(payload, 2)["points"] == [32, 44, 44, 24]
    assert member(payload, 3)["points"] == [40, 26, 34, 24]
    assert member(payload, 1)["places"] == [1, 2, 2, 2]
    assert member(payload, 2)["places"] == [3, 1, 1, 1]
    assert member(payload, 3)["places"] == [1, 3, 3, 3]
    assert [each["entry_id"] for each in payload["members"]] == [2, 1, 3]
    assert member(payload, 2)["total_points"] == 144
    # The earlier of two equal weeks; the transfers' cost is part of a week.
    assert member(payload, 2)["best_week"] == {
        "gameweek": 2,
        "points": 44,
        "place": 1,
        "over_average": 9,
    }
    assert member(payload, 3)["worst_week"]["gameweek"] == 4


def test_the_captain_is_the_one_who_counted() -> None:
    world = World(points={(13, 1): 12, (8, 2): 5, (13, 4): 4}, absent={(13, 2)})
    season = (Week(), Week(subs=((12, 13),)), Week(), Week(chip="3xc"))
    captain = member(report(world, season, PLAIN[:1] + season[1:]), 1)["captain"]
    # Twice 12, twice the vice's 5 while the captain was out, twice 2, and three times 4.
    assert captain["points"] == 24 + 10 + 4 + 12
    assert captain["best"] == {"points": 24, "gameweek": 1, "name": "P13"}
    assert captain["big_weeks"] == 1


def test_the_bench_is_what_did_not_count() -> None:
    world = World(points={(6, 1): 9, (12, 2): 7, (6, 3): 6, (7, 3): 8}, absent={(5, 2)})
    # In the second week one of the bench came on; in the third all four counted.
    season = (Week(), Week(subs=((6, 5),)), Week(chip="bboost"), Week())
    bench = member(report(world, season, PLAIN), 1)["bench"]
    assert bench["points"] == (2 + 9 + 2 + 2) + (2 + 0 + 2 + 7) + 0 + 4 * 2
    assert bench["most"] == {"gameweek": 1, "points": 15}
    assert bench["place"] == 1


def test_a_chip_brings_what_the_week_would_have_lacked() -> None:
    # Player 5 stays at home in the first week, and 6 would have come on for him anyway.
    world = World(points={(6, 1): 9, (7, 1): 4, (13, 2): 11, (24, 3): 15}, absent={(5, 1)})
    once = swapped(Week(chip="freehit", captain=24), 13, 24)
    season = (Week(chip="bboost"), Week(chip="3xc"), once, Week(chip="wildcard"))
    chips = member(report(world, season, PLAIN), 1)["chips"]
    assert [(chip["name"], chip["gameweek"]) for chip in chips] == [
        ("bboost", 1),
        ("3xc", 2),
        ("freehit", 3),
        ("wildcard", 4),
    ]
    # Without the Boost 6 scores all the same; 2, 7 and 12 are what it added.
    assert chips[0]["points"] == 2 + 4 + 2
    assert chips[1]["points"] == 11
    # Against the fifteen of the week before: 24 for 13, the armband with him.
    assert chips[2]["points"] == 2 * 15 - 2 * 2
    assert chips[3]["points"] is None


def test_a_transfer_is_counted_while_the_new_player_stays() -> None:
    world = World(points={(22, 2): 8, (3, 2): 1, (22, 3): 5, (22, 4): 20, (23, 4): 1})
    bought = swapped(Week(), 3, 22)
    season = (
        Week(),
        swapped(Week(), 3, 22, moves=((3, 22),)),
        bought,
        # 22 leaves again, and 9 goes by way of 12's old place: two moves, one change.
        swapped(swapped(bought, 22, 3), 9, 23, moves=((22, 3), (9, 21), (21, 23))),
    )
    rows = member(report(world, season, PLAIN), 1)["transfers"]
    assert rows["count"] == 3
    assert rows["best"] == {
        "gameweek": 2,
        "sold": "P3",
        "bought": "P22",
        "points": (8 - 1) + (5 - 2),
        "weeks": 2,
    }
    # Selling 22 before his best week is the costly one.
    assert (rows["worst"]["sold"], rows["worst"]["bought"]) == ("P22", "P3")
    assert rows["worst"]["points"] == 2 - 20


def test_a_rebuilt_squad_holds_no_transfer_and_a_free_hit_interrupts_none() -> None:
    world = World(points={(24, 2): 3, (24, 3): 50, (24, 4): 6})
    kept = swapped(Week(captain=14), 13, 24)
    season = (
        Week(captain=14),
        swapped(Week(captain=14), 13, 24, moves=((13, 24),)),
        # The Free Hit plays the first fifteen for a week; 24 is still the member's.
        Week(captain=14, chip="freehit", moves=((24, 13),)),
        kept,
    )
    rows = member(report(world, season, PLAIN), 1)["transfers"]
    assert rows["count"] == 1
    assert (rows["best"]["points"], rows["best"]["weeks"]) == ((3 - 2) + (6 - 2), 2)

    rebuilt = (Week(), swapped(Week(), 3, 22, chip="wildcard", moves=((3, 22),)))
    none = member(report(World(), rebuilt, PLAIN[:2]), 1)["transfers"]
    assert none == {"count": 0, "best": None, "worst": None}


def test_the_awards_go_to_everyone_who_shares_them() -> None:
    world = World(points={(13, 1): 10, (9, 2): 12, (3, 2): 6, (6, 1): 5})
    climbs = (Week(captain=8), Week(captain=9), Week(), Week())
    sells = (Week(), swapped(Week(), 3, 22, moves=((3, 22),)), *(swapped(Week(), 3, 22),) * 2)
    payload = report(world, PLAIN, climbs, sells)
    assert award(payload, "week") == [{"entry_id": 2, "points": 48, "gameweek": 2}]
    assert [each["entry_id"] for each in award(payload, "captain") or []] == [2]
    assert award(payload, "climb") == [{"entry_id": 2, "from": 3, "to": 1}]
    assert award(payload, "fall") == [{"entry_id": 3, "from": 1, "to": 3}]
    assert award(payload, "worst_transfer") == [
        {
            "entry_id": 3,
            "gameweek": 2,
            "sold": "P3",
            "bought": "P22",
            "points": -4,
            "weeks": 3,
        }
    ]
    # All three left the same four on the bench.
    assert [each["entry_id"] for each in award(payload, "bench") or []] == [2, 1, 3]
    assert {each["points"] for each in award(payload, "bench") or []} == {5 + 3 * 2 + 3 * 8}


def test_an_award_nobody_earned_is_left_out() -> None:
    payload = report(World(), PLAIN, PLAIN)
    for name in ("climb", "fall", "best_transfer", "worst_transfer"):
        assert award(payload, name) is None


def test_a_week_that_can_still_change_is_refused() -> None:
    with pytest.raises(DataError, match=r"\[3\]"):
        report(World(unchecked={3}), PLAIN)


def test_picks_that_do_not_add_up_are_refused() -> None:
    payloads = league(World(), PLAIN)
    name = entry_picks_payload(1, 2)
    document = json.loads(payloads[name])
    document["picks"][3]["multiplier"] = 0
    payloads[name] = _document(document)
    with pytest.raises(DataError, match="gameweek 2"):
        half_time_report(
            payloads,
            league_id=LEAGUE,
            season="2026-27",
            last_gameweek=4,
            generated_at_utc="2027-01-04T08:00:00Z",
        )


def example() -> dict[str, object]:
    """The league the page's own tests draw: a leader, a climber, a faller and one who never
    touched the squad."""

    world = World(
        points={(13, 1): 13, (9, 2): 16, (22, 2): 9, (22, 3): 11, (6, 4): 8, (8, 3): 10},
        absent={(5, 3)},
    )
    boosted = swapped(Week(captain=9), 3, 22)
    return half_time_report(
        league(
            world,
            (Week(chip="3xc"), Week(captain=9), Week(subs=((6, 5),)), Week(chip="bboost")),
            (Week(), swapped(Week(captain=9), 3, 22, moves=((3, 22),)), boosted, boosted),
            (Week(captain=8), Week(cost=4), Week(chip="freehit"), Week(chip="wildcard")),
            (Week(captain=14),) * 4,
            league_id=352490,
        ),
        league_id=352490,
        season="2026-27",
        last_gameweek=4,
        generated_at_utc="2027-01-04T08:00:00Z",
    )


def test_the_page_draws_this_modules_own_report() -> None:
    """``web/src/fixtures/half-time.json`` is ``example()``. After a change here write it again:
    ``python -c "from tests.unit import test_half_time_report as t; t.write_example()"``."""

    assert json.loads(EXAMPLE.read_text(encoding="utf-8")) == example()


def write_example() -> None:
    text = json.dumps(example(), ensure_ascii=False, indent=2) + "\n"
    EXAMPLE.write_text(text, encoding="utf-8", newline="\n")


def _served(payloads: Mapping[str, bytes]) -> dict[str, bytes]:
    """The same documents by the address the command asks for."""

    served = {
        command.ENDPOINTS[BOOTSTRAP_PAYLOAD]: payloads[BOOTSTRAP_PAYLOAD],
        f"{command.BASE_URL}/leagues-classic/{LEAGUE}/standings/": payloads[
            league_standings_payload(LEAGUE)
        ],
    }
    for week in range(1, 5):
        served[f"{command.BASE_URL}/event/{week}/live/"] = payloads[live_payload(week)]
        for entry in (1, 2):
            served[f"{command.BASE_URL}/entry/{entry}/event/{week}/picks/"] = payloads[
                entry_picks_payload(entry, week)
            ]
    for entry in (1, 2):
        base = f"{command.BASE_URL}/entry/{entry}"
        served[f"{base}/history/"] = payloads[entry_history_payload(entry)]
        served[f"{base}/transfers/"] = payloads[entry_transfers_payload(entry)]
    return served


def test_the_command_keeps_what_it_read_and_builds_from_it(tmp_path: Path) -> None:
    served = _served(league(World(points={(13, 1): 10}), PLAIN, PLAIN))
    asked: list[str] = []

    def fetcher(url: str) -> bytes:
        asked.append(url)
        return served[url]

    out = tmp_path / "half-time.json"
    arguments = ["--league", str(LEAGUE), "--through", "4", "--out", str(out)]
    arguments += ["--snapshot-root", str(tmp_path / "snapshots")]
    now = lambda: "2027-01-04T08:00:00Z"  # noqa: E731
    assert command.main(arguments, fetcher=fetcher, sleeper=lambda _: None, now=now) == 0
    # Every document once.
    assert sorted(asked) == sorted(served)
    first = out.read_bytes()
    assert json.loads(first)["payload"]["gameweeks"] == [1, 2, 3, 4]

    (kept,) = [path.name for path in (tmp_path / "snapshots").iterdir()]
    out.unlink()
    assert command.main([*arguments, "--snapshot", kept], fetcher=fetcher) == 0
    assert out.read_bytes() == first
    assert len(asked) == len(served)


def test_the_command_waits_for_the_games_own_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = _served(league(World(unchecked={4}), PLAIN, PLAIN))
    asked: list[str] = []

    def fetcher(url: str) -> bytes:
        asked.append(url)
        return served[url]

    out = tmp_path / "half-time.json"
    arguments = ["--league", str(LEAGUE), "--through", "4", "--out", str(out)]
    arguments += ["--snapshot-root", str(tmp_path / "snapshots")]
    assert command.main(arguments, fetcher=fetcher, sleeper=lambda _: None) == 1
    assert "[4]" in capsys.readouterr().err
    assert len(asked) == 1
    assert list(tmp_path.iterdir()) == []

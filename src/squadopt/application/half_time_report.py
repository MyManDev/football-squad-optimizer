"""A league's half-time report: each member's first half in a few figures, and the awards.

Every figure comes from what the game keeps of a finished week: a member's season history,
transfers and picks, and each week's player points. Nothing here is a forecast and nothing
reads advice. A week's points are net of what its transfers cost, as the league table counts
them.

The members read it beside the site's own pages, so a figure both show is worked out the same
way: what a chip brought is the week's score less what it would have been without the chip,
by the game's own rules.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from statistics import fmean
from typing import Any, Final

import pandas as pd

from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    POSITION_CODES,
    EntryGameweekPoints,
    EntryTransfer,
    LeagueStanding,
    entry_active_chip,
    entry_history_payload,
    entry_picks_payload,
    entry_squad_from_picks,
    entry_transfers,
    entry_transfers_payload,
    fpl_entry_history_points,
    fpl_league_name,
    fpl_league_standings,
    league_standings_payload,
    live_event_outcomes,
    live_payload,
    scored_gameweeks,
)
from squadopt.evaluation.models import FrozenSquadDecision
from squadopt.evaluation.scoring import score_frozen_squad_decision

CONTRACT_VERSION: Final = "half_time_report_v1"
#: A captain's week is a big one from this many points on, the armband counted.
BIG_CAPTAIN_POINTS: Final = 20

_STARTERS: Final = 11
_WILDCARD: Final = "wildcard"
_FREE_HIT: Final = "freehit"
_BENCH_BOOST: Final = "bboost"


@dataclass(frozen=True, slots=True)
class _Player:
    code: int
    name: str
    position: str


@dataclass(frozen=True, slots=True)
class _Week:
    """One settled week of a member: the fifteen as named, what counted, and the score."""

    named: tuple[int, ...]
    """Player codes, the eleven first and then the bench, before automatic substitutions."""
    captain: int
    vice_captain: int
    chip: str | None
    counted: Mapping[int, int]
    """How many times each of the fifteen counted, the armband and the substitutions in it."""
    score: EntryGameweekPoints

    @property
    def net(self) -> int:
        return self.score.points - (self.score.transfer_cost or 0)


@dataclass(frozen=True, slots=True)
class _Outcome:
    """What every player of the game did in one week."""

    table: pd.DataFrame
    points: Mapping[int, int]


@dataclass(frozen=True, slots=True)
class _Member:
    standing: LeagueStanding
    weeks: Mapping[int, _Week]
    transfers: tuple[EntryTransfer, ...]


def _roster(bootstrap: bytes) -> dict[int, _Player]:
    """Every player of the game by the element id the members' documents name him by."""

    return {
        element["id"]: _Player(
            element["code"], element["web_name"].strip(), POSITION_CODES[element["element_type"]]
        )
        for element in json.loads(bootstrap)["elements"]
        if element["element_type"] in POSITION_CODES
    }


def _week(
    picks: bytes, score: EntryGameweekPoints, roster: Mapping[int, _Player], outcome: _Outcome
) -> _Week:
    squad = entry_squad_from_picks(picks, entry_id=score.entry_id, gameweek=score.gameweek)
    document = json.loads(picks)
    named = list(squad.squad)
    for change in document.get("automatic_subs") or ():
        # A settled document lists a substitute in the place of the starter he came on for.
        on, off = named.index(change["element_in"]), named.index(change["element_out"])
        if on < _STARTERS <= off:
            named[on], named[off] = named[off], named[on]
    counted = {roster[pick["element"]].code: pick["multiplier"] for pick in document["picks"]}
    if sum(outcome.points[code] * times for code, times in counted.items()) != score.points:
        raise DataError(
            f"Entry {score.entry_id}'s picks do not add up to its gameweek {score.gameweek} score."
        )
    return _Week(
        named=tuple(roster[element].code for element in named),
        captain=roster[squad.captain].code,
        vice_captain=roster[squad.vice_captain].code,
        chip=entry_active_chip(picks, entry_id=score.entry_id, gameweek=score.gameweek),
        counted=counted,
        score=score,
    )


def _owned(weeks: Mapping[int, _Week]) -> dict[int, frozenset[int]]:
    """The fifteen a member owns in each week: after a Free Hit the game gives back the last one."""

    owned: dict[int, frozenset[int]] = {}
    for gameweek in sorted(weeks):
        kept = owned.get(gameweek - 1)
        free_hit = weeks[gameweek].chip == _FREE_HIT and kept is not None
        owned[gameweek] = kept if free_hit and kept else frozenset(weeks[gameweek].named)
    return owned


def _transfer_rows(
    member: _Member, roster: Mapping[int, _Player], outcomes: Mapping[int, _Outcome]
) -> list[dict[str, Any]]:
    """What each transfer brought: the points of the player bought less those of the one sold,
    over the weeks the new one stayed.

    The weeks of a Wildcard and of a Free Hit are left out, since they change a squad and not a
    player, and so is a player bought and sold again before the same deadline. A Free Hit's
    week counts for neither side of an earlier transfer.
    """

    weeks, owned = member.weeks, _owned(member.weeks)
    rows: list[dict[str, Any]] = []
    for gameweek in sorted(weeks)[1:]:
        if weeks[gameweek].chip in (_WILDCARD, _FREE_HIT):
            continue
        made: dict[int, int] = {}
        for transfer in member.transfers:
            if transfer.event != gameweek:
                continue
            # Two moves of one place are one change: the first player out, the last one in.
            first = next(
                (out for out, into in made.items() if into == transfer.element_out),
                transfer.element_out,
            )
            made[first] = transfer.element_in
        for out, into in made.items():
            sold, bought = roster[out], roster[into]
            if out == into or bought.code not in owned[gameweek]:
                continue
            stayed: list[int] = []
            for week in range(gameweek, max(weeks) + 1):
                if bought.code not in owned[week]:
                    break
                if weeks[week].chip != _FREE_HIT:
                    stayed.append(week)
            rows.append(
                {
                    "gameweek": gameweek,
                    "sold": sold.name,
                    "bought": bought.name,
                    "points": sum(
                        outcomes[week].points.get(bought.code, 0)
                        - outcomes[week].points.get(sold.code, 0)
                        for week in stayed
                    ),
                    "weeks": len(stayed),
                }
            )
    return rows


def _chip_points(
    member: _Member, gameweek: int, positions: Mapping[int, str], outcome: _Outcome
) -> int | None:
    """What a chip brought, as the site's chip page counts it; a Wildcard has no such number."""

    played = member.weeks[gameweek]
    other = member.weeks.get(gameweek - 1) if played.chip == _FREE_HIT else played
    if played.chip == _WILDCARD or other is None:
        return None
    squad = pd.DataFrame(
        {"player_id": other.named, "position": [positions[code] for code in other.named]}
    )
    without = score_frozen_squad_decision(
        FrozenSquadDecision(
            squad,
            other.named[:_STARTERS],
            other.named[_STARTERS:],
            other.captain,
            other.vice_captain,
        ),
        outcome.table,
    )
    return played.score.points - round(without.total_points)


def _place(value: float, among: Iterable[float]) -> int:
    """A place in a list that has the highest first; equals share the better one."""

    return 1 + sum(other > value for other in among)


def _members(
    payloads: Mapping[str, bytes],
    *,
    league_id: int,
    gameweeks: Sequence[int],
    roster: Mapping[int, _Player],
    outcomes: Mapping[int, _Outcome],
) -> list[_Member]:
    members = []
    standings = payloads[league_standings_payload(league_id)]
    for standing in fpl_league_standings(standings, league_id=league_id):
        entry = standing.entry_id
        scores = fpl_entry_history_points(payloads[entry_history_payload(entry)], entry_id=entry)
        weeks = {
            score.gameweek: _week(
                payloads[entry_picks_payload(entry, score.gameweek)],
                score,
                roster,
                outcomes[score.gameweek],
            )
            for score in scores
            if score.gameweek in gameweeks
        }
        if weeks:
            transfers = entry_transfers(payloads[entry_transfers_payload(entry)], entry_id=entry)
            members.append(_Member(standing, weeks, transfers))
    return members


def _member_view(
    member: _Member,
    members: Sequence[_Member],
    *,
    gameweeks: Sequence[int],
    roster: Mapping[int, _Player],
    outcomes: Mapping[int, _Outcome],
) -> dict[str, Any]:
    weeks = member.weeks
    names = {player.code: player.name for player in roster.values()}
    positions = {player.code: player.position for player in roster.values()}

    def among(gameweek: int, of: Callable[[_Week], int]) -> list[int]:
        return [of(other.weeks[gameweek]) for other in members if gameweek in other.weeks]

    def week_row(gameweek: int) -> dict[str, object]:
        net, league = weeks[gameweek].net, among(gameweek, lambda week: week.net)
        return {
            "gameweek": gameweek,
            "points": net,
            "place": _place(net, league),
            "over_average": round(net - fmean(league)),
        }

    captains = []
    for gameweek, week in weeks.items():
        for code, times in week.counted.items():
            if times > 1:
                captains.append((outcomes[gameweek].points[code] * times, gameweek, names[code]))
    best_captain = max(captains, key=lambda row: (row[0], -row[1]), default=None)
    # Four on a Bench Boost's bench count, so nothing was left on it.
    benched = {
        gameweek: sum(
            outcomes[gameweek].points[code] for code, times in counted.items() if not times
        )
        for gameweek, counted in ((g, w.counted) for g, w in weeks.items())
        if weeks[gameweek].chip != _BENCH_BOOST
    }
    most_benched = max(benched, key=lambda week: (benched[week], -week), default=None)
    transfers = _transfer_rows(member, roster, outcomes)
    last = max(weeks)
    return {
        "entry_id": member.standing.entry_id,
        "team_name": member.standing.entry_name,
        "manager_name": member.standing.player_name,
        "total_points": weeks[last].score.total_points,
        "place": _place(
            weeks[last].score.total_points, among(last, lambda week: week.score.total_points)
        ),
        "places": [
            _place(
                weeks[gameweek].score.total_points,
                among(gameweek, lambda week: week.score.total_points),
            )
            if gameweek in weeks
            else None
            for gameweek in gameweeks
        ],
        "points": [weeks[gameweek].net if gameweek in weeks else None for gameweek in gameweeks],
        "best_week": week_row(max(weeks, key=lambda gameweek: (weeks[gameweek].net, -gameweek))),
        "worst_week": week_row(min(weeks, key=lambda gameweek: (weeks[gameweek].net, gameweek))),
        "captain": {
            "points": sum(points for points, _, _ in captains),
            "big_weeks": sum(points >= BIG_CAPTAIN_POINTS for points, _, _ in captains),
            "best": best_captain
            and {
                "points": best_captain[0],
                "gameweek": best_captain[1],
                "name": best_captain[2],
            },
        },
        "transfers": {
            "count": len(transfers),
            "best": max(transfers, key=lambda row: row["points"], default=None),
            "worst": min(transfers, key=lambda row: row["points"], default=None),
        },
        "bench": {
            "points": sum(benched.values()),
            "most": most_benched and {"gameweek": most_benched, "points": benched[most_benched]},
        },
        "chips": [
            {
                "name": weeks[gameweek].chip,
                "gameweek": gameweek,
                "points": _chip_points(member, gameweek, positions, outcomes[gameweek]),
            }
            for gameweek in sorted(weeks)
            if weeks[gameweek].chip is not None
        ],
    }


def _awards(members: Sequence[Mapping[str, Any]]) -> list[dict[str, object]]:
    """The league's awards, each with everyone who shares it; one nobody earned is left out."""

    def climbed(member: Mapping[str, Any]) -> int:
        places = [place for place in member["places"] if place is not None]
        return int(places[0] - places[-1])

    def of(
        award: str,
        value: Callable[[Mapping[str, Any]], int | None],
        detail: Callable[[Mapping[str, Any]], Mapping[str, object]] = lambda member: {},
    ) -> dict[str, object] | None:
        values = {member["entry_id"]: value(member) for member in members}
        best = max((each for each in values.values() if each is not None), default=None)
        if best is None:
            return None
        holders = [member for member in members if values[member["entry_id"]] == best]
        return {
            "award": award,
            "holders": [{"entry_id": member["entry_id"], **detail(member)} for member in holders],
        }

    def path(member: Mapping[str, Any]) -> Mapping[str, object]:
        places = [place for place in member["places"] if place is not None]
        return {"from": places[0], "to": places[-1]}

    def transfer(member: Mapping[str, Any], which: str) -> int | None:
        row = member["transfers"][which]
        return None if row is None else int(row["points"])

    def lost(member: Mapping[str, Any]) -> int | None:
        points = transfer(member, "worst")
        return None if points is None or points >= 0 else -points

    awards = [
        of(
            "captain",
            lambda member: member["captain"]["points"],
            lambda member: {"points": member["captain"]["points"]},
        ),
        of(
            "week",
            lambda member: member["best_week"]["points"],
            lambda member: {
                "points": member["best_week"]["points"],
                "gameweek": member["best_week"]["gameweek"],
            },
        ),
        of("climb", lambda member: climbed(member) if climbed(member) > 0 else None, path),
        of("fall", lambda member: -climbed(member) if climbed(member) < 0 else None, path),
        of(
            "best_transfer",
            lambda member: transfer(member, "best"),
            lambda member: member["transfers"]["best"],
        ),
        of("worst_transfer", lost, lambda member: member["transfers"]["worst"]),
        of(
            "bench",
            lambda member: member["bench"]["points"],
            lambda member: {"points": member["bench"]["points"]},
        ),
    ]
    return [award for award in awards if award is not None]


def half_time_report(
    payloads: Mapping[str, bytes],
    *,
    league_id: int,
    season: str,
    last_gameweek: int,
    generated_at_utc: str,
) -> dict[str, object]:
    """The report of the gameweeks from the first one to ``last_gameweek``.

    ``payloads`` holds the bootstrap, the league's standings, every week's live document and,
    for each member, the history, the transfers and every played week's picks, under the names
    a capture keeps them by. A week the game has not finished and checked is refused: its
    points can still change, and so could every award.
    """

    bootstrap = payloads[BOOTSTRAP_PAYLOAD]
    gameweeks = list(range(1, last_gameweek + 1))
    unsettled = sorted(set(gameweeks) - scored_gameweeks(bootstrap))
    if not gameweeks or unsettled:
        raise DataError(f"The game has not finished and checked gameweeks {unsettled or 'yet'}.")
    roster = _roster(bootstrap)
    outcomes = {}
    for gameweek in gameweeks:
        table = live_event_outcomes(payloads[live_payload(gameweek)], bootstrap, gameweek=gameweek)
        points = dict(zip(table["player_id"].tolist(), table["total_points"].tolist(), strict=True))
        outcomes[gameweek] = _Outcome(table, points)
    members = _members(
        payloads, league_id=league_id, gameweeks=gameweeks, roster=roster, outcomes=outcomes
    )
    if not members:
        raise DataError(f"League {league_id} has no member who played these gameweeks.")
    views = [
        _member_view(member, members, gameweeks=gameweeks, roster=roster, outcomes=outcomes)
        for member in members
    ]
    for view in views:
        view["captain"]["place"] = _place(
            view["captain"]["points"], [other["captain"]["points"] for other in views]
        )
        # The fewest points left on a bench is the best use of one.
        view["bench"]["place"] = _place(
            -view["bench"]["points"], [-other["bench"]["points"] for other in views]
        )
    views.sort(key=lambda view: (view["place"], view["entry_id"]))
    return {
        "contract_version": LEAGUE_VIEW_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": {
            "contract_version": CONTRACT_VERSION,
            "season": season,
            "league_id": league_id,
            "league_name": fpl_league_name(
                payloads[league_standings_payload(league_id)], league_id=league_id
            ),
            "gameweeks": gameweeks,
            "members": views,
            "awards": _awards(views),
        },
    }


__all__ = ["BIG_CAPTAIN_POINTS", "CONTRACT_VERSION", "half_time_report"]

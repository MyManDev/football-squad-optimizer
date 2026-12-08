"""The season's forecasts beside what the players scored, one document for the page.

``data/<season>/forecast-record.json`` holds, per gameweek and per player, the expected
points the site published before that gameweek's deadline and the points the player
scored. The published tree keeps one forecast table, the coming gameweek's, and replaces
it every run, so without this document a played week's forecast is gone from the site.

The document is columnar. ``players`` lists every player a recorded forecast has named, in
the order they first appeared, and each gameweek carries one ``expected_scaled`` and one
``actual`` array in that order. A player joins at the end of the list and never moves, so
a publication changes the lines of the weeks it writes and adds lines for new players.

Two rules decide what is written:

- A gameweek's expected column is the last forecast published before its deadline. A
  table stamped at or after the deadline writes nothing, whether or not the column is
  there, and an older table never replaces a later one.
- A gameweek's actual column is written once every match of the week is over in the
  capture, from the week's live document, and read again by every later publication, so
  a figure the game's check corrects is corrected here. A column the game has checked is
  never replaced by an unchecked reading, nor any column by an older capture's.

Absent is not zero. A player the week's table did not hold has a null expected figure, a
player the week's live document does not list has a null actual figure, and a week with no
finished column has a null ``actual``. A player who was listed and did not play has the
zero the game gave him.

This is a page document. It is not the season ledger and no measurement reads it: an
actual column can be an unchecked reading, which ``actual_checked`` states.

Nothing here opens a capture or a file. A capture arrives as a ``CaptureReading``, which
``capture_entries.forecast_capture_reading`` makes from its payloads, and ``site.py``
reads and writes the document.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from squadopt.application.views import JsonValue
from squadopt.data.errors import DataError
from squadopt.data.timestamps import normalize_utc_timestamp
from squadopt.optimization.coefficients import scale_expected_points

FORECAST_RECORD_CONTRACT_VERSION: Final = "forecast_record_v1"
FORECAST_RECORD_FILE: Final = "forecast-record.json"
#: Expected points are published as integers on the scale the device-plan table states
#: its objective on (``expected_points_scale``), rounded by the same rule.
FORECAST_POINTS_SCALE: Final = 1000

_POSITIONS: Final = ("GK", "DEF", "MID", "FWD")
_PLAYER_KEYS: Final = ("id", "element_id", "name", "team", "position")


def forecast_record_schema() -> dict[str, JsonValue]:
    """The closed wire contract, also shipped with each site build."""

    def closed(properties: dict[str, JsonValue]) -> dict[str, JsonValue]:
        return {
            "type": "object",
            "additionalProperties": False,
            "required": list(properties),
            "properties": properties,
        }

    instant: JsonValue = {"type": "string", "format": "date-time"}
    player = closed(
        {
            "id": {"type": "integer", "minimum": 1},
            "element_id": {"type": ["integer", "null"], "minimum": 1},
            "name": {"type": "string", "minLength": 1},
            "team": {"type": "string", "minLength": 1},
            "position": {"enum": list(_POSITIONS)},
        }
    )
    column: JsonValue = {"type": "array", "items": {"type": ["integer", "null"]}}
    gameweek = closed(
        {
            "gameweek": {"type": "integer", "minimum": 1, "maximum": 38},
            "deadline_utc": instant,
            "forecast_snapshot_id": {"type": "string", "minLength": 1},
            "forecast_generated_at_utc": instant,
            "expected_scaled": column,
            "actual_snapshot_id": {"type": ["string", "null"], "minLength": 1},
            "actual_captured_at_utc": {"type": ["string", "null"], "format": "date-time"},
            "actual_checked": {"type": "boolean"},
            "actual": {
                "type": ["array", "null"],
                "items": {"type": ["integer", "null"]},
            },
        }
    )
    payload = closed(
        {
            "season": {"type": "string", "pattern": r"^\d{4}-\d{2}$"},
            "points_scale": {"const": FORECAST_POINTS_SCALE},
            "players": {"type": "array", "items": player},
            "gameweeks": {"type": "array", "items": gameweek},
        }
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": FORECAST_RECORD_CONTRACT_VERSION,
        **closed(
            {
                "contract_version": {"const": FORECAST_RECORD_CONTRACT_VERSION},
                "generated_at_utc": instant,
                "payload": payload,
            }
        ),
    }


def empty_forecast_record(season: str) -> dict[str, Any]:
    """A payload that records nothing yet."""

    return {
        "season": str(season),
        "points_scale": FORECAST_POINTS_SCALE,
        "players": [],
        "gameweeks": [],
    }


def check_forecast_record(document: object) -> dict[str, Any]:
    """The document's payload, or a refusal that names what is wrong with it.

    The schema holds the wire shape. This also holds what a schema cannot: every column
    is as long as the player list, no player and no gameweek is listed twice, the
    gameweeks are in order, and an actual column and its source are stated together.
    """

    error = best_match(Draft202012Validator(forecast_record_schema()).iter_errors(document))
    if error is not None:
        raise DataError(f"The forecast record is refused at {error.json_path}: {error.message}")
    assert isinstance(document, dict)
    payload: dict[str, Any] = document["payload"]
    identifiers = [player["id"] for player in payload["players"]]
    if len(set(identifiers)) != len(identifiers):
        raise DataError("The forecast record lists a player more than once.")
    weeks = [row["gameweek"] for row in payload["gameweeks"]]
    if weeks != sorted(set(weeks)):
        raise DataError(f"The forecast record's gameweeks are not in order, each once: {weeks}.")
    for row in payload["gameweeks"]:
        week = row["gameweek"]
        for name in ("expected_scaled", "actual"):
            column = row[name]
            if column is not None and len(column) != len(identifiers):
                raise DataError(
                    f"The forecast record's gameweek {week} holds {len(column)} {name} "
                    f"figures for {len(identifiers)} players."
                )
        absent = row["actual"] is None
        if (row["actual_snapshot_id"] is None) != absent or (
            row["actual_captured_at_utc"] is None
        ) != absent:
            raise DataError(
                f"The forecast record's gameweek {week} states an actual column and its "
                "capture apart from each other."
            )
        if row["actual"] is None and row["actual_checked"]:
            raise DataError(
                f"The forecast record's gameweek {week} is checked with no actual column."
            )
    return payload


def _instant(value: object, label: str) -> datetime:
    return datetime.fromisoformat(normalize_utc_timestamp(value, label=label))


def _week(payload: Mapping[str, Any], gameweek: int) -> dict[str, Any] | None:
    for row in payload["gameweeks"]:
        if row["gameweek"] == gameweek:
            assert isinstance(row, dict)
            return row
    return None


def with_forecast(
    payload: dict[str, Any],
    table: Mapping[str, Any],
    *,
    generated_at_utc: str,
    deadline_utc: str,
) -> bool:
    """Write one gameweek's expected column from a published device-plan table.

    ``table`` is the table's payload (either device-plan contract: the per-capture one
    names each player's element, the league tree's own copy does not), ``generated_at_utc``
    the stamp of the publication that wrote it and ``deadline_utc`` the deadline of the
    table's gameweek. Returns whether the column was written. It is not when the table
    was published at or after the deadline, or when the record already holds a later
    forecast of the week. A table of another season is refused.

    Every player the table names takes its name, club and position as the table states
    them, so the list shows a player where he plays now. A player the record does not
    hold yet joins the end of the list, with a null in every column already written.
    """

    if table.get("season") != payload["season"]:
        raise DataError(
            f"The device-plan table is for {table.get('season')!r}; the forecast record is "
            f"for {payload['season']!r}."
        )
    gameweek, snapshot_id, rows = (
        table.get("gameweek"),
        table.get("source_snapshot_id"),
        table.get("players"),
    )
    if (
        type(gameweek) is not int
        or not isinstance(snapshot_id, str)
        or not snapshot_id
        or not isinstance(rows, list)
        or not rows
    ):
        raise DataError(
            "The device-plan table names no gameweek, capture and players to record a "
            "forecast from."
        )
    generated = _instant(generated_at_utc, "The table's generated_at_utc")
    if generated >= _instant(deadline_utc, "The gameweek's deadline"):
        return False
    held = _week(payload, gameweek)
    if held is not None and generated < _instant(
        held["forecast_generated_at_utc"], "The recorded forecast's generated_at_utc"
    ):
        return False

    players: list[dict[str, Any]] = payload["players"]
    place = {player["id"]: index for index, player in enumerate(players)}
    figures: dict[int, int] = {}
    for row in rows:
        try:
            code = int(row["id"])
            stated = {
                "name": str(row["short_name"]),
                "team": str(row["team"]),
                "position": str(row["position"]),
            }
            figures[code] = scale_expected_points(row["expected_points"], FORECAST_POINTS_SCALE)
        except (KeyError, TypeError, ValueError, ArithmeticError) as error:
            raise DataError(
                f"A device-plan table row cannot be recorded ({type(error).__name__}: "
                f"{error}): {row!r}"
            ) from error
        element = row.get("element_id")
        if code in place:
            player = players[place[code]]
            player.update(stated)
            if type(element) is int:
                player["element_id"] = element
        else:
            place[code] = len(players)
            players.append(
                {"id": code, "element_id": element if type(element) is int else None, **stated}
            )
    if len(figures) != len(rows):
        raise DataError("The device-plan table names a player more than once.")

    size = len(players)
    for other in payload["gameweeks"]:
        for name in ("expected_scaled", "actual"):
            column = other[name]
            if column is not None:
                column.extend([None] * (size - len(column)))
    week = {
        "gameweek": gameweek,
        "deadline_utc": normalize_utc_timestamp(deadline_utc, label="The gameweek's deadline"),
        "forecast_snapshot_id": snapshot_id,
        "forecast_generated_at_utc": normalize_utc_timestamp(
            generated_at_utc, label="The table's generated_at_utc"
        ),
        "expected_scaled": [figures.get(player["id"]) for player in players],
        "actual_snapshot_id": None,
        "actual_captured_at_utc": None,
        "actual_checked": False,
        "actual": None,
    }
    if held is None:
        payload["gameweeks"].append(week)
        payload["gameweeks"].sort(key=lambda row: row["gameweek"])
    else:
        # A week still before its deadline has no actual column, and one that has is kept.
        held.update({key: value for key, value in week.items() if not key.startswith("actual")})
    return True


@dataclass(frozen=True, slots=True)
class WeekOutcome:
    """What every player scored in one gameweek, by persistent player code."""

    points: Mapping[int, int]
    checked: bool
    """Whether the capture's event list calls the week finished and checked."""


@dataclass(frozen=True, slots=True)
class CaptureReading:
    """What the record reads from one capture."""

    snapshot_id: str
    captured_at_utc: str
    season: str
    deadlines: Mapping[int, str]
    """Gameweek to its deadline, as the capture's event list states it."""
    elements: Mapping[int, int]
    """Persistent player code to the season's element id."""
    outcome: Callable[[int], WeekOutcome | None]
    """A gameweek's outcome once the capture shows the week over and its live document
    reads; None before that."""


def with_outcomes(payload: dict[str, Any], capture: CaptureReading) -> list[int]:
    """Write the actual column of every recorded gameweek the capture shows over.

    Returns the gameweeks written. A week the capture gives no outcome for is left as it
    stands. So is a checked column the capture shows unchecked, and any column a later
    capture already wrote.
    """

    captured = _instant(capture.captured_at_utc, "The capture's captured_at_utc")
    for player in payload["players"]:
        # A forecast read from a league tree's own table names no element; the page joins
        # the live week by it, so the capture's own list fills it in.
        if player["element_id"] is None and player["id"] in capture.elements:
            player["element_id"] = int(capture.elements[player["id"]])
    written: list[int] = []
    for row in payload["gameweeks"]:
        if row["actual"] is not None and captured < _instant(
            row["actual_captured_at_utc"], "The recorded capture time"
        ):
            continue
        outcome = capture.outcome(int(row["gameweek"]))
        if outcome is None or (row["actual_checked"] and not outcome.checked):
            continue
        row["actual"] = [
            None if player["id"] not in outcome.points else int(outcome.points[player["id"]])
            for player in payload["players"]
        ]
        row["actual_snapshot_id"] = capture.snapshot_id
        row["actual_captured_at_utc"] = normalize_utc_timestamp(
            capture.captured_at_utc, label="The capture's captured_at_utc"
        )
        row["actual_checked"] = bool(outcome.checked)
        written.append(int(row["gameweek"]))
    return written


def extend_forecast_record(
    existing: Mapping[str, Any] | None,
    *,
    season: str,
    capture: CaptureReading,
    table: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """The record after one publication, or None when there is still nothing to record.

    ``existing`` is the payload the site carries, ``table`` the envelope of the
    device-plan table this publication wrote for the capture (None when it wrote none).
    The table's gameweek takes its expected column when the table was published before
    that gameweek's deadline, read from the capture's own event list; every recorded week
    the capture shows over takes its actual column. The input is not changed. A capture
    or a record of another season is refused: its week numbers are another season's.
    """

    payload = empty_forecast_record(season) if existing is None else copy.deepcopy(dict(existing))
    if payload["season"] != season or capture.season != season:
        raise DataError(
            f"The forecast record is for {payload['season']!r} and the capture for "
            f"{capture.season!r}; this publication is {season!r}."
        )
    if table is not None:
        body = table.get("payload")
        if not isinstance(body, Mapping) or type(body.get("gameweek")) is not int:
            raise DataError("The capture's device-plan table has no payload naming a gameweek.")
        if body["gameweek"] not in capture.deadlines:
            raise DataError(
                f"The capture states no deadline for gameweek {body['gameweek']}, the "
                "device-plan table's."
            )
        with_forecast(
            payload,
            body,
            generated_at_utc=str(table.get("generated_at_utc")),
            deadline_utc=capture.deadlines[body["gameweek"]],
        )
    with_outcomes(payload, capture)
    return payload if payload["gameweeks"] else None


def forecast_record_document(payload: Mapping[str, Any], generated_at_utc: str) -> dict[str, Any]:
    """The payload in its envelope, checked."""

    document = {
        "contract_version": FORECAST_RECORD_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "payload": dict(payload),
    }
    check_forecast_record(document)
    return document


def render_forecast_record(document: Mapping[str, Any]) -> str:
    """The document's text: valid JSON, one line per player and three per gameweek.

    The site ships this file to phones and git keeps every publication of it, so it is
    written without indentation, and with a line per player and per column so that a
    publication changes only the lines of the weeks it wrote.
    """

    def compact(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    payload = document["payload"]
    lines = [
        "{",
        f'"contract_version":{compact(document["contract_version"])},',
        f'"generated_at_utc":{compact(document["generated_at_utc"])},',
        '"payload":{',
        f'"season":{compact(payload["season"])},',
        f'"points_scale":{compact(payload["points_scale"])},',
        '"players":[',
    ]
    players = [compact({key: player[key] for key in _PLAYER_KEYS}) for player in payload["players"]]
    lines.extend(",\n".join(players).split("\n") if players else [])
    lines.extend(["],", '"gameweeks":['])
    weeks: list[str] = []
    for row in payload["gameweeks"]:
        head = {
            key: row[key]
            for key in (
                "gameweek",
                "deadline_utc",
                "forecast_snapshot_id",
                "forecast_generated_at_utc",
                "actual_snapshot_id",
                "actual_captured_at_utc",
                "actual_checked",
            )
        }
        weeks.append(
            f"{compact(head)[:-1]},\n"
            f'"expected_scaled":{compact(row["expected_scaled"])},\n'
            f'"actual":{compact(row["actual"])}}}'
        )
    lines.extend(",\n".join(weeks).split("\n") if weeks else [])
    lines.extend(["]", "}", "}"])
    return "\n".join(lines) + "\n"

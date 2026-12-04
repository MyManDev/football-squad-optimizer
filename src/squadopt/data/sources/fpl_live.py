"""Adapter for a captured pre-deadline snapshot of the live Fantasy endpoints.

This module reads snapshot payloads that are already on disk. It never fetches,
which is what lets every test here run offline: capture is a deliberate step in a
script, and what arrives in this module is bytes.

What it produces is a *player snapshot*, not a canonical panel row. A canonical row
requires ``minutes`` and ``total_points``, and a roster read before kick-off has
neither. Inventing them to satisfy the canonical shape is exactly what the adapter
layer refuses to do, so the target here is the five deadline-known fields the
optimizer projection is assembled from: ``player_id``, ``name``, ``team_id``,
``position`` and ``price_tenths``.

The source publishes no contract and no documentation, so its shape is treated as an
observation rather than a promise. Every field this module depends on is checked and
named in the failure, because a renamed field must stop the run rather than quietly
produce a column of nulls.
"""

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

import pandas as pd

from squadopt.data.cleaning import normalize_positions, to_price_tenths
from squadopt.data.errors import (
    DataError,
    DataSourceError,
    DuplicateRecordsError,
    InvalidValueError,
    format_examples,
)
from squadopt.data.fixtures import validate_fixture_snapshot
from squadopt.data.schema import FIXTURE_COLUMNS, MIN_GAMEWEEK
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp

# Recorded in a snapshot's metadata as the source of its payloads.
FPL_LIVE_SOURCE: Final = "fpl-live"
# The Overall league's first two standings pages with the bootstrap: the Top-100 cohort.
FPL_TOP100_SOURCE: Final = "fpl-top100"
# The first four standings pages with the bootstrap. Its ranks 1..100 are the same Top-100.
FPL_TOP200_SOURCE: Final = "fpl-top200"
# One cohort's picks of the gameweek before the deadline they were captured for.
FPL_ELITE_PICKS_SOURCE: Final = "fpl-elite-picks"

# Payload names inside a snapshot. They name the endpoint each document came from so
# a snapshot stays readable without this module.
BOOTSTRAP_PAYLOAD: Final = "bootstrap-static.json"
FIXTURES_PAYLOAD: Final = "fixtures.json"


class IncompleteLiveHistoryError(DataSourceError):
    """A prior gameweek is present but not yet a final component-model outcome."""


def _positive(value: int, label: str) -> int:
    """An identifier the source only ever publishes as a positive integer."""

    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidValueError(f"{label} must be a positive integer, got {value!r}.")
    return value


# Per-entry and per-league payloads. Unlike the two above there is one of each per
# registered entry, so the names are built rather than named. They stay inside the
# snapshot's payload-name grammar (lowercase, digits, hyphens and dots) so a capture
# directory remains readable without this module.


def entry_payload(entry_id: int) -> str:
    """Payload name for one entry's summary document."""

    return f"entry-{_positive(entry_id, 'entry id')}.json"


def entry_history_payload(entry_id: int) -> str:
    """Payload name for one entry's season history."""

    return f"entry-{_positive(entry_id, 'entry id')}-history.json"


def entry_picks_payload(entry_id: int, gameweek: int) -> str:
    """Payload name for one entry's picks at one gameweek."""

    return (
        f"entry-{_positive(entry_id, 'entry id')}"
        f"-picks-gw{_positive(gameweek, 'gameweek'):02d}.json"
    )


def entry_transfers_payload(entry_id: int) -> str:
    """Payload name for one entry's list of every transfer it has made."""

    return f"entry-{_positive(entry_id, 'entry id')}-transfers.json"


def league_standings_payload(league_id: int) -> str:
    """Payload name for a classic league's standings page."""

    return f"league-{_positive(league_id, 'league id')}-standings.json"


def league_standings_page_payload(league_id: int, page: int) -> str:
    """Payload name for one explicitly numbered classic-league standings page."""

    return (
        f"league-{_positive(league_id, 'league id')}-standings-"
        f"page-{_positive(page, 'standings page'):02d}.json"
    )


def live_payload(gameweek: int) -> str:
    """Payload name for one gameweek's live scoring document."""

    return f"event-gw{_positive(gameweek, 'gameweek'):02d}-live.json"


# The platform encodes position numerically. This is the same encoding the archive's
# `players_raw.csv` carries, but it is declared here rather than shared with the
# archive adapter: each source module is meant to know exactly one source, and
# importing another adapter's constant would couple two of them for four lines.
#
# Codes outside this mapping are not players. From the 2024-25 season the platform
# added manager entries, which are excluded for the same reason the archive adapter
# excludes them: a manager is not a squad-eligible player under the canonical
# contract, not because they are inconvenient.
POSITION_CODES: Mapping[int, str] = MappingProxyType({1: "GK", 2: "DEF", 3: "MID", 4: "FWD"})

# The five deadline-known fields a projection is assembled from, in canonical order.
SNAPSHOT_COLUMNS: Final = ("player_id", "name", "team_id", "position", "price_tenths")

# Element fields this module reads. `code` is the persistent identifier and `id` is
# the per-season one; the canonical contract keys on the former, so `id` is read only
# so a failure can be reported in the source's own terms.
_ELEMENT_FIELDS: Final = (
    "code",
    "id",
    "first_name",
    "second_name",
    "team",
    "element_type",
    "now_cost",
)
_TEAM_FIELDS: Final = ("id", "name")
_AVAILABILITY_FIELDS: Final = (
    "code",
    "element_type",
    "status",
    "chance_of_playing_next_round",
    "news_added",
)
_NEWS_FIELDS: Final = (
    "code",
    "element_type",
    "status",
    "news",
    "news_added",
)
_EVENT_FIELDS: Final = ("id", "deadline_time", "finished")
_FIXTURE_FIELDS: Final = (
    "id",
    "event",
    "team_h",
    "team_a",
    "team_h_difficulty",
    "team_a_difficulty",
    "kickoff_time",
    "finished",
    "provisional_start_time",
)

# Seasons are spelled as the starting year and the two-digit finishing year.
_SEASON_PATTERN: Final = re.compile(r"^\d{4}-\d{2}$")


@dataclass(frozen=True, slots=True)
class GameweekDeadline:
    """One gameweek's published deadline, as the captured payload stated it."""

    gameweek: int
    deadline_utc: str
    finished: bool


def _document(payload: bytes, label: str) -> Mapping[str, object]:
    if not isinstance(payload, bytes):
        raise DataSourceError(f"{label} payload must be raw bytes, got {type(payload).__name__}.")
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DataSourceError(f"{label} payload is not valid UTF-8 JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise DataSourceError(
            f"{label} payload must be a JSON object, got {type(parsed).__name__}."
        )
    return parsed


def _records(
    document: Mapping[str, object], key: str, label: str
) -> tuple[Mapping[str, object], ...]:
    value = document.get(key)
    if not isinstance(value, list) or not value:
        raise DataSourceError(
            f"{label} payload must carry a non-empty {key!r} array, got "
            f"{type(value).__name__}. The source publishes no contract, so a missing "
            "section is treated as a changed payload rather than as an empty league."
        )
    non_objects = [index for index, record in enumerate(value) if not isinstance(record, dict)]
    if non_objects:
        raise DataSourceError(
            f"{label} payload has non-object entries in {key!r} at indexes "
            f"{format_examples(non_objects)}."
        )
    return tuple(record for record in value if isinstance(record, dict))


def _require_fields(
    records: Sequence[Mapping[str, object]], fields: Sequence[str], label: str
) -> None:
    """Reject a payload that no longer carries the fields this module reads."""

    missing = sorted({field for record in records for field in fields if field not in record})
    if missing:
        raise DataSourceError(
            f"{label} records are missing fields {missing!r} that this adapter reads. "
            "The source is undocumented and may have renamed them; the adapter has to "
            "be updated rather than allowed to emit nulls."
        )


def _integer(record: Mapping[str, object], key: str, label: str) -> int:
    value = record.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidValueError(
            f"{label} field {key!r} must be an integer, got {value!r} ({type(value).__name__})."
        )
    return value


def _text(record: Mapping[str, object], key: str, label: str) -> str:
    value = record.get(key)
    if not isinstance(value, str):
        raise InvalidValueError(
            f"{label} field {key!r} must be text, got {value!r} ({type(value).__name__})."
        )
    return value.strip()


def team_names(bootstrap: bytes) -> Mapping[int, str]:
    """Return the per-season team id to display-name mapping the payload declares.

    The canonical panel identifies a team by the platform's display name, while the
    live payload identifies it by a small integer. Resolving the integer here keeps
    the live snapshot joinable to the existing panel without redefining what
    ``team_id`` means, which is a canonical change and not this module's to make.

    Note that the integer is per-season and shifts with promotion and relegation, so
    it is resolved through the same payload it came from and never cached across
    seasons.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "teams", "Team")
    _require_fields(records, _TEAM_FIELDS, "Team")

    mapping: dict[int, str] = {}
    for record in records:
        identifier = _integer(record, "id", "Team")
        name = _text(record, "name", "Team")
        if not name:
            raise InvalidValueError(f"Team {identifier} declares an empty name.")
        if identifier in mapping:
            raise DuplicateRecordsError(
                f"Bootstrap payload declares team id {identifier} more than once."
            )
        mapping[identifier] = name
    return MappingProxyType(mapping)


def _array_records(payload: bytes, label: str) -> tuple[Mapping[str, object], ...]:
    """Read a payload whose top level is an array rather than an object."""

    if not isinstance(payload, bytes):
        raise DataSourceError(f"{label} payload must be raw bytes, got {type(payload).__name__}.")
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DataSourceError(f"{label} payload is not valid UTF-8 JSON: {error}") from error
    if not isinstance(parsed, list) or not parsed:
        raise DataSourceError(
            f"{label} payload must be a non-empty JSON array, got {type(parsed).__name__}."
        )
    non_objects = [index for index, record in enumerate(parsed) if not isinstance(record, dict)]
    if non_objects:
        raise DataSourceError(
            f"{label} payload has non-object entries at indexes {format_examples(non_objects)}."
        )
    return tuple(record for record in parsed if isinstance(record, dict))


def _boolean(record: Mapping[str, object], key: str, label: str) -> bool:
    value = record.get(key)
    if not isinstance(value, bool):
        raise InvalidValueError(
            f"{label} field {key!r} must be a boolean, got {value!r} ({type(value).__name__})."
        )
    return value


def gameweek_deadlines(bootstrap: bytes) -> tuple[GameweekDeadline, ...]:
    """Return every gameweek deadline the payload publishes, in gameweek order."""

    records = _records(_document(bootstrap, "Bootstrap"), "events", "Event")
    _require_fields(records, _EVENT_FIELDS, "Event")

    deadlines: dict[int, GameweekDeadline] = {}
    for record in records:
        gameweek = _integer(record, "id", "Event")
        if gameweek < MIN_GAMEWEEK:
            raise InvalidValueError(
                f"Event declares gameweek {gameweek}, below the minimum {MIN_GAMEWEEK}."
            )
        if gameweek in deadlines:
            raise DuplicateRecordsError(
                f"Bootstrap payload declares gameweek {gameweek} more than once."
            )
        deadlines[gameweek] = GameweekDeadline(
            gameweek=gameweek,
            deadline_utc=normalize_utc_timestamp(
                record.get("deadline_time"), label=f"Event {gameweek} deadline_time"
            ),
            finished=_boolean(record, "finished", "Event"),
        )
    return tuple(deadlines[gameweek] for gameweek in sorted(deadlines))


def next_open_deadline(
    deadlines: Sequence[GameweekDeadline], *, as_of_utc: str
) -> GameweekDeadline:
    """Return the earliest gameweek whose deadline has not passed at ``as_of_utc``.

    The payload also carries its own ``is_next`` flag, and this deliberately ignores
    it. That flag is state the source maintains on its own schedule, and we cannot
    establish when it was last updated; comparing a published deadline against the
    instant we captured the payload is something we can show. Replay depends on that
    distinction, because the whole claim being replayed is "this was still open when
    we looked".

    A deadline exactly equal to ``as_of_utc`` counts as closed. The boundary has to
    fall one way, and treating the instant of the deadline as still open would let a
    capture taken at the moment of closing produce a squad that could not be entered.
    """

    if not deadlines:
        raise DataSourceError("No gameweek deadlines were parsed from the payload.")
    moment = as_instant(normalize_utc_timestamp(as_of_utc, label="as_of_utc"))
    for deadline in sorted(deadlines, key=lambda entry: entry.gameweek):
        if as_instant(deadline.deadline_utc) > moment:
            return deadline
    latest = max(deadlines, key=lambda entry: entry.gameweek)
    raise DataSourceError(
        f"Every published deadline had closed by {moment.isoformat()}; the last one was "
        f"gameweek {latest.gameweek} at {latest.deadline_utc}. The season is over, or the "
        "capture is older than the payload it claims to describe."
    )


def availability_snapshot(bootstrap: bytes) -> pd.DataFrame:
    """Read what the source says about each player's availability, as captured.

    Deliberately a separate table from the player snapshot. These fields never enter a
    model matrix: the archive records them after the fact and their as-of time cannot be
    recovered, so a coefficient fitted on them would rest on information nobody held at
    the deadline. What makes them usable at all is that *we* captured them, at an instant
    we stamped ourselves, before the deadline they apply to.

    Observed in the 2026-27 pre-season capture: 584 players carry statuses `a` (514),
    `i` (35), `u` (18), `d` (14) and `s` (3), and the chance-of-playing field is quantised
    to 0, 75 and 100 or absent. The vocabulary is not documented anywhere, so a status
    this adapter has not seen is surfaced rather than mapped to a guess.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _AVAILABILITY_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        chance = record.get("chance_of_playing_next_round")
        if chance is not None and (isinstance(chance, bool) or not isinstance(chance, int)):
            raise InvalidValueError(
                f"chance_of_playing_next_round must be an integer or absent, got {chance!r}."
            )
        rows.append(
            {
                "player_id": _integer(record, "code", "Element"),
                "status": _text(record, "status", "Element"),
                "chance_of_playing": pd.NA if chance is None else int(chance),
                "news_added_utc": (
                    pd.NA
                    if record.get("news_added") is None
                    else normalize_utc_timestamp(
                        record.get("news_added"), label="Element news_added"
                    )
                ),
            }
        )

    if not rows:
        raise DataSourceError("Bootstrap payload declares no squad-eligible players.")

    frame = pd.DataFrame(
        rows, columns=["player_id", "status", "chance_of_playing", "news_added_utc"]
    )
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["status"] = frame["status"].astype("string")
    frame["chance_of_playing"] = frame["chance_of_playing"].astype("Int64")
    frame["news_added_utc"] = frame["news_added_utc"].astype("string")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


def news_snapshot(bootstrap: bytes) -> pd.DataFrame:
    """Read the source's own note about each player, with the instant it was added.

    Deliberately separate from :func:`availability_snapshot` rather than a column on it.
    That table is consumed by the projection path, and widening it would move every
    caller's shape for a field the projection must never read: this one carries **free
    text**, and free text is not a feature, not a column of an artifact and not
    something a member-facing surface may be handed.

    What it is for is measurement. ``news_added`` is the only instant the source stamps
    on its own editorial, so it is the only way to ask *when* the platform learned
    something — and therefore whether a capture taken earlier would have missed it. The
    caller reads the text to classify a note and keeps the count, never the words.

    Two states have to stay apart and both are real in a capture: a player who has never
    been flagged carries no ``news_added`` at all, and a player who was flagged and has
    since been cleared carries an empty ``news`` with the stamp still on it. Neither is
    "nothing happened", so ``news_added_utc`` is absent only for the first.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _NEWS_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        rows.append(
            {
                "player_id": _integer(record, "code", "Element"),
                "status": _text(record, "status", "Element"),
                "news": _text(record, "news", "Element"),
                "news_added_utc": (
                    pd.NA
                    if record.get("news_added") is None
                    else normalize_utc_timestamp(
                        record.get("news_added"), label="Element news_added"
                    )
                ),
            }
        )

    if not rows:
        raise DataSourceError("Bootstrap payload declares no squad-eligible players.")

    frame = pd.DataFrame(rows, columns=["player_id", "status", "news", "news_added_utc"])
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["status"] = frame["status"].astype("string")
    frame["news"] = frame["news"].astype("string")
    frame["news_added_utc"] = frame["news_added_utc"].astype("string")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


def team_codes(bootstrap: bytes) -> Mapping[int, int]:
    """Return the per-season team id to persistent team code mapping.

    The fixture table identifies a club by its persistent code, because the integer
    the payload uses is assigned per season and denotes different clubs in different
    seasons.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "teams", "Team")
    _require_fields(records, ("id", "code"), "Team")

    mapping: dict[int, int] = {}
    for record in records:
        identifier = _integer(record, "id", "Team")
        if identifier in mapping:
            raise DuplicateRecordsError(
                f"Bootstrap payload declares team id {identifier} more than once."
            )
        mapping[identifier] = _integer(record, "code", "Team")
    return MappingProxyType(mapping)


def player_codes(bootstrap: bytes) -> Mapping[int, int]:
    """Return the per-season element id to persistent player code mapping.

    The same problem as :func:`team_codes` and the same shape, one level down. The
    per-entry endpoints name a player by his **element** id, which is assigned per season;
    the canonical panel, the prices, the projection and the ledger all name him by
    ``code``, which survives a transfer window. Both are plain integers, so handing one
    where the other is meant does not raise -- it **matches nothing**, and the caller sees
    a full squad of players it cannot price. That is the failure
    :func:`squadopt.data.identity.reconcile_player_identity` was written to turn into a
    stated one, and its refusal message names this exact confusion.

    Two things this deliberately is not.

    It is **not a roster**. Unlike :func:`player_snapshot` it does not drop entries whose
    ``element_type`` is outside :data:`POSITION_CODES`, because it is a translation table:
    every element the payload names can appear in a document that needs translating, and
    silently omitting one would surface downstream as "the capture does not name element
    N" -- blaming a player for a filter applied here.

    It is **not tolerant of a thinner payload**. A missing or renamed field stops the run
    and names itself, rather than yielding a shorter mapping: a translation table that is
    quietly incomplete is worse than none, because the lookups that survive it look
    correct. For the same reason a repeated ``code`` is refused as well as a repeated
    ``id`` -- a duplicate key makes the mapping ambiguous, and a duplicate value silently
    merges two people into one identity, which is the more expensive half.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, ("id", "code"), "Element")

    mapping: dict[int, int] = {}
    owner: dict[int, int] = {}
    for record in records:
        identifier = _integer(record, "id", "Element")
        if identifier in mapping:
            raise DuplicateRecordsError(
                f"Bootstrap payload declares element id {identifier} more than once."
            )
        code = _integer(record, "code", "Element")
        if code in owner:
            raise DuplicateRecordsError(
                f"Bootstrap payload gives player code {code} to element ids "
                f"{owner[code]} and {identifier}; one code is one player, so a repeated "
                "code would merge two of them into one identity."
            )
        mapping[identifier] = code
        owner[code] = identifier
    return MappingProxyType(mapping)


def _require_season(season: object) -> str:
    if not isinstance(season, str) or not _SEASON_PATTERN.match(season):
        raise InvalidValueError(f"season must be spelled like '2026-27', got {season!r}.")
    return season


def _fixture_status(record: Mapping[str, object], label: str) -> str:
    if _boolean(record, "finished", label):
        return "final"
    return "provisional" if _boolean(record, "provisional_start_time", label) else "scheduled"


def fixture_snapshot(
    fixtures: bytes,
    bootstrap: bytes,
    *,
    season: str,
    snapshot_id: str,
    captured_at_utc: str,
) -> pd.DataFrame:
    """Build the fixture table from a captured pair of payloads.

    Unlike an archive backfill, a live capture can fill both provenance fields: the
    capture instant is ours, and the deadline comes from the payload's own event list.
    That is the difference the fixture table's nullable columns exist to record, and it
    is visible per row rather than inferred from which source a table came from.

    ``season`` is supplied rather than guessed. The payload does not state it in a
    field this adapter is willing to depend on, so the caller declares it and the
    declaration is checked against the first gameweek's deadline year — a typo that
    would file a capture under the wrong season is caught rather than stored.

    Fixtures with no gameweek are excluded, exactly as in the archive path: that is how
    a postponement awaiting refixturing appears, and a club whose match was postponed
    genuinely has no fixture that gameweek.
    """

    declared_season = _require_season(season)
    codes = team_codes(bootstrap)
    deadlines = {entry.gameweek: entry.deadline_utc for entry in gameweek_deadlines(bootstrap)}
    captured_at = normalize_utc_timestamp(captured_at_utc, label="captured_at_utc")

    first_gameweek = min(deadlines)
    deadline_year = as_instant(deadlines[first_gameweek]).year
    if str(deadline_year) != declared_season[:4]:
        raise InvalidValueError(
            f"season {declared_season!r} does not match the payload, whose earliest "
            f"deadline falls in {deadline_year}."
        )

    records = _array_records(fixtures, "Fixture")
    _require_fields(records, _FIXTURE_FIELDS, "Fixture")

    rows: list[dict[str, object]] = []
    unknown_teams: list[int] = []
    unknown_gameweeks: list[int] = []
    for record in records:
        event = record.get("event")
        if event is None:
            continue
        gameweek = _integer(record, "event", "Fixture")
        if gameweek not in deadlines:
            unknown_gameweeks.append(gameweek)
            continue
        home = _integer(record, "team_h", "Fixture")
        away = _integer(record, "team_a", "Fixture")
        missing_teams = [side for side in (home, away) if side not in codes]
        if missing_teams:
            unknown_teams.extend(missing_teams)
            continue
        label = f"Fixture {_integer(record, 'id', 'Fixture')}"
        kickoff = record.get("kickoff_time")
        shared: dict[str, object] = {
            "snapshot_id": snapshot_id,
            "captured_at_utc": captured_at,
            "season": declared_season,
            "gameweek": gameweek,
            "fixture_id": _integer(record, "id", "Fixture"),
            "kickoff_time_utc": (
                pd.NA
                if kickoff is None
                else normalize_utc_timestamp(kickoff, label=f"{label} kickoff_time")
            ),
            "deadline_timestamp_utc": deadlines[gameweek],
            "status": _fixture_status(record, label),
        }
        rows.append(
            {
                **shared,
                "team_id": codes[home],
                "opponent_team_id": codes[away],
                "is_home": True,
                "fixture_difficulty": record.get("team_h_difficulty"),
            }
        )
        rows.append(
            {
                **shared,
                "team_id": codes[away],
                "opponent_team_id": codes[home],
                "is_home": False,
                "fixture_difficulty": record.get("team_a_difficulty"),
            }
        )

    if unknown_teams:
        raise InvalidValueError(
            "Fixture payload references teams the bootstrap payload does not declare: "
            f"{format_examples(sorted(set(unknown_teams)))}."
        )
    if unknown_gameweeks:
        raise InvalidValueError(
            "Fixture payload references gameweeks the bootstrap payload does not "
            f"publish: {format_examples(sorted(set(unknown_gameweeks)))}."
        )
    if not rows:
        raise DataSourceError("Fixture payload produced no rows; every fixture lacked a gameweek.")

    frame = pd.DataFrame(rows, columns=list(FIXTURE_COLUMNS))
    for column in ("gameweek", "fixture_id", "team_id", "opponent_team_id"):
        frame[column] = frame[column].astype("int64")
    frame["is_home"] = frame["is_home"].astype("boolean")
    frame["fixture_difficulty"] = pd.to_numeric(
        frame["fixture_difficulty"], errors="coerce"
    ).astype("Int64")
    for column in (
        "snapshot_id",
        "season",
        "kickoff_time_utc",
        "status",
        "captured_at_utc",
        "deadline_timestamp_utc",
    ):
        frame[column] = frame[column].astype("string")
    return validate_fixture_snapshot(frame)


# --- season-relative element fields ------------------------------------------
#
# The element records carry cumulative counters -- minutes, total_points, starts and
# the rest -- and the number in them is not a property of the payload alone. Measured
# on the real captures (docs/capture_season_phase.md): in a capture taken before the
# opening deadline, 454 of 461 players carry *the previous season's* totals exactly,
# and after the season's first kick-off the platform resets them and begins the new
# season. Raya reads 3330 minutes and 162 points in the 2026-08-20 capture and 90
# minutes and 6 points afterwards; Saliba, who did not play, drops from 2614 and 137
# to zero.
#
# So the meaning of these fields flips at one instant, nothing in the payload states
# which side of it the capture sits on, and both readings are plausible numbers. That
# is a silent-wrong-answer shape, which is why they are named here and reached through
# one guarded entry point rather than read wherever they are wanted.
SEASON_RELATIVE_ELEMENT_FIELDS: Final = (
    "minutes",
    "total_points",
    "starts",
    "goals_scored",
    "assists",
    "clean_sheets",
    "goals_conceded",
    "saves",
    "bonus",
    "bps",
    "own_goals",
)

# What a capture's cumulative counters describe.
#
# `unobserved_transition` is not squeamishness. The reset happens somewhere between
# the opening deadline and the first kick-off, and no capture exists inside that
# ninety-minute window, so which of the two boundaries triggers it has not been
# observed. Both readings are plausible there and neither is measured, so that window
# refuses instead of guessing.
SEASON_PHASES: Final = ("prior_season", "unobserved_transition", "current_season")


@dataclass(frozen=True, slots=True)
class CaptureSeasonPhase:
    """Which season a capture's cumulative counters belong to, and the evidence."""

    phase: str
    captured_at_utc: str
    opening_deadline_utc: str
    first_kickoff_utc: str

    def __post_init__(self) -> None:
        if self.phase not in SEASON_PHASES:
            raise InvalidValueError(
                f"Unknown capture season phase {self.phase!r}; expected one of "
                f"{list(SEASON_PHASES)!r}."
            )

    @property
    def describes_current_season(self) -> bool:
        """Whether the counters may be read as this season's played history."""

        return self.phase == "current_season"


def _first_kickoff_utc(fixtures: bytes) -> str:
    """Return the earliest published kick-off, which is when the counters reset."""

    records = _array_records(fixtures, "Fixtures")
    kickoffs = [
        normalize_utc_timestamp(record.get("kickoff_time"), label="Fixture kickoff_time")
        for record in records
        if record.get("kickoff_time") is not None
    ]
    if not kickoffs:
        raise DataSourceError(
            "The fixtures payload publishes no kick-off time, so the instant the "
            "season's cumulative counters reset cannot be established."
        )
    return min(kickoffs)


def capture_season_phase(
    bootstrap: bytes, fixtures: bytes, *, captured_at_utc: str
) -> CaptureSeasonPhase:
    """Decide which season a capture's cumulative counters describe.

    Derived from the capture's own two payloads rather than accepted from the caller.
    A caller that could state the phase could state it wrongly, and the whole point of
    naming these fields is that a wrong answer here is not visible downstream.
    """

    captured = normalize_utc_timestamp(captured_at_utc, label="captured_at_utc")
    deadlines = gameweek_deadlines(bootstrap)
    if not deadlines:
        raise DataSourceError("The bootstrap payload publishes no gameweek deadlines.")
    opening = deadlines[0].deadline_utc
    kickoff = _first_kickoff_utc(fixtures)
    moment = as_instant(captured)
    if moment < as_instant(opening):
        phase = "prior_season"
    elif moment < as_instant(kickoff):
        phase = "unobserved_transition"
    else:
        phase = "current_season"
    return CaptureSeasonPhase(
        phase=phase,
        captured_at_utc=captured,
        opening_deadline_utc=opening,
        first_kickoff_utc=kickoff,
    )


def in_season_totals(bootstrap: bytes, fixtures: bytes, *, captured_at_utc: str) -> pd.DataFrame:
    """Return this season's played history per player, or refuse to guess.

    Keyed on the persistent ``player_id`` so it joins the canonical contract rather
    than the platform's per-season integer. Only squad-eligible players are returned,
    on the same grounds :func:`player_snapshot` uses.

    The refusal is the feature. Before the season's counters reset these numbers are
    the *previous* season's, and returning them as in-season history would put a full
    prior campaign's minutes into a second-gameweek feature without anything looking
    wrong.
    """

    phase = capture_season_phase(bootstrap, fixtures, captured_at_utc=captured_at_utc)
    if not phase.describes_current_season:
        raise DataSourceError(
            f"A capture taken at {phase.captured_at_utc} is {phase.phase!r}: its "
            "cumulative counters do not describe the current season, so it carries no "
            "in-season history. The counters reset between the opening deadline "
            f"({phase.opening_deadline_utc}) and the first kick-off "
            f"({phase.first_kickoff_utc}); capture after the first kick-off."
        )

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _ELEMENT_FIELDS, "Element")
    _require_fields(records, SEASON_RELATIVE_ELEMENT_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        row: dict[str, object] = {"player_id": _integer(record, "code", "Element")}
        for field_name in SEASON_RELATIVE_ELEMENT_FIELDS:
            row[field_name] = _integer(record, field_name, "Element")
        rows.append(row)
    if not rows:
        raise DataSourceError("The bootstrap payload contains no squad-eligible players.")

    table = pd.DataFrame.from_records(rows)
    duplicates = table.loc[table["player_id"].duplicated(), "player_id"].tolist()
    if duplicates:
        raise DuplicateRecordsError(
            f"Bootstrap payload repeats player codes: {format_examples(duplicates)}."
        )
    ordered = ("player_id", *SEASON_RELATIVE_ELEMENT_FIELDS)
    return table.loc[:, list(ordered)].sort_values("player_id").reset_index(drop=True)


def player_snapshot(bootstrap: bytes) -> pd.DataFrame:
    """Build the deadline-known player table from a captured bootstrap payload.

    Rows are the squad-eligible players the platform is currently offering. Managers
    and any other non-player entry are excluded. The result is sorted by
    ``player_id`` so the output does not depend on the order the source happened to
    serialise, and prices pass through the same integer-tenths conversion the
    canonical layer uses, so a fractional or missing price is rejected here rather
    than turning the column to float further downstream.

    Availability is deliberately absent. ``status`` and the chance-of-playing fields
    are in the captured payload and stay there: they are applied later as an explicit
    inference rule, never as a column of this table.
    """

    names = team_names(bootstrap)
    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _ELEMENT_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    unknown_teams: list[int] = []
    for record in records:
        element_type = _integer(record, "element_type", "Element")
        if element_type not in POSITION_CODES:
            continue
        team = _integer(record, "team", "Element")
        if team not in names:
            unknown_teams.append(team)
            continue
        first = _text(record, "first_name", "Element")
        second = _text(record, "second_name", "Element")
        full_name = f"{first} {second}".strip()
        if not full_name:
            raise InvalidValueError(
                f"Element with code {_integer(record, 'code', 'Element')} has no name."
            )
        rows.append(
            {
                "player_id": _integer(record, "code", "Element"),
                "name": full_name,
                "team_id": names[team],
                "position": POSITION_CODES[element_type],
                "price_tenths": _integer(record, "now_cost", "Element"),
            }
        )

    if unknown_teams:
        raise InvalidValueError(
            "Bootstrap payload has players on teams it does not declare: "
            f"{format_examples(sorted(set(unknown_teams)))}. A player whose club is "
            "unknown cannot be placed in a squad or joined to a fixture."
        )
    if not rows:
        raise DataSourceError(
            "Bootstrap payload declares no squad-eligible players. Position codes "
            f"{sorted(POSITION_CODES)} produced no rows, which means the platform's "
            "position encoding has changed."
        )

    frame = pd.DataFrame(rows, columns=list(SNAPSHOT_COLUMNS))
    duplicated = frame.loc[frame["player_id"].duplicated(), "player_id"].tolist()
    if duplicated:
        raise DuplicateRecordsError(
            "Bootstrap payload declares the same persistent player code more than "
            f"once: {format_examples(duplicated)}."
        )

    frame["position"] = normalize_positions(frame["position"])
    frame["price_tenths"] = to_price_tenths(frame["price_tenths"], unit="tenths")
    frame["name"] = frame["name"].astype("string")
    frame["team_id"] = frame["team_id"].astype("string")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


#: The short name the platform publishes, plus what a name has to be resolved *within*.
#: A separate field tuple from :data:`_ELEMENT_FIELDS` on purpose: adding ``web_name``
#: there would make :func:`player_snapshot` refuse every capture whose payload does not
#: carry it, which is a change to a contract this needs nothing from.
_SHORT_NAME_FIELDS: Final = ("code", "element_type", "team", "web_name")

SHORT_NAME_COLUMNS: Final = ("player_id", "web_name", "team_name")


def short_name_roster(bootstrap: bytes) -> pd.DataFrame:
    """Read the roster as the short names a club's own words would use.

    :func:`player_snapshot` joins ``first_name`` and ``second_name`` into one full name,
    which is what a projection wants and not what a press conference says. The platform
    also publishes ``web_name`` -- ``Saka``, ``B.Fernandes`` -- and nothing in this
    repository reads it. That is the form a claim about a player has to be matched
    against, so it is read here, in its own table, keyed on the persistent ``code``.

    The club travels with the name because it is the only thing that makes the match
    tractable: across a whole roster a bare surname is ambiguous for dozens of players,
    and inside one squad it is almost always unique.
    """

    names = team_names(bootstrap)
    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _SHORT_NAME_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    unknown_teams: list[int] = []
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        team = _integer(record, "team", "Element")
        if team not in names:
            unknown_teams.append(team)
            continue
        code = _integer(record, "code", "Element")
        web_name = _text(record, "web_name", "Element")
        if not web_name:
            raise InvalidValueError(f"Element with code {code} publishes an empty web_name.")
        rows.append({"player_id": code, "web_name": web_name, "team_name": names[team]})

    if unknown_teams:
        raise InvalidValueError(
            "Bootstrap payload has players on teams it does not declare: "
            f"{format_examples(sorted(set(unknown_teams)))}. A claim about a player whose "
            "club is unknown cannot be resolved within that club."
        )
    if not rows:
        raise DataSourceError(
            "Bootstrap payload declares no squad-eligible players, so there is no roster "
            "to resolve a claim against."
        )

    frame = pd.DataFrame(rows, columns=list(SHORT_NAME_COLUMNS))
    duplicated = frame.loc[frame["player_id"].duplicated(), "player_id"].tolist()
    if duplicated:
        raise DuplicateRecordsError(
            "Bootstrap payload declares the same persistent player code more than once: "
            f"{format_examples(duplicated)}."
        )
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["web_name"] = frame["web_name"].astype("string")
    frame["team_name"] = frame["team_name"].astype("string")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


_SCOUT_FIELDS: Final = ("code", "element_type", "scout_risks", "scout_news_link")

#: What :func:`scout_snapshot` returns. Its own tuple, so no existing contract moves.
SCOUT_COLUMNS: Final = ("player_id", "scout_risk_count", "scout_news_link_present")


def scout_snapshot(bootstrap: bytes) -> pd.DataFrame:
    """Read the source's own forward-looking risk notes, as counts and a flag.

    These two fields are structured, gameweek-stamped and currently thrown away, which is
    the only reason to read them: they are the one part of the feed that looks *forward*
    rather than recording what already happened, and they cost nothing to keep.

    What is kept is deliberately thin. The count says how many risks the source published
    for a player and the flag says whether it linked an article; neither carries a word of
    the text. A member-facing surface may not be handed free text from this path, and a
    column that held it would be one rename away from becoming a quote.

    **Absent and empty are different, and the difference decides the export.** A player the
    source published no risks for carries an empty list, and that is a real observation
    worth a zero. A payload that does not carry the field *at all* is not an observation of
    zero risks -- it is the source having renamed or dropped something -- so
    :func:`_require_fields` refuses rather than letting a column of nulls through. That is
    the same rule the evidence builder applies to its own bootstrap fields.

    **These two field names are unverified.** No capture in this repository has been read to
    confirm them; they come from the lane brief. The refusal above is what makes that
    honest: if the source spells them differently, the first real capture stops with the
    names it was looking for rather than quietly reporting that nobody has any risks.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _SCOUT_FIELDS, "Element")

    rows: list[dict[str, object]] = []
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        risks = record.get("scout_risks")
        # A list is the documented-by-inspection shape and ``None`` is how a source usually
        # spells "none of them"; both are observations. Any other type is an undocumented
        # shape, and guessing at one is how a count starts meaning something else.
        if risks is None:
            risk_count = 0
        elif isinstance(risks, list):
            risk_count = len(risks)
        else:
            raise InvalidValueError(
                f"scout_risks must be an array or absent, got {type(risks).__name__}. The "
                "shape is undocumented, so it is surfaced rather than counted as one."
            )
        link = record.get("scout_news_link")
        if link is not None and not isinstance(link, str):
            raise InvalidValueError(
                f"scout_news_link must be text or absent, got {type(link).__name__}."
            )
        rows.append(
            {
                "player_id": _integer(record, "code", "Element"),
                "scout_risk_count": risk_count,
                "scout_news_link_present": bool(link is not None and link.strip()),
            }
        )

    if not rows:
        raise DataSourceError("Bootstrap payload declares no squad-eligible players.")

    frame = pd.DataFrame(rows, columns=list(SCOUT_COLUMNS))
    duplicated = frame.loc[frame["player_id"].duplicated(), "player_id"].tolist()
    if duplicated:
        raise DuplicateRecordsError(
            "Bootstrap payload declares the same persistent player code more than once: "
            f"{format_examples(duplicated)}."
        )
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["scout_risk_count"] = frame["scout_risk_count"].astype("Int64")
    frame["scout_news_link_present"] = frame["scout_news_link_present"].astype("boolean")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


# --- registered entries and their league ---------------------------------------------
#
# Paths, not URLs. This module never fetches; the platform adapter owns the base URL and
# the transport, so declaring where a payload comes from stays separate from going to get
# it. Everything below reads bytes that are already on disk, like the rest of the module.

_PICK_FIELDS: Final = ("element", "position", "is_captain", "is_vice_captain", "multiplier")
_CHIP_FIELDS: Final = ("name", "event")
_STANDING_FIELDS: Final = ("entry", "entry_name", "player_name", "rank")
_LIVE_ELEMENT_FIELDS: Final = ("id", "stats")
_HISTORY_EVENT_FIELDS: Final = ("event", "points", "total_points")
# The two flags that together mean "this week's points are final". `finished` alone is what
# the ledger gates realized outcomes on; `data_checked` is the one that flips when bonus is
# added, and gameweek 1 sat finished-but-unchecked for eight and a half hours with every
# fixture already played. Both live in the same captured document, so the stricter reading
# costs one key.
_SCORED_EVENT_FIELDS: Final = ("id", "finished", "data_checked")

# The squad the platform publishes: fifteen picks, the first eleven of which start.
_SQUAD_SIZE: Final = 15
_STARTING_SIZE: Final = 11


def entry_endpoint_paths(entry_ids: Sequence[int], *, gameweek: int) -> Mapping[str, str]:
    """Payload name to API path for every registered entry at one gameweek.

    Three documents per entry, because they answer three different questions and the
    platform publishes them separately: the summary names the team, the history carries
    the chips a planner's windows need, and the picks are the squad itself. The
    transfers list and the opening picks, which the purchase prices are rebuilt from,
    are not here: the capture reads them in a later pass that may miss them without
    failing (``entry_transfers_endpoint_path``).

    The gameweek is the one whose picks are *known*. Per the time-of-knowledge rule in
    ``docs/data_contract.md``, the picks for gameweek N are only complete once N has been
    played, so the capture taken before the N+1 deadline reads ``event/N/picks``.
    """

    week = _positive(gameweek, "gameweek")
    identifiers = [_positive(entry_id, "entry id") for entry_id in entry_ids]
    duplicated = sorted({i for i in identifiers if identifiers.count(i) > 1})
    if duplicated:
        raise InvalidValueError(
            f"Entry ids must be distinct; {format_examples(duplicated)} appear more than once."
        )
    paths: dict[str, str] = {}
    for entry_id in identifiers:
        paths[entry_payload(entry_id)] = f"entry/{entry_id}/"
        paths[entry_history_payload(entry_id)] = f"entry/{entry_id}/history/"
        paths[entry_picks_payload(entry_id, week)] = entry_picks_endpoint_path(entry_id, week)
    return MappingProxyType(paths)


def league_standings_endpoint_path(league_id: int) -> Mapping[str, str]:
    """Payload name to API path for a classic league's first standings page."""

    identifier = _positive(league_id, "league id")
    return MappingProxyType(
        {league_standings_payload(identifier): f"leagues-classic/{identifier}/standings/"}
    )


def league_standings_page_endpoint_path(league_id: int, page: int) -> Mapping[str, str]:
    """Payload name to API path for one numbered classic-league standings page."""

    identifier = _positive(league_id, "league id")
    page_number = _positive(page, "standings page")
    return MappingProxyType(
        {
            league_standings_page_payload(identifier, page_number): (
                f"leagues-classic/{identifier}/standings/?page_standings={page_number}"
            )
        }
    )


def live_endpoint_path(gameweek: int) -> Mapping[str, str]:
    """Payload name to API path for one gameweek's live scoring document."""

    week = _positive(gameweek, "gameweek")
    return MappingProxyType({live_payload(week): f"event/{week}/live/"})


@dataclass(frozen=True, slots=True)
class LiveEventPoints:
    """What a gameweek's players have scored so far, and how far from final it is.

    The points are the platform's own running total per player. They are useful before a
    gameweek closes and they are *not* the settled outcome, so the two facts that decide
    what may be claimed from them travel in the same object rather than in a comment:

    - ``bonus_confirmed`` is false until every one of the gameweek's fixtures is finished.
      The platform adds bonus to a player's total only when his fixture finishes, so a
      score read earlier is short by up to three points per player, and short by different
      amounts for different players. That is not noise that averages out.
    - ``fixtures_finished`` against ``fixtures_total`` says how much of the gameweek is
      actually in the number, which is the difference between "your team scored 41" and
      "your team has scored 41 of what will be a larger figure".

    ``minutes_by_player`` travels here rather than in an object of its own because the two
    come out of one ``stats`` blob and because neither is sufficient alone: the platform's
    own score replaces a starter who played no minutes with a bench player, so a caller
    holding the points and not the minutes cannot say which eleven the points belong to.
    Which is why the key sets must match exactly -- a player whose minutes were dropped
    would read as "did not play", and the rule would field a substitute for a man who was
    on the pitch. This object supplies that rule's inputs; it does not apply it.
    """

    gameweek: int
    points_by_player: Mapping[int, int]
    minutes_by_player: Mapping[int, int]
    bonus_confirmed: bool
    fixtures_finished: int
    fixtures_total: int
    source_snapshot_id: str | None = None

    def __post_init__(self) -> None:
        if not self.points_by_player:
            raise InvalidValueError(
                f"Live payload for gameweek {self.gameweek} carries no player points."
            )
        if set(self.minutes_by_player) != set(self.points_by_player):
            scored = set(self.points_by_player) - set(self.minutes_by_player)
            timed = set(self.minutes_by_player) - set(self.points_by_player)
            raise InvalidValueError(
                f"Gameweek {self.gameweek} reports points and minutes for different "
                f"players: {len(scored)} with points and no minutes "
                f"({format_examples(sorted(scored))}), {len(timed)} the other way "
                f"({format_examples(sorted(timed))}). A missing minute count reads as "
                "'did not play', which is how a substitution gets fabricated."
            )
        negative = sorted(player for player, played in self.minutes_by_player.items() if played < 0)
        if negative:
            raise InvalidValueError(
                f"Gameweek {self.gameweek} reports negative minutes for "
                f"{format_examples(negative)}."
            )
        if self.fixtures_total < 1:
            raise InvalidValueError(
                f"Gameweek {self.gameweek} has no fixtures in the captured fixtures "
                "payload, so a live score for it describes nothing."
            )
        if not 0 <= self.fixtures_finished <= self.fixtures_total:
            raise InvalidValueError(
                f"Gameweek {self.gameweek} reports {self.fixtures_finished} finished "
                f"fixtures of {self.fixtures_total}."
            )
        if self.bonus_confirmed and self.fixtures_finished != self.fixtures_total:
            raise InvalidValueError(
                f"Gameweek {self.gameweek} claims confirmed bonus while "
                f"{self.fixtures_total - self.fixtures_finished} of its fixtures are "
                "unfinished. Bonus is confirmed per fixture, so the claim cannot hold "
                "before all of them are."
            )


def fpl_live_event_points(
    live: bytes,
    fixtures: bytes,
    *,
    gameweek: int,
    source_snapshot_id: str | None = None,
) -> LiveEventPoints:
    """Return one gameweek's running player points and minutes from its captured live document.

    Both documents are required, and the second one is the point. The live payload is a
    bare ``{"elements": [...]}`` with **no gameweek of its own** -- the platform identifies
    it only by the URL it was fetched from. So this module cannot verify that a payload
    named for gameweek N describes gameweek N, and pretending otherwise would be worse
    than saying it. What the fixtures payload does give is the gameweek's own progress,
    which is the caveat a reader of these points actually needs.

    Auto-substitutions are deliberately not modelled here, and the minutes do not change
    that. This returns points *and* minutes per player, which is what a substitution rule
    needs; which eleven those points are counted for stays a decision the ledger owns.
    Supplying an input is not the same as applying a rule, and keeping the two apart is
    what lets one caller score the named eleven and another the platform's, from one
    reading of one payload.

    ``minutes`` comes from the live document rather than from ``bootstrap-static`` because
    the bootstrap's counter is season-cumulative. It equals the gameweek's minutes for
    gameweek one and for no other, and a rule built on that coincidence would be silently
    wrong from gameweek two onward.
    """

    week = _positive(gameweek, "gameweek")
    records = _records(_document(live, "Live"), "elements", "Live element")
    _require_fields(records, _LIVE_ELEMENT_FIELDS, "Live element")

    points: dict[int, int] = {}
    minutes: dict[int, int] = {}
    for record in records:
        player = _integer(record, "id", "Live element")
        stats = record.get("stats")
        if not isinstance(stats, dict):
            raise DataSourceError(
                f"Live element {player} carries a {type(stats).__name__} 'stats' section "
                "rather than an object; the adapter reads its total_points and minutes."
            )
        if player in points:
            raise DuplicateRecordsError(
                f"Live payload for gameweek {week} declares player {player} more than once."
            )
        points[player] = _integer(stats, "total_points", f"Live element {player} stats")
        # Read rather than defaulted when absent. A player silently given zero minutes
        # reads as "did not play", and the substitution rule downstream would field a
        # bench player for someone who was on the pitch -- a wrong eleven, not a gap.
        minutes[player] = _integer(stats, "minutes", f"Live element {player} stats")

    finished, total = _gameweek_fixture_progress(fixtures, gameweek=week)
    return LiveEventPoints(
        gameweek=week,
        points_by_player=MappingProxyType(dict(sorted(points.items()))),
        minutes_by_player=MappingProxyType(dict(sorted(minutes.items()))),
        bonus_confirmed=finished == total,
        fixtures_finished=finished,
        fixtures_total=total,
        source_snapshot_id=source_snapshot_id,
    )


#: What a settled outcome reads out of one live element's ``stats`` blob. A superset of
#: what :func:`fpl_live_event_points` needs, because that function answers "what has this
#: squad scored so far" while a settled outcome has to separate *appearing* from
#: *starting* -- and only ``starts`` can do that. A payload missing any of the three stops
#: the run and names the field, rather than yielding a column of nulls: a settled outcome
#: table whose start column is empty is exactly the table nobody can measure rotation on.
_LIVE_OUTCOME_STATS_FIELDS: Final = ("minutes", "starts", "total_points")

#: What the live document alone can say about a player's gameweek. The artifact adds the
#: pre-deadline availability columns on top; these are the outcome half.
LIVE_OUTCOME_COLUMNS: Final = (
    "player_id",
    "appearance",
    "start",
    "minutes",
    "total_points",
)


def live_event_outcomes(live: bytes, bootstrap: bytes, *, gameweek: int) -> pd.DataFrame:
    """Return one settled gameweek's per-player outcome, keyed on the persistent code.

    Deliberately separate from :func:`fpl_live_event_points`, which keys on the per-season
    element ``id`` and reads points and minutes alone. Both differences matter here: an
    outcome recorded this week is read again next season, so it has to name a player by the
    identity that survives a transfer window; and rotation is a question about *starting*,
    which minutes cannot answer -- a substitute who played sixty minutes and a starter who
    played sixty are the same row without ``starts``.

    ``appearance`` is derived from minutes rather than read, because that is the basis the
    rest of this repository already uses and the payload publishes no separate flag this
    adapter has been shown to carry. ``start`` is read, never derived: minutes above zero
    is not a start, and inferring one would invent the very label the measurement is about.

    Nothing here decides whether the gameweek is settled. :func:`scored_gameweeks` owns
    that, from the bootstrap's own ``finished`` and ``data_checked`` flags, and a caller
    that skips it would be recording a running total as a final one.
    """

    week = _positive(gameweek, "gameweek")
    codes = player_codes(bootstrap)
    records = _records(_document(live, "Live"), "elements", "Live element")
    _require_fields(records, _LIVE_ELEMENT_FIELDS, "Live element")

    rows: list[dict[str, object]] = []
    # Older captured documents may predate card metadata. Preserve that legacy
    # shape, but refuse a partially supplied card contract rather than invent zeros.
    include_cards = any(
        isinstance(card_stats := record.get("stats"), dict)
        and any(key in card_stats for key in ("yellow_cards", "red_cards"))
        for record in records
    )
    for record in records:
        element = _integer(record, "id", "Live element")
        stats = record.get("stats")
        if not isinstance(stats, dict):
            raise DataSourceError(
                f"Live element {element} carries a {type(stats).__name__} 'stats' section "
                "rather than an object; the adapter reads its minutes, starts and points."
            )
        _require_fields((stats,), _LIVE_OUTCOME_STATS_FIELDS, f"Live element {element} stats")
        if element not in codes:
            raise DataSourceError(
                f"The captured bootstrap names no element {element}, which the live payload "
                f"for gameweek {week} scores. The two documents describe different squads, "
                "so the code this row would be filed under is unknown rather than missing."
            )
        # No duplicate guard here: :func:`player_codes` refuses a repeated id *and* a
        # repeated code, so the mapping it returns is injective and two elements cannot
        # arrive at one code. A check that can never fire is a dead branch, not a safeguard.
        player = codes[element]
        minutes = _integer(stats, "minutes", f"Live element {element} stats")
        if minutes < 0:
            raise InvalidValueError(
                f"Gameweek {week} reports {minutes} minutes for player {player}."
            )
        starts = _integer(stats, "starts", f"Live element {element} stats")
        rows.append(
            {
                "player_id": player,
                "appearance": minutes > 0,
                "start": starts > 0,
                "minutes": minutes,
                "total_points": _integer(stats, "total_points", f"Live element {element} stats"),
            }
        )

        if include_cards:
            counts = [
                _integer(stats, key, f"Live element {element} stats")
                for key in ("yellow_cards", "red_cards")
            ]
            if any(value < 0 for value in counts):
                raise InvalidValueError("Card counts must be non-negative.")
            rows[-1]["card_participation"] = any(value > 0 for value in counts)

    if not rows:
        raise DataSourceError(
            f"Live payload for gameweek {week} scores no players, so it describes no outcome."
        )

    columns = [*LIVE_OUTCOME_COLUMNS, *(["card_participation"] if include_cards else [])]
    frame = pd.DataFrame(rows, columns=columns)
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["appearance"] = frame["appearance"].astype("boolean")
    frame["start"] = frame["start"].astype("boolean")
    frame["minutes"] = frame["minutes"].astype("int64")
    frame["total_points"] = frame["total_points"].astype("int64")
    return frame.sort_values("player_id", kind="stable").reset_index(drop=True)


def build_live_player_history(
    bootstrap: bytes,
    fixtures: bytes,
    event_payloads: Mapping[int, bytes],
    *,
    season: str,
    target_gameweek: int,
    source_snapshot_id: str | None = None,
) -> tuple[pd.DataFrame, tuple[int, ...]]:
    """Build canonical prior-outcome rows plus an empty target row for live scoring.

    Only players present in every supplied historical live payload receive history. If a
    player is absent from one payload, their whole history is omitted and the prediction
    layer must use its explicit fallback for that player; treating a missing row as zero
    minutes would manufacture an appearance outcome. The target rows carry zeros solely
    as placeholders: shifted feature builders cannot read a target row's own outcome.
    """

    target = _positive(target_gameweek, "target_gameweek")
    declared_season = _require_season(season)
    weeks = tuple(sorted(event_payloads))
    if not weeks:
        raise DataSourceError("Live component history requires at least one completed gameweek.")
    if any(
        isinstance(week, bool) or not isinstance(week, int) or not 1 <= week < target
        for week in weeks
    ):
        raise InvalidValueError(
            f"Live component history weeks must be positive and earlier than GW{target}: "
            f"{list(weeks)!r}."
        )

    roster = player_snapshot(bootstrap)
    roster_by_code = {int(record["player_id"]): record for record in roster.to_dict("records")}
    element_to_code = player_codes(bootstrap)
    live_by_week: dict[int, LiveEventPoints] = {}
    complete_codes = set(int(value) for value in roster["player_id"].tolist())
    for week in weeks:
        live = fpl_live_event_points(
            event_payloads[week],
            fixtures,
            gameweek=week,
            source_snapshot_id=source_snapshot_id,
        )
        if not live.bonus_confirmed:
            raise IncompleteLiveHistoryError(
                f"Gameweek {week} is not fully settled in capture {source_snapshot_id!r}; "
                "component history cannot treat provisional points as outcomes."
            )
        unknown = sorted(set(live.points_by_player) - set(element_to_code))
        if unknown:
            raise DataSourceError(
                f"Gameweek {week} live points name element ids absent from bootstrap: "
                f"{format_examples(unknown)}."
            )
        available = {
            element_to_code[element]
            for element in live.points_by_player
            if element_to_code[element] in roster_by_code
        }
        complete_codes &= available
        live_by_week[week] = live

    roster_codes = set(int(value) for value in roster["player_id"].tolist())
    incomplete = tuple(sorted(roster_codes - complete_codes))
    rows: list[dict[str, object]] = []
    code_to_element = {code: element for element, code in element_to_code.items()}
    for week in weeks:
        live = live_by_week[week]
        for code in sorted(complete_codes):
            player = roster_by_code[code]
            element = code_to_element[code]
            rows.append(
                {
                    "season": declared_season,
                    "gameweek": week,
                    "player_id": code,
                    "name": player["name"],
                    "team_id": player["team_id"],
                    "position": player["position"],
                    "price_tenths": int(player["price_tenths"]),
                    "minutes": int(live.minutes_by_player[element]),
                    "total_points": int(live.points_by_player[element]),
                }
            )
    for player in roster.to_dict("records"):
        rows.append(
            {
                "season": declared_season,
                "gameweek": target,
                "player_id": int(player["player_id"]),
                "name": player["name"],
                "team_id": player["team_id"],
                "position": player["position"],
                "price_tenths": int(player["price_tenths"]),
                "minutes": 0,
                "total_points": 0,
            }
        )
    frame = pd.DataFrame(rows)
    frame["season"] = frame["season"].astype("string")
    frame["gameweek"] = frame["gameweek"].astype("int64")
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["name"] = frame["name"].astype("string")
    frame["team_id"] = frame["team_id"].astype("string")
    frame["position"] = frame["position"].astype("string")
    for column in ("price_tenths", "minutes", "total_points"):
        frame[column] = frame[column].astype("int64")
    return (
        frame.sort_values(["season", "gameweek", "player_id"], kind="stable").reset_index(
            drop=True
        ),
        incomplete,
    )


def _gameweek_fixture_progress(fixtures: bytes, *, gameweek: int) -> tuple[int, int]:
    """How many of one gameweek's fixtures are finished, and how many there are."""

    records = _array_records(fixtures, "Fixture")
    _require_fields(records, ("event", "finished"), "Fixture")
    mine = [record for record in records if record.get("event") == gameweek]
    finished = sum(1 for record in mine if _boolean(record, "finished", "Fixture"))
    return finished, len(mine)


@dataclass(frozen=True, slots=True)
class LeagueStanding:
    """One member of a classic league, as the standings page reports them."""

    entry_id: int
    entry_name: str
    player_name: str
    rank: int
    rank_sort: int | None = None
    last_rank: int | None = None
    """Previous rank as captured; missing, null and the zero sentinel mean unavailable."""


def _previous_league_rank(record: Mapping[str, object]) -> int | None:
    if record.get("last_rank") is None:
        return None
    previous = _integer(record, "last_rank", "League standing")
    if previous < 0:
        raise InvalidValueError("League standing last_rank cannot be negative.")
    return previous or None


@dataclass(frozen=True, slots=True)
class LeagueStandingsPage:
    """One verified page of a classic league's ordered standings."""

    page: int
    has_next: bool
    members: tuple[LeagueStanding, ...]
    last_updated_data: str


def fpl_league_standings_page(
    standings: bytes,
    *,
    league_id: int,
    expected_page: int,
) -> LeagueStandingsPage:
    """Read one numbered standings page while preserving the source's total order."""

    identifier = _positive(league_id, "league id")
    requested_page = _positive(expected_page, "standings page")
    document = _document(standings, "League standings")
    league = document.get("league")
    if not isinstance(league, dict) or league.get("id") != identifier:
        raise DataSourceError(f"League standings page must declare league {identifier}.")
    section = document.get("standings")
    if not isinstance(section, dict):
        raise DataSourceError("League standings payload must carry a 'standings' object.")
    page = _integer(section, "page", "League standings")
    if page != requested_page:
        raise DataSourceError(
            f"League standings payload is page {page}, not requested page {requested_page}."
        )
    has_next = _boolean(section, "has_next", "League standings")
    records = _records(section, "results", "League standing")
    _require_fields(records, (*_STANDING_FIELDS, "rank_sort"), "League standing")

    members: list[LeagueStanding] = []
    seen_entries: set[int] = set()
    seen_order: set[int] = set()
    for record in records:
        entry_id = _positive(_integer(record, "entry", "League standing"), "entry id")
        rank_sort = _positive(_integer(record, "rank_sort", "League standing"), "rank_sort")
        if entry_id in seen_entries:
            raise DuplicateRecordsError(
                f"League {identifier} page {page} lists entry {entry_id} more than once."
            )
        if rank_sort in seen_order:
            raise DuplicateRecordsError(
                f"League {identifier} page {page} repeats rank_sort {rank_sort}."
            )
        seen_entries.add(entry_id)
        seen_order.add(rank_sort)
        members.append(
            LeagueStanding(
                entry_id=entry_id,
                entry_name=_text(record, "entry_name", "League standing"),
                player_name=_text(record, "player_name", "League standing"),
                rank=_positive(_integer(record, "rank", "League standing"), "rank"),
                rank_sort=rank_sort,
                last_rank=_previous_league_rank(record),
            )
        )
    updated = document.get("last_updated_data")
    if not isinstance(updated, str) or not updated.strip():
        raise DataSourceError(
            "League standings payload must carry a non-empty last_updated_data timestamp."
        )
    return LeagueStandingsPage(
        page=page,
        has_next=has_next,
        members=tuple(members),
        last_updated_data=updated.strip(),
    )


def fpl_league_name(standings: bytes, *, league_id: int) -> str | None:
    """The league's own name as its standings payload states it, or ``None``.

    A payload that declares another league is refused, as the member reader refuses it.
    A payload that states no name, or a blank one, has no name: the caller says so in
    its own words rather than this reader inventing one.
    """

    identifier = _positive(league_id, "league id")
    league = _document(standings, "League standings").get("league")
    if not isinstance(league, dict):
        return None
    declared = league.get("id")
    if isinstance(declared, int) and not isinstance(declared, bool) and declared != identifier:
        raise DataSourceError(
            f"League standings payload declares league {declared}, not {identifier}."
        )
    name = league.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    return name.strip()


def fpl_league_standings(standings: bytes, *, league_id: int) -> tuple[LeagueStanding, ...]:
    """Return a classic league's members, in the order the page ranks them.

    Refuses a truncated league rather than returning part of one. Captures with multiple
    pages use ``fpl_captured_league_standings``; callers holding only the first page must
    not silently omit the rest of the league.
    """

    identifier = _positive(league_id, "league id")
    document = _document(standings, "League standings")
    league = document.get("league")
    if isinstance(league, dict):
        declared = league.get("id")
        if isinstance(declared, int) and not isinstance(declared, bool) and declared != identifier:
            raise DataSourceError(
                f"League standings payload declares league {declared}, not {identifier}. "
                "A payload named for one league and describing another would seed the "
                "wrong registry."
            )
    section = document.get("standings")
    if not isinstance(section, dict):
        raise DataSourceError(
            "League standings payload must carry a 'standings' object, got "
            f"{type(section).__name__}."
        )
    if section.get("has_next") is True:
        raise DataSourceError(
            f"League {identifier} has more standings pages than this capture holds. Only "
            "the first page is captured, so seeding from it would omit members; capture "
            "the remaining pages before reading this league."
        )
    records = _records(section, "results", "League standing")
    _require_fields(records, _STANDING_FIELDS, "League standing")

    members: list[LeagueStanding] = []
    seen: set[int] = set()
    for record in records:
        entry_id = _positive(_integer(record, "entry", "League standing"), "entry id")
        if entry_id in seen:
            raise DuplicateRecordsError(
                f"League {identifier} standings list entry {entry_id} more than once."
            )
        seen.add(entry_id)
        members.append(
            LeagueStanding(
                entry_id=entry_id,
                entry_name=_text(record, "entry_name", "League standing"),
                player_name=_text(record, "player_name", "League standing"),
                rank=_integer(record, "rank", "League standing"),
                last_rank=_previous_league_rank(record),
            )
        )
    return tuple(members)


MAX_PUBLISHED_LEAGUE_MEMBERS = 1000
MAX_PUBLISHED_LEAGUE_PAGES = 20


def fpl_captured_league_standings(
    payloads: Mapping[str, bytes], *, league_id: int
) -> tuple[LeagueStanding, ...]:
    """Read the complete bounded league, refusing missing or inconsistent pages.

    Old one-page captures keep their original reader and ordering. Numbered extra pages
    must share one source update timestamp and a continuous rank_sort, with each entry
    occurring once. No member can silently disappear at a page boundary.
    """

    first_name = league_standings_payload(league_id)
    first = payloads.get(first_name)
    if first is None:
        raise DataSourceError(f"Missing captured standings: {first_name}.")
    section = _document(first, "League standings").get("standings")
    if not isinstance(section, dict) or section.get("has_next") is not True:
        members = fpl_league_standings(first, league_id=league_id)
        if len(members) > MAX_PUBLISHED_LEAGUE_MEMBERS:
            raise DataSourceError(f"League {league_id} exceeds 1000 members.")
        return members

    collected: list[LeagueStanding] = []
    seen: set[int] = set()
    updated: str | None = None
    for number in range(1, MAX_PUBLISHED_LEAGUE_PAGES + 1):
        name = first_name if number == 1 else league_standings_page_payload(league_id, number)
        content = payloads.get(name)
        if content is None:
            raise DataSourceError(f"Missing captured standings page: {name}.")
        page = fpl_league_standings_page(content, league_id=league_id, expected_page=number)
        if updated is not None and page.last_updated_data != updated:
            raise DataSourceError(f"League {league_id} standings changed between pages.")
        updated = page.last_updated_data
        if not page.members:
            raise DataSourceError(f"League {league_id} standings page {number} is empty.")
        for member in page.members:
            if member.entry_id in seen:
                raise DuplicateRecordsError(f"League {league_id} repeats entry {member.entry_id}.")
            if member.rank_sort != len(collected) + 1:
                raise DataSourceError(f"League {league_id} has a gap or overlap in rank_sort.")
            seen.add(member.entry_id)
            collected.append(member)
            if len(collected) > MAX_PUBLISHED_LEAGUE_MEMBERS:
                raise DataSourceError(f"League {league_id} exceeds 1000 members.")
        if not page.has_next:
            return tuple(collected)
    raise DataSourceError(f"League {league_id} exceeds the 20-page / 1000-member limit.")


@dataclass(frozen=True, slots=True)
class EntryGameweekPoints:
    """One entry's score for one played gameweek, as that entry's own history states it.

    Read from ``entry/{id}/history/`` rather than from the league standings for two
    reasons that are properties of the documents rather than preferences. The history row
    **names the gameweek it belongs to**, while the standings' ``event_total`` names none
    and would have to be assumed to mean the current week — and the published members view
    is labelled with the *upcoming* gameweek, so an unlabelled score lands under the wrong
    week's heading. And the standings table carries ``last_updated_data``, which in the
    capture this was built against was thirteen hours older than the capture itself; the
    entry documents are fetched in the same pass as the picks.

    ``points`` is the week's **gross** score: the transfer cost has not been taken off.
    The source's own arithmetic says so — ``total_points`` advances by ``points`` minus
    ``event_transfers_cost`` (in the 2026-09-07 capture a 78-point week with a 4-point
    cost moved the total by 74, and every row of the fifteen histories held agrees). The
    cost travels as ``transfer_cost`` so a caller can state the net week, the number our
    ledger records; it is ``None`` only when the row carries no ``event_transfers_cost``
    at all, which the live source never omits. A negative ``points`` is read rather than
    refused — refusing it would be the same class of error as inventing a positive one.
    """

    entry_id: int
    gameweek: int
    points: int
    total_points: int
    transfer_cost: int | None = None


def fpl_entry_history_points(history: bytes, *, entry_id: int) -> tuple[EntryGameweekPoints, ...]:
    """Return one entry's played gameweeks, in gameweek order.

    Only weeks the source has actually played appear in ``current``; an unplayed week is
    absent rather than zero, and this function preserves that — a caller asking for a week
    that is not here gets nothing back, which is the honest answer.
    """

    identifier = _positive(entry_id, "entry id")
    document = _document(history, "Entry history")
    records = _records(document, "current", "Entry history")
    _require_fields(records, _HISTORY_EVENT_FIELDS, "Entry history")
    weeks: list[EntryGameweekPoints] = []
    seen: set[int] = set()
    for record in records:
        gameweek = _positive(_integer(record, "event", "Entry history"), "gameweek")
        if gameweek in seen:
            raise DuplicateRecordsError(
                f"Entry {identifier} history lists gameweek {gameweek} more than once."
            )
        seen.add(gameweek)
        weeks.append(
            EntryGameweekPoints(
                entry_id=identifier,
                gameweek=gameweek,
                points=_integer(record, "points", "Entry history"),
                total_points=_integer(record, "total_points", "Entry history"),
                transfer_cost=(
                    _integer(record, "event_transfers_cost", "Entry history")
                    if "event_transfers_cost" in record
                    else None
                ),
            )
        )
    return tuple(sorted(weeks, key=lambda week: week.gameweek))


def scored_gameweeks(bootstrap: bytes) -> frozenset[int]:
    """Return the gameweeks whose points are final: finished **and** checked.

    ``finished`` alone is not enough for a score published to a reader, nor for the realized
    outcome ``live/ledger.py`` records, which requires both flags as well. Bonus is added per
    fixture, so a score read before it lands is short by up to three points per player and
    short by *different* amounts for different players: biased rather than noisy, and it does
    not average out across a squad. Gameweek 1 was measured sitting at ``finished: false,
    data_checked: false`` eight and a half hours after its last kick-off with every fixture at
    ninety minutes, so the gap this guards against is hours wide rather than minutes.
    """

    document = _document(bootstrap, "Bootstrap")
    records = _records(document, "events", "Bootstrap event")
    _require_fields(records, _SCORED_EVENT_FIELDS, "Bootstrap event")
    scored: set[int] = set()
    for record in records:
        if _boolean(record, "finished", "Bootstrap event") and _boolean(
            record, "data_checked", "Bootstrap event"
        ):
            scored.add(_positive(_integer(record, "id", "Bootstrap event"), "gameweek"))
    return frozenset(scored)


def completed_gameweeks(fixtures: bytes) -> frozenset[int]:
    """Return the gameweeks whose every match is over with its bonus in, by the fixtures.

    A fixture's ``finished`` turns true once the match is over and its bonus is added, after
    ``finished_provisional`` at the final whistle. It is the flag
    ``LiveEventPoints.bonus_confirmed`` counts, so a week this names is one whose live
    document the component history already accepts. The event flags :func:`scored_gameweeks`
    reads turn true many hours later, after the game's own check of the week: on 4 December
    2026 every fixture of gameweek 13 was finished, bonus included, while its event still
    said ``finished: false, data_checked: false`` thirteen hours after the last kick-off.

    The two answer different questions. A reader that only needs the week to be over asks
    this one: the next week's projection, the gate that starts its run, and the published
    points, league table and history, which move to a week once its matches are over
    (:func:`gameweek_is_over`). A reader that records a final score, the season ledger and
    every measurement, still asks :func:`scored_gameweeks`, because the check can still
    correct a point.

    A match postponed out of its gameweek carries no ``event`` and belongs to no week, as in
    the game, and a week with no fixture is not completed.
    """

    records = _array_records(fixtures, "Fixture")
    _require_fields(records, ("event", "finished"), "Fixture")
    over: dict[int, bool] = {}
    for record in records:
        if record.get("event") is None:
            continue
        week = _positive(_integer(record, "event", "Fixture"), "gameweek")
        over[week] = _boolean(record, "finished", "Fixture") and over.get(week, True)
    return frozenset(week for week, finished in over.items() if finished)


def gameweek_is_checked(payloads: Mapping[str, bytes], gameweek: int) -> bool:
    """Whether a capture's event list says the week is finished and checked."""

    return gameweek in scored_gameweeks(payloads[BOOTSTRAP_PAYLOAD])


def gameweek_is_finalised(payloads: Mapping[str, bytes], gameweek: int) -> bool:
    """Whether a capture's event list calls the week ``finished``, checked or not.

    The game applies its automatic substitutions and vice-captains when it finalises a
    week, so from here on an entry's own history row is the week as the game scores it.
    Before it, with every match over, the row is short for an entry whose starter did not
    play.
    """

    records = _records(_document(payloads[BOOTSTRAP_PAYLOAD], "Bootstrap"), "events", "Event")
    return any(
        record.get("id") == gameweek and record.get("finished") is True for record in records
    )


def captured_completed_gameweeks(payloads: Mapping[str, bytes]) -> frozenset[int]:
    """The weeks every match of which is finished in a capture's own fixture list.

    A capture that holds no fixture list, or one that does not read, names no week: the
    reader then waits for the event flags, as it did before fixtures were read.
    """

    fixtures = payloads.get(FIXTURES_PAYLOAD)
    if fixtures is None:
        return frozenset()
    try:
        return completed_gameweeks(fixtures)
    except DataError:
        return frozenset()


def gameweek_matches_are_over(payloads: Mapping[str, bytes], gameweek: int) -> bool:
    """Whether every match of the week is finished in a capture's fixture list."""

    return gameweek in captured_completed_gameweeks(payloads)


def gameweek_is_over(payloads: Mapping[str, bytes], gameweek: int) -> bool:
    """Whether a capture shows the week over by either answer: its check, or its fixtures.

    The reader of a published result asks this one. The points, the league table and the
    history move to a week once its matches are over and do not wait for the game's check;
    a figure published in between can change by a few points when the check lands. A
    reader that records a final score, the season ledger and every measurement, still asks
    :func:`scored_gameweeks`.
    """

    return gameweek_is_checked(payloads, gameweek) or gameweek_matches_are_over(payloads, gameweek)


def _chips_used(history: bytes, *, entry_id: int) -> Mapping[str, tuple[int, ...]]:
    """Chip name to the gameweeks it was played, from the entry's season history."""

    document = _document(history, "Entry history")
    chips = document.get("chips")
    if not isinstance(chips, list):
        raise DataSourceError(
            f"Entry {entry_id} history must carry a 'chips' array, got "
            f"{type(chips).__name__}. An entry that has played no chip publishes an empty "
            "array, so a missing section is a changed payload rather than an unused chip."
        )
    records = tuple(record for record in chips if isinstance(record, dict))
    if len(records) != len(chips):
        raise DataSourceError(f"Entry {entry_id} history has non-object entries in 'chips'.")
    _require_fields(records, _CHIP_FIELDS, "Entry chip")
    played: dict[str, list[int]] = {}
    for record in records:
        name = _text(record, "name", "Entry chip")
        if not name:
            raise InvalidValueError(f"Entry {entry_id} played a chip with an empty name.")
        played.setdefault(name, []).append(_integer(record, "event", "Entry chip"))
    return MappingProxyType({name: tuple(sorted(events)) for name, events in played.items()})


FREE_HIT_CHIP: Final = "freehit"
CAPTURED_SQUAD_BASIS: Final = "captured"

_TRANSFER_ROW_FIELDS: Final = ("event", "event_transfers", "event_transfers_cost")


@dataclass(frozen=True, slots=True)
class EntryTransferWeek:
    """One gameweek's row of an entry's season history: how many transfers it made and
    the points the game charged for them."""

    transfers: int
    cost: int
    bank: int | None = None
    """The bank after the week's transfers, in tenths, or None when the row states none
    or states it as anything but an integer.

    Read when present and never required, so a history without it still answers the
    banking model; the purchase-price rebuild needs it and says so when it is absent. In a
    Free Hit week the source reports the bank from before the chip (two real entries,
    2026-10-05), because the chip's squad and bank revert after the week.
    """


@dataclass(frozen=True, slots=True)
class EntryTransferHistory:
    """The transfer rows and chips of one entry's season history, as the endpoint reports
    them: the raw inputs of the banking model in ``squadopt.live.banking``, which derives
    the free transfers held. This layer parses the document; it does not model the rules."""

    entry_id: int
    weeks: Mapping[int, EntryTransferWeek]
    """Gameweek to its transfers and cost, every row the history carries."""
    chips_used: Mapping[str, tuple[int, ...]]


def entry_transfer_history(history: bytes, *, entry_id: int) -> EntryTransferHistory:
    """Parse an entry's season history into its per-gameweek transfer rows and chips."""

    identifier = _positive(entry_id, "entry id")
    document = _document(history, "Entry history")
    current = document.get("current")
    if not isinstance(current, list):
        raise DataSourceError(
            f"Entry {identifier} history must carry a 'current' array, got "
            f"{type(current).__name__}."
        )
    rows = tuple(record for record in current if isinstance(record, dict))
    if len(rows) != len(current):
        raise DataSourceError(f"Entry {identifier} history has non-object entries in 'current'.")
    _require_fields(rows, _TRANSFER_ROW_FIELDS, "Entry history")
    by_week: dict[int, EntryTransferWeek] = {}
    for record in rows:
        event = _positive(_integer(record, "event", "Entry history"), "gameweek")
        if event in by_week:
            raise DuplicateRecordsError(
                f"Entry {identifier} history lists gameweek {event} more than once."
            )
        # Never required, so a null or malformed bank leaves the purchase-price rebuild to
        # refuse with its reason rather than making the whole history unreadable.
        bank = record.get("bank")
        by_week[event] = EntryTransferWeek(
            transfers=_integer(record, "event_transfers", "Entry history"),
            cost=_integer(record, "event_transfers_cost", "Entry history"),
            bank=bank if isinstance(bank, int) and not isinstance(bank, bool) else None,
        )
    return EntryTransferHistory(
        entry_id=identifier,
        weeks=MappingProxyType(by_week),
        chips_used=_chips_used(history, entry_id=identifier),
    )


# --- the transfers list and the prices it is read against -----------------------------
#
# The raw inputs of the purchase-price rebuild in ``squadopt.live.purchase_prices``. This
# layer parses them; the replay, and the checks that decide whether its answer is trusted,
# are the model's.

_TRANSFER_FIELDS: Final = (
    "element_in",
    "element_in_cost",
    "element_out",
    "element_out_cost",
    "entry",
    "event",
    "time",
)
_ELEMENT_PRICE_FIELDS: Final = ("id", "now_cost", "cost_change_start")


@dataclass(frozen=True, slots=True)
class EntryTransfer:
    """One row of an entry's transfers list: who left, who came, and at what prices.

    ``element_in_cost`` is what the member paid for the incoming player and
    ``element_out_cost`` what the sale of the outgoing one raised, both in tenths and both
    as the source states them. ``event`` is the gameweek whose deadline the transfer was
    made for, and ``time_utc`` the instant it was made.
    """

    event: int
    element_in: int
    element_in_cost: int
    element_out: int
    element_out_cost: int
    time_utc: str


def entry_transfers_endpoint_path(entry_id: int) -> str:
    """API path of one entry's transfers list."""

    return f"entry/{_positive(entry_id, 'entry id')}/transfers/"


def _cost(record: Mapping[str, object], key: str, label: str) -> int:
    value = _integer(record, key, label)
    if value < 0:
        raise InvalidValueError(f"{label} field {key!r} must not be negative, got {value}.")
    return value


def entry_transfers(payload: bytes, *, entry_id: int) -> tuple[EntryTransfer, ...]:
    """Parse ``entry/{id}/transfers/`` into the entry's transfers, in the order they were made.

    The top level is an array and an empty one is an answer: a member who has made no
    transfer is listed as ``[]``. That is why this does not share ``_array_records``, which
    reads an empty array as a changed payload.

    The source lists the newest first; the rows come back in time order instead, compared
    as instants rather than as text. The canonical spelling drops a zero fraction of a
    second, so as text ``...:02Z`` would sort after ``...:02.775205Z``. Rows stamped with
    the same instant keep the document's order, and nothing here reads meaning into it.
    """

    identifier = _positive(entry_id, "entry id")
    label = f"Entry {identifier} transfer"
    if not isinstance(payload, bytes):
        raise DataSourceError(f"{label}s payload must be raw bytes, got {type(payload).__name__}.")
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DataSourceError(f"{label}s payload is not valid UTF-8 JSON: {error}") from error
    if not isinstance(parsed, list):
        raise DataSourceError(
            f"{label}s payload must be a JSON array, got {type(parsed).__name__}. An entry "
            "that has made no transfer publishes an empty array."
        )
    non_objects = [index for index, record in enumerate(parsed) if not isinstance(record, dict)]
    if non_objects:
        raise DataSourceError(
            f"{label}s payload has non-object entries at indexes {format_examples(non_objects)}."
        )
    records = tuple(record for record in parsed if isinstance(record, dict))
    _require_fields(records, _TRANSFER_FIELDS, "Entry transfer")

    transfers: list[EntryTransfer] = []
    seen: set[EntryTransfer] = set()
    for record in records:
        declared = _integer(record, "entry", label)
        if declared != identifier:
            raise DataSourceError(f"Entry {identifier} transfers list a row for entry {declared}.")
        transfer = EntryTransfer(
            event=_positive(_integer(record, "event", label), "gameweek"),
            element_in=_positive(_integer(record, "element_in", label), "element id"),
            element_in_cost=_cost(record, "element_in_cost", label),
            element_out=_positive(_integer(record, "element_out", label), "element id"),
            element_out_cost=_cost(record, "element_out_cost", label),
            time_utc=normalize_utc_timestamp(record.get("time"), label=f"{label} time"),
        )
        if transfer.element_in == transfer.element_out:
            raise InvalidValueError(
                f"Entry {identifier} lists a gameweek {transfer.event} transfer that sells "
                f"and buys element {transfer.element_in}."
            )
        if transfer in seen:
            raise DuplicateRecordsError(
                f"Entry {identifier} lists the transfer of element {transfer.element_out} "
                f"for {transfer.element_in} at {transfer.time_utc} more than once."
            )
        seen.add(transfer)
        transfers.append(transfer)
    return tuple(sorted(transfers, key=lambda transfer: as_instant(transfer.time_utc)))


@dataclass(frozen=True, slots=True)
class ElementPrice:
    """One element's price at the capture and at the start of the season, in tenths."""

    current_tenths: int
    start_tenths: int


def element_prices(bootstrap: bytes) -> Mapping[int, ElementPrice]:
    """Return every element's current and start price, keyed by element id.

    ``now_cost`` is the price at the capture and ``cost_change_start`` how far it has moved
    since the season's first price, so the start price is their difference. Prices do not
    move before the opening deadline, so a squad built before it paid the start price for
    every player. Keyed by element id rather than by code, because the transfers list and
    the picks name players by element id. Like :func:`player_codes` this is a translation
    table and keeps every element the payload names.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, _ELEMENT_PRICE_FIELDS, "Element")
    prices: dict[int, ElementPrice] = {}
    for record in records:
        identifier = _integer(record, "id", "Element")
        if identifier in prices:
            raise DuplicateRecordsError(
                f"Bootstrap payload declares element id {identifier} more than once."
            )
        current = _integer(record, "now_cost", "Element")
        start = current - _integer(record, "cost_change_start", "Element")
        if current < 0 or start < 0:
            raise InvalidValueError(
                f"Element {identifier} states a current price of {current} and a start "
                f"price of {start} tenths; neither may be negative."
            )
        prices[identifier] = ElementPrice(current_tenths=current, start_tenths=start)
    return MappingProxyType(prices)


@dataclass(frozen=True, slots=True)
class EntryPicksRecord:
    """One entry's squad at one gameweek, as the public endpoints report it.

    The twin of ``squadopt.application.entries.EntryPicks``, declared here so the layer
    direction stays application to data. The field names match so the application side
    maps it without a translation table.
    """

    entry_id: int
    season: str
    gameweek: int
    squad: tuple[int, ...]
    """The fifteen picks in the platform's own order: positions 1 to 15.

    The order is load-bearing, not incidental. ``squad[:11]`` is the named eleven and
    ``squad[11:]`` is the bench **in substitution order** — the sequence the platform walks
    when it replaces a starter who played no minutes (#262). Sorting this tuple would keep
    every member and destroy the rule.
    """
    starting_xi: tuple[int, ...]
    captain: int
    vice_captain: int
    """Who inherits the multiplier when the captain plays no minutes.

    Required rather than defaulted: there is no value that can stand in for it. Guessing
    the vice would not fail loudly, it would hand the armband to the wrong player in exactly
    the weeks the captain blanked, which is when it matters most.

    The adapter requires the vice to be in the squad and to differ from the captain, and
    deliberately does **not** require him to be in the starting eleven. Six real entries
    were checked and all six named both inside the eleven, but six is not a rule, and an
    adapter that refuses a real capture is worse than one that accepts a bench vice.
    """
    bank_tenths: int
    squad_sell_value_tenths: int
    """``value`` minus ``bank`` from the picks document, in tenths: the fifteen at their
    market price, which is not what they sell for.

    The picks document's ``entry_history.value`` is the entry's worth at that gameweek's
    deadline: the bank plus the fifteen at the price the market put on them then; the same
    pair is on the entry endpoint as ``last_deadline_value`` and ``last_deadline_bank``.
    For the current gameweek's picks the difference equalled the fifteen's
    ``now_cost - cost_change_event`` for 15 of 15 members on 2026-10-05.
    ``cost_change_event`` counts moves since the current gameweek's deadline, so that
    identity is for the gameweek the bootstrap describes; a Free Hit basis record from an
    earlier week is at an older deadline's prices. Every entry reads 1000 at gameweek 1,
    because no price has moved by then.

    A market value is an upper bound on what the fifteen raise: the game keeps half of
    every rise since a player was bought (``planning.pricing.sell_price_tenths``). The
    parser still reports this aggregate, with ``purchase_prices`` empty and the flag down;
    the application provider rebuilds the purchase prices from the transfers list and,
    where every check of that rebuild holds, replaces this field with the rule's own sum at
    the capture's prices, as it replaces the free transfers. The field keeps its name: the
    record and its application twin share field names by design, and the name is in the
    published documents.
    """
    free_transfers: int
    free_transfers_known: bool
    chips_used: Mapping[str, tuple[int, ...]]
    purchase_prices: Mapping[int, int]
    purchase_prices_known: bool
    source_snapshot_id: str | None = None
    active_chip: str | None = None
    """The chip the picks document says was active in ``gameweek``, or None.

    Load-bearing for one chip: a Free Hit squad lasts its own week only, so the squad
    a member holds going into the next deadline is the one from *before* the Free Hit,
    not the fifteen in this document. The resolver that walks back reads this field;
    the parser only reports it.
    """
    squad_basis: str = CAPTURED_SQUAD_BASIS
    """Which squad the record's fifteen and bank describe: the parser always says
    ``"captured"``; the application resolver that substitutes a pre-Free-Hit squad
    carries its own descriptor on the application twin."""

    def __post_init__(self) -> None:
        if not isinstance(self.squad_basis, str) or not self.squad_basis.strip():
            raise InvalidValueError(f"Entry {self.entry_id} squad_basis must be non-empty text.")
        if len(self.squad) != _SQUAD_SIZE or len(set(self.squad)) != _SQUAD_SIZE:
            raise InvalidValueError(
                f"Entry {self.entry_id} gameweek {self.gameweek} must hold {_SQUAD_SIZE} "
                f"distinct players, got {len(self.squad)} ({len(set(self.squad))} distinct)."
            )
        if len(self.starting_xi) != _STARTING_SIZE or not set(self.starting_xi) <= set(self.squad):
            raise InvalidValueError(
                f"Entry {self.entry_id} gameweek {self.gameweek} must start "
                f"{_STARTING_SIZE} of its own squad."
            )
        if self.captain not in self.squad:
            raise InvalidValueError(
                f"Entry {self.entry_id} gameweek {self.gameweek} names a captain who is "
                "not in the squad."
            )
        if self.vice_captain not in self.squad:
            raise InvalidValueError(
                f"Entry {self.entry_id} gameweek {self.gameweek} names a vice-captain who "
                "is not in the squad."
            )
        if self.vice_captain == self.captain:
            raise InvalidValueError(
                f"Entry {self.entry_id} gameweek {self.gameweek} names the same player as "
                "captain and vice-captain, which would leave the multiplier nowhere to go "
                "when he plays no minutes."
            )
        if self.bank_tenths < 0:
            raise InvalidValueError(
                f"Entry {self.entry_id} reports a negative bank of {self.bank_tenths}."
            )
        if self.squad_sell_value_tenths < 0:
            raise InvalidValueError(
                f"Entry {self.entry_id} reports a squad selling value of "
                f"{self.squad_sell_value_tenths} tenths, which is less than nothing."
            )


@dataclass(frozen=True, slots=True)
class EntrySquad:
    """One entry's fifteen picks at one gameweek: who, in what order, and who wore what.

    The part of a picks document that needs no season history. It exists so a consumer that
    only wants squad membership -- counting how many of an elite cohort held a player -- does
    not have to capture the history payload it will never read, and so that consumer and
    ``fpl_entry_picks`` share one parser instead of two copies that drift.
    """

    entry_id: int
    gameweek: int
    squad: tuple[int, ...]
    starting_xi: tuple[int, ...]
    captain: int
    vice_captain: int


def entry_active_chip(picks: bytes, *, entry_id: int, gameweek: int) -> str | None:
    """Return the chip a picks document reports active for its gameweek, or None.

    The platform writes ``"active_chip": null`` on an ordinary week and the chip's short
    name (``"freehit"``, ``"wildcard"``, ``"bboost"``, ``"3xc"``) when one was played.
    An absent key is read as no chip: the field is descriptive, and the documents we
    hold from before it was read all lack nothing else.
    """

    identifier = _positive(entry_id, "entry id")
    week = _positive(gameweek, "gameweek")
    document = _document(picks, "Entry picks")
    value = document.get("active_chip")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} picks carry an active_chip of "
            f"{value!r}; expected a chip name or null."
        )
    return value


def entry_picks_endpoint_path(entry_id: int, gameweek: int) -> str:
    """API path of one entry's picks document for one gameweek."""

    identifier = _positive(entry_id, "entry id")
    week = _positive(gameweek, "gameweek")
    return f"entry/{identifier}/event/{week}/picks/"


def entry_squad_from_picks(picks: bytes, *, entry_id: int, gameweek: int) -> EntrySquad:
    """Parse one ``event/{gw}/picks`` document into its squad, order and armbands."""

    identifier = _positive(entry_id, "entry id")
    week = _positive(gameweek, "gameweek")
    document = _document(picks, "Entry picks")
    records = _records(document, "picks", "Entry pick")
    _require_fields(records, _PICK_FIELDS, "Entry pick")

    by_position: dict[int, int] = {}
    captains: list[int] = []
    vice_captains: list[int] = []
    for record in records:
        position = _integer(record, "position", "Entry pick")
        element = _positive(_integer(record, "element", "Entry pick"), "element id")
        if position in by_position:
            raise DuplicateRecordsError(
                f"Entry {identifier} gameweek {week} lists squad position {position} twice."
            )
        by_position[position] = element
        if _boolean(record, "is_captain", "Entry pick"):
            captains.append(element)
        if _boolean(record, "is_vice_captain", "Entry pick"):
            vice_captains.append(element)

    if set(by_position) != set(range(1, _SQUAD_SIZE + 1)):
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} must list squad positions 1 to "
            f"{_SQUAD_SIZE}; got {sorted(by_position)}."
        )
    if len(captains) != 1:
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} names {len(captains)} captains; the "
            "platform names exactly one."
        )
    if len(vice_captains) != 1:
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} names {len(vice_captains)} vice-captains; "
            "the platform names exactly one."
        )

    squad = tuple(by_position[position] for position in sorted(by_position))
    return EntrySquad(
        entry_id=identifier,
        gameweek=week,
        squad=squad,
        starting_xi=squad[:_STARTING_SIZE],
        captain=captains[0],
        vice_captain=vice_captains[0],
    )


@dataclass(frozen=True, slots=True)
class EntryWeekLineup:
    """The lineup one entry named for one gameweek, as a scorer needs it.

    Players are named by the persistent ``code``, the identity
    :func:`live_event_outcomes` keys a week's outcome on, so the lineup and the outcome
    meet without a translation table. ``squad`` keeps the game's order: the first eleven
    start and the last four are the bench **in substitution order**.
    """

    entry_id: int
    gameweek: int
    squad: tuple[int, ...]
    positions: tuple[str, ...]
    """Each of the fifteen's position, in ``squad`` order."""
    captain: int
    vice_captain: int
    chip: str | None
    transfer_cost: int
    """The ``event_transfers_cost`` the picks state: fixed at the deadline, so it is final
    before any match of the week is played."""
    finalised: EntryGameweekPoints | None
    """The entry's own figures for the week when the picks list automatic substitutions.

    The game lists them only once it has finalised the entry, and from then on the
    document's order is the lineup after substitution rather than the one the member
    named. Its own ``points`` and ``total_points`` are final at that moment, so a scorer
    takes them as they stand instead of substituting a second time. ``None`` while the
    game has applied nothing, which is when the lineup has to be scored.
    """


def entry_week_lineup(
    picks: bytes, bootstrap: bytes, *, entry_id: int, gameweek: int
) -> EntryWeekLineup:
    """Read one entry's named lineup for a gameweek from its picks and the bootstrap.

    The bootstrap is the capture's own: it maps the picks' element ids onto codes and gives
    each player's position. The picks must carry their own ``entry_history`` for the same
    gameweek, which is where the week's transfer cost is read.
    """

    named = entry_squad_from_picks(picks, entry_id=entry_id, gameweek=gameweek)
    identifier, week = named.entry_id, named.gameweek
    document = _document(picks, "Entry picks")
    entry_history = document.get("entry_history")
    if not isinstance(entry_history, dict) or entry_history.get("event") != week:
        raise DataSourceError(
            f"Entry {identifier} picks do not carry gameweek {week}'s own 'entry_history'."
        )
    cost = _integer(entry_history, "event_transfers_cost", "Entry history")
    if cost < 0:
        raise InvalidValueError(
            f"Entry {identifier} gameweek {week} states a transfer cost of {cost}."
        )
    codes = player_codes(bootstrap)
    positions: dict[int, str] = {}
    for record in _records(_document(bootstrap, "Bootstrap"), "elements", "Element"):
        kind = record.get("element_type")
        if type(kind) is int and kind in POSITION_CODES:
            positions[_integer(record, "id", "Element")] = POSITION_CODES[kind]
    unknown = sorted(
        element for element in named.squad if element not in codes or element not in positions
    )
    if unknown:
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} picks name elements "
            f"{format_examples(unknown)} the capture's bootstrap does not offer as players."
        )
    substitutions = document.get("automatic_subs")
    finalised = None
    if isinstance(substitutions, list) and substitutions:
        finalised = EntryGameweekPoints(
            entry_id=identifier,
            gameweek=week,
            points=_integer(entry_history, "points", "Entry history"),
            total_points=_integer(entry_history, "total_points", "Entry history"),
            transfer_cost=cost,
        )
    return EntryWeekLineup(
        entry_id=identifier,
        gameweek=week,
        squad=tuple(codes[element] for element in named.squad),
        positions=tuple(positions[element] for element in named.squad),
        captain=codes[named.captain],
        vice_captain=codes[named.vice_captain],
        chip=entry_active_chip(picks, entry_id=identifier, gameweek=week),
        transfer_cost=cost,
        finalised=finalised,
    )


def fpl_entry_picks(
    picks: bytes,
    history: bytes,
    *,
    entry_id: int,
    season: str,
    gameweek: int,
    source_snapshot_id: str | None = None,
) -> EntryPicksRecord:
    """Return one entry's squad at one gameweek from its two captured documents.

    Two limits are recorded rather than papered over, because both change what a consumer
    may claim.

    ``purchase_prices`` is empty and flagged unknown: the picks document publishes no
    purchase price, so nothing here can say what any one player would sell for.
    ``squad_sell_value_tenths`` is ``value`` minus ``bank``, the fifteen at the deadline's
    market prices, which bounds the budget from above. The application provider rebuilds
    the purchase prices from the transfers list (``entry_transfers``) and sets both fields
    in the parser's place where that rebuild holds.

    ``free_transfers`` is the rule floor of one, flagged unknown: the endpoints never
    state the banked count, and deriving it is a season-rules question this parsing layer
    does not answer. The banking model in ``squadopt.live.banking`` derives it from the
    same history (``entry_transfer_history``) and the application provider that builds
    the picks for a deadline sets the derived count in the parser's place.
    """

    named = entry_squad_from_picks(picks, entry_id=entry_id, gameweek=gameweek)
    identifier = named.entry_id
    week = named.gameweek
    squad = named.squad
    document = _document(picks, "Entry picks")
    entry_history = document.get("entry_history")
    if not isinstance(entry_history, dict):
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} picks must carry an 'entry_history' "
            f"object, got {type(entry_history).__name__}."
        )

    # After automatic substitutions FPL can retain the original captain flag on a
    # benched DNP while the vice carries multiplier=2. Preserve that observation:
    # inventing a new captain or reversing the source's order would rewrite history.
    # A bench captain without a matching, identified substitution is still refused.
    if named.captain not in named.starting_xi:
        substitutions = document.get("automatic_subs", [])
        matches = []
        if isinstance(substitutions, list):
            for substitution in substitutions:
                if not isinstance(substitution, dict):
                    continue
                fields = ("entry", "event", "element_out", "element_in")
                if not all(type(substitution.get(key)) is int for key in fields):
                    continue
                if (
                    substitution["entry"] == identifier
                    and substitution["event"] == week
                    and substitution["element_out"] == named.captain
                    and substitution["element_in"] in named.starting_xi
                ):
                    matches.append(substitution)
        if len(matches) != 1:
            raise InvalidValueError(
                f"Entry {identifier} gameweek {week} names a captain who is not in the "
                "starting eleven and has no unique matching automatic substitution."
            )

    active_chip = entry_active_chip(picks, entry_id=identifier, gameweek=week)
    chips_used = _chips_used(history, entry_id=identifier)

    bank_tenths = _integer(entry_history, "bank", "Entry history")
    entry_value_tenths = _integer(entry_history, "value", "Entry history")
    if entry_value_tenths < bank_tenths:
        raise DataSourceError(
            f"Entry {identifier} gameweek {week} reports a worth of {entry_value_tenths} "
            f"tenths against a bank of {bank_tenths}; the bank is part of the worth, so "
            "the squad would have a negative selling value."
        )

    return EntryPicksRecord(
        entry_id=identifier,
        season=_require_season(season),
        gameweek=week,
        squad=squad,
        starting_xi=named.starting_xi,
        captain=named.captain,
        vice_captain=named.vice_captain,
        bank_tenths=bank_tenths,
        squad_sell_value_tenths=entry_value_tenths - bank_tenths,
        free_transfers=1,
        free_transfers_known=False,
        chips_used=chips_used,
        purchase_prices=MappingProxyType({}),
        purchase_prices_known=False,
        source_snapshot_id=source_snapshot_id,
        active_chip=active_chip,
    )


def game_forecast(bootstrap: bytes) -> Mapping[int, float]:
    """Return the game's own next-gameweek forecast (``ep_next``), keyed on the persistent code.

    The platform publishes, for every player, the points it expects of him in the next
    gameweek, already adjusted for the availability it shows. It costs nothing, it was made
    with the information of the capture's own instant, and nothing in this repository read
    it until the live projection audit needed a yardstick.

    It is a yardstick and never an input. A forecast somebody else made is not a feature this
    repository can account for, and a model that read it would inherit whatever it rests on
    without being able to say what that is.

    The field is a decimal string, or null. A null or an unparseable value is **left out**
    rather than read as zero: a player the game has no forecast for is not a player it
    expects nothing of. Entries that are not squad-eligible players are skipped, as
    :func:`player_snapshot` skips them.
    """

    records = _records(_document(bootstrap, "Bootstrap"), "elements", "Element")
    _require_fields(records, ("code", "element_type", "ep_next"), "Element")
    forecast: dict[int, float] = {}
    for record in records:
        if _integer(record, "element_type", "Element") not in POSITION_CODES:
            continue
        raw = record.get("ep_next")
        if raw is None:
            continue
        try:
            value = float(raw) if isinstance(raw, (str, int, float)) else None
        except ValueError:
            value = None
        if isinstance(raw, bool) or value is None or not math.isfinite(value):
            continue
        forecast[_integer(record, "code", "Element")] = value
    return MappingProxyType(forecast)

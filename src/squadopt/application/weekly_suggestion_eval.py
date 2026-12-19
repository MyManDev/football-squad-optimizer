"""Read-only, settled evaluation of recorded member advice; never invokes a solver.

The archive proves recorded bytes, not that a member viewed or adopted them. A run that
records advice and never publishes it writes a record too, so a member's history counts
only the record whose capture the published tree names for that member and week, and both
that capture and the record's stamp must precede the deadline. The one exception is a
server baseline rebuilt after the deadline for a week whose published page was never
recorded: it names the capture that page was built from and the code that solved it, and
it is read only for that capture. Scores are descriptive
counterfactuals; a difference against the member's actual score is not a causal gain.

A week is reviewed once it is over, by either answer a capture gives: the game's check of
it, or every match of it finished in the fixture list, which comes many hours earlier. A
week reviewed before the check carries ``data_checked: false``. Its figures can change by a
few points when the check lands, the next publication carries the checked ones, and the
measured series (``settled_member_week_comparisons``) leaves it out until then. Until the
game finalises a week a member's own history row is short for anyone whose starter did not
play, so the member's side of such a week is scored from the picks they named
(``capture_entries.early_member_week``).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, cast

import pandas as pd

from squadopt.application.advice_record import (
    MEMBER_ADVICE_RECORD_CONTRACT_VERSION,
    MEMBER_BASELINE_RECORD_CONTRACT_VERSION,
    load_member_advice_record,
    rebuilt_shown_capture,
    recorded_captures,
)
from squadopt.application.capture_entries import early_member_week
from squadopt.application.early_results import EARLY_SCORE_ERRORS
from squadopt.application.player_names import with_full_name_accents
from squadopt.application.settled_member import ActualMemberDetails, settled_member_details
from squadopt.contracts.league_list import (
    LEAGUE_LIST_FILE,
    LeagueListError,
    parse_legacy_record_league,
)
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FPL_LIVE_SOURCE,
    EntryGameweekPoints,
    entry_history_payload,
    entry_picks_payload,
    entry_squad_from_picks,
    entry_transfers,
    entry_transfers_payload,
    fpl_entry_history_points,
    gameweek_deadlines,
    gameweek_is_checked,
    gameweek_is_finalised,
    gameweek_is_over,
    live_event_outcomes,
    live_payload,
    player_codes,
    scored_gameweeks,
)
from squadopt.data.snapshots import CapturedSnapshot, list_snapshot_ids, read_snapshot
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp
from squadopt.evaluation.live_series import (
    BACKTEST_PRECISION_ARTIFACT,
    BACKTEST_PRECISION_FLOOR_POINTS,
    DEFAULT_DETECTION_POLICY,
    MINIMUM_WEEKS_FOR_CORRELATION,
    DetectionPolicy,
    LiveSeriesPower,
    LiveSeriesReading,
    MemberWeekComparison,
    read_live_series,
)
from squadopt.evaluation.models import (
    EvaluationValidationError,
    FrozenSquadDecision,
    ScoringPolicy,
)
from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.live.recommendation import infer_season

CONTRACT_VERSION = "weekly_suggestion_history_v1"

# The horizon handoff, specified in docs/contracts/member_week_horizon_v1.md. A reader has
# to reject the whole document when any one of these disagrees with the scoreboard, so each
# constant is the contract's own spelling rather than a description of it.
MEMBER_WEEK_HORIZON_CONTRACT_VERSION: Final = "member_week_horizon_v1"
SERIES_HORIZON_FILE: Final = "series-horizon.json"
# The contract fixes these two. They are promises about what produced the numbers, so the
# document builder refuses a series that does not carry them instead of stamping them over
# one that was built some other way. They are compared against, never assigned from.
CONTRACT_SCORING_BASIS: Final = ScoringPolicy.OFFICIAL_AUTOSUB_CAPTAIN_V2.value
CONTRACT_POPULATION: Final = "recorded_member_suggestions_vs_actual"
_MEASUREMENT_ARTIFACT = re.compile(r"docs/[a-z0-9_-]+\.json")
# A recorded advice digest is a lowercase sha256 hexdigest. Checking it here rather than
# trusting it keeps a malformed key out of a set a reader has to compare for exact equality.
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class SuggestionEvaluationError(DataError):
    """A historical result cannot be supported by its recorded inputs."""


def legacy_record_league(league_list: Path = LEAGUE_LIST_FILE) -> int | None:
    """The league that keeps the legacy advice records, as ``config/leagues.json`` marks it.

    It is the first league the site published (``legacy_advice_records`` on its line). On
    every recorded run its publications still write ``member_advice_record_v2`` under
    ``data/advice_records`` (``league_publication.records_advice_for``), and its history
    reads those records first and reads a member-week directory holding no record as its
    own week (:func:`_records_advice`). Every other league reads only the baseline records.
    None when the list marks no league. The default path is relative to the working
    directory, as the weekly run and the scripts are run from the checkout. It is read on
    every call, never at import, so a process that never asks needs no list.
    """
    try:
        document = json.loads(Path(league_list).read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise LeagueListError(f"No league list at {league_list}.") from error
    except ValueError as error:
        raise LeagueListError(f"{league_list} does not parse as JSON.") from error
    return parse_legacy_record_league(document)


def _named_or_legacy(league_id: int | None) -> int:
    """``league_id``, or the league that keeps the legacy records when it is None."""
    if league_id is not None:
        return league_id
    legacy = legacy_record_league()
    if legacy is None:
        raise SuggestionEvaluationError(
            "The league list marks no league that keeps legacy advice records; name the league."
        )
    return legacy


@dataclass(frozen=True, slots=True)
class ActualScore:
    gross_points: float
    transfer_hit_points: float
    net_points: float
    details: ActualMemberDetails | None = None


@dataclass(frozen=True, slots=True)
class SuggestedScore:
    gross_points: float
    transfer_hit_points: float
    net_points: float
    captain_bonus_points: float
    autosub_points: float
    chip: str | None


@dataclass(frozen=True, slots=True)
class PlayerReview:
    player_id: int
    name: str
    position: str
    role: str
    captain: bool
    vice_captain: bool
    expected_points: float | None
    realized_points: float
    minutes: int
    multiplier: int
    counted_points: float
    forecast_error: float | None


@dataclass(frozen=True, slots=True)
class WeekReview:
    gameweek: int
    status: str
    reason: str | None
    deadline_utc: str | None = None
    advice_snapshot_id: str | None = None
    advice_captured_at_utc: str | None = None
    advice_generated_at_utc: str | None = None
    advice_sha256: str | None = None
    outcome_snapshot_id: str | None = None
    outcome_captured_at_utc: str | None = None
    expected_own_points: float | None = None
    suggested: SuggestedScore | None = None
    actual: ActualScore | None = None
    actual_reason: str | None = None
    net_difference: float | None = None
    players: tuple[PlayerReview, ...] = ()
    data_checked: bool = True
    """False for a week scored once its matches were over, before the game's check of
    it. Such a figure can still change by a few points; a later review replaces it."""


def week_document(week: WeekReview) -> dict[str, Any]:
    """A week as the history publishes it.

    ``data_checked`` is written only where it is false, on a week reviewed before the
    game's check, so every checked week keeps the document it always had.
    """

    document = asdict(week)
    if document.pop("data_checked"):
        return document
    return {**document, "data_checked": False}


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise SuggestionEvaluationError("Expected a finite recorded number.")
    return float(value)


def _identifier(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise SuggestionEvaluationError("Expected a positive integer identity.")
    return value


def _ids(value: object) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise SuggestionEvaluationError("Missing recorded lineup.")
    return tuple(_identifier(item) for item in value)


#: What a published league tree says each member was shown: for ``(entry_id, gameweek)``,
#: the capture that member's advice for that week was built from.
PublishedCaptures = Mapping[tuple[int, int], str]


def _published_payload(path: Path) -> dict[str, Any] | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    payload = document.get("payload") if isinstance(document, dict) else None
    return payload if isinstance(payload, dict) else None


def _named_capture(gameweek: object, capture: object) -> tuple[int, str] | None:
    if type(gameweek) is not int or gameweek <= 0 or not isinstance(capture, str) or not capture:
        return None
    return gameweek, capture


def published_page_captures(league_dir: Path) -> dict[tuple[int, int], str]:
    """The capture each member page in a published league tree was built from.

    ``entries/{id}.json`` is one member's page for one gameweek, addressed by the id in its
    name, and its ``source_snapshot_id`` names the capture the page and its advice came
    from. A page that names no capture names nothing here. A page that cannot be read is
    skipped: the week it would have named is then not known to be published, which is an
    absence, and one unreadable file does not stop a publication.
    """
    carried: dict[tuple[int, int], str] = {}
    for path in sorted((league_dir / "entries").glob("*.json")):
        payload = _published_payload(path)
        if payload is None or not path.stem.isdigit():
            continue
        named = _named_capture(payload.get("gameweek"), payload.get("source_snapshot_id"))
        if named is not None:
            carried[int(path.stem), named[0]] = named[1]
    return carried


def published_advice_captures(league_dir: Path) -> dict[tuple[int, int], str]:
    """Every member-week a published league tree says it showed, and the capture shown.

    A member's page names its own week (:func:`published_page_captures`). Each earlier week
    is named by the history the same tree carries (``advice_snapshot_id``), which the
    publication that wrote it took, by this same rule, from the tree it replaced. Where both
    name one week the page wins, because it is what the member is shown now.
    """
    carried: dict[tuple[int, int], str] = {}
    for path in sorted((league_dir / "history").glob("*.json")):
        payload = _published_payload(path)
        if payload is None or not path.stem.isdigit() or payload.get("entry_id") != int(path.stem):
            continue
        weeks = payload.get("weeks")
        for week in weeks if isinstance(weeks, list) else ():
            if not isinstance(week, dict):
                continue
            named = _named_capture(week.get("gameweek"), week.get("advice_snapshot_id"))
            if named is not None:
                carried[int(path.stem), named[0]] = named[1]
    carried.update(published_page_captures(league_dir))
    return carried


class _AnotherLeaguesWeek(Exception):
    """The member-week is another league's: not this league's week.

    Either every record in it belongs to another league, or it holds no record and this
    league records none (:func:`_records_advice`), and the baseline store holds no directory
    for it. Not a :class:`DataError`, so
    :func:`_evaluate_week` cannot report it as an unavailable week; the walk that asked for
    it leaves the week out. The public :func:`select_record` and :func:`evaluate_week` never
    raise it.
    """


def _records_advice(league_id: int) -> bool:
    """Whether publications of ``league_id`` write legacy member advice records.

    The rule ``league_publication.records_advice_for`` applies, and both read
    :func:`legacy_record_league`. Only a league that records advice can leave one of its own
    member-week directories without a record, from a write that never landed. For any other
    league such a directory was left by the league that does record.
    """
    return league_id == legacy_record_league()


def _check_record_identity(
    record: Mapping[str, Any], *, season: str, gameweek: int, entry_id: int, league_id: int
) -> None:
    if (
        record.get("contract_version") != MEMBER_ADVICE_RECORD_CONTRACT_VERSION
        or record.get("season") != season
        or _identifier(record.get("gameweek")) != gameweek
        or _identifier(record.get("entry_id")) != entry_id
        or _identifier(record.get("league_id")) != league_id
        or record.get("player_id_space") != "fpl_element_code"
    ):
        raise SuggestionEvaluationError("Record identity does not match the requested member.")


def _check_baseline_identity(
    record: Mapping[str, Any], *, season: str, gameweek: int, entry_id: int
) -> None:
    if (
        record.get("contract_version") != MEMBER_BASELINE_RECORD_CONTRACT_VERSION
        or record.get("season") != season
        or _identifier(record.get("gameweek")) != gameweek
        or _identifier(record.get("entry_id")) != entry_id
        or "league_id" in record
        or record.get("source") != "server_one_week_baseline"
        or record.get("player_id_space") != "fpl_element_code"
    ):
        raise SuggestionEvaluationError("Record identity does not match the requested member.")


def _another_leagues_record(
    record: Mapping[str, Any], *, season: str, gameweek: int, entry_id: int, league_id: int
) -> bool:
    """Whether ``record`` is a sound record of this member-week for a league not ``league_id``.

    Only a record sound in every other identity belongs to the league it names. One naming no
    league, or wrong in any other identity, belongs to no other league and stays refused.
    """
    try:
        named = _identifier(record.get("league_id"))
        _check_record_identity(
            record, season=season, gameweek=gameweek, entry_id=entry_id, league_id=named
        )
    except SuggestionEvaluationError:
        return False
    return named != league_id


def select_record(
    root: Path,
    *,
    season: str,
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
    published: PublishedCaptures | None = None,
    league_id: int | None = None,
    baseline_record_root: Path | None = None,
) -> dict[str, Any] | None:
    """Select the recorded advice for one member-week, checking both clocks and all identities.

    With ``published`` (:func:`published_advice_captures`), only the record of the capture
    the published tree names for this member and week counts. A record's stamp is its
    build's clock, not a publication time, and a run that never published wrote a record as
    well, so the latest stamp alone is no evidence of what a member was shown.
    When records pass both clocks and none of them is the published one, this raises
    ``not_published`` rather than returning the latest.

    Without ``published`` the latest record by its stamp is taken, as the measurement
    readers that hold no published tree always have. That reading does not establish that a
    member was shown the plan, so no member-facing document is built from it:
    :func:`publish_suggestion_histories` requires the map.

    An unreadable candidate is refused instead of silently falling back to an older one.
    Without ``league_id`` the league is the one that keeps the legacy records
    (:func:`legacy_record_league`).
    """
    return _select_record(
        root,
        season=season,
        gameweek=gameweek,
        entry_id=entry_id,
        deadline_utc=deadline_utc,
        published=published,
        league_id=_named_or_legacy(league_id),
        other_leagues_absent=False,
        baseline_record_root=baseline_record_root,
    )


def _select_record(
    root: Path,
    *,
    season: str,
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
    published: PublishedCaptures | None,
    league_id: int,
    other_leagues_absent: bool,
    baseline_record_root: Path | None = None,
) -> dict[str, Any] | None:
    """:func:`select_record`, and for the history walk the weeks that are another league's.

    A record's path names no league, so a member of two leagues has one directory per week
    for both. With ``other_leagues_absent`` a sound record of another league is absent
    rather than refused, and a week whose records are all another league's raises
    :class:`_AnotherLeaguesWeek`, as does a week holding no record for a league that records
    none; neither applies to a week the baseline store holds a directory for, which stays
    every league's. Without it, another league's record is refused as before, unless
    ``baseline_record_root`` is given: a legacy record of another league is then absent too.
    Only :func:`review_member_weeks` sets ``other_leagues_absent``, and it is the one caller
    that catches the signal.
    """
    _identifier(league_id)
    deadline = as_instant(normalize_utc_timestamp(deadline_utc, label="deadline_utc"))
    stores = [root] if baseline_record_root is None else [baseline_record_root, root]
    listed = [(store, recorded_captures(store, season, gameweek, entry_id)) for store in stores]
    total = sum(len(captures) for _, captures in listed)
    # A baseline directory is every league's, so a week it names stays this league's even
    # when its record never landed and every legacy record beside it is another league's.
    baseline_week = (
        baseline_record_root is not None
        and (baseline_record_root / season / f"gw{gameweek:02d}" / f"entry-{entry_id}").is_dir()
    )
    if other_leagues_absent and not total and not _records_advice(league_id) and not baseline_week:
        # A directory a record never landed in, left by the league that records advice.
        # That league shows it without advice; for this league it is no week at all.
        raise _AnotherLeaguesWeek
    others = 0
    held: dict[str, tuple[datetime, str, dict[str, Any], bool] | None] = {}
    for store, captures in listed:
        for capture in captures:
            record = load_member_advice_record(
                store, season, gameweek, entry_id, capture.snapshot_id
            )
            # A legacy record names its league; a baseline record names none and is every
            # league's. With the baseline store, as in the history walk, a sound legacy
            # record of another league is absent rather than refused.
            if (
                store == root
                and (other_leagues_absent or baseline_record_root is not None)
                and _another_leagues_record(
                    record,
                    season=season,
                    gameweek=gameweek,
                    entry_id=entry_id,
                    league_id=league_id,
                )
            ):
                others += 1
                continue
            if record.get("contract_version") == MEMBER_BASELINE_RECORD_CONTRACT_VERSION:
                _check_baseline_identity(
                    record, season=season, gameweek=gameweek, entry_id=entry_id
                )
            else:
                _check_record_identity(
                    record, season=season, gameweek=gameweek, entry_id=entry_id, league_id=league_id
                )
            stamp = record.get("generated_at_utc")
            if not isinstance(stamp, str):
                raise SuggestionEvaluationError("Recorded publication time is missing.")
            stamped = as_instant(normalize_utc_timestamp(stamp, label="generated_at_utc"))
            if stamped < capture.instant:
                raise SuggestionEvaluationError("Recorded publication precedes its capture.")
            candidate = None
            # A baseline solved after the deadline counts only when it names the capture
            # the published page was built from and the code that solved it: the week's
            # page was never recorded, and the rebuild says so instead of borrowing a clock.
            rebuilt = (
                store == baseline_record_root
                and stamped >= deadline
                and rebuilt_shown_capture(record) == capture.snapshot_id
            )
            if capture.instant < deadline and (stamped < deadline or rebuilt):
                try:
                    _advice(record)
                except SuggestionEvaluationError as error:
                    if str(error) != "missing_advice":
                        raise
                else:
                    candidate = (stamped, capture.snapshot_id, record, rebuilt)
            # Check every input before merging stores. A valid legacy record must not hide
            # a broken baseline; a late legacy publication must not borrow the earlier
            # baseline's clock. Its original digest remains authoritative.
            held[capture.snapshot_id] = candidate
    if other_leagues_absent and total and others == total and not baseline_week:
        raise _AnotherLeaguesWeek
    candidates = [candidate for candidate in held.values() if candidate is not None]
    if not candidates:
        return None
    if published is not None:
        shown = published.get((entry_id, gameweek))
        # A tree that names no capture for the week lost the name with the unrecorded
        # page; only a rebuilt baseline, which names it itself, can stand for that week.
        candidates = [
            candidate
            for candidate in candidates
            if (candidate[1] == shown if shown is not None else candidate[3])
        ]
        if not candidates:
            raise SuggestionEvaluationError("not_published")
    candidates.sort(key=lambda candidate: candidate[0])
    if len(candidates) > 1 and candidates[-2][0] == candidates[-1][0]:
        raise SuggestionEvaluationError("ambiguous_record")
    return candidates[-1][2]


#: The basis ``score_recorded_advice`` produces, named where the scorer is chosen rather than
#: at the publication that quotes it. That function completes the eleven from the recorded
#: bench order and falls back to the recorded vice-captain, and refuses a record that froze
#: neither, so a number on the named-eleven basis cannot enter this series and be relabelled
#: as this one. If this function ever selects between scorers, this stops being a constant
#: and becomes something it returns.
RECORDED_ADVICE_SCORING_BASIS: Final = ScoringPolicy.OFFICIAL_AUTOSUB_CAPTAIN_V2.value


def score_recorded_advice(
    record: Mapping[str, Any], advice: Mapping[str, Any], outcomes: pd.DataFrame
) -> tuple[SuggestedScore, tuple[PlayerReview, ...]]:
    """Use the existing official autosub/captain scorer, then known chip/hit adjustments.

    One scorer, unconditionally: the result is on ``RECORDED_ADVICE_SCORING_BASIS`` and on no
    other. A record without a full recorded bench order and a starting vice-captain has
    nothing to complete the eleven with, and is refused below rather than scored on the
    named-eleven basis and carried onwards under this one.
    """
    if advice.get("scoring_complete") is not True:
        raise SuggestionEvaluationError("incomplete_advice")
    starters, bench = _ids(advice.get("starting_xi")), _ids(advice.get("bench"))
    captain = _identifier(advice.get("captain"))
    vice = _identifier(advice.get("vice_captain"))
    if vice not in starters:
        raise SuggestionEvaluationError("Recorded vice-captain must start.")
    players = record.get("players")
    if not isinstance(players, dict):
        raise SuggestionEvaluationError("Recorded player metadata is missing.")
    metadata = [players[str(player)] for player in (*starters, *bench)]
    squad = pd.DataFrame(
        {"player_id": (*starters, *bench), "position": [row["position"] for row in metadata]}
    )
    decision = FrozenSquadDecision(squad, starters, bench, captain, vice)
    scored = score_frozen_squad_decision(decision, outcomes)
    rows = outcomes.to_dict("records")
    points = {int(row["player_id"]): float(row["total_points"]) for row in rows}
    minutes = {int(row["player_id"]): int(row["minutes"]) for row in rows}
    chip = advice.get("chip")
    if chip not in (None, "wildcard", "freehit", "bboost", "3xc"):
        raise SuggestionEvaluationError("unsupported_chip")
    hits = _number(advice.get("transfer_hit_points"))
    if hits < 0 or (chip in ("wildcard", "freehit") and hits != 0):
        raise SuggestionEvaluationError("Invalid recorded transfer charge.")
    counted = (
        set((*starters, *bench))
        if chip == "bboost"
        else set(cast(tuple[int, ...], scored.final_xi))
    )
    bonus_multiplier = 2 if chip == "3xc" else 1
    bonus = scored.captain_bonus_points * bonus_multiplier
    gross = sum(points[int(player)] for player in counted) + bonus
    reviews = []
    for player, meta in zip((*starters, *bench), metadata, strict=True):
        expected = meta.get("expected_points")
        expected = _number(expected) if expected is not None else None
        multiplier = int(player in counted) + (
            bonus_multiplier if player == scored.captain_bonus_player_id else 0
        )
        reviews.append(
            PlayerReview(
                player,
                str(meta["name"]),
                str(meta["position"]),
                "starter" if player in starters else "bench",
                player == captain,
                player == vice,
                expected,
                points[player],
                minutes[player],
                multiplier,
                points[player] * multiplier,
                points[player] - expected if expected is not None else None,
            )
        )
    return (
        SuggestedScore(
            gross,
            hits,
            gross - hits,
            bonus,
            0.0 if chip == "bboost" else scored.autosub_points,
            chip,
        ),
        tuple(reviews),
    )


def _advice(record: Mapping[str, Any]) -> Mapping[str, Any]:
    documents = record.get("advice")
    if not isinstance(documents, list):
        raise SuggestionEvaluationError("missing_advice")
    baseline_path = f"advice/{record.get('entry_id')}/saf-puan/1.json"
    found = [
        doc
        for doc in documents
        if isinstance(doc, dict)
        and doc.get("strategy") == "saf-puan"
        and type(doc.get("window")) is int
        and doc["window"] == 1
        and doc.get("rival_entry_id") is None
        # Legacy records may omit the path; switched publications always carry it.
        and doc.get("published_path", baseline_path) == baseline_path
    ]
    if not found:
        raise SuggestionEvaluationError("missing_advice")
    if len(found) != 1:
        raise SuggestionEvaluationError("ambiguous_advice")
    return found[0]


def _actual_member_details(
    capture: CapturedSnapshot,
    outcomes: pd.DataFrame,
    *,
    entry_id: int,
    gameweek: int,
    deadline_utc: str,
    gross_points: float,
) -> ActualMemberDetails:
    """Decode the captured source here; contribution arithmetic reads no storage."""
    bootstrap = capture.payloads[BOOTSTRAP_PAYLOAD]
    if gameweek not in scored_gameweeks(bootstrap) or as_instant(
        capture.metadata.captured_at_utc
    ) < as_instant(deadline_utc):
        raise DataError("The member report requires settled outcomes.")
    raw = capture.payloads[entry_picks_payload(entry_id, gameweek)]
    named = entry_squad_from_picks(raw, entry_id=entry_id, gameweek=gameweek)
    document = json.loads(raw)
    history = document.get("entry_history")
    if (
        not isinstance(history, dict)
        or type(history.get("event")) is not int
        or history["event"] != gameweek
    ):
        raise DataError("The captured picks do not identify this gameweek.")
    names = {
        element["id"]: element["web_name"].strip()
        for element in json.loads(bootstrap)["elements"]
        if isinstance(element.get("web_name"), str) and element["web_name"].strip()
    }
    transfers = tuple(
        move
        for move in entry_transfers(
            capture.payloads[entry_transfers_payload(entry_id)], entry_id=entry_id
        )
        if move.event == gameweek
    )
    if any(as_instant(move.time_utc) >= as_instant(deadline_utc) for move in transfers):
        raise DataError("A transfer for the week was recorded after its deadline.")
    return settled_member_details(
        outcomes,
        source_snapshot_id=capture.metadata.snapshot_id,
        picks=[(pick["element"], pick.get("multiplier")) for pick in document["picks"]],
        codes=player_codes(bootstrap),
        names=names,
        captain=named.captain,
        vice_captain=named.vice_captain,
        transfers=[(move.element_in, move.element_out) for move in transfers],
        gross_points=gross_points,
    )


def evaluate_week(
    root: Path,
    *,
    season: str,
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
    captures: Sequence[CapturedSnapshot],
    selected_records: dict[tuple[int, int], dict[str, Any]] | None = None,
    published: PublishedCaptures | None = None,
    league_id: int | None = None,
    baseline_record_root: Path | None = None,
) -> WeekReview:
    """Review one member-week; without ``league_id``, for :func:`legacy_record_league`."""
    return _evaluate_week(
        root,
        season=season,
        gameweek=gameweek,
        entry_id=entry_id,
        deadline_utc=deadline_utc,
        captures=captures,
        selected_records=selected_records,
        published=published,
        league_id=_named_or_legacy(league_id),
        other_leagues_absent=False,
        baseline_record_root=baseline_record_root,
    )


def _evaluate_week(
    root: Path,
    *,
    season: str,
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
    captures: Sequence[CapturedSnapshot],
    selected_records: dict[tuple[int, int], dict[str, Any]] | None,
    published: PublishedCaptures | None,
    league_id: int,
    other_leagues_absent: bool,
    baseline_record_root: Path | None = None,
) -> WeekReview:
    """:func:`evaluate_week`; ``other_leagues_absent`` as :func:`_select_record` takes it."""
    base: dict[str, Any] = {"gameweek": gameweek, "deadline_utc": deadline_utc}
    try:
        record = _select_record(
            root,
            league_id=league_id,
            season=season,
            gameweek=gameweek,
            entry_id=entry_id,
            deadline_utc=deadline_utc,
            published=published,
            other_leagues_absent=other_leagues_absent,
            baseline_record_root=baseline_record_root,
        )
        if record is None:
            return no_advice_week(
                base,
                reason="no_pre_deadline_record",
                captures=captures,
                gameweek=gameweek,
                entry_id=entry_id,
                deadline_utc=deadline_utc,
            )
        advice = _advice(record)
        base.update(
            advice_snapshot_id=record["capture"]["snapshot_id"],
            advice_captured_at_utc=record["capture"]["captured_at_utc"],
            advice_generated_at_utc=record["generated_at_utc"],
            advice_sha256=advice["advice_sha256"],
            expected_own_points=(
                None
                if advice.get("expected_own_points") is None
                else _number(advice["expected_own_points"])
            ),
        )
        if selected_records is not None:
            selected_records[entry_id, gameweek] = record
    except (DataError, ValueError, TypeError, KeyError, OSError) as error:
        reason = (
            str(error)
            if str(error) in ("ambiguous_record", "missing_advice", "not_published")
            else "invalid_record"
        )
        if reason in NO_ADVICE_REASONS:
            return no_advice_week(
                base,
                reason=reason,
                captures=captures,
                gameweek=gameweek,
                entry_id=entry_id,
                deadline_utc=deadline_utc,
            )
        return WeekReview(**base, status="unavailable", reason=reason)
    return score_selected_week(
        record,
        advice,
        base=base,
        captures=captures,
        gameweek=gameweek,
        entry_id=entry_id,
        deadline_utc=deadline_utc,
    )


#: The reasons that mean no advice was given for the week: no record at all, none before
#: the deadline, none for the capture the page was built from, or a record without the plan.
#: Such a week still carries the member's own score once it settles, and the page says that
#: no advice was given.
NO_ADVICE_REASONS: Final = frozenset(
    {"no_record", "no_pre_deadline_record", "not_published", "missing_advice"}
)


def no_advice_week(
    base: Mapping[str, Any],
    *,
    reason: str,
    captures: Sequence[CapturedSnapshot],
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
) -> WeekReview:
    """A week the system gave no advice for, with the member's own score once it settled."""
    if reason not in NO_ADVICE_REASONS:
        raise SuggestionEvaluationError(f"{reason!r} is not a no-advice reason.")
    base = dict(base)
    try:
        settled = [
            capture
            for capture in captures
            if as_instant(capture.metadata.captured_at_utc) >= as_instant(deadline_utc)
            and gameweek_is_over(capture.payloads, gameweek)
        ]
    except (DataError, ValueError, TypeError, KeyError):
        settled = []
    actual = None
    actual_reason: str | None = None
    checked = True
    for capture in sorted(
        settled, key=lambda item: as_instant(item.metadata.captured_at_utc), reverse=True
    ):
        if not _history_is_final(capture, gameweek):
            # The matches are over and the game has applied no substitution yet.
            try:
                early = early_member_week(capture.payloads, entry_id=entry_id, gameweek=gameweek)
            except EARLY_SCORE_ERRORS:
                continue
            base.update(
                outcome_snapshot_id=capture.metadata.snapshot_id,
                outcome_captured_at_utc=capture.metadata.captured_at_utc,
            )
            actual, checked = _early_actual(early), False
            break
        checked = gameweek_is_checked(capture.payloads, gameweek)
        history = capture.payloads.get(entry_history_payload(entry_id))
        if history is None:
            continue
        try:
            rows = fpl_entry_history_points(history, entry_id=entry_id)
        except (DataError, ValueError, TypeError):
            actual_reason = "actual_score_invalid"
            break
        row = next((row for row in rows if row.gameweek == gameweek), None)
        if row is not None and row.transfer_cost is not None and row.transfer_cost >= 0:
            base.update(
                outcome_snapshot_id=capture.metadata.snapshot_id,
                outcome_captured_at_utc=capture.metadata.captured_at_utc,
            )
            actual = ActualScore(
                float(row.points), float(row.transfer_cost), float(row.points - row.transfer_cost)
            )
        else:
            actual_reason = "actual_score_missing"
        break
    return WeekReview(
        **base,
        status="unavailable",
        reason=reason,
        actual=actual,
        actual_reason=actual_reason,
        data_checked=checked or actual is None,
    )


def _history_is_final(capture: CapturedSnapshot, gameweek: int) -> bool:
    """Whether a member's own history row is the week as the game scores it.

    It is once the game has finalised the week, checked or not: the automatic
    substitutions and the vice-captains are applied then. In a capture where only the
    fixtures say the week is over, the row is short for a member whose starter did not
    play, and the member's week is scored from their picks instead.
    """

    return gameweek_is_checked(capture.payloads, gameweek) or gameweek_is_finalised(
        capture.payloads, gameweek
    )


def _early_actual(week: EntryGameweekPoints) -> ActualScore:
    """A week scored from picks, as the member's side of a review: gross, cost and net."""

    cost = float(week.transfer_cost or 0)
    return ActualScore(float(week.points), cost, float(week.points) - cost)


def score_selected_week(
    record: Mapping[str, Any],
    advice: Mapping[str, Any],
    *,
    base: dict[str, Any],
    captures: Sequence[CapturedSnapshot],
    gameweek: int,
    entry_id: int,
    deadline_utc: str,
) -> WeekReview:
    """Score an already selected, validated record without selecting or solving a plan.

    Weekly publication and requested-answer history establish different evidence of
    availability. They share only this settled scoring step, never their record selection.
    """
    base = dict(base)
    try:
        settled = [
            capture
            for capture in captures
            if as_instant(capture.metadata.captured_at_utc) >= as_instant(deadline_utc)
            and gameweek_is_over(capture.payloads, gameweek)
        ]
    except (DataError, ValueError, TypeError, KeyError):
        return WeekReview(**base, status="unavailable", reason="invalid_outcomes")
    if not settled:
        return WeekReview(**base, status="unsettled", reason="not_settled")
    with_outcomes = [capture for capture in settled if live_payload(gameweek) in capture.payloads]
    if not with_outcomes:
        return WeekReview(**base, status="unavailable", reason="missing_outcomes")
    capture = max(with_outcomes, key=lambda item: as_instant(item.metadata.captured_at_utc))
    unsettled = WeekReview(**base, status="unsettled", reason="not_settled")
    base.update(
        outcome_snapshot_id=capture.metadata.snapshot_id,
        outcome_captured_at_utc=capture.metadata.captured_at_utc,
    )
    try:
        checked = gameweek_is_checked(capture.payloads, gameweek)
        outcomes = live_event_outcomes(
            capture.payloads[live_payload(gameweek)],
            capture.payloads[BOOTSTRAP_PAYLOAD],
            gameweek=gameweek,
        )
        suggested, players = score_recorded_advice(record, advice, outcomes)
    except (DataError, EvaluationValidationError, ValueError, TypeError, KeyError) as error:
        reason = (
            str(error)
            if str(error) in ("incomplete_advice", "unsupported_chip")
            else "invalid_outcomes"
        )
        return WeekReview(**base, status="unavailable", reason=reason)
    newest_first = sorted(
        settled, key=lambda item: as_instant(item.metadata.captured_at_utc), reverse=True
    )
    if not _history_is_final(capture, gameweek):
        # The matches are over and the game has applied no substitution yet, so the
        # member's own row is short. Their week is scored from the picks they named, in
        # the newest such capture that holds them; without one the week waits.
        for held_capture in newest_first:
            if _history_is_final(held_capture, gameweek):
                continue
            try:
                early = _early_actual(
                    early_member_week(
                        held_capture.payloads,
                        entry_id=entry_id,
                        gameweek=gameweek,
                        outcomes=outcomes,
                    )
                )
            except EARLY_SCORE_ERRORS:
                continue
            return WeekReview(
                **base,
                status="available",
                reason=None,
                suggested=suggested,
                actual=early,
                actual_reason=None,
                net_difference=suggested.net_points - early.net_points,
                players=players,
                data_checked=False,
            )
        return unsettled
    actual = None
    actual_reason: str | None = "actual_score_missing"
    try:
        history = capture.payloads.get(entry_history_payload(entry_id))
        rows = fpl_entry_history_points(history, entry_id=entry_id) if history is not None else ()
        row = next((row for row in rows if row.gameweek == gameweek), None)
        if row is not None and row.transfer_cost is not None and row.transfer_cost >= 0:
            actual = ActualScore(
                float(row.points), float(row.transfer_cost), float(row.points - row.transfer_cost)
            )
            actual_reason = None
    except (DataError, ValueError, TypeError):
        actual_reason = "actual_score_invalid"
    if actual is not None:
        for held_capture in newest_first:
            if not all(
                path in held_capture.payloads
                for path in (
                    entry_picks_payload(entry_id, gameweek),
                    entry_transfers_payload(entry_id),
                )
            ):
                continue
            try:
                details = _actual_member_details(
                    held_capture,
                    outcomes,
                    entry_id=entry_id,
                    gameweek=gameweek,
                    deadline_utc=deadline_utc,
                    gross_points=actual.gross_points,
                )
                actual = ActualScore(
                    actual.gross_points, actual.transfer_hit_points, actual.net_points, details
                )
            except (DataError, ValueError, TypeError, KeyError):
                # Optional detail cannot invalidate the independently captured total.
                pass
            break
    return WeekReview(
        **base,
        status="available",
        reason=None,
        suggested=suggested,
        actual=actual,
        actual_reason=actual_reason,
        net_difference=suggested.net_points - actual.net_points if actual else None,
        players=players,
        data_checked=checked,
    )


def review_member_weeks(
    *,
    record_root: Path,
    snapshot_root: Path,
    as_of_snapshot: CapturedSnapshot,
    season: str,
    league_id: int,
    entry_ids: Sequence[int],
    selected_records: dict[tuple[int, int], dict[str, Any]] | None = None,
    published: PublishedCaptures | None = None,
    read_capture: Callable[[Path, str], CapturedSnapshot] | None = None,
    baseline_record_root: Path | None = None,
    other_league_weeks: set[tuple[int, int]] | None = None,
) -> dict[int, tuple[WeekReview, ...]]:
    """Review every recorded week of every member, newest gameweek first, from evidence only.

    This is the body the publisher serializes, so the document and any later reading of the
    same weeks are the same reviews rather than two walks that could drift apart.
    ``published`` is passed to :func:`select_record` for every week.

    A week whose records all belong to another league is not one of this league's weeks and
    is left out, as is a week holding no record when this league records none. A week the
    baseline store holds a directory for is every league's and is never left out.
    ``other_league_weeks``, when given, receives each such ``(entry_id, week)``.
    """
    _identifier(league_id)
    if not re.fullmatch(r"\d{4}-\d{2}", season):
        raise SuggestionEvaluationError("A valid season is required.")
    if infer_season(as_of_snapshot) != season:
        raise SuggestionEvaluationError("The publication anchor belongs to another season.")
    cutoff = as_instant(as_of_snapshot.metadata.captured_at_utc)
    captures = []
    for identifier in list_snapshot_ids(snapshot_root, source=FPL_LIVE_SOURCE):
        captured = (read_capture or read_snapshot)(snapshot_root, identifier)
        if (
            as_instant(captured.metadata.captured_at_utc) <= cutoff
            and infer_season(captured) == season
        ):
            captures.append(captured)
    deadlines = {
        row.gameweek: row.deadline_utc
        for row in gameweek_deadlines(as_of_snapshot.payloads[BOOTSTRAP_PAYLOAD])
    }
    reviews: dict[int, tuple[WeekReview, ...]] = {}
    for entry_id in entry_ids:
        _identifier(entry_id)
        if entry_id in reviews:
            continue
        weeks = []
        stores = (
            [record_root] if baseline_record_root is None else [record_root, baseline_record_root]
        )
        recorded_weeks = {
            int(directory.name[2:])
            for store in stores
            for directory in (store / season).glob("gw[0-9][0-9]")
            if (directory / f"entry-{entry_id}").is_dir()
        }
        for week in sorted(recorded_weeks, reverse=True):
            if week not in deadlines:
                weeks.append(WeekReview(week, "unavailable", "missing_deadline"))
                continue
            try:
                reviewed = _evaluate_week(
                    record_root,
                    league_id=league_id,
                    season=season,
                    gameweek=week,
                    entry_id=entry_id,
                    deadline_utc=deadlines[week],
                    captures=captures,
                    selected_records=selected_records,
                    published=published,
                    other_leagues_absent=True,
                    baseline_record_root=baseline_record_root,
                )
            except _AnotherLeaguesWeek:
                if other_league_weeks is not None:
                    other_league_weeks.add((entry_id, week))
                continue
            weeks.append(reviewed)
        # Every week from the first one this league tracked the member to the last whose
        # deadline has passed gets a row, so a week the system gave no advice for says so
        # instead of disappearing and leaving the page on an older week. A week only
        # another league recorded is a week this league gave no advice for.
        tracked = {week.gameweek for week in weeks}
        passed = [
            week
            for week, deadline in deadlines.items()
            if as_instant(normalize_utc_timestamp(deadline, label="deadline_utc")) <= cutoff
        ]
        if tracked and passed:
            for week in range(min(tracked), max(passed) + 1):
                if week in tracked:
                    continue
                weeks.append(
                    no_advice_week(
                        {"gameweek": week, "deadline_utc": deadlines[week]},
                        reason="no_record",
                        captures=captures,
                        gameweek=week,
                        entry_id=entry_id,
                        deadline_utc=deadlines[week],
                    )
                )
        weeks.sort(key=lambda week: week.gameweek, reverse=True)
        reviews[entry_id] = tuple(weeks)
    return reviews


#: The population ``settled_member_week_comparisons`` selects: members who have both a
#: recorded suggestion and a settled actual score, and no others. Named at the filter that
#: produces it so a publication can state what it is holding rather than assert it.
SETTLED_COMPARISON_POPULATION: Final = "recorded_member_suggestions_vs_actual"


def settled_member_week_comparisons(
    reviews: Mapping[int, Sequence[WeekReview]], *, season: str
) -> tuple[MemberWeekComparison, ...]:
    """Keep the member-weeks that actually settled into a comparison, and only those.

    An unsettled week, a refused week and a settled week whose actual score is unknown each
    contribute nothing. An unknown actual score is not a difference of zero.

    The same filter decides what is measured and what is named, so the published key set and
    the measured rows are one list rather than two that could drift. A reader has to apply
    the matching filter to the histories it loads; a week enters both sides or neither.
    """
    comparisons = []
    for entry_id, weeks in reviews.items():
        for week in weeks:
            if week.status != "available" or week.actual is None or week.net_difference is None:
                continue
            if not week.data_checked:
                # Reviewed before the game's check: published, and not yet a measurement.
                continue
            if week.advice_sha256 is None or week.outcome_snapshot_id is None:
                raise SuggestionEvaluationError(
                    "A settled member-week must name the advice it scored and the capture it "
                    f"settled on; gameweek {week.gameweek} for member {entry_id} names neither."
                )
            if not _SHA256_HEX.fullmatch(week.advice_sha256):
                raise SuggestionEvaluationError(
                    f"Recorded advice digest {week.advice_sha256!r} is not a sha256 hexdigest."
                )
            comparisons.append(
                MemberWeekComparison(
                    season=season,
                    gameweek=week.gameweek,
                    entry_id=entry_id,
                    difference=week.net_difference,
                    advice_sha256=week.advice_sha256,
                    outcome_snapshot_id=week.outcome_snapshot_id,
                )
            )
    return tuple(comparisons)


def series_horizon_document(
    reading: LiveSeriesReading,
    *,
    season: str,
    league_id: int,
    scoring_basis: str,
    population: str,
    measurement_artifact: str = BACKTEST_PRECISION_ARTIFACT,
    effect: float = BACKTEST_PRECISION_FLOOR_POINTS,
) -> dict[str, Any] | None:
    """Build the member_week_horizon_v1 handoff, or return None when there is no horizon.

    The basis and the population are arguments rather than constants because the contract
    fixes both to one value each, and a fixed value in a schema is a promise about what
    produced the numbers. A series measured on any other basis or over any other population
    is refused here instead of being stamped with the two constants and published as
    something it is not.

    None is the whole answer to a refusal. The reading refuses below two settled weeks,
    below any within-week replication and on a record with no variation, and it carries no
    correlation to publish in those states. The true statement is the absent document; a
    document built from a substituted correlation would be a claim, and zero, the only
    substitution available, is the most optimistic one there is.

    ``required_week_clusters`` is floored at the instrument's own two-week minimum. A
    clustered reading does not exist below two settled weeks, so an arithmetic target of one
    is not a count anyone could measure at, and the contract refuses anything under two. The
    floor applies to the published target only; the estimator's arithmetic is unchanged.
    """
    if scoring_basis != CONTRACT_SCORING_BASIS or population != CONTRACT_POPULATION:
        raise SuggestionEvaluationError(
            f"{MEMBER_WEEK_HORIZON_CONTRACT_VERSION} fixes the basis to "
            f"{CONTRACT_SCORING_BASIS!r} over {CONTRACT_POPULATION!r}; a series measured as "
            f"{scoring_basis!r} over {population!r} would be mislabelled by those constants."
        )
    if not _MEASUREMENT_ARTIFACT.fullmatch(measurement_artifact):
        raise SuggestionEvaluationError(
            f"The measurement artifact {measurement_artifact!r} is not a committed "
            "docs/<slug>.json record the reader will accept."
        )
    if not isinstance(reading, LiveSeriesPower):
        return None
    horizon = reading.weeks_to_detect(effect)
    return {
        "contract_version": MEMBER_WEEK_HORIZON_CONTRACT_VERSION,
        "season": season,
        "league_id": league_id,
        "scoring_basis": scoring_basis,
        "population": population,
        # The committed record the target effect and the two error rates come from. Nothing
        # after this fetches the path, so the producer is what stands behind it being a real,
        # indexed measurement.
        "measurement_artifact": measurement_artifact,
        # Published although nothing renders it: it is the entire distance between this
        # target and the one an independence assumption would have produced, and it cannot be
        # recovered later from a record that has since grown.
        "within_week_correlation": reading.within_week_correlation,
        "required_week_clusters": max(MINIMUM_WEEKS_FOR_CORRELATION, horizon.total_weeks),
        "member_week_keys": list(reading.member_week_keys),
    }


def publish_series_horizon(
    reading: LiveSeriesReading,
    *,
    season: str,
    league_id: int,
    scoring_basis: str,
    population: str,
    out_dir: Path,
    measurement_artifact: str = BACKTEST_PRECISION_ARTIFACT,
    effect: float = BACKTEST_PRECISION_FLOOR_POINTS,
) -> Path | None:
    """Write the horizon handoff, or remove a stale one and publish nothing.

    A previous week's document names a key set this publication no longer measures; removing
    it keeps a target that nothing supports from sitting on disk beside the histories that
    replaced it.
    """
    path = out_dir / SERIES_HORIZON_FILE
    document = series_horizon_document(
        reading,
        season=season,
        league_id=league_id,
        scoring_basis=scoring_basis,
        population=population,
        measurement_artifact=measurement_artifact,
        effect=effect,
    )
    if document is None:
        path.unlink(missing_ok=True)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def live_series_reading(
    *,
    record_root: Path,
    snapshot_root: Path,
    as_of_snapshot: CapturedSnapshot,
    season: str,
    league_id: int,
    entry_ids: Sequence[int],
    policy: DetectionPolicy = DEFAULT_DETECTION_POLICY,
) -> LiveSeriesReading:
    """Read how much the settled record can support, from the same reviews we publish.

    This walks the record itself, so it is the entry point for a reader asking the question
    outside a publication. The weekly publication does not call it; it reads the reviews it
    already has. Either way the reading writes nothing and says nothing about which of the
    two columns scores better, and neither does the document built from it.
    """
    reviews = review_member_weeks(
        record_root=record_root,
        snapshot_root=snapshot_root,
        as_of_snapshot=as_of_snapshot,
        season=season,
        league_id=league_id,
        entry_ids=entry_ids,
    )
    return read_live_series(settled_member_week_comparisons(reviews, season=season), policy=policy)


def _game_short_names(bootstrap: bytes) -> dict[int, str]:
    """The game's own name (``web_name``) for each player of ``bootstrap``, keyed by the
    persistent ``code`` a record names its players by."""

    names: dict[int, str] = {}
    for element in json.loads(bootstrap).get("elements", []):
        code, web_name = element.get("code"), element.get("web_name")
        if type(code) is int and isinstance(web_name, str) and web_name.strip():
            names[code] = web_name.strip()
    return names


def _game_named(recorded: str, code: object, names: Mapping[int, str]) -> str:
    """A record's full name for ``code`` as the game writes it: Ezri Konsa Ngoyo is
    "Konsa". A player the capture does not name keeps the name his record gives him."""

    short = names.get(code) if type(code) is int else None
    return recorded if short is None else with_full_name_accents(short, recorded)


def _game_named_rows(document: dict[str, Any], names: Mapping[int, str]) -> dict[str, Any]:
    """``document`` (one history week) with each suggested player named as the game names
    him, as every other page names him."""

    for row in document.get("players", []):
        row["name"] = _game_named(str(row["name"]), row["player_id"], names)
    return document


def _history_week(
    week: WeekReview,
    record: Mapping[str, Any] | None,
    names: Mapping[int, str] | None = None,
) -> dict[str, Any]:
    """Add only recorded decisions from the exact publication already selected for this week.

    ``names`` holds the game's own names (:func:`_game_short_names`); a plan's captain and
    moves are written with them, as the week's players are.
    """
    names = {} if names is None else names
    result = week_document(week)
    if record is None:
        return result
    if week.status == "unsettled":
        # A device-only menu has no public advice file. Keep the ordered picks and
        # charge of the very same selected baseline that settlement will score.
        advice = _advice(record)
        if advice.get("scoring_complete") is True:
            result["recorded_lineup"] = {
                key: advice[key]
                for key in (
                    "starting_xi",
                    "bench",
                    "captain",
                    "vice_captain",
                    "chip",
                    "transfer_hit_points",
                )
            }
            result["recorded_lineup"]["moves"] = [
                {key: move.get(key) for key in ("player_out", "player_in")}
                for move in advice.get("moves", [])
            ]
    documents = cast(list[dict[str, Any]], record.get("advice", []))
    fields = (
        "expected_points_cost",
        "expected_points_cost_ceiling",
        "top100_weight",
        "managers_word",
    )
    # Older archives did not retain settings. Missing evidence cannot mean switches off.
    if not any(any(field in doc for field in fields) for doc in documents):
        return result
    players = cast(dict[str, dict[str, Any]], record.get("players", {}))
    entry_id = record["entry_id"]
    # The unsuffixed one-week documents name the publication's default rival.
    default_rivals = {
        doc["rival_entry_id"]
        for doc in documents
        if doc.get("rival_entry_id") is not None
        and doc.get("published_path") == f"advice/{entry_id}/{doc['strategy']}/1.json"
    }
    by_path = {doc.get("published_path"): doc for doc in documents}

    def listed(doc: dict[str, Any]) -> bool:
        if doc.get("window") != 1 or "published_path" not in doc:
            return False
        rival = doc.get("rival_entry_id")
        if rival is not None and rival not in default_rivals:
            return False
        alias = f"advice/{entry_id}/{doc['strategy']}/1.json"
        twin = by_path.get(f"advice/{entry_id}/{doc['strategy']}/1/vs-{rival}.json")
        return not (
            rival is not None
            and doc["published_path"] == alias
            and twin is not None
            and doc.get("advice_sha256") is not None
            and twin.get("advice_sha256") == doc["advice_sha256"]
        )

    def name(player_id: object) -> str | None:
        if player_id is None:
            return None
        recorded = players.get(str(player_id), {}).get("name")
        if recorded is None:
            return f"#{player_id}"
        return _game_named(str(recorded), player_id, names)

    result["recorded_plans"] = [
        {
            "published_path": doc["published_path"],
            "strategy": doc["strategy"],
            "window": doc["window"],
            "rival_entry_id": doc.get("rival_entry_id"),
            "chip": doc.get("chip"),
            "captain": name(doc.get("captain")),
            "moves": [
                {
                    "player_out": name(move.get("player_out")),
                    "player_in": name(move.get("player_in")),
                }
                for move in doc.get("moves", [])
            ],
            **{field: doc[field] for field in fields if field in doc},
        }
        for doc in documents
        if listed(doc)
    ]
    return result


def publish_suggestion_histories(
    *,
    record_root: Path,
    snapshot_root: Path,
    as_of_snapshot: CapturedSnapshot,
    season: str,
    league_id: int,
    entry_ids: Sequence[int],
    out_dir: Path,
    published: PublishedCaptures,
    policy: DetectionPolicy = DEFAULT_DETECTION_POLICY,
    read_capture: Callable[[Path, str], CapturedSnapshot] | None = None,
    baseline_record_root: Path | None = None,
) -> tuple[Path, ...]:
    """Publish member-safe derived documents from existing verified, bounded captures.

    Two documents come out of one walk: each member's history, and the horizon those same
    member-weeks can support. They are published together because the horizon's key set names
    these very histories, and two separate walks could return two sets that no reader could
    reconcile. A record that supports no horizon publishes histories and no horizon file.

    ``published`` is what the tree these documents join says each member was shown
    (:func:`published_advice_captures`), and it is required: a history shows a week as what
    the member was told only when its record is the capture that tree names.
    """
    selected_records: dict[tuple[int, int], dict[str, Any]] = {}
    other_league_weeks: set[tuple[int, int]] = set()
    reviews = review_member_weeks(
        record_root=record_root,
        snapshot_root=snapshot_root,
        as_of_snapshot=as_of_snapshot,
        season=season,
        league_id=league_id,
        entry_ids=entry_ids,
        selected_records=selected_records,
        published=published,
        read_capture=read_capture,
        baseline_record_root=baseline_record_root,
        other_league_weeks=other_league_weeks,
    )
    # Validate the whole replacement before writing the first member. An incomplete
    # record store must not turn a previously published week into a week that vanished.
    for entry_id in entry_ids:
        previous = out_dir / "history" / f"{entry_id}.json"
        if not previous.is_file():
            continue
        old = json.loads(previous.read_text(encoding="utf-8"))["payload"]
        if old.get("season") != season:
            continue
        if old.get("entry_id") != entry_id or old.get("league_id") != league_id:
            raise SuggestionEvaluationError(f"History identity does not match {previous}.")
        old_weeks = {_identifier(row["gameweek"]) for row in old["weeks"]}
        # A history written before the walk left out other leagues' weeks shows each of them
        # without advice. Withdrawing such a row loses no record; a row naming advice stays.
        withdrawn = {
            row["gameweek"]
            for row in old["weeks"]
            if row.get("advice_snapshot_id") is None
            and (entry_id, row["gameweek"]) in other_league_weeks
        }
        # A week that named advice and would now name none has lost its record too.
        advised = {week.gameweek for week in reviews[entry_id] if week.advice_snapshot_id}
        lost = {
            row["gameweek"]
            for row in old["weeks"]
            if row.get("advice_snapshot_id") is not None and row["gameweek"] not in advised
        }
        dropped = sorted(
            (old_weeks - withdrawn - {week.gameweek for week in reviews[entry_id]}) | lost
        )
        if dropped:
            raise SuggestionEvaluationError(
                f"Entry {entry_id} history would drop gameweeks {dropped}; restore the records."
            )
    written = []
    # Every page names a player as the game does; a record keeps the full name it was
    # published with, so the history names its players from the capture it is written at.
    names = _game_short_names(as_of_snapshot.payloads[BOOTSTRAP_PAYLOAD])
    for entry_id in entry_ids:
        weeks = []
        for week in reviews[entry_id]:
            try:
                weeks.append(
                    _history_week(week, selected_records.get((entry_id, week.gameweek)), names)
                )
            except (DataError, ValueError, TypeError, KeyError, OSError):
                # Malformed optional rows cannot erase the independently reviewed baseline.
                weeks.append(week_document(week))
            _game_named_rows(weeks[-1], names)
        document = {
            "contract_version": CONTRACT_VERSION,
            "generated_at_utc": as_of_snapshot.metadata.captured_at_utc,
            "payload": {
                "league_id": league_id,
                "entry_id": entry_id,
                "season": season,
                "as_of_snapshot_id": as_of_snapshot.metadata.snapshot_id,
                "weeks": weeks,
            },
        }
        path = out_dir / "history" / f"{entry_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        written.append(path)
    horizon = publish_series_horizon(
        read_live_series(settled_member_week_comparisons(reviews, season=season), policy=policy),
        season=season,
        league_id=league_id,
        # Both read from where they were produced: the scorer that ran, and the filter that
        # chose the rows. Neither is the contract's constant repeated at the call site.
        scoring_basis=RECORDED_ADVICE_SCORING_BASIS,
        population=SETTLED_COMPARISON_POPULATION,
        out_dir=out_dir,
    )
    if horizon is not None:
        written.append(horizon)
    return tuple(written)

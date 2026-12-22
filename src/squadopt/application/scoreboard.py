"""The weekly scoreboard: our paper squad beside the league, the Top-100, and the field.

    python -m scripts.build_scoreboard --league <league-id> --out web/public
    python -m scripts.build_scoreboard --league <league-id> --snapshot-id <fpl-live id> \\
        --cohort-snapshot <fpl-top100 id> --elite-snapshot <fpl-elite-picks id>

Writes ``scoreboard.json`` into the league's tree under ``<out>/data`` in the provisional
league envelope: one row
per gameweek whose deadline had passed when the live capture was taken, each carrying what
the files on disk prove and ``null`` where they prove nothing. Nothing is decided here; the
ledger is read, never written.

Where each number comes from, and what it is:

- ``finished``: the week is over. The game's event says so, or every match of the week is
  finished in the capture's fixture list while the event has not caught up (``early``,
  below). ``data_checked`` stays the game's own flag, so a row with ``finished: true``
  and ``data_checked: false`` is a week published before the game's check, and a figure
  in it can change by a few points when the check lands.
- ``average_entry_score`` and ``highest_score``: the game's own summary of every manager's
  week, from the live capture's bootstrap ``events[]``. Published for a finished gameweek
  only — before that the source carries ``0`` and ``null``, and a zero average is not a
  measurement. A week published before the check carries whatever the source already
  states, and null where it states nothing yet.
- ``members[]``: each registered member's week from that member's own
  ``entry-<id>-history.json`` in the same capture. The history's ``points`` is gross of the
  week's transfer cost (its ``total_points`` advances by ``points - event_transfers_cost``),
  so a row carries both and ``net`` is the difference — the same net our ledger records,
  which is what makes the two columns comparable. For a week published before the check
  the history row is short, because the game has applied no substitution yet, so each
  member's week is scored from the picks they named and the week's live document with
  the official rules, and the running total is the checked week before plus that net
  (``capture_entries.early_member_week``). A week is published early only when every
  member with a history row can be scored that way.
- ``ours``: the ledger entry for the gameweek, when one exists: the settled net and named-
  eleven score, the hit points, the projection, and the mode the decision was made in
  (``live`` decided before its deadline from a capture that run took; ``replay`` recorded
  after that deadline, or from a capture the run did not take but named). Its
  ``scoring_basis`` remains ``named_eleven_no_autosubs`` for legacy decisions.
  Frozen bench order and vice-captain permit ``official_autosub_captain_v2`` from
  finished, checked event-live captures at settlement time. Both publication paths
  render the persisted outcome without re-scoring. Missing inputs yield null diagnostics.
  For a week published before the check the ledger holds no outcome yet, so our row
  carries the outcome this capture would settle the frozen decision with, computed in
  memory by the same scorer. The ledger is not written and still settles on the check.
  When the local ledger is empty, already published rows are retained as before,
  unless a retained row states a score without a basis, which is dropped instead.
  A row that is not settled carries ``net`` and ``scoring_basis`` both null: the basis
  describes the number, and there is no number.
- ``cumulative.ours_net``: the running total, on one basis and one only, named by
  ``cumulative.ours_basis``. A finished week scored on any other basis stays published in
  its own row and is listed in ``cumulative.ours_excluded_gameweeks`` with the basis that
  produced it, rather than being added in. Gameweek 1 of 2026-27 is such a week: its
  decision froze no bench order and no vice-captain, so no autosub scorer could score it,
  and its number is not the same measurement as the weeks that follow. ``ours_net`` is
  null while no week is on the series basis, which reads as "nothing to total" and never
  as zero.
- ``top100``: the Top-100 cohort's mean week, one cell per gameweek, each from captures of
  that week alone. The cohort is re-ranked every week, so a total is never differenced
  across captures. The week of the cohort capture the run names comes from that capture
  and its picks capture, strictly: one that does not read, or is not of the live
  capture's season and played weeks, refuses the scoreboard. Every other played week is
  read from the store, best effort (``top100_history``): its latest elite-picks capture
  taken no later than the live capture, with its cohort, the latest standings capture of
  the same season and gameweek taken no later than the picks that ranks every manager
  they hold. A week with no such pair takes its latest standings capture alone. A stored
  capture that does not read or does not check out is left out with one printed line and
  never stops the scoreboard, and a week nothing covers stays ``null``. Every cell names
  its cohort capture in ``cohort_snapshot_id`` and, when its mean is net, its picks
  capture in ``picks_snapshot_id``; the payload's ``cohort_snapshot_id`` and
  ``cohort_picks_snapshot_id`` name the run's. ``final`` says whether the gameweek was
  finished and checked in the cohort capture's own bootstrap. ``basis`` says what the
  mean is:

  - ``net`` — every one of ranks 1..100 was found in the elite-picks capture for that same
    gameweek, so the mean is over each member's ``entry_history.points`` minus their
    ``event_transfers_cost``. ``hit_points`` is the cost taken off across the cohort. This
    is the same net the members' and our columns carry, so the numbers compare.
  - ``gross`` — no picks capture covered the cohort, so the mean is over the standings'
    ``event_total``, which is **before** the transfer cost (in the 2026-09-07 capture,
    entry 7018833's standings row reads ``event_total 78`` while its own history reads
    ``points 78, event_transfers_cost 4``). A gross mean is not comparable with the net
    columns. ``basis`` is where that is said: the page prints the figure with no mark.
"""

import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pandas as pd

from squadopt.application.capture_entries import early_member_weeks
from squadopt.application.entries import EntryRegistry
from squadopt.application.league_tree_identity import record_tree_identity
from squadopt.application.ports.league_documents import LeagueDocuments
from squadopt.application.scoreboard_baselines import human_baseline_rows
from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
from squadopt.contracts.league_publication_identity import IDENTITY_FILE
from squadopt.contracts.league_tree import LEGACY_TREE, league_tree_dir
from squadopt.data._long_paths import addressable
from squadopt.data.capture import (
    CapturedSnapshot,
    CaptureReader,
    CaptureReaderWithRead,
    snapshot_id_second,
)
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FPL_ELITE_PICKS_SOURCE,
    FPL_LIVE_SOURCE,
    FPL_TOP100_SOURCE,
    FPL_TOP200_SOURCE,
    EntryGameweekPoints,
    captured_completed_gameweeks,
    fpl_entry_history_points,
    gameweek_deadlines,
    gameweek_is_finalised,
    live_event_outcomes,
    live_payload,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp
from squadopt.evaluation.models import ScoringBasis
from squadopt.live import (
    LedgerEntry,
    decision_mode,
    infer_season,
    load_ledger,
    season_from_bootstrap,
)
from squadopt.live.settlement import empty_diagnostics, score_recorded_decision
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION

SCOREBOARD_FILE: Final = "scoreboard.json"
TOP100_SIZE: Final = 100
COMPARISON_KINDS: Final = (
    "system",
    "base",
    "elite_xi",
    "ownership_template",
    "league_mean",
    "game_mean",
)
#: The basis the running total is kept on. A week scored on any other basis is a different
#: measurement, so it is published with its own basis named and left out of the total
#: rather than folded in. Named here once, deliberately fixed rather than inferred from
#: the weeks on hand: a total that quietly re-bases itself whenever the scorer changes is
#: the exact failure this constant exists to prevent. Moving the series to a new basis is
#: a decision about the record, and it should cost an edit here and an explanation.
SERIES_SCORING_BASIS: Final = str(ScoringBasis.OFFICIAL_AUTOSUB_CAPTAIN_V2)
#: The Overall standings pages a cohort capture holds, in page order.
_COHORT_PAGE = re.compile(r"^league-314-standings-page-(\d+)\.json$")
#: One cohort member's picks inside an elite-picks capture.
_COHORT_PICKS = re.compile(r"^entry-(\d+)-picks-gw(\d+)\.json$")
#: The captures whose Overall standings hold the Top-100: the two pages the weekly run
#: takes, and the four of a Top-200 capture, whose ranks 1..100 are the same cohort.
_COHORT_SOURCES: Final = (FPL_TOP100_SOURCE, FPL_TOP200_SOURCE)


@dataclass(frozen=True, slots=True)
class CohortCapture:
    """A Top-100 capture as the scoreboard reads it: when, its bootstrap, its pages."""

    snapshot_id: str
    captured_at_utc: str
    bootstrap: bytes
    pages: tuple[bytes, ...]


@dataclass(frozen=True, slots=True)
class CohortPicks:
    """An elite-picks capture as the scoreboard reads it: one gameweek's net per entry.

    ``capture_elite_picks`` writes each cohort member's picks document for the gameweek
    before the one it was taken for, and each carries that member's own ``entry_history``
    — the same block a member's history row is read from. ``net`` is that row's ``points``
    minus its ``event_transfers_cost``, and ``hits`` is the cost, so the cohort's mean can
    be stated on the same basis as every other column.
    """

    snapshot_id: str
    gameweek: int
    net: Mapping[int, int]
    hits: Mapping[int, int]


def played_gameweeks(bootstrap: bytes, *, as_of_utc: str) -> list[int]:
    """Gameweeks whose deadline had passed at ``as_of_utc``: played, or being played.

    A deadline exactly equal to the instant counts as passed, the same boundary
    ``next_open_deadline`` draws from the other side.
    """

    moment = as_instant(normalize_utc_timestamp(as_of_utc, label="as_of_utc"))
    return [
        deadline.gameweek
        for deadline in gameweek_deadlines(bootstrap)
        if as_instant(deadline.deadline_utc) <= moment
    ]


def _events(bootstrap: bytes) -> dict[int, Mapping[str, Any]]:
    document = json.loads(bootstrap.decode("utf-8"))
    events = document.get("events") if isinstance(document, dict) else None
    if not isinstance(events, list):
        raise DataError("The bootstrap payload carries no events list.")
    return {int(event["id"]): event for event in events if isinstance(event, dict)}


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def cohort_standings(cohort: CohortCapture) -> dict[int, tuple[int, int]]:
    """Ranks 1..100 of a cohort capture: rank to (entry id, ``event_total``).

    All 100 must be present exactly once across the pages: a cohort missing a rank is not
    a smaller cohort but one whose composition depends on which page failed.
    """

    rows: dict[int, tuple[int, int]] = {}
    for page in cohort.pages:
        document = json.loads(page.decode("utf-8"))
        section = document.get("standings") if isinstance(document, dict) else None
        results = section.get("results") if isinstance(section, dict) else None
        if not isinstance(results, list):
            raise DataError("A cohort standings page carries no standings.results list.")
        for row in results:
            if not isinstance(row, dict):
                continue
            rank, total, entry = row.get("rank_sort"), row.get("event_total"), row.get("entry")
            if isinstance(rank, bool) or not isinstance(rank, int):
                raise DataError("A cohort standings row has no integer rank_sort.")
            if rank > TOP100_SIZE:
                continue
            if isinstance(total, bool) or not isinstance(total, int):
                raise DataError(f"Cohort rank {rank} has no integer event_total.")
            if isinstance(entry, bool) or not isinstance(entry, int):
                raise DataError(f"Cohort rank {rank} has no integer entry id.")
            if rank in rows:
                raise DataError(f"Cohort rank {rank} appears on more than one page.")
            rows[rank] = (entry, total)
    if set(rows) != set(range(1, TOP100_SIZE + 1)):
        raise DataError(
            f"The cohort pages hold {len(rows)} of ranks 1..{TOP100_SIZE}; the mean over a "
            "partial cohort would be a number nobody can place."
        )
    return rows


def top100_week(
    cohort: CohortCapture, picks: CohortPicks | None = None
) -> dict[str, object] | None:
    """The Top-100's mean week for the cohort capture's current gameweek, and its basis.

    Net when ``picks`` covers every one of the hundred for that same gameweek — the
    standings publish ``event_total`` before the transfer cost, so the picks capture's own
    ``entry_history`` is what makes the cohort comparable with the net columns. Gross, and
    labelled gross, when no picks capture covers them. ``None`` only when no deadline had
    passed at capture time, so the pages describe no played week at all.
    """

    played = played_gameweeks(cohort.bootstrap, as_of_utc=cohort.captured_at_utc)
    if not played:
        return None
    gameweek = played[-1]
    rows = cohort_standings(cohort)
    week: dict[str, object] = {
        "gameweek": gameweek,
        "cohort_size": TOP100_SIZE,
        "final": gameweek in scored_gameweeks(cohort.bootstrap),
    }
    entries = {entry for entry, _ in rows.values()}
    if picks is not None and picks.gameweek != gameweek:
        raise DataError(
            f"The picks capture {picks.snapshot_id} holds gameweek {picks.gameweek}, which "
            f"is not the cohort capture's gameweek {gameweek}; netting one week's cohort "
            "with another week's costs would be a number nobody can place."
        )
    if picks is not None and entries <= set(picks.net):
        return {
            **week,
            "basis": "net",
            "mean_score": sum(picks.net[entry] for entry in entries) / TOP100_SIZE,
            "hit_points": float(sum(picks.hits[entry] for entry in entries)),
            "picks_snapshot_id": picks.snapshot_id,
        }
    return {
        **week,
        "basis": "gross",
        "mean_score": sum(total for _, total in rows.values()) / TOP100_SIZE,
        "hit_points": None,
        "picks_snapshot_id": None,
    }


def _top100_cell(
    cohort: CohortCapture, picks: CohortPicks | None = None
) -> dict[str, object] | None:
    """The scoreboard's Top-100 cell: ``top100_week``, naming its cohort capture.

    Every cell is built here, the run's own week from the captures it names and every other
    week from the store, so each one says which standings capture its mean came from.
    """

    week = top100_week(cohort, picks)
    return None if week is None else {**week, "cohort_snapshot_id": cohort.snapshot_id}


def _ours(entry: LedgerEntry) -> dict[str, object]:
    decision = entry.decision
    transfers = decision.get("transfers")
    block = transfers if isinstance(transfers, Mapping) else {}
    outcome = entry.outcome
    net = None if outcome is None else _number(outcome.get("realized_net_score"))
    basis = None if outcome is None else outcome.get("scoring_basis")
    if net is not None and basis is None:
        raise DataError(
            f"GW{entry.gameweek} publishes a settled score of {net} and no scoring_basis. "
            "The rule that produced a number is not recoverable from the number, so it is "
            "stated or the row is refused; it is never supplied by the reader."
        )
    return {
        "net": net,
        "xi": None if outcome is None else _number(outcome.get("realized_xi_score")),
        "hits": float(str(block.get("transfer_hit_points", 0.0))),
        "projected": float(str(decision["projected_score"])),
        "mode": decision_mode(decision),
        # The basis describes the number beside it. An unsettled row has no number, so it
        # states no basis: claiming one here would assert a rule that never ran, and from
        # GW2 on it would name the wrong one, since those decisions settle officially.
        "scoring_basis": None if net is None else str(basis),
        "diagnostics": empty_diagnostics()
        if outcome is None
        else outcome.get("diagnostics", empty_diagnostics()),
        "outcome_snapshot_id": None if outcome is None else outcome.get("source_snapshot_id"),
        "vice_captain_named": decision.get("vice_captain_player_id") is not None,
    }


def _states_its_basis(ours: Mapping[str, object]) -> bool:
    """Whether a published row says what produced its number, if it has one."""

    return _number(ours.get("net")) is None or ours.get("scoring_basis") is not None


def _published_ours(path: Path, season: str) -> dict[int, dict[str, object]]:
    """Our rows the scoreboard at ``path`` already publishes for ``season``, by gameweek.

    Empty when there is no such file or it describes another season; a row is taken only
    where the published ``ours`` is an object, never made up for a gameweek without one.

    A row carrying a score but no stated basis is dropped rather than carried. Inertia is
    not evidence: a row that cannot say what produced its number does not earn a place in
    the series by having been published once before.

    A score published before the game's check is not carried either. It is the one that
    was scored from the publication's own capture in a week that capture had not checked,
    and it stood in for a ledger outcome that did not exist yet. The row is kept as the
    unsettled decision it was, without the number.
    """

    try:
        document = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    payload = document.get("payload") if isinstance(document, dict) else None
    if not isinstance(payload, dict) or payload.get("season") != season:
        return {}
    rows = payload.get("gameweeks")
    if not isinstance(rows, list):
        return {}
    source = payload.get("source_snapshot_id")
    return {
        int(row["gameweek"]): (
            _without_score(row["ours"])
            if row.get("data_checked") is False
            and row["ours"].get("net") is not None
            and isinstance(source, str)
            and row["ours"].get("outcome_snapshot_id") == source
            else dict(row["ours"])
        )
        for row in rows
        if isinstance(row, dict)
        and isinstance(row.get("gameweek"), int)
        and isinstance(row.get("ours"), dict)
        and _states_its_basis(row["ours"])
    }


def _without_score(ours: Mapping[str, object]) -> dict[str, object]:
    """A published row of ours as the unsettled decision it was before any score."""

    return {
        **ours,
        "net": None,
        "xi": None,
        "scoring_basis": None,
        "diagnostics": empty_diagnostics(),
        "outcome_snapshot_id": None,
    }


def _member_row(entry_id: int, week: EntryGameweekPoints) -> dict[str, object]:
    return {
        "entry_id": entry_id,
        "points": week.points,
        "hit_cost": week.transfer_cost,
        "net": None if week.transfer_cost is None else week.points - week.transfer_cost,
        "total_points": week.total_points,
    }


@dataclass(frozen=True, slots=True)
class EarlyResults:
    """What a live capture proves about weeks whose matches are over before their check.

    The game's event flags turn true many hours after a week's last match, once the game
    has checked it. The scoreboard moves to a week as soon as every match of it is
    finished in the capture's fixture list, and this is what it publishes for such a week.
    Everything here is computed in memory from the one capture; nothing is recorded.
    """

    completed: frozenset[int] = frozenset()
    """The weeks every match of which is finished in the capture's fixture list while
    its event list does not yet say finished and checked."""
    members: Mapping[int, Mapping[int, EntryGameweekPoints]] = field(default_factory=dict)
    """Gameweek to each member's week scored from picks with the official rules, for a
    completed week the event does not call finished. A week is here only when every
    member with a history row for it could be scored."""
    ours: Mapping[int, Mapping[str, object]] = field(default_factory=dict)
    """Gameweek to the outcome the capture would settle our frozen decision with."""
    base: Mapping[int, Mapping[str, object]] = field(default_factory=dict)
    """The same for the paired component-only decision."""


def _early_outcome(entry: LedgerEntry, snapshot: CapturedSnapshot) -> dict[str, object] | None:
    """The outcome ``snapshot`` would settle ``entry`` with, in memory only.

    The scorer and its inputs are the ones settlement uses: the frozen decision, its own
    frozen projections and the week's live document. ``None``, with one printed line, when
    any of them does not read; our row then stays unsettled, as it was before.
    """

    payloads = snapshot.payloads
    try:
        outcomes = live_event_outcomes(
            payloads[live_payload(entry.gameweek)],
            payloads[BOOTSTRAP_PAYLOAD],
            gameweek=entry.gameweek,
        )
        scored = score_recorded_decision(
            entry.decision, pd.read_csv(entry.directory / "projections.csv"), outcomes
        )
    except (DataError, OSError, ValueError, TypeError, KeyError) as error:
        print(
            f"early results: our gameweek {entry.gameweek} stays unsettled, its frozen "
            f"decision cannot be scored from {snapshot.metadata.snapshot_id} "
            f"({type(error).__name__}: {error})"
        )
        return None
    return {
        "source_snapshot_id": snapshot.metadata.snapshot_id,
        "realized_xi_score": scored["xi"],
        "realized_net_score": scored["net"],
        "scoring_basis": scored["scoring_basis"],
        "diagnostics": scored["diagnostics"],
    }


def early_results(
    snapshot: CapturedSnapshot,
    *,
    histories: Mapping[int, bytes],
    ledger_entries: Sequence[LedgerEntry] = (),
    baseline_entries: Sequence[LedgerEntry] = (),
) -> EarlyResults:
    """Read what ``snapshot`` proves about its played weeks that are over but unchecked."""

    payloads = snapshot.payloads
    bootstrap = payloads[BOOTSTRAP_PAYLOAD]
    # The event list is read only when the fixture list names a played week at all.
    completed = captured_completed_gameweeks(payloads) & frozenset(
        played_gameweeks(bootstrap, as_of_utc=snapshot.metadata.captured_at_utc)
    )
    if completed:
        completed -= scored_gameweeks(bootstrap)
    members: dict[int, Mapping[int, EntryGameweekPoints]] = {}
    for week in sorted(completed):
        if gameweek_is_finalised(payloads, week):
            # The game has finalised the week: its histories carry the substitutions.
            continue
        with_a_row = [
            entry_id
            for entry_id, payload in sorted(histories.items())
            if any(
                row.gameweek == week for row in fpl_entry_history_points(payload, entry_id=entry_id)
            )
        ]
        scored = early_member_weeks(payloads, with_a_row, gameweek=week)
        if scored is not None:
            members[week] = scored

    def outcomes(entries: Sequence[LedgerEntry]) -> dict[int, Mapping[str, object]]:
        return {
            entry.gameweek: outcome
            for entry in entries
            if entry.outcome is None
            and entry.gameweek in completed
            and (outcome := _early_outcome(entry, snapshot)) is not None
        }

    return EarlyResults(
        completed=completed,
        members=members,
        ours=outcomes(ledger_entries),
        base=outcomes(baseline_entries),
    )


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def single_basis(rows: Iterable[Mapping[str, object]]) -> str | None:
    """The one scoring basis a group of settled rows shares, or a refusal.

    Handed rows on two bases this raises instead of picking one, because the caller was
    about to combine them and the combination means nothing: a week completed by automatic
    substitutions and a week scored on the eleven that were named measure different
    things, and their sum is not a season score. Handed a settled row that states no basis
    it raises too, for the same reason in a weaker form: an unknown basis cannot be shown
    to match a known one.

    Handed nothing settled it returns ``None``, which reads as "there is nothing to
    combine". That is not zero, and a caller must not render it as one.
    """

    bases: set[str] = set()
    for row in rows:
        if _number(row.get("net")) is None:
            continue
        basis = row.get("scoring_basis")
        if basis is None:
            raise DataError(
                "A settled row states no scoring basis, so it cannot be shown to share "
                "one with the rows it would be totalled with."
            )
        bases.add(str(basis))
    if len(bases) > 1:
        raise DataError(
            f"Two scoring bases cannot enter one total: {sorted(bases)}. Weeks scored "
            "under different rules are different measurements; publish each with its "
            "basis named rather than summing across them."
        )
    return next(iter(bases), None)


def scoreboard_payload(
    *,
    season: str,
    league_id: int,
    bootstrap: bytes,
    captured_at_utc: str,
    source_snapshot_id: str,
    histories: Mapping[int, bytes],
    registered: Sequence[int],
    ledger_entries: Sequence[LedgerEntry],
    cohort: CohortCapture | None,
    cohort_picks: CohortPicks | None = None,
    published_ours: Mapping[int, Mapping[str, object]] | None = None,
    generated_at_utc: str,
    baseline_entries: Sequence[LedgerEntry] = (),
    human_baselines: Mapping[int, Mapping[str, Mapping[str, object]]] | None = None,
    top100_weeks: Mapping[int, Mapping[str, object]] | None = None,
    early: EarlyResults | None = None,
) -> dict[str, object]:
    """The scoreboard envelope, from bytes and ledger entries alone; pure, so testable.

    ``early`` is what the live capture proves about weeks whose matches are over before
    the game's check (``early_results``). Such a week is published as ``finished`` with
    ``data_checked`` still false: the members' weeks scored from their picks, our row from
    the outcome the capture would settle it with, and every comparison the row holds a
    source for. Without ``early`` a week waits for the event flags, as it always did.

    ``published_ours`` is our row per gameweek as already published, used only for a
    gameweek ``ledger_entries`` does not cover; the ledger entry wins where there is one.

    ``top100_weeks`` is the Top-100 cell of other gameweeks, by gameweek, as
    ``top100_history`` reads them from the store. The week ``cohort`` describes always
    takes the cell ``cohort`` and ``cohort_picks`` give, and a played week neither covers
    stays ``null``.
    """

    events = _events(bootstrap)
    played = played_gameweeks(bootstrap, as_of_utc=captured_at_utc)
    weeks: dict[int, dict[int, EntryGameweekPoints]] = {
        entry_id: {
            week.gameweek: week for week in fpl_entry_history_points(payload, entry_id=entry_id)
        }
        for entry_id, payload in histories.items()
    }
    ledger = {entry.gameweek: entry for entry in ledger_entries}
    baseline = {entry.gameweek: entry for entry in baseline_entries}
    if cohort is not None:
        # A gameweek number repeats every season, so the week check below proves the two
        # captures are from the same week only once they are known to be from the same
        # season. Both seasons come from the captures' own published deadlines.
        cohort_season = season_from_bootstrap(cohort.bootstrap)
        if cohort_season != season:
            raise DataError(
                f"The cohort capture {cohort.snapshot_id} describes season {cohort_season}, "
                f"not {season}; its mean would sit in another season's row unmarked."
            )
    top100 = _top100_cell(cohort, cohort_picks) if cohort is not None else None
    if top100 is not None and top100["gameweek"] not in played:
        raise DataError(
            f"The cohort capture describes gameweek {top100['gameweek']}, which the live "
            f"capture {source_snapshot_id} had not played; the two captures are not from "
            "the same week."
        )

    rows: list[dict[str, object]] = []
    # Each member's week as it is published, which the running totals below read: the
    # history row, or the week scored from picks when it is published before the check.
    member_weeks: dict[int, dict[int, EntryGameweekPoints]] = {}
    for gameweek in played:
        event = events.get(gameweek)
        if event is None:
            raise DataError(f"The bootstrap publishes no gameweek {gameweek}.")
        event_finished = event.get("finished") is True
        checked = event_finished and event.get("data_checked") is True
        # Every match of the week is finished in the fixture list, ahead of the event.
        complete = early is not None and gameweek in early.completed
        from_history = {
            entry_id: weeks[entry_id][gameweek]
            for entry_id in sorted(weeks)
            if gameweek in weeks[entry_id]
        }
        from_picks = (
            early.members.get(gameweek) if early is not None and not event_finished else None
        )
        # Before the event finishes, a history row is short for a member whose starter
        # did not play. The week moves only when every such row has its scored twin.
        promoted = complete and from_picks is not None and set(from_history) <= set(from_picks)
        member_weeks[gameweek] = (
            {entry_id: from_picks[entry_id] for entry_id in from_history}
            if promoted and from_picks is not None
            else from_history
        )
        finished = event_finished or promoted
        members = [_member_row(entry_id, week) for entry_id, week in member_weeks[gameweek].items()]
        nets = [float(str(row["net"])) for row in members if row["net"] is not None]
        settled = checked or (finished and complete)
        entry = ledger.get(gameweek)
        if (
            entry is not None
            and entry.outcome is None
            and early is not None
            and settled
            and not checked
            and gameweek in early.ours
        ):
            entry = replace(entry, outcome=early.ours[gameweek])
        our_row: dict[str, object] | None = None
        if entry is not None:
            our_row = _ours(entry)
        elif published_ours is not None and gameweek in published_ours:
            our_row = dict(published_ours[gameweek])
        average = _number(event.get("average_entry_score")) if finished else None
        if not event_finished and not average:
            # Before its event finishes the source can still carry its zero, which is
            # not a measurement.
            average = None
        comparisons: list[dict[str, object]] = [
            {
                "kind": kind,
                "net": None,
                "diagnostics": empty_diagnostics(),
                "scoring_basis": None,
                "source_snapshot_id": None,
            }
            for kind in COMPARISON_KINDS
        ]
        if our_row is not None:
            comparisons[0].update(
                net=our_row["net"] if settled else None,
                diagnostics=our_row.get("diagnostics", empty_diagnostics())
                if settled
                else empty_diagnostics(),
                scoring_basis=our_row.get("scoring_basis"),
                source_snapshot_id=our_row.get("outcome_snapshot_id"),
            )
        control = baseline.get(gameweek)
        if control is not None:
            if (
                control.outcome is None
                and early is not None
                and settled
                and not checked
                and gameweek in early.base
            ):
                control = replace(control, outcome=early.base[gameweek])
            if (
                entry is None
                or control.season != season
                or control.decision.get("snapshot_id") != entry.decision.get("snapshot_id")
                or not control.decision.get("snapshot_id")
                or not control.decision.get("deadline_utc")
                or control.decision.get("deadline_utc") != entry.decision.get("deadline_utc")
            ):
                raise DataError(
                    "Paired base decision must use the system's same season and capture."
                )
            if control.decision.get("model_version") != COMPONENT_MODEL_VERSION:
                raise DataError("The bare component row needs a frozen component-only decision.")
            base_row = _ours(control)
            comparisons[1].update(
                net=base_row["net"] if settled else None,
                diagnostics=base_row.get("diagnostics", empty_diagnostics())
                if settled
                else empty_diagnostics(),
                scoring_basis=base_row.get("scoring_basis"),
                source_snapshot_id=base_row.get("outcome_snapshot_id"),
            )
        if settled:
            for index, kind in ((2, "elite_xi"), (3, "ownership_template")):
                human = (human_baselines or {}).get(gameweek, {}).get(kind)
                if human is not None:
                    comparisons[index].update(
                        {
                            key: human[key]
                            for key in (
                                "net",
                                "diagnostics",
                                "scoring_basis",
                                "source_snapshot_id",
                                "outcome_snapshot_id",
                                "construction",
                            )
                        }
                    )
        for index, value, basis in (
            (4, _mean(nets), "net"),
            (5, average, "source_average"),
        ):
            comparisons[index].update(
                net=value if settled else None,
                scoring_basis=basis,
                source_snapshot_id=source_snapshot_id,
            )
        for comparison in comparisons:
            if comparison["net"] is not None and comparison["scoring_basis"] not in (
                "named_eleven_no_autosubs",
                "official_autosub_captain_v2",
                "net",
                "source_average",
            ):
                raise DataError("A measured scoreboard row must name its scoring basis.")
        if top100 is not None and top100["gameweek"] == gameweek:
            week_top100: dict[str, object] | None = top100
        else:
            stored = (top100_weeks or {}).get(gameweek)
            week_top100 = None if stored is None else dict(stored)
        rows.append(
            {
                "gameweek": gameweek,
                "deadline_utc": str(event.get("deadline_time", "")),
                "finished": finished,
                "data_checked": event.get("data_checked") is True,
                "average_entry_score": average,
                "highest_score": _number(event.get("highest_score")) if finished else None,
                "ours": our_row,
                "top100": week_top100,
                "members": members,
                "members_mean_net": _mean(nets),
                "members_counted": len(nets),
                "comparisons": comparisons,
            }
        )

    # Each cumulative figure names the weeks it covers, because they are not the same
    # weeks: our net is summed over the finished weeks the ledger has settled, the field's
    # average is summed over the finished weeks that published one, and the members'
    # figure is their own running total at the last finished week — which spans every week
    # they have played through it, finished or not. Those coincide while the finished
    # weeks run without a gap, and a gap (a week left unfinished by a postponed fixture,
    # with later weeks finished) is exactly when they do not.
    #
    # Our running total is kept on one basis and one only. A week scored under a different
    # rule is still published, with its own basis named, and appears in
    # ``ours_excluded_gameweeks`` rather than being added in: the reader is told the week
    # exists and is told why it is not in the total. Summing across bases would produce a
    # number that looks like a season score and is not one, which is worse than no total.
    finished_rows = [row for row in rows if row["finished"]]
    finished_gameweeks = [int(str(row["gameweek"])) for row in finished_rows]
    settled_ours: dict[int, Mapping[str, object]] = {}
    averages: list[float] = []
    for row in finished_rows:
        ours = row["ours"]
        if isinstance(ours, dict) and ours["net"] is not None:
            settled_ours[int(str(row["gameweek"]))] = ours
        if row["average_entry_score"] is not None:
            averages.append(float(str(row["average_entry_score"])))
    on_basis = {
        week: ours
        for week, ours in settled_ours.items()
        if str(ours.get("scoring_basis")) == SERIES_SCORING_BASIS
    }
    ours_excluded = [
        {"gameweek": week, "scoring_basis": str(settled_ours[week].get("scoring_basis"))}
        for week in sorted(settled_ours)
        if week not in on_basis
    ]
    # The filter above already leaves one basis behind. This re-derives it from the rows
    # actually being summed, so that a later edit which widens or drops that filter meets
    # a refusal here instead of silently producing a mixed total.
    ours_basis = single_basis(on_basis.values())
    ours_nets = {week: float(str(ours["net"])) for week, ours in on_basis.items()}
    through = finished_gameweeks[-1] if finished_gameweeks else None
    totals = [
        float(week.total_points)
        for week in (member_weeks[through].values() if through is not None else ())
    ]
    cumulative: dict[str, object] = {
        "through_gameweek": through,
        "gameweeks": finished_gameweeks,
        "ours_net": sum(ours_nets.values()) if ours_nets else None,
        "ours_gameweeks": sorted(ours_nets),
        "ours_basis": ours_basis,
        "ours_excluded_gameweeks": ours_excluded,
        "members_mean_total_points": _mean(totals),
        "members_gameweeks": (
            [] if through is None else [week for week in played if week <= through]
        ),
        "members_counted": len(totals),
        "average_entry_score": (
            sum(averages) if averages and len(averages) == len(finished_rows) else None
        ),
    }
    return {
        "contract_version": LEAGUE_VIEW_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": {
            "season": season,
            "league_id": int(league_id),
            "source_snapshot_id": source_snapshot_id,
            "captured_at_utc": captured_at_utc,
            "cohort_snapshot_id": None if cohort is None else cohort.snapshot_id,
            "cohort_picks_snapshot_id": None if cohort_picks is None else cohort_picks.snapshot_id,
            "registered_members": len(registered),
            "histories_held": len(histories),
            "gameweeks": rows,
            "cumulative": cumulative,
        },
    }


def resolve_live_snapshot_id(
    root: Path, requested: str | None, *, capture_reader: CaptureReader
) -> str:
    """The capture to read: the one named, or the most recent live one held.

    Only the automatic pick is filtered. Several collectors share this root and an
    identifier begins with its source, so a lexical listing orders by collector before
    capture time; ``list_snapshot_ids`` takes the source as a filter rather than this
    module keeping a copy of the prefix. A capture an operator names outright is still
    looked for in everything held, so any capture on disk stays replayable and a
    misspelling still reports against what is really there.
    """

    if requested:
        if requested not in capture_reader.list_snapshot_ids(root):
            raise DataError(f"No snapshot {requested!r} under {root}.")
        return requested
    live = capture_reader.list_snapshot_ids(root, source=FPL_LIVE_SOURCE)
    if not live:
        raise DataError(f"No {FPL_LIVE_SOURCE}-* snapshots under {root}; capture one first.")
    return live[-1]


def read_cohort(
    root: Path,
    snapshot_id: str,
    *,
    capture_reader: CaptureReader,
) -> CohortCapture:
    """A Top-100 capture's bootstrap and its Overall standings pages, in page order."""

    return _cohort_capture(capture_reader.read_snapshot(root, snapshot_id), snapshot_id)


def _cohort_capture(snapshot: CapturedSnapshot, snapshot_id: str) -> CohortCapture:
    payloads = snapshot.payloads
    if BOOTSTRAP_PAYLOAD not in payloads:
        raise DataError(f"Cohort capture {snapshot_id} carries no bootstrap.")
    numbered = sorted(
        (int(match.group(1)), name)
        for name in payloads
        if (match := _COHORT_PAGE.match(name)) is not None
    )
    if not numbered:
        raise DataError(f"Cohort capture {snapshot_id} holds no Overall standings pages.")
    return CohortCapture(
        snapshot_id=snapshot_id,
        captured_at_utc=snapshot.metadata.captured_at_utc,
        bootstrap=payloads[BOOTSTRAP_PAYLOAD],
        pages=tuple(payloads[name] for _, name in numbered),
    )


def read_cohort_picks(
    root: Path,
    snapshot_id: str,
    *,
    capture_reader: CaptureReader,
) -> CohortPicks:
    """One elite-picks capture's net week per cohort member, from their own histories.

    Every picks document in the capture must describe the same gameweek and carry an
    ``entry_history`` with both ``points`` and ``event_transfers_cost``: a mean netted
    from some rows and not others would be neither gross nor net.
    """

    return _cohort_picks(capture_reader.read_snapshot(root, snapshot_id), snapshot_id)


def _cohort_picks(snapshot: CapturedSnapshot, snapshot_id: str) -> CohortPicks:
    net: dict[int, int] = {}
    hits: dict[int, int] = {}
    gameweeks: set[int] = set()
    for name, payload in snapshot.payloads.items():
        match = _COHORT_PICKS.match(name)
        if match is None:
            continue
        entry_id, gameweek = int(match.group(1)), int(match.group(2))
        document = json.loads(payload.decode("utf-8"))
        history = document.get("entry_history") if isinstance(document, dict) else None
        if not isinstance(history, Mapping):
            raise DataError(f"{name} in {snapshot_id} carries no entry_history block.")
        points, cost = history.get("points"), history.get("event_transfers_cost")
        if isinstance(points, bool) or not isinstance(points, int):
            raise DataError(f"{name} in {snapshot_id} has no integer entry_history.points.")
        if isinstance(cost, bool) or not isinstance(cost, int):
            raise DataError(
                f"{name} in {snapshot_id} has no integer entry_history.event_transfers_cost; "
                "without it the row is gross and the cohort's mean cannot be netted."
            )
        gameweeks.add(gameweek)
        net[entry_id] = points - cost
        hits[entry_id] = cost
    if not net:
        raise DataError(f"Picks capture {snapshot_id} holds no entry-<id>-picks-gwNN.json.")
    if len(gameweeks) != 1:
        raise DataError(
            f"Picks capture {snapshot_id} spans gameweeks {sorted(gameweeks)}; one capture "
            "describes one week."
        )
    return CohortPicks(snapshot_id=snapshot_id, gameweek=gameweeks.pop(), net=net, hits=hits)


@dataclass(frozen=True, slots=True)
class _StoredCohort:
    """A stored standings capture the history can use: when, and every manager it ranks."""

    capture: CohortCapture
    taken: datetime
    managers: frozenset[int]


class _LeftOut(Exception):
    """Why the Top-100 history passes over a stored capture, in words naming no manager."""


def _leave_out(identifier: str, reason: str) -> None:
    # One line per capture the history passes over. The reason never quotes an error's
    # own text: a picks capture's payload names carry the managers' entry ids.
    print(f"Top-100 history leaves out {identifier}: {reason}.")


@contextmanager
def _fails_as(reason: str) -> Iterator[None]:
    """One check of a stored capture: any failure inside it becomes ``_LeftOut(reason)``.

    Each check names itself, so the line printed for a capture left out says which check
    failed, with the exception's type and never its text.
    """

    try:
        yield
    except _LeftOut:
        raise
    except Exception as error:
        raise _LeftOut(f"{reason} ({type(error).__name__})") from error


def _taken_at(snapshot: CapturedSnapshot) -> datetime:
    """When a stored capture was taken, as its metadata records it, in UTC."""

    return as_instant(
        normalize_utc_timestamp(snapshot.metadata.captured_at_utc, label="captured_at_utc")
    )


def _ranked_managers(cohort: CohortCapture) -> frozenset[int]:
    """Every manager a cohort capture's standings pages rank, at any rank."""

    managers: set[int] = set()
    for page in cohort.pages:
        document = json.loads(page.decode("utf-8"))
        section = document.get("standings") if isinstance(document, dict) else None
        results = section.get("results") if isinstance(section, dict) else None
        for row in results if isinstance(results, list) else ():
            entry = row.get("entry") if isinstance(row, dict) else None
            if isinstance(entry, int) and not isinstance(entry, bool):
                managers.add(entry)
    return frozenset(managers)


def _windows(
    root: Path,
    sources: Sequence[str],
    deadlines: Sequence[tuple[int, datetime]],
    as_of: datetime,
    *,
    capture_reader: CaptureReader,
) -> dict[int, list[tuple[datetime, str]]]:
    """Stored captures by the gameweek they were taken in, newest first, none opened.

    A capture belongs to the last gameweek whose deadline had passed at the second its
    identifier carries, and to none when no deadline had, which is where every capture of
    an earlier season falls. A capture whose second is after ``as_of`` is not listed.
    """

    windows: dict[int, list[tuple[datetime, str]]] = {}
    for source in sources:
        try:
            identifiers = capture_reader.list_snapshot_ids(root, source=source)
        except Exception as error:
            _leave_out(f"every {source} capture", f"they cannot be listed ({type(error).__name__})")
            continue
        for identifier in identifiers:
            try:
                second = snapshot_id_second(identifier)
            except Exception as error:
                _leave_out(identifier, f"its name carries no capture time ({type(error).__name__})")
                continue
            passed = [gameweek for gameweek, deadline in deadlines if deadline <= second]
            if passed and second <= as_of:
                windows.setdefault(max(passed), []).append((second, identifier))
    for held in windows.values():
        held.sort(reverse=True)
    return windows


def _open_cohort(
    read: Callable[[Path, str], CapturedSnapshot],
    root: Path,
    identifier: str,
    *,
    season: str,
    gameweek: int,
    as_of: datetime,
) -> _StoredCohort | None:
    """A standings capture of ``season`` whose own bootstrap puts it in ``gameweek``.

    ``None`` for a capture taken after ``as_of``, which is passed over without a line, and
    for one that fails a check, which is left out with a line naming that check.
    """

    try:
        with _fails_as("it does not read"):
            snapshot = read(root, identifier)
        with _fails_as("its capture time does not read"):
            taken = _taken_at(snapshot)
        if taken > as_of:
            return None
        with _fails_as("it carries no bootstrap or no Overall standings pages"):
            capture = _cohort_capture(snapshot, identifier)
        with _fails_as("its bootstrap does not name a season"):
            described = season_from_bootstrap(capture.bootstrap)
        if described != season:
            raise _LeftOut(f"it describes season {described}, not {season}")
        with _fails_as("its own deadlines do not read"):
            played = played_gameweeks(capture.bootstrap, as_of_utc=capture.captured_at_utc)
        if not played or played[-1] != gameweek:
            raise _LeftOut(f"its own deadlines do not place it in gameweek {gameweek}")
        with _fails_as("it is not one week's standings of ranks 1..100"):
            cohort_standings(capture)
            managers = _ranked_managers(capture)
    except _LeftOut as reason:
        _leave_out(identifier, str(reason))
        return None
    return _StoredCohort(capture, taken, managers)


def _open_picks(
    read: Callable[[Path, str], CapturedSnapshot],
    root: Path,
    identifier: str,
    *,
    gameweek: int,
    as_of: datetime,
) -> tuple[datetime, CohortPicks] | None:
    """An elite-picks capture of ``gameweek``'s picks, with when it was taken.

    ``None`` for a capture taken after ``as_of``, which is passed over without a line, and
    for one that fails a check, which is left out with a line naming that check.
    """

    try:
        with _fails_as("it does not read"):
            snapshot = read(root, identifier)
        with _fails_as("its capture time does not read"):
            taken = _taken_at(snapshot)
        if taken > as_of:
            return None
        with _fails_as("its picks are not one gameweek's points and transfer cost per manager"):
            picks = _cohort_picks(snapshot, identifier)
        if picks.gameweek != gameweek:
            raise _LeftOut(f"it holds gameweek {picks.gameweek} picks and was taken in {gameweek}")
    except _LeftOut as reason:
        _leave_out(identifier, str(reason))
        return None
    return taken, picks


def _stored_week(cohort: CohortCapture, picks: CohortPicks | None) -> dict[str, object] | None:
    """The cell of stored captures, as ``_top100_cell`` builds it; ``None`` on failure."""

    try:
        return _top100_cell(cohort, picks)
    except Exception as error:
        _leave_out(
            cohort.snapshot_id if picks is None else picks.snapshot_id,
            f"its Top-100 week cannot be computed ({type(error).__name__})",
        )
        return None


def top100_history(
    root: Path,
    *,
    season: str,
    bootstrap: bytes,
    as_of_utc: str,
    capture_reader: CaptureReader,
) -> dict[int, dict[str, object]]:
    """The Top-100 cell of every played gameweek the stored captures cover, best effort.

    ``bootstrap`` and ``as_of_utc`` are the live capture's. A stored capture is placed in
    the gameweek it was taken in by the second its identifier carries, before it is opened,
    so a week only ever opens captures taken in it. A capture of an earlier season falls in
    no gameweek and one from a later second than the live capture is not listed, so neither
    is opened. One from the live capture's own second is opened, and not used when the time
    its metadata records is later than the live capture's. In each gameweek the latest
    elite-picks capture is paired with its cohort: the latest standings capture of
    ``season`` and that gameweek, taken no later than the picks, that ranks every manager
    they hold. That is the capture the weekly run took seconds before the picks; a picks
    capture records no link to it, so the pairing is proved from the bytes. The cell is
    ``top100_week`` of the pair, net when the picks cover all hundred and gross otherwise,
    and names its cohort capture in ``cohort_snapshot_id`` as the run's own cell does. When
    no picks capture of the week pairs, its latest standings capture alone gives the gross
    mean.

    Never fatal: a capture that cannot be listed, read or checked is left out with one
    printed line naming it and the check that failed, and a week nothing covers is absent.
    Each capture is opened at most once per call.
    """

    read = capture_reader.read_snapshot
    try:
        as_of = as_instant(normalize_utc_timestamp(as_of_utc, label="as_of_utc"))
        deadlines = [
            (deadline.gameweek, as_instant(deadline.deadline_utc))
            for deadline in gameweek_deadlines(bootstrap)
        ]
    except Exception as error:
        _leave_out(
            "every stored capture",
            f"the live capture's deadlines do not read ({type(error).__name__})",
        )
        return {}
    picks_windows = _windows(
        root, (FPL_ELITE_PICKS_SOURCE,), deadlines, as_of, capture_reader=capture_reader
    )
    cohort_windows = _windows(
        root, _COHORT_SOURCES, deadlines, as_of, capture_reader=capture_reader
    )
    opened: dict[str, _StoredCohort | None] = {}

    def stored_cohort(identifier: str, gameweek: int) -> _StoredCohort | None:
        if identifier not in opened:
            opened[identifier] = _open_cohort(
                read, root, identifier, season=season, gameweek=gameweek, as_of=as_of
            )
        return opened[identifier]

    weeks: dict[int, dict[str, object]] = {}
    for gameweek in sorted(picks_windows.keys() | cohort_windows.keys()):
        cohorts = cohort_windows.get(gameweek, [])
        for second, identifier in picks_windows.get(gameweek, []):
            held = _open_picks(read, root, identifier, gameweek=gameweek, as_of=as_of)
            if held is None:
                continue
            taken, picks = held
            paired: _StoredCohort | None = None
            for cohort_second, cohort_id in cohorts:
                if cohort_second > second:
                    continue
                stored = stored_cohort(cohort_id, gameweek)
                if (
                    stored is not None
                    and stored.taken <= taken
                    and picks.net.keys() <= stored.managers
                ):
                    paired = stored
                    break
            if paired is None:
                _leave_out(
                    identifier,
                    f"no stored standings capture of gameweek {gameweek}, taken no later "
                    "than it, ranks every manager it holds",
                )
                continue
            cell = _stored_week(paired.capture, picks)
            if cell is not None:
                weeks[gameweek] = cell
                break
        if gameweek not in weeks:
            for _, cohort_id in cohorts:
                stored = stored_cohort(cohort_id, gameweek)
                cell = None if stored is None else _stored_week(stored.capture, None)
                if cell is not None:
                    weeks[gameweek] = cell
                    break
    return weeks


@dataclass(frozen=True, slots=True)
class ScoreboardPublicationRequest:
    snapshot_root: Path
    snapshot_id: str
    registry_path: Path
    ledger_root: Path
    out_dir: Path
    league_id: int
    season: str | None = None
    cohort_snapshot_id: str | None = None
    elite_snapshot_id: str | None = None
    now_utc: str | None = None
    baseline_ledger_root: Path | None = None
    evidence_root: Path | None = None


@dataclass(frozen=True, slots=True)
class ScoreboardPublicationResult:
    snapshot_id: str
    season: str
    target: Path
    document: Mapping[str, Any]
    histories_held: int
    registered_members: int
    ours_kept_from_published: tuple[int, ...] = ()
    """Gameweeks whose ``ours`` row came from the scoreboard already at ``target`` because
    the ledger root held no entry of the season."""

    @property
    def output_paths(self) -> tuple[Path, ...]:
        identity = self.target.with_name(IDENTITY_FILE)
        return (self.target, identity) if identity.is_file() else (self.target,)


def _retained_publication_capture(tree: Path) -> str | None:
    """Read only the retained capture header so an interrupted writer can retry.

    The inherited file hashes were verified at preview seeding. They can be stale
    during this writer's retry, while the original decision capture stays required.
    """
    identity_path = tree / IDENTITY_FILE
    readable = Path(addressable(identity_path))
    if not readable.exists():
        return None
    try:
        record = json.loads(readable.read_bytes())
    except (OSError, ValueError) as error:
        raise DataError(
            f"Cannot read retained publication identity {identity_path}: {error}"
        ) from error
    if not isinstance(record, dict):
        raise DataError(f"Retained publication identity {identity_path} must be a JSON object.")
    capture = record.get("source_snapshot_id")
    if not isinstance(capture, str) or not capture.strip():
        raise DataError(
            f"Retained publication identity {identity_path} needs a nonempty source_snapshot_id."
        )
    return capture


def _read_once(
    read: Callable[[Path, str], CapturedSnapshot],
) -> Callable[[Path, str], CapturedSnapshot]:
    """``read``, opening each capture at most once while the returned reader is held."""

    held: dict[tuple[Path, str], CapturedSnapshot] = {}

    def read_once(root: Path, snapshot_id: str) -> CapturedSnapshot:
        key = (root, snapshot_id)
        if key not in held:
            held[key] = read(root, snapshot_id)
        return held[key]

    return read_once


def publish_scoreboard(
    request: ScoreboardPublicationRequest,
    *,
    league_documents: LeagueDocuments,
    capture_reader: CaptureReader,
) -> ScoreboardPublicationResult:
    """Write the existing scoreboard from explicitly named captured inputs."""

    snapshot_id = request.snapshot_id
    reader = capture_reader.read_snapshot
    snapshot = reader(request.snapshot_root, snapshot_id)
    if BOOTSTRAP_PAYLOAD not in snapshot.payloads:
        raise DataError(f"Capture {snapshot_id} carries no bootstrap.")
    season = request.season or infer_season(snapshot)
    registry = EntryRegistry.load(request.registry_path)
    if not registry.entries:
        raise DataError(
            f"No registered entries in {request.registry_path}; seed it first with "
            "`python -m scripts.seed_entry_registry --league <id>`."
        )
    registered = registry.in_league(snapshot.payloads, request.league_id).ids()
    histories = {
        entry_id: snapshot.payloads[name]
        for entry_id in registered
        if (name := f"entry-{entry_id}-history.json") in snapshot.payloads
    }
    ledger = load_ledger(request.ledger_root, season)
    controls = (
        load_ledger(request.baseline_ledger_root, season)
        if request.baseline_ledger_root is not None
        else ()
    )
    snapshot_ids = capture_reader.list_snapshot_ids(request.snapshot_root, source=FPL_LIVE_SOURCE)
    # Publication reads the same persisted outcome as settled_publication.
    # A later capture must never silently change a recorded score or its basis.
    entries, baseline_entries = ledger, controls
    # A week whose matches are over is published before the game's check, from this
    # capture alone and in memory: the ledger is read here, never written.
    early = early_results(
        snapshot, histories=histories, ledger_entries=entries, baseline_entries=baseline_entries
    )
    # The human baselines replay against the capture an entry's outcome names, which for
    # a week published before the check is this one.
    scored_entries = tuple(
        replace(entry, outcome=early.ours[entry.gameweek])
        if entry.outcome is None and entry.gameweek in early.ours
        else entry
        for entry in entries
    )
    # Retain only decision and selected outcome captures, not the entire archive.
    needed_ids = {
        str(identifier)
        for entry in scored_entries
        for identifier in (
            entry.decision.get("snapshot_id"),
            (entry.outcome or {}).get("source_snapshot_id"),
        )
        if identifier
    }
    baseline_snapshots = tuple(
        snapshot if name == snapshot_id else reader(request.snapshot_root, name)
        for name in sorted(needed_ids & set(snapshot_ids))
    )
    human_baselines = human_baseline_rows(
        scored_entries,
        baseline_snapshots,
        evidence_root=request.evidence_root,
        as_of_utc=snapshot.metadata.captured_at_utc,
    )
    # The scoreboard sits in the league's tree: the directory's line for it, else the
    # league's path in the new layout. A site from before the directory is adopted by the
    # league publication, which runs first; a scoreboard written beside a legacy tree
    # would be published in a tree nothing lists.
    site_data = Path(request.out_dir) / "data"
    listed = league_documents.read_league_directory(site_data)
    if not listed and (site_data / LEGACY_TREE).is_dir():
        raise DataError(
            f"{site_data / LEGACY_TREE} is a tree from before the league directory; "
            "publish the league first, which adopts it."
        )
    tree = (
        league_documents.find_league_tree(site_data, request.league_id) if listed else None
    ) or league_tree_dir(site_data, request.league_id)
    target = tree / SCOREBOARD_FILE
    # The inherited tree was verified when the weekly preview was seeded. A retry
    # may already contain this stage's new scoreboard beside the previous record.
    prior_capture = _retained_publication_capture(tree)
    # An empty ledger root beside a scoreboard that already publishes our rows: the
    # decisions were made, their local record is what is missing. Keep the rows.
    published_ours = _published_ours(target, season) if not entries else {}
    # The named captures are the newest of their week, so the history opens them too.
    top100_reader = CaptureReaderWithRead(capture_reader, _read_once(reader))
    cohort = (
        read_cohort(
            request.snapshot_root,
            request.cohort_snapshot_id,
            capture_reader=top100_reader,
        )
        if request.cohort_snapshot_id
        else None
    )
    cohort_picks = (
        read_cohort_picks(
            request.snapshot_root,
            request.elite_snapshot_id,
            capture_reader=top100_reader,
        )
        if request.elite_snapshot_id
        else None
    )
    # Read after the named captures, which stay strict: nothing the history meets in the
    # store can stop the scoreboard.
    top100_weeks = top100_history(
        request.snapshot_root,
        season=season,
        bootstrap=snapshot.payloads[BOOTSTRAP_PAYLOAD],
        as_of_utc=snapshot.metadata.captured_at_utc,
        capture_reader=top100_reader,
    )
    document = scoreboard_payload(
        season=season,
        league_id=request.league_id,
        bootstrap=snapshot.payloads[BOOTSTRAP_PAYLOAD],
        captured_at_utc=snapshot.metadata.captured_at_utc,
        source_snapshot_id=snapshot_id,
        histories=histories,
        registered=registered,
        ledger_entries=entries,
        baseline_entries=baseline_entries,
        human_baselines=human_baselines,
        cohort=cohort,
        cohort_picks=cohort_picks,
        top100_weeks=top100_weeks,
        early=early,
        published_ours=published_ours or None,
        generated_at_utc=request.now_utc
        or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    )
    payload = document["payload"]
    published_rows: list[object] = payload["gameweeks"] if isinstance(payload, dict) else []
    kept = tuple(
        int(str(row["gameweek"]))
        for row in published_rows
        if isinstance(row, dict)
        and row.get("ours") is not None
        and int(str(row["gameweek"])) in published_ours
    )
    if kept:
        print(
            f"Ledger root {request.ledger_root} holds no {season} entry; kept our published "
            f"scoreboard rows for gameweeks {list(kept)} rather than publishing none."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    # LF on every platform: the preview is what a publish commits, byte for byte, and a
    # platform newline here would be the one file git normalised on the way in.
    league_documents.write_text(
        target, json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    if prior_capture is not None:
        record_tree_identity(
            tree, source_snapshot_id=prior_capture, league_documents=league_documents
        )
    return ScoreboardPublicationResult(
        snapshot_id,
        season,
        target,
        document,
        len(histories),
        len(registered),
        kept,
    )

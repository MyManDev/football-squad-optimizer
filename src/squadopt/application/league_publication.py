"""Installed assembly of a member publication from an explicit capture.

The service reads already captured inputs and writes the existing league/advice contracts.
Scheduling, process pools, argument parsing and console output are supplied by callers.
"""

import json
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from squadopt.application.advice import (
    MEMBER_SOLVE_ERRORS,
    AdviseEntryRequest,
    MemberControl,
    advise_entry,
    member_horizon_builder,
    solve_member_control,
)
from squadopt.application.advice_record import (
    AdviceRecordError,
    RecordCapture,
    build_member_baseline_record,
    record_directory,
    record_member_advice,
    repository_commit,
)
from squadopt.application.capture_entries import CapturePicksProvider, early_member_weeks
from squadopt.application.chip_forecast_publication import forecast_source
from squadopt.application.club_weeks import club_weeks
from squadopt.application.device_plan import (
    PUBLISH_DEVICE_HORIZON,
    captured_availability,
    device_plan_capture_table,
    device_plan_horizon,
)
from squadopt.application.entries import EntryError, EntryRegistration, EntryRegistry
from squadopt.application.league_tree_identity import record_tree_identity
from squadopt.application.league_views import (
    LeagueViewsReport,
    MemberMapper,
    MemberStanding,
    build_league_views,
)
from squadopt.application.manager_words import ManagerWords, load_manager_words
from squadopt.application.player_figures import player_figures
from squadopt.application.player_names import game_names, with_game_short_names
from squadopt.application.ports.advice_records import AdviceRecordFiles
from squadopt.application.ports.league_documents import LeagueDocuments
from squadopt.application.publication_history import explicit_archive_seasons
from squadopt.application.top100_weight import (
    Top100Counts,
    Top100InputsRefused,
    load_top100_counts,
)
from squadopt.application.weekly_suggestion_eval import (
    legacy_record_league,
    publish_suggestion_histories,
    published_advice_captures,
    published_page_captures,
)
from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
from squadopt.contracts.league_tree import (
    DEVICE_ROOT,
    LEAGUES_ROOT,
    LEGACY_TREE,
    LeagueDirectoryError,
    PublishedLeague,
    device_horizon_path,
    device_plan_capture,
    device_plan_path,
    league_tree,
    league_tree_dir,
    player_figures_path,
)
from squadopt.data.capture import CapturedSnapshot, CaptureReader
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FPL_LIVE_SOURCE,
    EntryGameweekPoints,
    LeagueStanding,
    fpl_captured_league_standings,
    fpl_entry_history_points,
    fpl_league_name,
    gameweek_is_finalised,
    gameweek_matches_are_over,
    scored_gameweeks,
)
from squadopt.data.sources.vaastav import build_panel
from squadopt.live import (
    Projection,
    RecommendationInputs,
    project,
    read_inputs,
    read_projection_handoff,
    read_season_rules,
)
from squadopt.live.recommendation import infer_season


@dataclass(frozen=True, slots=True)
class LeaguePublicationRequest:
    snapshot_root: Path
    snapshot_id: str
    archive_root: Path
    registry_path: Path
    out_dir: Path
    league_id: int
    season: str | None = None
    gameweek: int | None = None
    handoff_path: Path | None = None
    record_root: Path | None = None
    rival_menu: bool = True
    now: datetime | None = None
    history_record_root: Path | None = None
    baseline_record_root: Path | None = None
    #: The week's rotation evidence table (its manifest beside it) and the club-news
    #: source it was coded from: the fixture file, or a capture directory. Both or
    #: neither; one without the other is refused, because words without their evidence
    #: are a paraphrase and evidence without its words is a claim nobody can read.
    rotation_evidence: Path | None = None
    club_news_source: Path | None = None
    #: The week's Top 100 evidence export (``player_evidence_v1`` csv, its manifest
    #: beside it). With it, every member gets the Top 100 influence menu; a table the
    #: handoff's own gate refuses turns the menu off with the reason, never the publish.
    top100_evidence: Path | None = None
    #: Explicit prospective inputs; current-season rows come from the named capture.
    #: None preserves the existing archive policy.
    training_seasons: tuple[str, ...] | None = None
    menu: str = "full"

    def __post_init__(self) -> None:
        if self.menu not in ("full", "device"):
            raise ValueError("A league menu is full or device.")
        if self.training_seasons is not None:
            explicit_archive_seasons(self.training_seasons)


@dataclass(frozen=True, slots=True)
class PreparedLeaguePublication:
    request: LeaguePublicationRequest
    snapshot: CapturedSnapshot
    inputs: RecommendationInputs
    registrations: tuple[EntryRegistration, ...]
    season: str
    standings: Mapping[int, MemberStanding]
    scored_gameweek: int | None
    scored_members: int
    #: The league's own name from the capture's standings; ``None`` when it states none.
    league_name: str | None = None


#: What one tracked entry's baseline may fail with and still stay that entry's: the member
#: solve errors a page already refuses a member for, and the record builder's refusal.
#: ``AdviceRecordError`` is a ``DataError`` today; it is named so the record's refusals
#: stay covered whatever its base becomes. Anything else is a programming error that would
#: hit every member alike, and it stops the run, as it does on a page.
BASELINE_ERRORS: tuple[type[Exception], ...] = (*MEMBER_SOLVE_ERRORS, AdviceRecordError)


@dataclass(frozen=True, slots=True)
class TrackedBaselines:
    """One server baseline per tracked entry of a capture, solved before any league renders.

    An entry in ``refused`` has neither a control nor a record: its full-menu page solves
    the member itself, as before the batch, and refuses it there when that solve fails
    too. No baseline record is written for it.
    """

    snapshot_id: str
    controls: Mapping[int, MemberControl]
    records: Mapping[int, dict[str, object]]
    refused: Mapping[int, str]


def prepare_tracked_baselines(
    requests: Sequence[LeaguePublicationRequest],
    *,
    capture_reader: CaptureReader,
) -> TrackedBaselines:
    """Solve distinct entries before league rendering; page writers reuse these controls."""
    if not requests:
        raise DataError("A baseline batch needs at least one tracked league.")
    first = requests[0]
    shared_fields = (
        "snapshot_root",
        "snapshot_id",
        "archive_root",
        "season",
        "gameweek",
        "handoff_path",
        "training_seasons",
    )
    if any(
        any(getattr(request, field) != getattr(first, field) for field in shared_fields)
        for request in requests[1:]
    ):
        raise DataError("Tracked baselines require one capture, projection and season.")
    prepared = [
        prepare_league_publication(request, capture_reader=capture_reader) for request in requests
    ]
    context = prepared[0]
    snapshot, inputs, season = context.snapshot, context.inputs, context.season
    panel = (
        build_panel(
            first.archive_root,
            seasons=explicit_archive_seasons(first.training_seasons, current_season=season),
        )
        if first.training_seasons is not None
        else build_panel(first.archive_root)
    )
    handoff = read_projection_handoff(first.handoff_path) if first.handoff_path else None
    projection = project(inputs, panel, in_season=handoff)
    rules = read_season_rules(snapshot, season=season)
    provider = CapturePicksProvider(snapshot, first.snapshot_id)
    entry_ids = sorted({entry.entry_id for league in prepared for entry in league.registrations})
    controls: dict[int, MemberControl] = {}
    records: dict[int, dict[str, object]] = {}
    refused: dict[int, str] = {}
    capture = RecordCapture(inputs.snapshot_id, inputs.captured_at_utc)
    commit = repository_commit()
    for entry_id in entry_ids:
        # One entry's failure stays that entry's: a squad the capture cannot price, a
        # planner refusal or a record the builder refuses. The entry keeps no control
        # and no record, so its full-menu page solves it again as it did before this
        # batch and refuses it there when that solve fails too, while every other entry
        # and every league still publish.
        try:
            picks = provider.picks(entry_id, season, int(inputs.deadline.gameweek) - 1)
            # At TRACKED_MEMBER_LINEARIZATION_LEVEL, the level every member control uses.
            control = solve_member_control(picks, inputs, projection, rules)
            payload = advise_entry(
                AdviseEntryRequest(
                    season, int(inputs.deadline.gameweek), first.league_id, entry_id
                ),
                provider=provider,
                inputs=inputs,
                projection=projection,
                rules=rules,
                control=control,
            )
            record = build_member_baseline_record(
                picks,
                projection,
                payload,
                capture=capture,
                generated_at_utc=datetime.now(UTC).isoformat(),
                transfer_config_fingerprint=control.transfer_config.configuration_fingerprint,
                commit=commit,
            )
        except BASELINE_ERRORS as error:
            refused[entry_id] = str(error)
            continue
        controls[entry_id] = control
        records[entry_id] = record
    return TrackedBaselines(first.snapshot_id, controls, records, refused)


@dataclass(frozen=True, slots=True)
class LeaguePublicationResult:
    snapshot_id: str
    season: str
    gameweek: int
    report: LeagueViewsReport
    output_paths: tuple[Path, ...]
    #: Why the Top 100 menu is off this run, for the operator; empty when it is on or
    #: was not asked for.
    top100_note: str = ""
    #: For how many of the captured members the purchase prices were rebuilt from the
    #: transfers list, and why not for the rest, for the operator; empty when the capture
    #: holds no member's picks.
    purchase_prices_note: str = ""
    #: What became of a tree from before the league directory: "adopted" (moved to the
    #: league's path, its histories kept) or "removed" (a leftover beside a directory);
    #: empty when there was none.
    legacy_tree: str = ""
    #: This league's line of the site's directory, for a run that renders several leagues
    #: and lists each one beside the next.
    published: PublishedLeague | None = None


def member_points(
    payloads: Mapping[str, bytes], entry_ids: Sequence[int], *, gameweek: int
) -> dict[int, EntryGameweekPoints]:
    """Each member's score for one gameweek, from that member's own history.

    A member whose history the capture does not hold, or who has no row for this week, is
    **omitted** rather than recorded as zero: the caller publishes null for them, which
    says the capture does not prove their score. Omission is the honest answer and a zero
    would be a claim.
    """

    scores: dict[int, EntryGameweekPoints] = {}
    for entry_id in entry_ids:
        payload = payloads.get(f"entry-{entry_id}-history.json")
        if payload is None:
            continue
        for week in fpl_entry_history_points(payload, entry_id=entry_id):
            if week.gameweek == gameweek:
                scores[entry_id] = week
                break
    return scores


def last_scored_gameweek(bootstrap: bytes, *, before: int) -> int | None:
    """The most recent week whose points are final, earlier than the week being built.

    ``None`` while no week has been both finished and checked — before the opening
    deadline, and during the hours after the last whistle when bonus has not landed.
    """

    scored = [week for week in scored_gameweeks(bootstrap) if week < before]
    return max(scored) if scored else None


def published_member_points(
    payloads: Mapping[str, bytes], entry_ids: Sequence[int], *, before: int
) -> tuple[int | None, dict[int, EntryGameweekPoints]]:
    """The week the league table's points belong to, and each member's score in it.

    The table moves to the week before the one being built as soon as every match of it
    is finished in the capture's fixture list, and does not wait for the game's check. A
    figure published in between can change by a few points when the check lands.

    Until the game finalises that week it has applied no automatic substitution, so a
    history row is short for a member whose starter did not play. Each member's week is
    then scored from the picks they named (``capture_entries.early_member_weeks``), all
    of them or none: when one cannot be scored, the table stays on the last checked
    week, as it did before. Once the event says finished, the histories are read as they
    are.
    """

    checked = last_scored_gameweek(payloads[BOOTSTRAP_PAYLOAD], before=before)
    latest = before - 1
    if latest >= 1 and latest != checked and gameweek_matches_are_over(payloads, latest):
        from_history = member_points(payloads, entry_ids, gameweek=latest)
        if gameweek_is_finalised(payloads, latest):
            return latest, from_history
        from_picks = early_member_weeks(payloads, sorted(from_history), gameweek=latest)
        if from_picks is not None:
            return latest, from_picks
    if checked is None:
        return None, {}
    return checked, member_points(payloads, entry_ids, gameweek=checked)


def published_standings(
    payloads: Mapping[str, bytes],
    entry_ids: Sequence[int],
    rows: Sequence[LeagueStanding],
    *,
    before: int,
) -> tuple[int | None, dict[int, EntryGameweekPoints], dict[int, tuple[int, int | None]]]:
    """The table's week, each member's score in it, and each row's place and last place.

    The standings page moves only when the game checks a week. While the table's points
    belong to the last checked week, each row keeps the page's own ``rank`` and
    ``last_rank``.

    When the points belong to a later week whose matches are over, the page's places are
    one week behind them. The page's ``rank`` is then the place before this week, so it
    is published as ``last_rank``, and ``rank`` is the place by the week's running
    totals, highest first, a tie keeping the page's order. The movement the table shows
    is read from that pair and so belongs to the same week as the points.

    A table cannot be ordered around a row without a total. When one row of the page has
    no score for the later week, nothing moves: the week, the scores and the places are
    all those of the last checked week.
    """

    scored, scores = published_member_points(payloads, entry_ids, before=before)
    places: dict[int, tuple[int, int | None]] = {
        row.entry_id: (row.rank, row.last_rank) for row in rows
    }
    checked = last_scored_gameweek(payloads[BOOTSTRAP_PAYLOAD], before=before)
    if scored == checked or not rows:
        return scored, scores, places
    if any(row.entry_id not in scores for row in rows):
        if checked is None:
            return None, {}, places
        return checked, member_points(payloads, entry_ids, gameweek=checked), places
    order = sorted(
        range(len(rows)), key=lambda index: (-scores[rows[index].entry_id].total_points, index)
    )
    for place, index in enumerate(order, start=1):
        places[rows[index].entry_id] = (place, rows[index].rank)
    return scored, scores, places


def resolve_live_snapshot_id(
    root: Path, requested: str | None, *, capture_reader: CaptureReader
) -> str:
    """The capture to read: the one named, or the most recent *live* one held.

    Only a live capture can serve the league tree; Top-100 and elite-picks captures share
    the snapshot root and sort after it by name, so "the latest snapshot" must not be
    "the last directory".
    """

    if requested:
        if requested not in capture_reader.list_snapshot_ids(root):
            raise DataError(f"No snapshot {requested!r} under {root}.")
        return requested
    live = capture_reader.list_snapshot_ids(root, source=FPL_LIVE_SOURCE)
    if not live:
        raise DataError(f"No {FPL_LIVE_SOURCE}-* snapshots under {root}; capture one first.")
    return live[-1]


def prepare_league_publication(
    request: LeaguePublicationRequest,
    *,
    capture_reader: CaptureReader,
) -> PreparedLeaguePublication:
    """Read and validate the capture/registry without solving or writing a publication."""

    snapshot = capture_reader.read_snapshot(request.snapshot_root, request.snapshot_id)
    season = request.season or infer_season(snapshot)
    if request.training_seasons is not None:
        explicit_archive_seasons(request.training_seasons, current_season=season)
    inputs = read_inputs(snapshot, season=season, gameweek=request.gameweek)
    registry = EntryRegistry.load(Path(request.registry_path))
    if not registry.entries:
        raise DataError(
            f"No registered entries in {request.registry_path}; seed it first with "
            "`python -m scripts.seed_entry_registry --league <id>`."
        )

    standings_name = f"league-{request.league_id}-standings.json"
    payloads = getattr(snapshot, "payloads", {})
    # The league's own members: the registry holds every league's, the standings page
    # says which are this league's.
    registry = registry.in_league(payloads, request.league_id)
    if not registry.entries:
        raise DataError(
            f"None of the registered entries is in league {request.league_id} by its "
            f"captured standings page; seed the registry from the league list."
        )
    standings: dict[int, MemberStanding] = {}
    league_name: str | None = None
    registered = [int(entry.entry_id) for entry in registry.entries]
    rows: tuple[LeagueStanding, ...] = ()
    if standings_name in payloads:
        rows = fpl_captured_league_standings(payloads, league_id=request.league_id)
    scored, scores, places = published_standings(
        payloads, registered, rows, before=int(inputs.deadline.gameweek)
    )
    if standings_name in payloads:
        league_name = fpl_league_name(payloads[standings_name], league_id=request.league_id)
        standings = {
            row.entry_id: MemberStanding(
                entry_id=row.entry_id,
                team_name=row.entry_name,
                manager_name=row.player_name,
                rank=places[row.entry_id][0],
                last_rank=places[row.entry_id][1],
                gameweek_points=(scores[row.entry_id].points if row.entry_id in scores else None),
                total_points=(
                    scores[row.entry_id].total_points if row.entry_id in scores else None
                ),
                transfer_cost=(
                    scores[row.entry_id].transfer_cost if row.entry_id in scores else None
                ),
            )
            for row in rows
        }
    return PreparedLeaguePublication(
        request=request,
        snapshot=snapshot,
        inputs=inputs,
        registrations=registry.entries,
        season=season,
        standings=standings,
        scored_gameweek=scored,
        scored_members=len(scores),
        league_name=league_name,
    )


def publish_league(
    request: LeaguePublicationRequest,
    *,
    league_documents: LeagueDocuments,
    advice_records: AdviceRecordFiles,
    mapper: MemberMapper = map,
    on_prepared: Callable[[PreparedLeaguePublication], None] | None = None,
    beside: Sequence[PublishedLeague] = (),
    on_stage: Callable[[str], None] | None = None,
    baselines: TrackedBaselines | None = None,
    capture_reader: CaptureReader,
) -> LeaguePublicationResult:
    """Publish the existing contracts; callbacks observe progress without owning the work."""

    prepared = prepare_league_publication(request, capture_reader=capture_reader)
    if on_stage is not None:
        on_stage("prepared")
    if on_prepared is not None:
        on_prepared(prepared)
    return publish_prepared_league(
        prepared,
        mapper=mapper,
        beside=beside,
        on_stage=on_stage,
        baselines=baselines,
        league_documents=league_documents,
        advice_records=advice_records,
        capture_reader=capture_reader,
    )


def load_publication_manager_words(
    request: LeaguePublicationRequest,
    *,
    capture_reader: CaptureReader,
) -> ManagerWords | None:
    """The manager's word for this publication, or ``None`` when it names no evidence.

    A weekly run shares its capture reader across leagues for the club-news and roster reads.
    """

    if request.rotation_evidence is None and request.club_news_source is None:
        return None
    if request.rotation_evidence is None or request.club_news_source is None:
        raise DataError(
            "The manager's word needs both the rotation evidence table and the club-news "
            "source it was coded from; one without the other is refused."
        )
    return load_manager_words(
        request.rotation_evidence,
        club_news_source=request.club_news_source,
        snapshot_root=request.snapshot_root,
        capture_reader=capture_reader,
    )


def load_publication_top100(
    request: LeaguePublicationRequest,
    inputs: RecommendationInputs,
    projection: Projection,
) -> tuple[Top100Counts | None, str | None, str]:
    """The week's Top 100 counts, or ``None`` with the index reason and the operator's note.

    ``(None, None, "")`` when the request names no evidence: the index then says the run
    read none. A refusal is a reason, not an error: the menu is an addition to the week,
    and the plans every member already gets do not depend on it.
    """

    if request.top100_evidence is None:
        return None, None, ""
    try:
        counts = load_top100_counts(request.top100_evidence, inputs=inputs, projection=projection)
    except Top100InputsRefused as refusal:
        return None, refusal.reason, f"Top 100 menu off ({refusal.reason}): {refusal}"
    return counts, None, ""


def purchase_prices_note(
    provider: CapturePicksProvider,
    registrations: Sequence[EntryRegistration],
    *,
    season: str,
    gameweek: int,
) -> str:
    """One line for the operator: whose purchase prices were rebuilt, and why not the rest.

    Asked of a provider in this process because, with workers, each member is rendered in
    a process of its own whose provider the parent never sees. A member's page carries the
    flag only; without this line a renamed source field would quietly put every member
    back on the stated worth as the budget. ``gameweek`` is the captured picks' week.
    Empty when the capture holds no member's picks.
    """

    held = [entry.entry_id for entry in registrations if provider.holds(entry.entry_id, gameweek)]
    if not held:
        return ""
    reasons: list[str] = []
    rebuilt = pending = 0
    for entry_id in held:
        try:
            result = provider.purchase_prices_for(entry_id, season, gameweek)
        except (DataError, EntryError) as error:
            reasons.append(f"{entry_id}: the squad itself was refused ({error})")
            continue
        pending += result.pending
        if result.known:
            rebuilt += 1
        else:
            reasons.append(f"{entry_id}: {result.reason}")
    note = f"rebuilt for {rebuilt} of {len(held)}"
    if pending:
        note += f"; {pending} transfer(s) for the open deadline left out"
    return "; ".join([note, *reasons])


def adopt_legacy_tree(
    site_data_root: Path, league_id: int, *, league_documents: LeagueDocuments
) -> tuple[str, Path] | None:
    """Make the legacy tree the league's own before a publication into the new layout.

    A site from before the directory carries the league under ``data/league/``; the
    documents there (the member histories above all, which carry every earlier week) are
    the league's, so the tree is moved to ``data/leagues/<league_id>/`` rather than left
    beside it or rebuilt from nothing: ``("adopted", new path)``. A legacy tree beside a
    directory is a leftover nothing lists, and is removed: ``("removed", its path)``.
    None where there is no legacy tree. A legacy tree naming another league on a site
    without a directory is left alone and refused: this publication cannot say whose it is.
    """

    root = Path(site_data_root)
    legacy = root / LEGACY_TREE
    if not legacy.is_dir():
        return None
    if league_documents.read_league_directory(root):
        shutil.rmtree(legacy)
        return ("removed", legacy)
    named = league_documents.legacy_tree_league_id(root)
    if named != league_id:
        raise LeagueDirectoryError(
            f"{legacy} names league {named}, not league {league_id}; it cannot be adopted."
        )
    target = league_tree_dir(root, league_id)
    if target.exists():
        raise LeagueDirectoryError(f"{target} exists beside the legacy tree {legacy}.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # The one rename helper: it waits out the handle Windows may still hold on the tree.
    league_documents.replace_tree(legacy, target)
    return ("adopted", target)


def records_advice_for(league_id: int) -> bool:
    """Whether to retain this league's legacy full-menu archive.

    New tracked leagues all receive independent baseline records. The league
    ``config/leagues.json`` marks with ``legacy_advice_records`` (the first league the site
    published, :func:`legacy_record_league`) also keeps its existing published-menu records,
    so prospective measurements and historical advice digests retain their original meaning.
    """

    return league_id == legacy_record_league()


def settle_legacy_tree(
    site_data_root: Path, league_ids: Sequence[int], *, league_documents: LeagueDocuments
) -> tuple[str, int | None] | None:
    """Settle a tree from before the league directory before any league renders.

    ``("adopted", league)`` when the site has no directory and the legacy tree names one
    of ``league_ids``: it moves to that league's path, histories included. ``("removed",
    None)`` when a directory already lists the site's trees: the legacy tree is a leftover
    nothing reads. None when there is no legacy tree. A legacy tree that names no league,
    or a league this publication does not render, is refused: nothing here can say whose
    it is, and its member histories are not to be dropped.
    """

    root = Path(site_data_root)
    legacy = root / LEGACY_TREE
    if not legacy.is_dir():
        return None
    if league_documents.read_league_directory(root):
        shutil.rmtree(legacy)
        return ("removed", None)
    named = league_documents.legacy_tree_league_id(root)
    if named is None:
        raise LeagueDirectoryError(
            f"{legacy} has no readable members.json naming its league; it cannot be adopted."
        )
    if named not in league_ids:
        raise LeagueDirectoryError(
            f"{legacy} names league {named}, which this publication does not render; it "
            "cannot be adopted."
        )
    adopt_legacy_tree(root, named, league_documents=league_documents)
    return ("adopted", named)


def remove_unlisted_trees(site_data_root: Path, league_ids: Sequence[int]) -> list[str]:
    """Remove the trees of leagues this publication does not render.

    A league dropped from the list would otherwise keep its tree, member and team names
    included, on the public site with no directory line pointing at it, where nothing reads
    or checks it again. Returns the removed trees, relative to the site's data root.
    """

    root = Path(site_data_root) / LEAGUES_ROOT
    removed: list[str] = []
    if not root.is_dir():
        return removed
    for tree in sorted(root.iterdir()):
        if tree.is_dir() and not (tree.name.isdigit() and int(tree.name) in league_ids):
            shutil.rmtree(tree)
            removed.append(f"{LEAGUES_ROOT}/{tree.name}")
    return removed


def remove_device_tables(site_data_root: Path, *, keep: str | None = None) -> list[str]:
    """Remove the per-capture device-plan tables, all of them or every capture but ``keep``.

    The weekly preview is seeded from the published tree, so without this each week's
    table would stay on the site beside the next one's, keyed by a capture no directory
    line names any more. The weekly league stage removes every table, its own capture's
    included: the run rebuilds every tree from that capture and writes the table again, so
    a republish of a capture after a code change replaces the table as it replaces the
    trees. Returns the removed directories, relative to the site's data root.
    """

    root = Path(site_data_root) / DEVICE_ROOT
    removed: list[str] = []
    if not root.is_dir():
        return removed
    for table in sorted(root.iterdir()):
        if table.is_dir() and table.name != keep:
            shutil.rmtree(table)
            removed.append(f"{DEVICE_ROOT}/{table.name}")
    return removed


#: The site builder's way out of a capture table that differs. Removing the table by hand
#: is none on a site with two or more leagues: a build of one league then refuses every
#: other line whose table is gone (``leagues_beside``).
BUILDER_TABLE_REMEDY = (
    "Rebuild every league with the weekly run's league list, or let the weekly run "
    "rebuild the week."
)


def check_device_plan_table(
    site_data_root: Path, snapshot_id: str, document: Mapping[str, object], *, remedy: str
) -> Path:
    """The capture's table path; refuse one already on disk that holds another payload.

    Within one run every league shares the capture's table, so a second league finds it
    written and leaves it. A table from an earlier build of the same capture that differs,
    which a changed handoff, the Top 100 inputs or a code change can produce, is refused
    rather than overwritten, before any member is solved. The weekly run removes its own
    capture's table at the start of its league stage and never meets this. The refusal
    ends with ``remedy``, the caller's own way out: the site builder names the weekly
    run's league list (``BUILDER_TABLE_REMEDY``), and ``scripts/add_device_plan_inputs.py``,
    which never reads the other leagues' lines, names removing ``data/device/<capture>/``
    and running the script again for every league of the list.
    """

    target = Path(site_data_root) / Path(*device_plan_path(snapshot_id).parts)
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            existing = None
        if not isinstance(existing, dict) or existing.get("payload") != dict(document):
            raise DataError(
                f"{target} already holds another device-plan table for capture {snapshot_id}; "
                f"a table is written once per capture. {remedy}"
            )
    return target


def write_device_plan_table(
    site_data_root: Path,
    snapshot_id: str,
    document: Mapping[str, object],
    *,
    league_documents: LeagueDocuments,
    generated_at_utc: str,
    remedy: str,
) -> Path:
    """Write the capture's device-plan table once, under ``data/device/<capture>/``.

    A table already on disk with the same payload is left as it is, so the publication
    stamp stays the first league's; one with another payload is refused with the
    caller's ``remedy`` (``check_device_plan_table``).
    """

    target = check_device_plan_table(site_data_root, snapshot_id, document, remedy=remedy)
    if target.is_file():
        return target
    envelope = {
        "contract_version": LEAGUE_VIEW_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": dict(document),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    league_documents.write_text(target, json.dumps(envelope, indent=2))
    return target


def write_player_figures(
    site_data_root: Path,
    snapshot_id: str,
    document: Mapping[str, object],
    *,
    league_documents: LeagueDocuments,
    generated_at_utc: str,
) -> Path:
    """Write the capture's player figures beside its table, under ``data/device/<capture>/``.

    The figures are the capture's bootstrap and nothing else, so every league of a run
    writes the same payload. One already on disk with that payload is left as it is, so
    the publication stamp stays the first league's; one with another payload, from a build
    by older code, is replaced. No directory line names the file, so replacing it moves no
    digest.
    """

    target = Path(site_data_root) / Path(*player_figures_path(snapshot_id).parts)
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            existing = None
        if isinstance(existing, dict) and existing.get("payload") == dict(document):
            return target
    envelope = {
        "contract_version": LEAGUE_VIEW_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": dict(document),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    league_documents.write_text(target, json.dumps(envelope, indent=2))
    return target


def write_device_horizon(
    site_data_root: Path,
    snapshot_id: str,
    horizon: Mapping[str, object],
    *,
    generated_at_utc: str,
    league_documents: LeagueDocuments,
) -> Path:
    """Write the capture's longer windows beside its table, under ``data/device/<capture>/``.

    The payload is ``device_plan_horizon``'s block with the capture it was built from, so a
    page can refuse a file that is not its capture's. Like the player figures, every league
    of a run writes the same payload: one already on disk with it is left as it is, one with
    another payload, from a build by older code, is replaced, and no directory line names
    the file, so replacing it moves no digest.
    """

    payload = {**dict(horizon), "source_snapshot_id": snapshot_id}
    target = Path(site_data_root) / Path(*device_horizon_path(snapshot_id).parts)
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            existing = None
        if isinstance(existing, dict) and existing.get("payload") == payload:
            return target
    envelope = {
        "contract_version": LEAGUE_VIEW_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": payload,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    league_documents.write_text(target, json.dumps(envelope, separators=(",", ":")))
    return target


def league_tree_capture(tree: Path) -> str | None:
    """The capture a published tree was rendered from: its first human entry's
    ``source_snapshot_id``; None when the tree names no member or cannot be read."""

    try:
        members = json.loads((Path(tree) / "members.json").read_text(encoding="utf-8"))
        rows = members["payload"]["members"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    # The first human member whose entry was published: a member who was not rendered keeps
    # a row in members.json and has no entry document.
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("member_kind") != "human":
            continue
        try:
            entry = json.loads(
                (Path(tree) / "entries" / f"{row['entry_id']}.json").read_text(encoding="utf-8")
            )
            capture = entry["payload"]["source_snapshot_id"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        return capture if isinstance(capture, str) else None
    return None


def leagues_beside(
    site_data_root: Path, league_id: int, snapshot_id: str, *, league_documents: LeagueDocuments
) -> list[PublishedLeague]:
    """The other leagues a build of ``league_id`` alone keeps in the site's directory.

    A league whose tree is gone is not kept. One rendered from another capture refuses
    the build: the site would serve two captures at once, which the backend and the
    release check both refuse; every league is rebuilt together by the weekly run.
    """

    root = Path(site_data_root)
    kept: list[PublishedLeague] = []
    for line in league_documents.read_league_directory(root):
        if line.league_id == league_id:
            continue
        tree = root / Path(*PurePosixPath(line.path).parts)
        if not (tree / "members.json").is_file():
            continue
        capture = league_tree_capture(tree)
        if capture != snapshot_id:
            raise DataError(
                f"The site lists league {line.league_id} rendered from capture {capture}; "
                f"building league {league_id} alone from {snapshot_id} would leave the site "
                "on two captures. Rebuild every league with the weekly run's league list."
            )
        if line.device_plan is not None:
            table = device_plan_capture(line.device_plan)
            if table is None:
                raise DataError(
                    f"The site lists league {line.league_id} with a device plan at "
                    f"{line.device_plan}, which is no per-capture table. Rebuild every league "
                    "with the weekly run's league list."
                )
            if table != snapshot_id:
                raise DataError(
                    f"The site lists league {line.league_id} with the device-plan table of "
                    f"capture {table}; building league {league_id} alone from {snapshot_id} "
                    "would leave the site on two captures. Rebuild every league with the "
                    "weekly run's league list."
                )
            if (
                league_documents.device_plan_sha256(root, line.device_plan)
                != line.device_plan_sha256
            ):
                raise DataError(
                    f"The site lists league {line.league_id} with a device-plan table whose "
                    f"bytes are not the ones its line names ({line.device_plan}). Rebuild every "
                    "league with the weekly run's league list."
                )
        kept.append(line)
    return kept


def publish_prepared_league(
    prepared: PreparedLeaguePublication,
    *,
    league_documents: LeagueDocuments,
    advice_records: AdviceRecordFiles,
    mapper: MemberMapper = map,
    beside: Sequence[PublishedLeague] = (),
    on_stage: Callable[[str], None] | None = None,
    baselines: TrackedBaselines | None = None,
    capture_reader: CaptureReader,
) -> LeaguePublicationResult:
    """Complete a prepared publication without rereading a possibly changing selector.

    ``beside`` lists the other leagues the same run has rendered, so the site's directory
    is written with every league of the run: this one and those.
    """

    request = prepared.request
    snapshot, inputs, season = prepared.snapshot, prepared.inputs, prepared.season
    if baselines is not None and (
        baselines.snapshot_id != request.snapshot_id or request.baseline_record_root is None
    ):
        raise DataError("The publication needs a matching baseline batch and record root.")
    panel = (
        build_panel(
            request.archive_root,
            seasons=explicit_archive_seasons(request.training_seasons, current_season=season),
        )
        if request.training_seasons is not None
        else build_panel(request.archive_root)
    )
    in_season = read_projection_handoff(request.handoff_path) if request.handoff_path else None
    projection = project(inputs, panel, in_season=in_season)
    if on_stage is not None:
        on_stage("projection")
    site_data = request.out_dir / "data"
    # A tree from before the directory is this league's: adopted before anything reads
    # or writes the league's path, so its histories carry over.
    legacy = settle_legacy_tree(site_data, (request.league_id,), league_documents=league_documents)
    out_dir = league_tree_dir(site_data, request.league_id)
    manager_words = load_publication_manager_words(request, capture_reader=capture_reader)
    if manager_words is not None and (manager_words.season, manager_words.gameweek) != (
        season,
        int(inputs.deadline.gameweek),
    ):
        raise DataError(
            f"The rotation evidence is for {manager_words.season} gameweek "
            f"{manager_words.gameweek}; this publication is {season} gameweek "
            f"{int(inputs.deadline.gameweek)}. Refused before any member is solved."
        )
    top100_counts, top100_reason, top100_note = load_publication_top100(request, inputs, projection)
    # The capture's own table, shared by every league of the run and written once: checked
    # against any table already on disk before a member is solved, written after the tree,
    # which keeps its own copy for pages from before the per-capture table.
    # Every page names a player as the game does, and the device table beside them too.
    short_names = game_names(snapshot.payloads[BOOTSTRAP_PAYLOAD], inputs.players)
    device_horizon_builder = member_horizon_builder(
        snapshot, season=season, panel=panel, in_season=in_season
    )
    horizon_arguments = (inputs, projection, read_season_rules(snapshot, season=season))
    device_horizon = (
        device_plan_horizon(*horizon_arguments, device_horizon_builder, top100=top100_counts)
        if PUBLISH_DEVICE_HORIZON
        else None
    )
    # What each club's coming weeks are worth against this one, for the page's chip calendar.
    calendar_source = forecast_source(snapshot)
    coming_weeks = club_weeks(calendar_source.calendar, gameweek=int(inputs.deadline.gameweek))
    table_payload = with_game_short_names(
        device_plan_capture_table(
            inputs,
            projection,
            read_season_rules(snapshot, season=season),
            bootstrap=snapshot.payloads[BOOTSTRAP_PAYLOAD],
            top100=top100_counts,
            club_weeks=coming_weeks,
            # Whom the capture's availability rule reduced and from what, so a page that
            # reads a newer status applies the same rule again before it solves.
            availability=captured_availability(
                inputs,
                projection,
                handoff=in_season,
            ),
        ),
        short_names,
    )
    check_device_plan_table(
        site_data, request.snapshot_id, table_payload, remedy=BUILDER_TABLE_REMEDY
    )
    history_root = request.history_record_root or request.record_root
    # Read before the build below rewrites the tree: the tree this publication replaces is
    # the only place that says which capture each earlier week showed each member.
    shown = published_advice_captures(out_dir) if history_root is not None else {}
    provider = CapturePicksProvider(snapshot, request.snapshot_id)
    report = build_league_views(
        provider,
        prepared.registrations,
        inputs,
        projection,
        read_season_rules(snapshot, season=season),
        league_id=request.league_id,
        # The members know their league by its name. The number stands in only when the
        # capture states no name.
        league_name=prepared.league_name or f"League {request.league_id}",
        out_dir=out_dir,
        standings=prepared.standings,
        scored_gameweek=prepared.scored_gameweek,
        rival_menu=request.rival_menu,
        mapper=mapper,
        horizon_builder=device_horizon_builder,
        advice_record_root=request.record_root if request.menu == "full" else None,
        now=request.now,
        manager_words=manager_words,
        top100_counts=top100_counts,
        top100_unavailable_reason=top100_reason,
        chip_forecast_source=calendar_source,
        controls=baselines.controls if baselines is not None else None,
        device_only=request.menu == "device",
        short_names=short_names,
        device_horizon=device_horizon,
        club_weeks=coming_weeks,
        league_documents=league_documents,
        advice_records=advice_records,
    )
    if on_stage is not None:
        on_stage("members")
    outputs = [out_dir / name for name in report.files]
    if baselines is not None and request.baseline_record_root is not None:
        for member in report.members:
            if not member.rendered or member.entry_id not in baselines.records:
                continue
            # The decision came from the server batch, before page rendering. Its
            # first write is dated after the member page has actually been emitted.
            record = {
                **baselines.records[member.entry_id],
                "generated_at_utc": report.generated_at_utc,
            }
            directory = record_member_advice(
                request.baseline_record_root, record, advice_records=advice_records
            )
            outputs.extend(path for path in directory.iterdir() if path.is_file())
    table_file = write_device_plan_table(
        site_data,
        request.snapshot_id,
        table_payload,
        generated_at_utc=report.generated_at_utc,
        remedy=BUILDER_TABLE_REMEDY,
        league_documents=league_documents,
    )
    outputs.append(table_file)
    # The game's own figures for the capture's players (season points, ownership share),
    # beside the table. Optional: a bootstrap that yields none publishes without them.
    figures = player_figures(
        snapshot.payloads[BOOTSTRAP_PAYLOAD], season=season, snapshot_id=request.snapshot_id
    )
    if figures is not None:
        outputs.append(
            write_player_figures(
                site_data,
                request.snapshot_id,
                figures,
                generated_at_utc=report.generated_at_utc,
                league_documents=league_documents,
            )
        )
    # The longer windows a member may ask the device for, in their own file: the members'
    # inputs name the windows (``device_plan_entry``), and only such a request reads them.
    if device_horizon is not None:
        outputs.append(
            write_device_horizon(
                site_data,
                request.snapshot_id,
                device_horizon,
                generated_at_utc=report.generated_at_utc,
                league_documents=league_documents,
            )
        )
    if history_root is not None:
        # This publication's own member pages name this week's capture.
        shown.update(published_page_captures(out_dir))
        outputs.extend(
            publish_suggestion_histories(
                record_root=history_root,
                snapshot_root=request.snapshot_root,
                as_of_snapshot=snapshot,
                season=season,
                league_id=request.league_id,
                entry_ids=[entry.entry_id for entry in prepared.registrations],
                out_dir=out_dir,
                published=shown,
                baseline_record_root=request.baseline_record_root,
                capture_reader=capture_reader,
            )
        )
    if request.record_root is not None and request.menu == "full":
        for member in report.members:
            if member.rendered:
                directory = record_directory(
                    request.record_root,
                    season,
                    report.gameweek,
                    member.entry_id,
                    request.snapshot_id,
                )
                outputs.extend(path for path in directory.iterdir() if path.is_file())
    # The site's directory is what this run rendered: this league, beside the others the
    # run listed; a league the run did not render is not listed.
    published = PublishedLeague(
        league_id=report.league_id,
        league_name=report.league_name,
        season=report.season,
        gameweek=report.gameweek,
        path=league_tree(report.league_id).as_posix(),
        device_plan=device_plan_path(request.snapshot_id).as_posix(),
        # The table's version: a republish of the capture replaces the file at this path.
        device_plan_sha256=league_documents.device_plan_sha256(
            site_data, device_plan_path(request.snapshot_id).as_posix()
        ),
    )
    directory = league_documents.write_league_directory(
        site_data,
        [*(line for line in beside if line.league_id != published.league_id), published],
        generated_at_utc=report.generated_at_utc,
    )
    outputs.append(directory)
    # The scoreboard stage completes and journals this record after its own write.
    # Keeping its intermediate bytes among the league outputs would invalidate the
    # completed journal when that later stage updates the retained scoreboard.
    record_tree_identity(
        out_dir, source_snapshot_id=request.snapshot_id, league_documents=league_documents
    )
    if on_stage is not None:
        on_stage("publication")
    return LeaguePublicationResult(
        snapshot_id=request.snapshot_id,
        season=season,
        gameweek=report.gameweek,
        report=report,
        output_paths=tuple(sorted(outputs)),
        top100_note=top100_note,
        purchase_prices_note=purchase_prices_note(
            provider, prepared.registrations, season=season, gameweek=report.gameweek - 1
        ),
        legacy_tree=legacy[0] if legacy is not None else "",
        published=published,
    )

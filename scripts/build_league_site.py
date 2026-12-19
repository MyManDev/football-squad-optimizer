"""Write the site's league tree from a capture that read the registered entries.

    python -m scripts.build_league_site --league 352490 --out web/public
    python -m scripts.build_league_site --league 352490 --snapshot-id <id> --dry-run

The capture must have been taken with ``--entries`` so it holds each registered member's
three public documents plus the league standings page; ``scripts.seed_entry_registry``
writes the registry that names them. This shell reads those payloads, hands them to
``build_league_views`` through the ``EntryPicksProvider`` seam, and writes
``<out>/data/leagues/<league>/**`` and lists the league in ``<out>/data/leagues.json``.

What it does not do is decide anything of ours: our season ledger is neither read nor
written here. A member's advice is computed from that member's own squad and the shared
projection, and the invariance test in ``tests/unit/test_league_views.py`` pins that as
fact rather than as intention.

It does record what it published. The site's advice paths carry no gameweek and are
overwritten every week, so ``build_league_views`` also writes an immutable advice record
under ``--advice-record-root``, one per member, gameweek and capture; without it, a week
that has been published can never afterwards be reviewed. A week is published more than
once — mid-week, then again with fresh availability before the deadline — and each of those
captures records its own, so the advice that stood at the deadline is on disk too.
Only the league ``config/leagues.json`` marks with ``legacy_advice_records`` writes that
record. Every league's member histories also read the league-independent baseline records
under ``--baseline-record-root`` (by default ``member_baselines`` beside the advice record
root, where the weekly run writes them); a by-hand build reads them and writes none.

The three- and five-week searches run on native HiGHS in a separate interpreter, as the
weekly run's do. Before anything is solved the build asks that interpreter which HiGHS it
loads and refuses without the pinned one; after the build it prints, per member and window
length, how many searches native HiGHS answered and why any fell back to CP-SAT.
``--cp-sat-windows`` binds no native solver at all, so every search runs on CP-SAT alone:
the comparison build a rehearsal diffs against, and a way to build where the child cannot
run.

Nothing personal is committed. The registry, the captures and the advice records stay
local (``.gitignore`` excludes ``data/entries/``, ``data/snapshots/`` and
``data/advice_records/``); what this writes under ``web/public`` is the public
post-deadline picture the league's own standings page already shows.
"""

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from squadopt.application.advice_record import AdviceRecordConflictError
from squadopt.application.capture_entries import CapturePicksProvider as CapturePicksProvider
from squadopt.application.league_publication import (
    LeaguePublicationRequest,
    PreparedLeaguePublication,
    leagues_beside,
    prepare_league_publication,
    publish_prepared_league,
    records_advice_for,
)
from squadopt.application.league_publication import (
    last_scored_gameweek as last_scored_gameweek,
)
from squadopt.application.league_publication import (
    member_points as member_points,
)
from squadopt.application.league_publication import (
    resolve_live_snapshot_id as resolve_live_snapshot_id,
)
from squadopt.contracts.league_tree import league_tree_dir
from squadopt.data.errors import DataError
from squadopt.planning.native_highs import NATIVE_VERSION, NativeWindowOutcome
from squadopt.platform.native_windows import native_window_version, summarize_native_windows
from squadopt.platform.publication_workers import (
    _render_in_worker as _render_in_worker,
)
from squadopt.platform.publication_workers import (
    _worker_init as _worker_init,
)
from squadopt.platform.publication_workers import (
    league_mapper,
)
from squadopt.platform.publication_workers import (
    pool_mapper as pool_mapper,
)
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_ROOT = REPOSITORY_ROOT / "data" / "snapshots"
ARCHIVE_ROOT = REPOSITORY_ROOT / "data" / "raw" / "vaastav-fpl"
REGISTRY_PATH = REPOSITORY_ROOT / "data" / "entries" / "registry.json"
#: Where the immutable per-member, per-gameweek advice record lands. Local like the
#: captures and the registry: it names identifiable people's squads, so ``.gitignore``
#: keeps it out of the repository for the same reason ``data/entries/`` is out.
ADVICE_RECORD_ROOT = REPOSITORY_ROOT / "data" / "advice_records"


def _capture_note(prepared: PreparedLeaguePublication) -> None:
    scored = prepared.scored_gameweek
    scored_note = (
        f"points for {prepared.scored_members} of {len(prepared.registrations)} "
        f"from gameweek {scored}"
        if scored is not None
        else "no scored gameweek yet, so no points are published"
    )
    print(
        f"capture {prepared.request.snapshot_id}: {len(prepared.registrations)} registered, "
        f"{len(prepared.standings)} in the standings, targeting {prepared.season} "
        f"gameweek {prepared.inputs.deadline.gameweek}; {scored_note}"
    )


def _native_window_refusal() -> str | None:
    """Why the isolated child cannot answer the windows with the pinned HiGHS, if it cannot.

    The same probe the weekly preflight makes. Without it a broken or different highspy
    would turn every window into a CP-SAT fallback, which publishes, but not the plans the
    weekly run publishes from the same capture.
    """

    remedy = (
        f"Install the pin into this environment (python -m pip install "
        f"highspy=={NATIVE_VERSION}) and run again, or pass --cp-sat-windows to solve every "
        "window on CP-SAT alone."
    )
    try:
        version = native_window_version()
    except (OSError, RuntimeError, ValueError) as error:
        return f"The native window solver cannot start in this environment: {error} {remedy}"
    if version != NATIVE_VERSION:
        return (
            f"The native window solver loads HiGHS {version}; this commit pins "
            f"{NATIVE_VERSION}. {remedy}"
        )
    return None


def _window_solver_lines(entry_id: int, outcomes: tuple[NativeWindowOutcome, ...]) -> list[str]:
    """The receipt's ``window_solvers`` rows for one member, one line per window length."""

    lines: list[str] = []
    for row in summarize_native_windows(outcomes):
        versions, reasons = row["native_versions"], row["fallback_reasons"]
        assert isinstance(versions, list) and isinstance(reasons, dict)
        reported = f" {', '.join(str(version) for version in versions)}" if versions else ""
        lines.append(
            f"  windows       {entry_id}  {row['weeks']} weeks: {row['solves']} searches, "
            f"{row['native']} native HiGHS{reported}, {row['fallback']} CP-SAT fallback"
        )
        for reason, count in reasons.items():
            lines.append(f"                fallback x{count}: {reason}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", type=int, required=True)
    parser.add_argument("--snapshot-id", help="default: the most recent live capture")
    parser.add_argument("--snapshot-root", type=Path, default=SNAPSHOT_ROOT)
    parser.add_argument("--out", default="web/public")
    parser.add_argument("--season")
    parser.add_argument("--archive-root", default=str(ARCHIVE_ROOT))
    parser.add_argument(
        "--training-season",
        action="append",
        dest="training_seasons",
        help="Explicit prospective inputs; repeat allowed archive seasons and 2026-27 for "
        "captured current history. Omit to preserve the existing archive policy.",
    )
    parser.add_argument("--registry", default=str(REGISTRY_PATH))
    parser.add_argument(
        "--in-season-projection",
        type=Path,
        help="projection handoff for this capture and gameweek; required from GW2 on, "
        "the same file the decision reads (projection_handoff_v1)",
    )
    parser.add_argument(
        "--mode-residuals",
        type=Path,
        help=argparse.SUPPRESS,  # Compatibility with older publication commands.
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="member tasks solved in parallel processes (each solver stays single-threaded); "
        "the bytes do not depend on this",
    )
    parser.add_argument(
        "--no-rival-menu",
        action="store_true",
        help="omit the full index and chip menu for baseline-only publication",
    )
    parser.add_argument(
        "--advice-record-root",
        type=Path,
        default=ADVICE_RECORD_ROOT,
        help="where the immutable per-member, per-gameweek, per-capture advice record is "
        "written; the published tree has no gameweek in its paths and is overwritten every "
        "week, so without this nothing survives to say what a member was told for a given "
        "week",
    )
    parser.add_argument(
        "--baseline-record-root",
        type=Path,
        help="where the weekly run wrote the league-independent member baseline records, "
        "which every league's member histories read; read only, never written here "
        "(default: member_baselines beside --advice-record-root)",
    )
    parser.add_argument(
        "--no-advice-record",
        action="store_true",
        help="publish without recording what was published; a week built this way can "
        "never be reviewed",
    )
    parser.add_argument(
        "--rotation-evidence",
        type=Path,
        help="this week's rotation evidence table (rotation_evidence_v4 csv, its manifest "
        "beside it); with --club-news-source, the manager's word is solved for every "
        "member as a switchable, priced constraint",
    )
    parser.add_argument(
        "--club-news-source",
        type=Path,
        help="what the evidence was coded from: the committed fixture file (example data, "
        "labelled as such) or a club-news capture directory under the snapshot root",
    )
    parser.add_argument(
        "--top100-evidence",
        type=Path,
        help="this week's Top 100 evidence export (player_evidence_v1 csv, its manifest "
        "beside it); every member then gets the Top 100 influence menu, priced against "
        "their own pure-points plan. Refused, with the reason in the index, when the "
        "handoff already carries the uplift or the export fails the handoff's own gate",
    )
    parser.add_argument(
        "--cp-sat-windows",
        action="store_true",
        help="solve every three- and five-week search on CP-SAT alone, with no native "
        "HiGHS child: the comparison build a rehearsal diffs against, or a build where the "
        "child cannot run",
    )
    parser.add_argument("--dry-run", action="store_true", help="report, write nothing")
    arguments = parser.parse_args()
    if arguments.workers < 1:
        parser.error("--workers must be at least 1")

    # The weekly run's rule (WeeklyPaths.baselines): the baseline store sits beside the
    # advice record root.
    baseline_root = (
        Path(arguments.baseline_record_root)
        if arguments.baseline_record_root is not None
        else Path(arguments.advice_record_root).parent / "member_baselines"
    )
    try:
        # Only the league the league list marks keeps the legacy advice record.
        recorded = not arguments.no_advice_record and records_advice_for(arguments.league)
        if not arguments.no_advice_record and not recorded:
            print(
                f"League {arguments.league} writes no legacy advice record: only the league "
                "config/leagues.json marks with legacy_advice_records keeps one."
            )
        print(
            f"Member histories read the baseline records under {baseline_root}; a by-hand "
            "build writes none (the weekly run's --record-advice or --publish does)."
        )
        snapshot_root = Path(arguments.snapshot_root)
        snapshot_id = resolve_live_snapshot_id(
            snapshot_root, arguments.snapshot_id, capture_reader=FILE_CAPTURE_READER
        )
        request = LeaguePublicationRequest(
            snapshot_root=snapshot_root,
            snapshot_id=snapshot_id,
            archive_root=Path(arguments.archive_root),
            registry_path=Path(arguments.registry),
            out_dir=Path(arguments.out),
            league_id=arguments.league,
            season=arguments.season,
            handoff_path=arguments.in_season_projection,
            record_root=Path(arguments.advice_record_root) if recorded else None,
            history_record_root=Path(arguments.advice_record_root),
            baseline_record_root=baseline_root,
            rival_menu=not arguments.no_rival_menu,
            rotation_evidence=arguments.rotation_evidence,
            club_news_source=arguments.club_news_source,
            top100_evidence=arguments.top100_evidence,
            training_seasons=(
                tuple(arguments.training_seasons)
                if arguments.training_seasons is not None
                else None
            ),
        )
        prepared = prepare_league_publication(request, capture_reader=FILE_CAPTURE_READER)
        _capture_note(prepared)
        if arguments.dry_run:
            print("Dry run: nothing written.")
            return 0
        if arguments.cp_sat_windows:
            print("window solver: CP-SAT alone for every search (--cp-sat-windows)")
        else:
            refusal = _native_window_refusal()
            if refusal is not None:
                print(f"build_league_site refused:\n  {refusal}", file=sys.stderr)
                return 1
            print(
                f"window solver: native HiGHS {NATIVE_VERSION} for three- and five-week "
                "searches, CP-SAT where one falls back"
            )
        # A by-hand build of one league keeps the other leagues the site lists when their
        # trees are there and were rendered from the same capture; another capture is
        # refused, before anything is solved.
        beside = leagues_beside(
            request.out_dir / "data",
            request.league_id,
            snapshot_id,
            league_documents=LEAGUE_DOCUMENTS,
        )
        with league_mapper(
            replace(request, season=prepared.season),
            arguments.workers,
            native_windows=not arguments.cp_sat_windows,
        ) as mapper:
            result = publish_prepared_league(
                prepared,
                mapper=mapper,
                beside=beside,
                league_documents=LEAGUE_DOCUMENTS,
                advice_records=ADVICE_RECORDS,
                capture_reader=FILE_CAPTURE_READER,
            )
        report = result.report
        out_dir = league_tree_dir(request.out_dir / "data", request.league_id)
        print(f"Rendered {report.rendered_count} of {len(report.members)} members into {out_dir}")
        for member in report.members:
            if not member.rendered:
                print(f"  not rendered  {member.entry_id}  {member.reason}")
            elif member.reason:
                # A rendered member can still carry a note — competitive modes that did
                # not price, or a name the publisher had to normalise, truncate or refuse.
                # Printing it is the only place an operator learns that a published name
                # is not byte-for-byte what the capture held.
                print(f"  note          {member.entry_id}  {member.reason}")
            # Which backend answered this member's window searches, and why any fell back:
            # the rows the weekly receipt carries under ``window_solvers``.
            for line in _window_solver_lines(member.entry_id, member.native_windows):
                print(line)
        # A member this run did not render must not keep the last publish's document: the
        # tree is checked out of origin/develop and committed as a union, so leaving it
        # would serve a finished gameweek's advice under this week's league.
        for path in report.removed:
            print(f"  removed       {path}  (not produced by this run)")
        if result.top100_note:
            print(f"  top100        {result.top100_note}")
        if result.purchase_prices_note:
            print(f"  purchase      {result.purchase_prices_note}")
        if result.legacy_tree:
            print(f"  legacy tree   {result.legacy_tree}  (data/league from before the directory)")
        menu_files = sum(1 for name in report.files if "/vs-" in name)
        window_files = sum(1 for name in report.files if name.endswith(("/3.json", "/5.json")))
        print(
            f"Wrote {len(report.files)} files, {menu_files} of them rival-menu entries and "
            f"{window_files} of them multi-week windows"
        )
        return 0
    except AdviceRecordConflictError as error:
        # The published files are already on disk; only the record refused. Name the
        # escape, because the alternative to naming it is an operator improvising one
        # against a deadline — and every improvisation here loses evidence.
        print(
            f"build_league_site refused:\n  {error}\n"
            "  This is one capture rebuilt into different advice, not a second publish and "
            "not a re-run at a later minute: a publish from a fresh capture writes its own "
            "record, and a re-publish of this one that says the same thing is a replay. "
            "Both are accepted. Check the capture, rotation table, Top 100 export and code "
            "revision for changes before "
            "the deadline. If the deadline will not wait, re-run with --no-advice-record "
            "(scripts.run_week takes the same flag beside --publish): the "
            "recorded capture is kept as it stands and the difference above is what to "
            "reconcile afterwards.",
            file=sys.stderr,
        )
        return 1
    except (DataError, OSError, ValueError) as error:
        print(f"build_league_site failed:\n  {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

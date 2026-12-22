"""Rebuild one past week's member baselines when its published page was never recorded.

From the final run of gameweek 10 of 2026-27 until #1494, a league published as a device
menu wrote no record, so the weekly history and the comparison against the system had no
system side for gameweeks 10 and 11. The captures and the code that published those pages
are kept, so the one-week baseline each member's page showed can be solved again. It is
solved after the deadline, and the record says so: it keeps its own clock and carries a
``rebuilt_after_deadline`` block naming the published capture, the site commit that
published the page and the commit that solved it.

Two steps, because the solve must run the code that published the week:

1. ``solve`` runs from a checkout of that commit (its ``src`` first on ``PYTHONPATH``, the
   checkout as the working directory) and writes the baselines to a JSON file. It imports
   only what that commit already had (``prepare_tracked_baselines``).

       PYTHONPATH=/tmp/solver/src python /path/to/scripts/rebuild_week_baselines.py solve \\
           --snapshots data/snapshots --snapshot-id <published capture> \\
           --archive data/raw/vaastav-fpl --registry data/entries/registry.json \\
           --handoff data/handoffs/by-capture/<capture>/<fingerprint>.json \\
           --league 352490 --season 2026-27 --gameweek 10 --out solved.json

2. ``record`` runs from this checkout, marks each baseline and writes it to the baseline
   store. A capture that already holds a baseline is refused rather than overwritten.

       python -m scripts.rebuild_week_baselines record --input solved.json \\
           --root data/member_baselines --shown-capture <published capture> \\
           --site-commit <site commit> --solver-commit <solving commit> --gameweek 10
"""

from __future__ import annotations

import argparse
import inspect
import json
import sys
import tempfile
from pathlib import Path


def _solve(arguments: argparse.Namespace) -> int:
    # The operator runs this script with the publishing commit first on PYTHONPATH.
    from squadopt.application.league_publication import (
        LeaguePublicationRequest,
        prepare_tracked_baselines,
    )

    with tempfile.TemporaryDirectory() as scratch:
        request = LeaguePublicationRequest(
            arguments.snapshots,
            arguments.snapshot_id,
            arguments.archive,
            arguments.registry,
            Path(scratch),
            arguments.league,
            season=arguments.season,
            gameweek=arguments.gameweek,
            handoff_path=arguments.handoff,
            menu="device",
        )
        options = {}
        if "capture_reader" in inspect.signature(prepare_tracked_baselines).parameters:
            from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER

            options["capture_reader"] = FILE_CAPTURE_READER
        baselines = prepare_tracked_baselines((request,), **options)
    document = {
        "snapshot_id": baselines.snapshot_id,
        "records": {str(entry): record for entry, record in sorted(baselines.records.items())},
        "refused": {str(entry): reason for entry, reason in sorted(baselines.refused.items())},
    }
    arguments.out.write_text(json.dumps(document, sort_keys=True, indent=1), encoding="utf-8")
    print(
        f"solved {len(baselines.records)} baselines, refused {len(baselines.refused)}: "
        f"{arguments.out}"
    )
    return 0


def _record(arguments: argparse.Namespace) -> int:
    from squadopt.application.advice_record import mark_rebuilt_baseline, record_member_advice
    from squadopt.platform.storage.advice_records import ADVICE_RECORDS

    document = json.loads(arguments.input.read_text(encoding="utf-8"))
    if document.get("snapshot_id") != arguments.shown_capture:
        raise SystemExit(
            f"The baselines were solved from {document.get('snapshot_id')!r}, "
            f"not from {arguments.shown_capture!r}."
        )
    records = document.get("records") or {}
    if document.get("refused"):
        print(f"refused while solving, not recorded: {sorted(document['refused'])}")
    marked = []
    for entry, record in sorted(records.items()):
        solver = (record.get("provenance") or {}).get("repository_commit")
        if solver != arguments.solver_commit:
            raise SystemExit(f"Entry {entry} was solved by {solver!r}, not the named commit.")
        if record.get("gameweek") != arguments.gameweek:
            raise SystemExit(f"Entry {entry} is gameweek {record.get('gameweek')!r}.")
        marked.append(
            mark_rebuilt_baseline(
                record, shown_capture=arguments.shown_capture, site_commit=arguments.site_commit
            )
        )
    # Every record is checked before the first one is written.
    for record in marked:
        print(record_member_advice(arguments.root, record, advice_records=ADVICE_RECORDS))
    print(f"recorded {len(marked)} rebuilt baselines")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = parser.add_subparsers(dest="step", required=True)
    solve = steps.add_parser("solve", help="solve the baselines with the publishing commit")
    solve.add_argument("--snapshots", type=Path, required=True)
    solve.add_argument("--snapshot-id", required=True)
    solve.add_argument("--archive", type=Path, required=True)
    solve.add_argument("--registry", type=Path, required=True)
    solve.add_argument("--handoff", type=Path, required=True)
    solve.add_argument("--league", type=int, required=True)
    solve.add_argument("--season", required=True)
    solve.add_argument("--gameweek", type=int, required=True)
    solve.add_argument("--out", type=Path, required=True)
    record = steps.add_parser("record", help="mark and store solved baselines")
    record.add_argument("--input", type=Path, required=True)
    record.add_argument("--root", type=Path, required=True)
    record.add_argument("--shown-capture", required=True)
    record.add_argument("--site-commit", required=True)
    record.add_argument("--solver-commit", required=True)
    record.add_argument("--gameweek", type=int, required=True)
    arguments = parser.parse_args(argv)
    return _solve(arguments) if arguments.step == "solve" else _record(arguments)


if __name__ == "__main__":
    sys.exit(main())

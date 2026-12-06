"""Fill the season's forecast record with the forecasts the site already published.

    python -m scripts.backfill_forecast_record --league 352490
    python -m scripts.backfill_forecast_record --league 352490 --dry-run

The published tree keeps one device-plan table, the coming gameweek's, and every weekly
publication replaces it. Git still holds each one: a site commit carries the table of the
gameweek it published. This reads every commit of ``--revision`` that changed the league's
table, oldest first, and hands each table to the rule the weekly site build applies
(``with_forecast``): a gameweek's expected column is the last table published before that
gameweek's deadline. The deadline is the one the same commit's ``fixtures.json`` states.

It reads nothing outside the repository, so it writes expected columns only. No commit
carries what every player scored in a gameweek; the actual columns come from the capture
of the next weekly run, which holds every played week's live document. A gameweek no
commit published a table for stays out of the record: nothing is estimated.

Where a commit also carries the capture's own table (``data/device/<capture>/``), that
one is read, because it names each player's element; the league tree's copy does not.

A record already at ``--out`` is extended, never rebuilt: its actual columns stay and a
later forecast it holds is not replaced by an older one. The schema is written beside it
under ``schema/``, where the site build ships it.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from squadopt.application.forecast_record import (
    FORECAST_RECORD_CONTRACT_VERSION,
    FORECAST_RECORD_FILE,
    check_forecast_record,
    empty_forecast_record,
    forecast_record_document,
    forecast_record_schema,
    render_forecast_record,
    with_forecast,
)
from squadopt.contracts.league_tree import DEVICE_PLAN_FILE, device_plan_path, league_tree
from squadopt.data.errors import DataError
from squadopt.data.timestamps import normalize_utc_timestamp

SITE_DATA = "web/public/data"
FIXTURES_FILE = "fixtures.json"


@dataclass(frozen=True, slots=True)
class PublishedTable:
    """One commit's device-plan table, with the deadline that commit stated for its week."""

    commit: str
    generated_at_utc: str
    deadline_utc: str
    payload: dict[str, Any]


def _git(repository: Path, *arguments: str) -> bytes | None:
    """A git command's output, or None when git refuses it (a path a commit does not hold)."""

    completed = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repository), *arguments], capture_output=True
    )
    return completed.stdout if completed.returncode == 0 else None


def _document(repository: Path, commit: str, path: str) -> dict[str, Any] | None:
    body = _git(repository, "show", f"{commit}:{path}")
    if body is None:
        return None
    try:
        document = json.loads(body)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def published_tables(
    repository: Path, revision: str, league_id: int, *, season: str
) -> Iterator[PublishedTable | str]:
    """Every table the revision's history published for the league, oldest first.

    A commit whose table cannot be used yields the sentence that says why instead.
    """

    tree_table = f"{SITE_DATA}/{league_tree(league_id).as_posix()}/{DEVICE_PLAN_FILE}"
    log = _git(repository, "log", "--reverse", "--format=%H", revision, "--", tree_table)
    if log is None:
        raise DataError(f"git cannot read the history of {tree_table} at {revision!r}.")
    for commit in log.decode("ascii").split():
        short = commit[:9]
        table = _document(repository, commit, tree_table)
        body = table.get("payload") if table is not None else None
        if table is None or not isinstance(body, dict) or body.get("season") != season:
            yield f"{short}: no {season} table in {tree_table}"
            continue
        generated = table.get("generated_at_utc")
        capture = body.get("source_snapshot_id")
        own = (
            _document(repository, commit, f"{SITE_DATA}/{device_plan_path(capture).as_posix()}")
            if isinstance(capture, str) and capture
            else None
        )
        own_body = own.get("payload") if own is not None else None
        # The capture's own table of the same publication: the same week under the same stamp.
        if (
            own is not None
            and isinstance(own_body, dict)
            and own.get("generated_at_utc") == generated
            and (own_body.get("season"), own_body.get("gameweek")) == (season, body.get("gameweek"))
        ):
            body = own_body
        fixtures = _document(repository, commit, f"{SITE_DATA}/{FIXTURES_FILE}")
        weeks = fixtures.get("payload", {}).get("gameweeks") if fixtures is not None else None
        deadline = next(
            (
                row.get("deadline_utc")
                for row in (weeks if isinstance(weeks, list) else [])
                if isinstance(row, dict) and row.get("gameweek") == body.get("gameweek")
            ),
            None,
        )
        if not isinstance(deadline, str):
            yield (
                f"{short}: gameweek {body.get('gameweek')} has no deadline in this commit's "
                f"{FIXTURES_FILE}"
            )
            continue
        yield PublishedTable(commit, str(generated), deadline, body)


def backfill(
    existing: dict[str, Any] | None, tables: Iterator[PublishedTable | str], *, season: str
) -> tuple[dict[str, Any], list[str]]:
    """The record after every published table, and one line per commit read."""

    payload = empty_forecast_record(season) if existing is None else existing
    lines: list[str] = []
    for item in tables:
        if isinstance(item, str):
            lines.append(f"  skipped   {item}")
            continue
        week = item.payload.get("gameweek")
        try:
            written = with_forecast(
                payload,
                item.payload,
                generated_at_utc=item.generated_at_utc,
                deadline_utc=item.deadline_utc,
            )
        except DataError as error:
            lines.append(f"  skipped   {item.commit[:9]}: {error}")
            continue
        lines.append(
            f"  {'expected' if written else 'kept    '}  {item.commit[:9]}  gameweek {week}  "
            f"published {item.generated_at_utc}  deadline {item.deadline_utc}"
            + ("" if written else "  (at or after the deadline, or older than the recorded one)")
        )
    return payload, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", type=int, required=True, help="the league whose tree is read")
    parser.add_argument("--season", default="2026-27")
    parser.add_argument("--revision", default="origin/develop", help="the history to read")
    parser.add_argument(
        "--out", type=Path, default=Path(SITE_DATA), help="the site's data directory to write"
    )
    parser.add_argument("--dry-run", action="store_true", help="report, write nothing")
    arguments = parser.parse_args(argv)

    repository = Path.cwd()
    target = arguments.out / arguments.season / FORECAST_RECORD_FILE
    try:
        existing = (
            check_forecast_record(json.loads(target.read_bytes())) if target.is_file() else None
        )
        payload, lines = backfill(
            existing,
            published_tables(
                repository, arguments.revision, arguments.league, season=arguments.season
            ),
            season=arguments.season,
        )
        head = _git(repository, "rev-parse", arguments.revision)
        stamp = _git(repository, "log", "-1", "--format=%cI", arguments.revision)
        if head is None or stamp is None:
            raise DataError(f"git cannot name {arguments.revision!r}.")
        # Stamped with the revision's own commit time, so the same history writes the same bytes.
        document = forecast_record_document(
            payload,
            normalize_utc_timestamp(stamp.decode("ascii").strip(), label="The commit time"),
        )
    except (DataError, OSError, ValueError) as error:
        print(f"backfill_forecast_record failed:\n  {error}", file=sys.stderr)
        return 1

    print(f"Read {arguments.revision} at {head.decode('ascii').strip()[:9]}:")
    print("\n".join(lines))
    for row in payload["gameweeks"]:
        expected = sum(figure is not None for figure in row["expected_scaled"])
        actual = (
            "no actual column"
            if row["actual"] is None
            else f"{sum(figure is not None for figure in row['actual'])} actual"
        )
        print(
            f"gameweek {row['gameweek']:>2}: {expected} expected from "
            f"{row['forecast_snapshot_id']} ({row['forecast_generated_at_utc']}), {actual}"
        )
    print(f"{len(payload['players'])} players, {len(payload['gameweeks'])} gameweeks")
    if arguments.dry_run:
        print("Dry run: nothing written.")
        return 0
    text = render_forecast_record(document)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
    schema = arguments.out / "schema" / f"{FORECAST_RECORD_CONTRACT_VERSION}.schema.json"
    schema.parent.mkdir(parents=True, exist_ok=True)
    schema.write_bytes(
        (json.dumps(forecast_record_schema(), indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    print(f"Wrote {target} ({len(text.encode('utf-8'))} bytes) and {schema}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Take the outcomes of a capture into the season's forecast record, and nothing else.

    python -m scripts.settle_forecast_record --record web/public/data/2026-27/forecast-record.json \
        --snapshot-id fpl-live-20270530T080000Z-0123456789ab
    python -m scripts.settle_forecast_record ... --dry-run

The weekly site build extends the record from each capture it publishes, but no weekly
capture holds the season's last live document: a capture reads the live documents of the
weeks before the next open deadline, and before the season-end capture
(``squadopt.platform.fpl_capture.capture_gameweek``) none could be taken once every deadline
had closed. So the last gameweek is never checked by the weekly run. This applies the same
rule (``extend_forecast_record`` with no device-plan table) to one capture, typically the
season-end capture taken after the game has checked the last fixtures: every recorded week
the capture shows over takes its actual column, a checked column is never replaced by an
unchecked one, and no forecast column changes. The record is written only when a week
changed, with the same envelope and rendering as the site build's.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from squadopt.application.capture_entries import forecast_capture_reading
from squadopt.application.forecast_record import (
    check_forecast_record,
    extend_forecast_record,
    forecast_record_document,
    render_forecast_record,
)
from squadopt.data.errors import DataError
from squadopt.data.snapshots import read_snapshot

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT_ROOT = REPOSITORY_ROOT / "data" / "snapshots"


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", type=Path, required=True, help="the forecast record file")
    parser.add_argument("--snapshot-id", required=True, help="the capture to read outcomes from")
    parser.add_argument("--snapshot-root", type=Path, default=DEFAULT_SNAPSHOT_ROOT)
    parser.add_argument("--dry-run", action="store_true", help="report, write nothing")
    return parser.parse_args(argv)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def settle(
    payload: dict[str, Any], snapshot_root: Path, snapshot_id: str
) -> tuple[dict[str, Any], list[int]]:
    """The record's payload after the capture's outcomes, and the gameweeks that changed."""

    snapshot = read_snapshot(snapshot_root, snapshot_id)
    capture = forecast_capture_reading(
        snapshot.payloads,
        snapshot_id=snapshot.metadata.snapshot_id,
        captured_at_utc=snapshot.metadata.captured_at_utc,
    )
    settled = extend_forecast_record(
        payload, season=str(payload["season"]), capture=capture, table=None
    )
    if settled is None:
        raise DataError("The forecast record holds no gameweek to settle.")
    changed = [
        int(after["gameweek"])
        for before, after in zip(payload["gameweeks"], settled["gameweeks"], strict=True)
        if before != after
    ]
    return settled, changed


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _arguments(argv)
    try:
        payload = check_forecast_record(json.loads(arguments.record.read_bytes()))
        settled, changed = settle(payload, arguments.snapshot_root, arguments.snapshot_id)
    except (DataError, OSError, ValueError) as error:
        print(f"No change to {arguments.record}: {error}", file=sys.stderr)
        return 1
    for row in settled["gameweeks"]:
        if int(row["gameweek"]) in changed:
            state = "checked" if row["actual_checked"] else "not yet checked"
            print(f"gameweek {row['gameweek']}: outcome from {row['actual_snapshot_id']}, {state}")
    if not changed:
        print(f"No gameweek of {arguments.record} changes with {arguments.snapshot_id}.")
        return 0
    if arguments.dry_run:
        print("Dry run: nothing written.")
        return 0
    document = forecast_record_document(settled, _now())
    arguments.record.write_text(render_forecast_record(document), encoding="utf-8", newline="\n")
    print(f"Wrote {arguments.record}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

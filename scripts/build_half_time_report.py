"""Build a league's half-time report from the game's own documents.

    python -m scripts.build_half_time_report --through 19
    python -m scripts.build_half_time_report --through 19 --snapshot fpl-half-time-...

The first form reads every member's season, transfers and picks and every week's player points
once, keeps them as one snapshot under ``data/snapshots`` (git-ignored) and writes the report
into the published tree. The second builds it again from a snapshot already kept, with no
request. Every week must be finished and checked, so a run before the game has checked the last
one writes nothing and can be repeated later.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from squadopt.application.half_time_report import half_time_report
from squadopt.application.weekly_suggestion_eval import legacy_record_league
from squadopt.data.errors import DataError
from squadopt.data.snapshots import read_snapshot, write_snapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    entry_history_payload,
    entry_picks_endpoint_path,
    entry_picks_payload,
    entry_transfers_endpoint_path,
    entry_transfers_payload,
    fpl_entry_history_points,
    fpl_league_standings,
    league_standings_endpoint_path,
    league_standings_payload,
    live_endpoint_path,
    scored_gameweeks,
)
from squadopt.live import season_from_bootstrap
from squadopt.platform.fpl_capture import BASE_URL, ENDPOINTS, fetch

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_SOURCE = "fpl-half-time"
REPORT_FILE = "half-time.json"
#: Between two requests: one run reads some twenty documents a member.
PAUSE_SECONDS = 0.3

Fetcher = Callable[[str], bytes]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def season_payloads(
    league_id: int, last_gameweek: int, *, fetcher: Fetcher, sleeper: Callable[[float], None]
) -> dict[str, bytes]:
    """Every document the report reads, under the name a capture keeps it by.

    The bootstrap comes first and a gameweek the game has not checked stops the run there,
    before the league is read.
    """

    bootstrap = fetcher(ENDPOINTS[BOOTSTRAP_PAYLOAD])
    unsettled = sorted(set(range(1, last_gameweek + 1)) - scored_gameweeks(bootstrap))
    if unsettled:
        raise DataError(f"the game has not finished and checked gameweeks {unsettled}")
    payloads = {BOOTSTRAP_PAYLOAD: bootstrap}

    def take(paths: Mapping[str, str]) -> None:
        for name, path in paths.items():
            sleeper(PAUSE_SECONDS)
            payloads[name] = fetcher(f"{BASE_URL}/{path}")

    take(league_standings_endpoint_path(league_id))
    for gameweek in range(1, last_gameweek + 1):
        take(live_endpoint_path(gameweek))
    standings = payloads[league_standings_payload(league_id)]
    for member in fpl_league_standings(standings, league_id=league_id):
        entry = member.entry_id
        take(
            {
                entry_history_payload(entry): f"entry/{entry}/history/",
                entry_transfers_payload(entry): entry_transfers_endpoint_path(entry),
            }
        )
        history = payloads[entry_history_payload(entry)]
        for week in fpl_entry_history_points(history, entry_id=entry):
            if week.gameweek <= last_gameweek:
                take(
                    {
                        entry_picks_payload(entry, week.gameweek): entry_picks_endpoint_path(
                            entry, week.gameweek
                        )
                    }
                )
    return payloads


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--through", type=int, required=True, help="the half's last gameweek")
    parser.add_argument("--league", type=int, default=legacy_record_league())
    parser.add_argument(
        "--snapshot-root", type=Path, default=REPOSITORY_ROOT / "data" / "snapshots"
    )
    parser.add_argument("--snapshot", help="build from this kept snapshot and read nothing")
    parser.add_argument(
        "--out", type=Path, help="the report's file; the league's published tree by default"
    )
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    fetcher: Fetcher = fetch,
    sleeper: Callable[[float], None] = time.sleep,
    now: Callable[[], str] = _now,
) -> int:
    arguments = _arguments(argv)
    out = arguments.out or (
        REPOSITORY_ROOT
        / "web"
        / "public"
        / "data"
        / "leagues"
        / str(arguments.league)
        / REPORT_FILE
    )
    try:
        identifier = arguments.snapshot
        if identifier is None:
            payloads = season_payloads(
                arguments.league, arguments.through, fetcher=fetcher, sleeper=sleeper
            )
            identifier = write_snapshot(
                arguments.snapshot_root,
                source=SNAPSHOT_SOURCE,
                captured_at_utc=now(),
                payloads=payloads,
            ).snapshot_id
            print(f"Kept {len(payloads)} documents as {identifier}")
        snapshot = read_snapshot(arguments.snapshot_root, identifier)
        report = half_time_report(
            snapshot.payloads,
            league_id=arguments.league,
            season=season_from_bootstrap(snapshot.payloads[BOOTSTRAP_PAYLOAD]),
            last_gameweek=arguments.through,
            generated_at_utc=snapshot.metadata.captured_at_utc,
        )
    except (DataError, OSError, KeyError) as error:
        print(f"No half-time report: {error}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

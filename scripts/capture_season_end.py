"""Take the season-end capture once the game has checked the season's last gameweek.

    python -m scripts.capture_season_end
    python -m scripts.capture_season_end --workspace /srv/squadopt/weekly
    python -m scripts.capture_season_end --without-members

The gate starts no weekly run after the season's last deadline, so no scheduled capture holds
the last gameweek's live document, and none is taken once the game has checked that week. The
forecast record takes its outcomes from one capture taken after that check
(``scripts/settle_forecast_record.py``): a capture that shows every recorded week checked
becomes the outcome capture of each of them. This command takes that capture, from the stores
and the league list the weekly run reads (``WeeklyPaths.under`` and ``config/leagues.json`` in
the workspace), so it also holds every member's documents and every listed league's standings.
``--without-members`` leaves those out and reads neither the registry nor the league list: the
game's own documents are all the record reads.

The game serves only its present season. The command closes the season the workspace
publishes (``web/public/data/fixtures.json``) and refuses for good once the game serves another
one. It reads the bootstrap first and writes nothing while a deadline lies ahead or while the
bootstrap does not call the last gameweek finished and checked, so running it early is
harmless. After writing, it reads the capture back through its checksums and checks what the
record will read: the season, no deadline ahead at its capture time, and every gameweek's live
document read to a checked outcome. A capture that fails that check stays where it was
written, and the command exits 1; while the game still serves the season, take another one
later.
"""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from squadopt.application.capture_entries import forecast_capture_reading
from squadopt.contracts.league_list import LEAGUE_LIST_FILE
from squadopt.data.errors import DataError
from squadopt.data.snapshots import read_snapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    gameweek_deadlines,
    live_payload,
    scored_gameweeks,
)
from squadopt.live import season_from_bootstrap
from squadopt.platform import fpl_capture
from squadopt.platform.weekly_operations import WeeklyPaths, read_league_menus
from squadopt.platform.weekly_schedule import FIXTURES, published_season

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

#: What a step that reads or writes files can raise besides the data errors: an unreadable or
#: unwritable file, and a document that does not parse.
FAILURES = (DataError, OSError, ValueError)
#: What reading a written capture back can raise as well: a payload the capture does not hold,
#: or a field of the wrong type, as the weekly build's early scores allow for.
READ_BACK_FAILURES = (*FAILURES, KeyError, TypeError)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--workspace",
        type=Path,
        default=REPOSITORY_ROOT,
        help="the checkout whose data/ the weekly run reads and writes",
    )
    parser.add_argument(
        "--without-members",
        action="store_true",
        help="take the game's own documents only: no member documents, no league standings",
    )
    return parser.parse_args(argv)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _stop(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def last_gameweek(bootstrap: bytes) -> int:
    """The season's last gameweek, the highest one the bootstrap states a deadline for."""

    deadlines = gameweek_deadlines(bootstrap)
    if not deadlines:
        raise DataError("The bootstrap states no gameweek deadline.")
    return max(deadline.gameweek for deadline in deadlines)


def refusal(bootstrap: bytes, *, season: str, as_of_utc: str) -> tuple[str, bool] | None:
    """Why a capture at ``as_of_utc`` would not be ``season``'s season-end capture, and
    whether a later run can take it; None when it would be that capture."""

    last = last_gameweek(bootstrap)
    served = season_from_bootstrap(bootstrap)
    if served > season:
        return (
            f"the game now serves season {served}, and the workspace publishes {season}. The "
            f"game serves only its present season, so {season}'s season-end capture can no "
            "longer be taken",
            False,
        )
    if served != season:
        return (f"the game serves season {served}, and the workspace publishes {season}", False)
    target = fpl_capture.capture_gameweek(bootstrap, as_of_utc=as_of_utc)
    if target <= last:
        deadline = {item.gameweek: item.deadline_utc for item in gameweek_deadlines(bootstrap)}
        return f"gameweek {target}'s deadline, {deadline[target]}, lies ahead", True
    if last not in scored_gameweeks(bootstrap):
        return f"the game does not yet call gameweek {last} finished and checked", True
    return None


def missing_live_documents(payloads: Mapping[str, bytes], last: int) -> list[int]:
    """The gameweeks from 1 to ``last`` whose live document the capture does not hold."""

    return [week for week in range(1, last + 1) if live_payload(week) not in payloads]


def _weeks(weeks: Sequence[int]) -> str:
    return ", ".join(str(week) for week in weeks)


def _written_problem(
    snapshot_root: Path, snapshot_id: str, *, season: str
) -> tuple[str | None, bool, int]:
    """Why the written capture is not the season-end capture, whether a later capture can be,
    and the last gameweek.

    The capture is read back through its checksums and then as the forecast record reads it,
    so a week the record would not take as checked from it is named here rather than when the
    record is settled.
    """

    snapshot = read_snapshot(snapshot_root, snapshot_id)
    bootstrap = snapshot.payloads[BOOTSTRAP_PAYLOAD]
    last = last_gameweek(bootstrap)
    captured_at_utc = snapshot.metadata.captured_at_utc
    refused = refusal(bootstrap, season=season, as_of_utc=captured_at_utc)
    if refused is not None:
        reason, later = refused
        return reason, later, last
    missing = missing_live_documents(snapshot.payloads, last)
    if missing:
        return f"it holds no live document for gameweek {_weeks(missing)}", True, last
    reading = forecast_capture_reading(
        snapshot.payloads, snapshot_id=snapshot_id, captured_at_utc=captured_at_utc
    )
    unread: list[int] = []
    unchecked: list[int] = []
    for week in range(1, last + 1):
        outcome = reading.outcome(week)
        if outcome is None:
            unread.append(week)
        elif not outcome.checked:
            unchecked.append(week)
    problems = []
    if unread:
        problems.append(f"the forecast record reads no outcome of gameweek {_weeks(unread)}")
    if unchecked:
        problems.append(f"it shows gameweek {_weeks(unchecked)} over but not checked")
    return ("; ".join(problems) or None), True, last


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _arguments(argv)
    workspace = arguments.workspace.resolve()
    paths = WeeklyPaths.under(workspace)
    try:
        season = published_season(workspace)
    except json.JSONDecodeError as error:
        return _stop(f"No capture: {workspace / FIXTURES} does not parse: {error}")
    except FAILURES as error:
        return _stop(f"No capture: {error}")
    league_ids: tuple[int, ...] = ()
    try:
        if not arguments.without_members:
            league_ids = tuple(read_league_menus(workspace / LEAGUE_LIST_FILE))
        bootstrap = fpl_capture.fetch(fpl_capture.ENDPOINTS[BOOTSTRAP_PAYLOAD])
        refused = refusal(bootstrap, season=season, as_of_utc=_now())
    except FAILURES as error:
        return _stop(f"No capture: {error}")
    if refused is not None:
        reason, later = refused
        advice = "; run this again later" if later else ""
        return _stop(f"No capture: {reason}. Nothing was written{advice}.")
    try:
        written = fpl_capture.capture(
            paths.snapshots,
            archive_root=paths.archive,
            entry_registry=None if arguments.without_members else paths.registry,
            league_ids=league_ids,
        )
    except FAILURES as error:
        return _stop(f"No season-end capture: {error}")
    if written is None:
        return _stop("No season-end capture: the capture wrote nothing.")
    identifier = written.snapshot_id
    try:
        problem, later, last = _written_problem(paths.snapshots, identifier, season=season)
    except READ_BACK_FAILURES as error:
        problem, later, last = f"it does not read back ({error})", True, 0
    if problem is not None:
        advice = "; take another one later" if later else ""
        return _stop(
            f"{identifier} was written to {paths.snapshots}, but it is not the season-end "
            f"capture: {problem}. It stays there{advice}."
        )
    members = (
        "no member documents and no league standings"
        if arguments.without_members
        else f"the standings of {len(league_ids)} league(s)"
    )
    print(
        f"Season-end capture {identifier} of {season}: gameweek {last} finished and checked, "
        f"the live documents of gameweeks 1 to {last} read, {members}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

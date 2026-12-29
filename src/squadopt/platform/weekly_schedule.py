"""The scheduled gate of the weekly run: a morning run once a UTC day, a final run per deadline.

    python -m squadopt.platform.weekly_schedule --dry-run
    python -m squadopt.platform.weekly_schedule --dry-run --now 2026-10-31T07:05:00Z

A scheduler on the host that runs the week calls this every 15 minutes (#1243). It is
``scripts/weekly_schedule.ps1`` (#1244) in Python, with the decisions of
``scripts/weekly_run.ps1`` a run needs, so the same gate runs on Linux and on Windows. From the
public bootstrap's deadlines (cached under ``data/runtime/weekly-schedule`` for an hour), the
clock and the markers of the runs it has already started, it starts at most one weekly run, for
the first gameweek whose deadline is still ahead:

- the final run, once per gameweek, from the deadline minus the lead, once the gameweek before
  is over: a midweek round can close a day after the one before it, and a capture taken while
  that week is being played is mid-gameweek, which the handoff refuses. It waits tick by tick
  while a run still fits before the deadline;
- a morning run, once per UTC day, from the morning time, once the gameweek before is over,
  unless the final run would start before a morning run could finish;
- inside a fixture gap, where that deadline is more than the lead-time window away at the
  morning time, one morning run only, the first once the gameweek before has settled, which
  publishes its settled view; the other mornings start nothing until the window (D4 on #1243).

A gameweek is over once every match of it is finished in the game's fixture list, which the
gate reads on a tick whose answer turns on it, or once its event is finished and checked in
the bootstrap. The check follows the last match by many hours (gameweek 13 of 2026-27 was
unchecked thirteen hours after its last kick-off with every fixture finished), and the next
week's advice needs the matches, not the check. The settled view of a fixture gap is the one
run that waits for the check itself: it is the only run for days, and what it publishes about
the week before should be final.

Deadlines decide, not weekdays, so a midweek deadline needs no exception. A start leaves its
marker (``started/morning-<date>.json``, ``started/settled-<season>-gw<NN>.json`` for the
settled view in a gap, or ``started/final-<season>-gw<NN>.json``) before anything runs, so a
run that fails is not started again by the next tick, and each run publishes under its own
site suffix (``morning-<stamp>`` or ``final-<stamp>``). A Friday-kind run, which the final run
always is, first acquires the week's club news in this process and passes it to the run's
manager's word; a morning run is a Tuesday-kind run with no club news (D3 on #1243) and no
manager's word, so its pages offer none.

A run takes its gameweek from the bootstrap and its season from the site data in the checkout.
Once the game opens its next season the two are for different seasons, and the gate refuses,
naming both: a run would put the new season's week under the old season's name. No option
passes this. The weekly command serves gameweeks 2 to 38, so a person decides and publishes a
new season's first gameweek by hand (``docs/opening_week_runbook.md``) and then pulls the
checkout, which the gate itself pulls only at the start of a run. From then on the two agree
and the gate starts the season's runs.

A final run that club news refuses leaves a second marker,
``started/final-<season>-gw<NN>-news-refused-<stamp>.json``, and starts once more at the first
tick `NEWS_AGAIN_MINUTES` after the refusal while a run still fits before the deadline, under
``started/final-<season>-gw<NN>-again.json``. On 2026-12-01 the model answered none of the
three clubs' calls (one 503, two timeouts), club news refused gameweek 13's final run, and
the week kept its morning view; the second start was added for that, and a refusal of its
own stood. On 2026-12-29 club news refused gameweek 18's final run twice (two clubs' terms
readings were older than 90 days, so they were not read, and the third club's one model call
got a 503), and the week had no final run at all. Since then club news refuses a final run
only while a second start is still to come: the second start, and a first start whose
refusal would leave a second start no time before the deadline, go on without club news when
its acquisition fails, a failed configuration check and an error the command raises included.
A second start has time only where a run still fits one tick after it is due. Such a run passes no
``--rotation``, as a morning run passes none, so its pages offer no manager's word, and it
says so in the tick's journal and in one notice on #1093. Nothing starts a third time.

A run ends at its site pull request. D1 on #1243 (6559389043) releases it only after İbo has
seen its preview and said yes, by ``python -m squadopt.platform.weekly_release --run-id <id>``.
``--release`` would release a run the gate started in the same tick, once its weekly command
exited 0, with ``weekly_release.release_run`` (#1249 in Python); it stays off, and switching it
on is a new decision, recorded on #1243 first.

A run the gate starts posts a start line and an end line on #1093, the heavy-run slot, which a
weekly run outranks (6461334333), so that nobody merges into develop or starts a heavy run
under it. A run that is refused, fails or ends late, a final run the gate missed, and a gate
that cannot decide (once a UTC day) post an alarm there naming the run and the stage (D6 on
#1243). Every comment goes through one seam, `Notify`, and a post that fails is printed and
never stops the gate.

Each run the gate starts records its wall duration and peak memory, the figures of the first
week that decide whether the host moves to a Contabo Cloud VPS 8 (#1243, 6559768575): one JSON
line in ``data/logs/weekly/measurements.jsonl``, the same line in the tick's journal, and both
figures on its end line on #1093. Under systemd the peak is the tick's whole unit, read from
its cgroup (``memory.peak``, the number systemd reports as ``MemoryPeak``, and
``memory.swap.peak``); on any POSIX host the largest single process is read as well.

After the season's last deadline no gameweek is left to decide, and the gate takes the
season-end capture instead (``scripts/capture_season_end.py``). The forecast record and the
crowd transfer reading take the last gameweek's checked outcome from that one capture, and
the game serves only its present season, so a capture not taken before the next season opens
can never be taken. Each tick starts nothing until the bootstrap calls the last gameweek
finished and checked; then it takes the capture as it starts a run: the marker
``started/season-end-<season>-attempt-<stamp>.json`` first, then the checkout's
fast-forward, then the command, logged under ``data/logs/weekly``. A capture that succeeds
leaves ``started/season-end-<season>.json`` with its id and posts the id on #1093, and the
ticks after it start nothing. An attempt that fails posts its own alarm there, naming its log,
and the gate tries again `SEASON_END_AGAIN_HOURS` after it, with the game's own documents
only after `SEASON_END_FULL_ATTEMPTS` attempts; after `SEASON_END_ATTEMPTS` it stops trying,
posts that once a UTC day, and a person takes the capture by hand
(``deploy/weekly-schedule/README.md``, "The season's end"). A check still missing
`SEASON_END_WAIT_HOURS` after the last deadline, as when the game's answers fail and the gate
decides on an old copy, is posted once a UTC day too. Each attempt, and the first overdue
tick, leaves its line in the measurements like a run, so the host's watch sends its ``run``
alert for one that failed and stops once an attempt succeeds. Every season-end tick exits 0:
a tick that failed would leave the service failed, and the watch's ``gate`` alert would come
and clear around each tick.

``--dry-run`` prints the decision and the command it would run, and writes and posts nothing.
The exit code is 0 for a decision (starting nothing is one, as is every tick after the
season's last deadline), the weekly command's own when one ran (with ``--release``, the
release's after a run that exited 0), 3 when the final run's window was missed, and 2 for a
refusal before the weekly command ran, or a season-end tick whose records cannot be written.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Literal

from squadopt.contracts.run_logs import LOG_ROOT_NAME
from squadopt.data.atomic import replace_retrying
from squadopt.data.errors import DataError
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    completed_gameweeks,
    gameweek_deadlines,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant
from squadopt.live.recommendation import season_from_bootstrap
from squadopt.platform import club_news_acquire, weekly_release
from squadopt.platform.fpl_capture import ENDPOINTS, fetch
from squadopt.platform.weekly_journal import WeeklyJournalError, inspect_run
from squadopt.platform.weekly_publish import WEEKLY_RUNS

#: The defaults #1243 proposes, its decision D2: a morning run from 02:00 UTC, the final run
#: 4 h before the deadline, and 3.5 h for a run from capture to live (GW8 took 3 h 34 min).
MORNING_UTC: Final = "02:00"
FINAL_LEAD_HOURS: Final = 4.0
RUN_HOURS: Final = 3.5
#: How long after club news refused a final run it starts once more: long enough for a
#: model's 503 or timeouts to pass, and short enough to fit a host whose final run has an hour
#: to spare (``--final-lead-hours 8 --run-hours 7``: the refusal came 8 min into the run).
NEWS_AGAIN_MINUTES: Final = 20
#: How far apart the scheduler's ticks are (`weekly-schedule.timer`, ``OnCalendar=*:0/15``). A
#: second start is made by the first tick at or after its time, so a refusal promises one only
#: where a run still fits a whole tick later: a tick fires seconds past its quarter, and a
#: deadline on a quarter hour would otherwise lose the last one by those seconds.
TICK_MINUTES: Final = 15
#: The marker of a final run's second start, and the stamp of a club-news refusal's marker.
AGAIN: Final = "-again"
NEWS_REFUSED: Final = "-news-refused-"
NEWS_STAMP: Final = "%Y%m%dT%H%MZ"
#: D3 on #1243 (6559389043): club news on the final run only. A morning run is a Tuesday-kind
#: run, which acquires no club news, so makes no model call, and passes no ``--rotation``.
MORNING_KIND: Final = "tuesday"
#: `weekly_run.ps1`'s default.
WORKERS: Final = 15
#: D4 on #1243: inside a fixture gap the settled view is published once, and morning runs stop
#: until the next deadline is inside the lead-time window (``docs/deployment_runbook.md``, "A
#: run inside a fixture gap is not automatically safe"), which names no number of days. The
#: longest gap between consecutive deadlines of a normal week in 2026-27 is 8 days (GW36
#: 2027-05-15T12:30Z to GW37 2027-05-23T12:30Z), and one day more is the margin, so a normal
#: week keeps every morning run. The six longer gaps, 9.8 to 21.7 days, each hold a weekend
#: with no Premier League round: three international breaks (GW5 to GW6, GW10 to GW11, GW30
#: to GW31) and the weekends after three midweek rounds (GW20, GW25 and GW28).
LEAD_WINDOW_DAYS: Final = 9.0

#: GW8's release from its site pull request to live: four CI rounds and the deploy, 102 min,
#: with a few minutes between them (#1243). A final run that ends later than this before its
#: deadline cannot be live in time once its release waits for a person (D1).
RELEASE_HOURS: Final = 1.75
#: The heavy-run slot, where a weekly run posts its start, its end and its alarms (D6).
SLOT_ISSUE: Final = "1093"
#: Where a Linux host mounts its cgroup v2 tree.
CGROUP_ROOT: Final = Path("/sys/fs/cgroup")
PROC_CGROUP: Final = Path("/proc/self/cgroup")

SCHEDULE_STATE: Final = Path("data/runtime/weekly-schedule")
WEEKLY_LOGS: Final = LOG_ROOT_NAME / "weekly"
FIXTURES: Final = Path("web/public/data/fixtures.json")
#: One JSON line per run the gate started: its duration and its memory peaks.
MEASUREMENTS: Final = WEEKLY_LOGS / "measurements.jsonl"
BOOTSTRAP_MAX_AGE: Final = timedelta(hours=1)
SETTINGS_VARIABLE: Final = "SQUADOPT_CLUB_NEWS_SETTINGS"

#: The season-end capture after an attempt that failed: tried again 2 h later; from the third
#: attempt with the game's own documents only (``--without-members``), since one member's or
#: one league's document can fail every full capture and the record and the crowd reading read
#: neither; and not tried after the twelfth, a day of attempts, so failures cannot fill the disk.
SEASON_END_AGAIN_HOURS: Final = 2.0
SEASON_END_FULL_ATTEMPTS: Final = 2
SEASON_END_ATTEMPTS: Final = 12
#: The game checks the last gameweek within a day of its last match. Three days after its
#: deadline a missing check is reported: the game's answers may be failing, and the gate then
#: decides on the copy it holds, which never shows the check.
SEASON_END_WAIT_HOURS: Final = 72.0
SEASON_END: Final = "season-end-"
SEASON_END_ATTEMPT: Final = "-attempt-"
SEASON_END_OVERDUE: Final = "-overdue"
SEASON_END_MODULE: Final = "scripts.capture_season_end"
#: The line the season-end command prints on success: the capture's id and the season.
SEASON_END_TAKEN: Final = re.compile(r"^Season-end capture (\S+) of (\S+):", re.MULTILINE)

Action = Literal["morning", "final", "missed", "none"]
#: A tick after the season's last deadline: wait for the check, or report it overdue; take
#: the season-end capture; nothing more once it is taken; wait for the next attempt after one
#: that failed; or, all attempts spent, report that a person must take it.
SeasonEndAction = Literal["wait", "overdue", "capture", "taken", "retry", "spent"]
#: Runs one command (its arguments, working directory and log) and answers its exit code.
Runner = Callable[[Sequence[str], Path, Path], int]
#: The club-news command's `main`: its arguments in, its exit code out, its lines printed.
Acquire = Callable[[list[str]], int]
#: Releases a completed run by its id (#1249), answering the release's exit code.
Release = Callable[[Path, str], int]
#: Posts one comment on the slot issue from the checkout (D6); never raises.
Notify = Callable[[Path, str], None]
#: A monotonic clock in seconds, for a run's duration.
Clock = Callable[[], float]


class ScheduleError(ValueError):
    """A refusal: the gate starts nothing further and exits 2."""


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a started run came to: its exit code, where it stopped and what a person reads.

    `stage` and `log` are empty for a run that completed; `log` is relative to the checkout,
    so a comment names no path of the host.
    """

    code: int
    stage: str = ""
    verb: str = ""
    log: str = ""
    released: bool = False


@dataclass(frozen=True, slots=True)
class MemoryPeaks:
    """A run's memory peaks in bytes, `None` where the host exposes none.

    `unit` and `swap` cover every process of the systemd unit the tick runs in, the run's
    workers together; `largest` is the largest single process the gate waited for.
    """

    unit: int | None = None
    swap: int | None = None
    largest: int | None = None


#: Reads the memory peaks of the run that just ended.
Peaks = Callable[[], MemoryPeaks]


@dataclass(frozen=True, slots=True)
class Decision:
    """The action of one tick, the gameweek it is for, the marker it leaves and why."""

    action: Action
    gameweek: int
    deadline: datetime
    final_start: datetime
    marker: str
    reason: str
    #: The gameweek before, when it was not over: what a morning or a final run waited for.
    unfinished: int | None = None


@dataclass(frozen=True, slots=True)
class SeasonEnd:
    """What one tick after the season's last deadline does, and why.

    `last` is the season's last gameweek and `deadline` its deadline. `marker` names the
    attempt a ``capture`` leaves, the last attempt for ``spent``, and the overdue check's own
    for ``overdue``; `without_members` says whether a ``capture`` takes the game's own
    documents only, and `first` whether an ``overdue`` tick is the first to find it so.
    """

    action: SeasonEndAction
    last: int
    deadline: datetime
    reason: str
    marker: str = ""
    without_members: bool = False
    first: bool = False


def utc_text(instant: datetime) -> str:
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def _hours(value: float) -> str:
    # 3, 3.5 and 4, as the PowerShell gate printed them on every culture.
    return f"{value:g}"


def schedule_events(bootstrap: bytes) -> tuple[tuple[int, datetime], ...]:
    """Each gameweek and its deadline as a UTC instant, in gameweek order."""

    return tuple(
        (row.gameweek, as_instant(row.deadline_utc)) for row in gameweek_deadlines(bootstrap)
    )


def started_markers(directory: Path) -> frozenset[str]:
    """The runs already started: the name of each `.json` marker, none before the first."""

    if not directory.is_dir():
        return frozenset()
    return frozenset(path.stem for path in directory.glob("*.json") if path.is_file())


def morning_start(now: datetime, morning_utc: str) -> datetime:
    match = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", morning_utc)
    if match is None:
        raise ScheduleError(f"--morning-utc must be HH:MM in UTC, not {morning_utc!r}.")
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day + timedelta(hours=int(match[1]), minutes=int(match[2]))


def first_morning(instant: datetime, morning_utc: str) -> datetime:
    """The first morning time at or after `instant`."""

    start = morning_start(instant, morning_utc)
    return start if start >= instant else start + timedelta(days=1)


def decide(
    events: Sequence[tuple[int, datetime]],
    now: datetime,
    season: str,
    markers: Collection[str],
    *,
    settled: Collection[int] = frozenset(),
    played: Collection[int] = frozenset(),
    morning_utc: str = MORNING_UTC,
    lead_hours: float = FINAL_LEAD_HOURS,
    run_hours: float = RUN_HOURS,
    window_days: float = LEAD_WINDOW_DAYS,
) -> Decision:
    """Pure: the action of this tick, from the deadlines, the clock and the runs started.

    `settled` holds the gameweeks the bootstrap says are finished and checked, and `played`
    the ones whose every match is finished in the fixture list. A fixture gap reads `settled`
    alone, for the settled view. Both a morning run inside the window and the final run wait
    for the gameweek before to be in either: until then a capture is mid-gameweek and the
    handoff refuses it. The final run waits while a run still fits before the deadline.
    """

    if lead_hours < run_hours:
        raise ScheduleError(
            f"A final run {_hours(lead_hours)} h before the deadline cannot be live before it: "
            f"a run takes about {_hours(run_hours)} h."
        )
    if window_days <= 0:
        raise ScheduleError(f"--lead-window-days must be above 0, not {_hours(window_days)}.")
    ahead = [(gameweek, deadline) for gameweek, deadline in events if deadline > now]
    if not ahead:
        raise ScheduleError(f"No gameweek deadline lies ahead of {utc_text(now)} in the bootstrap.")
    gameweek, deadline = min(ahead)
    final_start = deadline - timedelta(hours=lead_hours)
    run = timedelta(hours=run_hours)
    final = f"final-{season}-gw{gameweek:02d}"
    morning = f"morning-{now.astimezone(UTC):%Y-%m-%d}"
    morning_from = morning_start(now, morning_utc)

    listed = {week for week, _ in events}
    before = gameweek - 1
    over = before in settled or before in played
    unfinished = before if before in listed and not over else None

    def chosen(action: Action, reason: str, marker: str = "") -> Decision:
        return Decision(action, gameweek, deadline, final_start, marker, reason, unfinished)

    if now >= final_start:
        if final in markers:
            refused = news_refusal(markers, final)
            if refused is None or f"{final}{AGAIN}" in markers:
                return chosen("none", f"the final run for gameweek {gameweek} has already started")
            again = refused + timedelta(minutes=NEWS_AGAIN_MINUTES)
            if deadline - now < run:
                return chosen(
                    "none",
                    f"club news refused the final run for gameweek {gameweek} at "
                    f"{utc_text(refused)}, and a second start no longer fits before the deadline",
                )
            if now < again:
                return chosen(
                    "none",
                    f"club news refused the final run for gameweek {gameweek} at "
                    f"{utc_text(refused)}; it starts once more at {utc_text(again)}",
                )
            return chosen(
                "final",
                f"the final run for gameweek {gameweek}, once more: club news refused it at "
                f"{utc_text(refused)}",
                f"{final}{AGAIN}",
            )
        if deadline - now < run:
            # Rounded half away from zero, as .NET's "0" format rounds.
            minutes = math.floor((deadline - now).total_seconds() / 60 + 0.5)
            cause = "" if unfinished is None else f"gameweek {unfinished} is not over, "
            return chosen(
                "missed",
                f"the final run for gameweek {gameweek} did not start: {cause}the deadline is "
                f"{minutes} min away and a run takes about {_hours(run_hours)} h",
            )
        if unfinished is not None:
            # A final run started while the week before is being played stops at the handoff
            # and the week has no advice, so waiting loses nothing that starting would give.
            return chosen(
                "none",
                f"gameweek {unfinished} is not over yet; the final run for gameweek "
                f"{gameweek} waits for it until {utc_text(deadline - run)}",
            )
        return chosen("final", f"the final run for gameweek {gameweek}", final)
    if now < morning_from:
        return chosen("none", f"today's morning run starts at {utc_text(morning_from)}")
    window = timedelta(days=window_days)
    if deadline - morning_from > window:
        # A fixture gap (D4), judged at the morning time so that every tick of a day agrees.
        previous = gameweek - 1
        settled_view = f"settled-{season}-gw{previous:02d}"
        resume = f"morning runs resume at {utc_text(first_morning(deadline - window, morning_utc))}"
        gap = (
            f"a fixture gap: gameweek {gameweek}'s deadline is more than "
            f"{_hours(window_days)} days away"
        )
        if previous < 1:
            return chosen("none", f"{gap}; {resume}")
        if previous not in settled:
            return chosen(
                "none",
                f"{gap}; gameweek {previous}'s settled view waits for it to settle, and {resume}",
            )
        if settled_view in markers:
            return chosen(
                "none",
                f"{gap}; gameweek {previous}'s settled view has already started, and {resume}",
            )
        return chosen(
            "morning",
            f"the settled view of gameweek {previous}, once in the fixture gap before gameweek "
            f"{gameweek}",
            settled_view,
        )
    if morning in markers:
        return chosen("none", "today's morning run has already started")
    if unfinished is not None:
        # GW12 of 2026-27 closed six days after GW11, inside the window while GW11 was still
        # being played; each morning run then stopped at the handoff and raised an alarm.
        return chosen(
            "none",
            f"gameweek {unfinished} is not over yet; morning runs for gameweek {gameweek} "
            "wait for it",
        )
    if final_start - now < run:
        return chosen(
            "none",
            f"the final run starts at {utc_text(final_start)}, before a morning run could finish",
        )
    return chosen("morning", f"today's morning run for gameweek {gameweek}", morning)


def season_end_marker(season: str) -> str:
    """The marker a taken season-end capture of `season` leaves, its attempts' prefix too."""

    return f"{SEASON_END}{season}"


def season_end_attempts(markers: Collection[str], season: str) -> list[datetime]:
    """When each season-end capture of `season` was started, from its markers, oldest first."""

    prefix = f"{season_end_marker(season)}{SEASON_END_ATTEMPT}"
    stamps = []
    for marker in markers:
        if marker.startswith(prefix):
            with contextlib.suppress(ValueError):
                stamps.append(datetime.strptime(marker[len(prefix) :], NEWS_STAMP))
    return sorted(stamp.replace(tzinfo=UTC) for stamp in stamps)


def plan_season_end(
    events: Sequence[tuple[int, datetime]],
    now: datetime,
    season: str,
    markers: Collection[str],
    settled: Collection[int],
) -> SeasonEnd | None:
    """Pure: this tick once every deadline of the season has passed; None while one lies ahead.

    None too for a bootstrap that states no deadline at all, which `decide` refuses. An
    attempt with no taken capture after it failed or was stopped: a tick starts no second one
    while one runs.
    """

    if not events or any(deadline > now for _, deadline in events):
        return None
    last, deadline = max(events)
    done = season_end_marker(season)
    if done in markers:
        return SeasonEnd("taken", last, deadline, f"{season}'s season-end capture was taken")
    if last not in settled:
        waited = now - deadline
        if waited < timedelta(hours=SEASON_END_WAIT_HOURS):
            return SeasonEnd(
                "wait",
                last,
                deadline,
                f"the game does not yet call gameweek {last} finished and checked; the "
                "season-end capture waits for it",
            )
        overdue = f"{done}{SEASON_END_OVERDUE}"
        return SeasonEnd(
            "overdue",
            last,
            deadline,
            f"gameweek {last} is still not finished and checked in the bootstrap the gate "
            f"decides on, {math.floor(waited.total_seconds() / 3600)} h after its deadline, so "
            "the season-end capture cannot start; read the game's bootstrap and the gate's "
            "journal (a read that fails leaves the gate on its last copy)",
            marker=overdue,
            first=overdue not in markers,
        )
    attempts = season_end_attempts(markers, season)
    stamp = NEWS_STAMP
    if len(attempts) >= SEASON_END_ATTEMPTS:
        return SeasonEnd(
            "spent",
            last,
            deadline,
            f"all {len(attempts)} attempts at the season-end capture failed, the last from "
            f"{utc_text(attempts[-1])}; the gate tries no more, so take it by hand",
            marker=f"{done}{SEASON_END_ATTEMPT}{attempts[-1].strftime(stamp)}",
        )
    again = timedelta(hours=SEASON_END_AGAIN_HOURS)
    if attempts and now < attempts[-1] + again:
        return SeasonEnd(
            "retry",
            last,
            deadline,
            f"the season-end capture from {utc_text(attempts[-1])} failed; the next attempt "
            f"from {utc_text(attempts[-1] + again)}",
        )
    without = len(attempts) >= SEASON_END_FULL_ATTEMPTS
    return SeasonEnd(
        "capture",
        last,
        deadline,
        f"gameweek {last} is finished and checked: attempt {len(attempts) + 1} of "
        f"{SEASON_END_ATTEMPTS} at the season-end capture"
        + (", with the game's own documents only" if without else ""),
        marker=f"{done}{SEASON_END_ATTEMPT}{now.astimezone(UTC).strftime(stamp)}",
        without_members=without,
    )


def run_kind(action: Action, morning_kind: str = MORNING_KIND) -> str:
    """The final run is the decision run with real club news; a morning run takes none (D3)."""

    return "friday" if action == "final" else morning_kind


def run_suffix(action: Action, now: datetime) -> str:
    """One site suffix per run: `weekly_run.ps1`'s own is one per kind and day."""

    return f"{action}-{now.astimezone(UTC):%Y%m%dT%H%M}"


def run_id(kind: str, season: str, gameweek: int, now: datetime) -> str:
    return f"{season}-gw{gameweek:02d}-{kind}-{now.astimezone(UTC):%Y%m%dT%H%MZ}"


def weekly_arguments(
    kind: str,
    season: str,
    gameweek: int,
    workers: int,
    identity: str,
    suffix: str,
    rotation_capture: str = "",
    *,
    without_club_news: bool = False,
) -> list[str]:
    """The weekly command's arguments, as `Build-WeeklyArguments` in `weekly_run.ps1` but one.

    The manager's word rides on the run's own club news alone: a run with a club-news capture
    passes ``--rotation --rotation-capture <capture>``, and a run without one, a morning run
    (D3 on #1243), passes no ``--rotation`` at all. Its index then says
    ``no_evidence_this_run`` and its pages offer no word, where `weekly_run.ps1`'s Tuesday
    run read the committed example fixture and published its example-data label.

    A Friday-kind run names its capture, or says with `without_club_news` that its
    acquisition failed and it goes on as a morning run does: a capture id left empty by
    mistake must not publish a decision that silently has no word.
    """

    if kind == "friday" and not rotation_capture and not without_club_news:
        raise ScheduleError(
            "A Friday decision requires a real club-news capture; the example fixture cannot "
            "be published instead."
        )
    arguments = [
        *("-m", "squadopt.platform.weekly_operations", "--season", season),
        *("--gameweek", str(gameweek), "--league-list", "config/leagues.json"),
        *("--workers", str(workers), "--projection", "component-only"),
    ]
    if rotation_capture:
        arguments += ["--rotation", "--rotation-capture", rotation_capture]
    arguments += ["--record-advice", "--publish", "--publish-suffix", suffix, "--run-id", identity]
    return arguments


def published_season(workspace: Path) -> str:
    """The season the published site serves, read where `weekly_run.ps1` reads it."""

    document = json.loads((workspace / FIXTURES).read_text(encoding="utf-8"))
    payload = document.get("payload") if isinstance(document, dict) else None
    season = payload.get("season") if isinstance(payload, dict) else None
    if not isinstance(season, str):
        raise ScheduleError(f"{workspace / FIXTURES} names no payload.season.")
    return season


def check_season(published: str, bootstrap: bytes) -> None:
    """Refuse a bootstrap of another season than `published`, the one the site data is for.

    Refusing changes nothing, so the checkout is not pulled here: a run started by hand may be
    using it. The message says what a person does instead.
    """

    served = season_from_bootstrap(bootstrap)
    if served != published:
        raise ScheduleError(
            f"The bootstrap is for season {served} and the site data in the gate's checkout for "
            f"season {published}. The gate starts runs once both are for the same season. A new "
            "season's first gameweek is decided and published by hand, and the checkout is "
            "pulled after it."
        )


def fpl_bootstrap() -> bytes:
    return fetch(ENDPOINTS[BOOTSTRAP_PAYLOAD])


def fpl_fixtures(gameweek: int) -> bytes:
    """One gameweek's matches from the game's fixture list, a few kilobytes of it."""

    return fetch(f"{ENDPOINTS[FIXTURES_PAYLOAD]}?event={gameweek}")


def matches_over(gameweek: int, read: Callable[[int], bytes]) -> bool:
    """Whether every match of `gameweek` is finished in the fixture list `read` answers.

    A read that fails, and a list that does not read, leave the week as not over: the gate
    waits one more tick, as it did before it read fixtures at all, and raises no alarm.
    """

    try:
        return gameweek in completed_gameweeks(read(gameweek))
    except (DataError, OSError) as error:
        print(f"fixtures: gameweek {gameweek} is taken as not over, its matches did not read")
        print(f"fixtures: {error}")
        return False


def decide_on_matches(
    decided: Callable[[Collection[int]], Decision], read: Callable[[int], bytes]
) -> Decision:
    """The tick's decision, the gameweek before judged by its matches where they decide.

    `decided` answers the decision for the gameweeks whose every match is finished. The
    bootstrap alone answers first. Where it does not call the gameweek before finished and
    checked, that week's matches are read only on a tick whose answer turns on them: not
    while today's run has already started, and not inside a fixture gap, whose settled view
    waits for the check.
    """

    waiting = decided(frozenset())
    before = waiting.unfinished
    if before is None:
        return waiting
    over = decided(frozenset({before}))
    if (over.action, over.reason) == (waiting.action, waiting.reason):
        return waiting
    return over if matches_over(before, read) else waiting


def cached_bootstrap(cache: Path, now: datetime, read: Callable[[], bytes]) -> bytes:
    """The bootstrap, read again once the held copy is an hour old: deadlines move rarely.

    A read that fails while a copy is held decides on that copy: the game answers nothing
    while it updates after each deadline, and that is no reason to refuse or raise an alarm.
    """

    held = datetime.fromtimestamp(cache.stat().st_mtime, UTC) if cache.is_file() else None
    if held is not None and now - held < BOOTSTRAP_MAX_AGE:
        return cache.read_bytes()
    try:
        payload = read()
    except DataError as error:
        if held is None:
            raise
        print(f"bootstrap: the read failed ({error}); deciding on the copy of {utc_text(held)}")
        return cache.read_bytes()
    cache.parent.mkdir(parents=True, exist_ok=True)
    partial = cache.with_name(f"{cache.name}.partial")
    partial.write_bytes(payload)
    replace_retrying(partial, cache)
    return payload


def latest_capture(snapshots: Path) -> str:
    """The newest `fpl-live` capture on disk, whose roster the club-news acquisition reads."""

    captures = sorted(path.name for path in snapshots.glob("fpl-live-*") if path.is_dir())
    if not captures:
        raise ScheduleError(f"No fpl-live capture under {snapshots} to read a roster from.")
    return captures[-1]


def acquire_club_news(workspace: Path, settings: Path | None, log: Path, acquire: Acquire) -> str:
    """Acquire the week's club news through the command's own `main`; the capture id it wrote.

    The offline configuration check runs first, so a missing key refuses with no page read.
    Both steps print into `log`, the run's `<run id>.club-news.log`.
    """

    settings_arguments = ["--settings-file", str(settings)] if settings else []
    log.parent.mkdir(parents=True, exist_ok=True)

    def step(arguments: list[str]) -> tuple[int, str]:
        printed = io.StringIO()
        failure = ""
        try:
            with contextlib.redirect_stdout(printed):
                code = acquire(arguments)
        except Exception as error:
            # The command answers its own refusals with an exit code. Anything else it raises
            # is a failure of the acquisition too, not of the tick: left to escape, it would
            # end the tick after the start marker and the week would have no final run.
            failure = f"{type(error).__name__}: {error}"
            printed.write(traceback.format_exc())
            code = 1
        with log.open("a", encoding="utf-8") as handle:
            handle.write(printed.getvalue())
        if failure:
            raise ScheduleError(f"Club-news acquisition raised {failure}. Read the club-news log.")
        return code, printed.getvalue()

    if step(["--check-config", *settings_arguments])[0] != 0:
        raise ScheduleError(
            "Club-news configuration failed its offline check; no news was requested. Read the "
            "club-news log."
        )
    snapshots = workspace / club_news_acquire.DEFAULT_SNAPSHOT_ROOT
    code, printed = step(
        [
            *("--roster-snapshot", latest_capture(snapshots)),
            *("--registry", str(workspace / club_news_acquire.DEFAULT_REGISTRY)),
            *("--snapshot-root", str(snapshots), *settings_arguments),
        ]
    )
    if code != 0:
        raise ScheduleError("Club-news acquisition failed. Read the club-news log.")
    # The command prints "Capture       club-news-<stamp>-<hash>" once it has written the week.
    capture = re.search(r"^Capture\s+(club-news-\S+)", printed, flags=re.MULTILINE)
    if capture is None:
        raise ScheduleError("Club-news acquisition produced no capture id.")
    return capture[1]


def run_logged(arguments: Sequence[str], cwd: Path, log: Path) -> int:
    """Run one command from `cwd` to its end on the checkout's `src`, appending it to `log`."""

    log.parent.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join((str(cwd / "src"), str(cwd)))}
    with log.open("ab") as handle:
        completed = subprocess.run(
            list(arguments),
            cwd=cwd,
            env=environment,
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=False,
        )
    return completed.returncode


def news_refusal(markers: Collection[str], final: str) -> datetime | None:
    """When club news last refused the final run `final`, from its markers; None if never."""

    prefix = f"{final}{NEWS_REFUSED}"
    stamps = []
    for marker in markers:
        if marker.startswith(prefix):
            with contextlib.suppress(ValueError):
                stamps.append(datetime.strptime(marker[len(prefix) :], NEWS_STAMP))
    return max(stamps).replace(tzinfo=UTC) if stamps else None


def write_news_refusal(directory: Path, final: str, refused: datetime) -> datetime:
    """Leave the marker that lets the final run `final` start once more; the refusal's minute."""

    stamp = refused.astimezone(UTC).strftime(NEWS_STAMP)
    directory.mkdir(parents=True, exist_ok=True)
    document = {"final": final, "refused_at_utc": utc_text(refused)}
    path = directory / f"{final}{NEWS_REFUSED}{stamp}.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return datetime.strptime(stamp, NEWS_STAMP).replace(tzinfo=UTC)


def write_marker(
    directory: Path, decision: Decision, kind: str, suffix: str, now: datetime
) -> Path:
    path = directory / f"{decision.marker}.json"
    directory.mkdir(parents=True, exist_ok=True)
    document = {
        "action": decision.action,
        "gameweek": decision.gameweek,
        "deadline_utc": utc_text(decision.deadline),
        "kind": kind,
        "suffix": suffix,
        "started_at_utc": utc_text(now),
    }
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def _counter(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def unit_peaks(proc: Path = PROC_CGROUP, root: Path = CGROUP_ROOT) -> tuple[int | None, int | None]:
    """The memory and swap peaks of the systemd service this process runs in, if it is one.

    cgroup v2 names one group, ``0::/system.slice/weekly-schedule.service``, and each systemd
    start of a service makes its group anew, so its peak is the tick's. A shell's session
    scope holds more than the run, so only a service's group is read.
    """

    try:
        lines = proc.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None, None
    group = next((line[3:] for line in lines if line.startswith("0::")), "")
    if not group.endswith(".service"):
        return None, None
    directory = root / group.lstrip("/")
    return _counter(directory / "memory.peak"), _counter(directory / "memory.swap.peak")


def largest_process() -> int | None:
    """The peak resident memory of the largest process the gate waited for, on POSIX."""

    if sys.platform == "win32":
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    # Linux counts kibibytes, macOS bytes.
    return int(peak) * (1 if sys.platform == "darwin" else 1024) if peak else None


def memory_peaks() -> MemoryPeaks:
    unit, swap = unit_peaks()
    return MemoryPeaks(unit, swap, largest_process())


def size_text(size: int) -> str:
    gibibytes = size / 2**30
    return f"{gibibytes:.1f} GiB" if gibibytes >= 1 else f"{round(size / 2**20)} MiB"


def memory_text(peaks: MemoryPeaks) -> str:
    parts = []
    if peaks.unit is not None:
        swap = "" if peaks.swap is None else f" and {size_text(peaks.swap)} of swap"
        parts.append(f"peak memory {size_text(peaks.unit)}{swap} for the whole run")
    if peaks.largest is not None:
        parts.append(f"{size_text(peaks.largest)} in its largest process")
    return ", ".join(parts) if parts else "peak memory not measured on this host"


def record_measurement(workspace: Path, document: dict[str, object]) -> None:
    """Append the run's measurement to `MEASUREMENTS` and print it into the tick's journal."""

    line = json.dumps(document)
    print(f"measured: {line}")
    path = workspace / MEASUREMENTS
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{line}\n")
    except OSError as error:
        print(f"measured: not written to {MEASUREMENTS.as_posix()} ({error})")


def comment_on_slot_issue(workspace: Path, text: str) -> None:
    """Post `text` as a comment on #1093 with `gh` from the checkout; a failure is printed."""

    try:
        completed = subprocess.run(
            ["gh", "issue", "comment", SLOT_ISSUE, "--body-file", "-"],
            cwd=workspace,
            input=text,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=120,
        )
        code, said = completed.returncode, completed.stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        code, said = 127, str(error)
    if code == 0:
        print(f"#{SLOT_ISSUE}: {said or 'posted'}")
    else:
        print(f"#{SLOT_ISSUE}: the comment was not posted (gh exited {code}): {said}")


def post_once(workspace: Path, name: str, text: str, notify: Notify) -> None:
    """Post the alarm `name` once: its marker is written first, and a held one posts nothing."""

    directory = workspace / SCHEDULE_STATE / "alarms"
    marker = directory / f"{name}.json"
    if marker.exists() or not workspace.is_dir():
        return
    try:
        directory.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"text": text}, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        print(f"alarm {name}: not posted, its marker could not be written ({error})")
        return
    notify(workspace, text)


def public(text: str, workspace: Path) -> str:
    """`text` with the checkout's path and the home folder's taken out, for a public comment.

    A path in the checkout becomes relative to it, as the logs are named in every comment.
    """

    swaps = (
        (f"{workspace}{os.sep}", ""),
        (str(workspace), "the checkout"),
        (str(Path.home()), "~"),
    )
    for path, name in swaps:
        if len(path) > 1:
            text = text.replace(path, name)
    return text


def run_title(decision: Decision) -> str:
    if decision.action == "final":
        return f"the final run for gameweek {decision.gameweek}, with club news"
    if decision.marker.startswith("settled-"):
        return (
            f"the morning run for gameweek {decision.gameweek} that publishes the settled view "
            f"of gameweek {decision.gameweek - 1} in a fixture gap"
        )
    return f"the morning run for gameweek {decision.gameweek}"


def duration_text(seconds: float) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def start_text(identity: str, decision: Decision, now: datetime) -> str:
    return (
        f"Weekly run `{identity}` started at {utc_text(now)} on the scheduled host: "
        f"{run_title(decision)}, deadline {utc_text(decision.deadline)}. Until its end line "
        "here, please merge nothing into develop and start no heavy run."
    )


def without_news_text(identity: str, log: str, second: bool) -> str:
    why = (
        "its acquisition failed on the second start too"
        if second
        else "its acquisition failed, and a second start would no longer fit before the deadline"
    )
    return (
        f"Weekly run `{identity}` goes on without club news: {why}. Its pages offer no "
        f"manager's word, as a morning run's offer none. Read `{log}` on the scheduled host."
    )


def end_text(
    identity: str, outcome: Outcome, ended: datetime, seconds: float, peaks: MemoryPeaks
) -> str:
    if outcome.code != 0:
        result = f"it stopped at stage `{outcome.stage}`, and the alarm follows"
    elif outcome.released:
        result = "its release is live"
    else:
        result = (
            "its site pull request waits for a preview and a yes before its release (D1 on #1243)"
        )
    return (
        f"Weekly run `{identity}` ended at {utc_text(ended)} with exit {outcome.code}: "
        f"{result}. It took {duration_text(seconds)}; {memory_text(peaks)}. The hold on "
        "develop and heavy runs is lifted."
    )


def alarm_text(subject: str, verb: str, stage: str, detail: str) -> str:
    return (
        f"Alarm: {subject} {verb} at stage `{stage}`. {detail} The last accepted publication "
        "stays live."
    )


def missed_alarm(decision: Decision, season: str, now: datetime, run_hours: float) -> str:
    minutes = math.floor((decision.deadline - now).total_seconds() / 60 + 0.5)
    waited = (
        ""
        if decision.unfinished is None
        else f"gameweek {decision.unfinished} was still not over, "
    )
    return alarm_text(
        f"the final run for gameweek {decision.gameweek} "
        f"(`final-{season}-gw{decision.gameweek:02d}`)",
        "was missed",
        "gate",
        f"At {utc_text(now)} {waited}the deadline {utc_text(decision.deadline)} was {minutes} "
        f"min away and a run takes about {_hours(run_hours)} h, so no run was started.",
    )


def refused_alarm(now: datetime, reason: str) -> str:
    return alarm_text(
        "the weekly schedule gate",
        "refused",
        "gate",
        f"At {utc_text(now)} it could not decide, so no run could start: {reason} This alarm "
        "is posted once a UTC day while the refusal lasts.",
    )


def outcome_alarm(identity: str, outcome: Outcome) -> str:
    detail = f"Read `{outcome.log}` on the scheduled host before anything is run again."
    if outcome.stage == "release":
        detail = (
            f"Read `{outcome.log}` on the scheduled host: a release that stopped after the "
            "enqueue is reconciled by hand, never run again."
        )
    return alarm_text(f"weekly run `{identity}`", outcome.verb, outcome.stage, detail)


def late_alarm(
    identity: str,
    decision: Decision,
    outcome: Outcome,
    now: datetime,
    ended: datetime,
    run_hours: float,
) -> str:
    """The alarm of a run that ended too late for its budget, or "" for one in time.

    A final run must leave its release by hand its `RELEASE_HOURS` before the deadline, or,
    released in the same tick, be live by it; a morning run must end within `run_hours`, the
    time the gate leaves it before a final run.
    """

    if decision.action == "final" and outcome.released:
        limit, why = decision.deadline, "the deadline"
    elif decision.action == "final":
        limit = decision.deadline - timedelta(hours=RELEASE_HOURS)
        why = (
            f"the last end that leaves its release by hand {_hours(RELEASE_HOURS)} h before "
            f"the deadline {utc_text(decision.deadline)}"
        )
    else:
        limit = now + timedelta(hours=run_hours)
        why = (
            f"{_hours(run_hours)} h after its start, the time the gate leaves a morning run "
            "before a final run"
        )
    if ended <= limit:
        return ""
    return alarm_text(
        f"weekly run `{identity}`",
        "is late",
        "release" if outcome.released else "weekly run",
        f"It ended at {utc_text(ended)}, after {utc_text(limit)}, {why}.",
    )


def stopped_stage(workspace: Path, identity: str) -> str:
    """The first stage the run's journal did not complete, or `weekly run` without a journal."""

    try:
        stages = inspect_run(workspace / WEEKLY_RUNS, identity).get("stages", ())
    except (OSError, WeeklyJournalError):
        return "weekly run"
    for stage in stages:
        if stage.get("status") not in {"completed", "skipped"}:
            return f"weekly run: {stage.get('name')}"
    return "weekly run"


def start_run(
    workspace: Path,
    decision: Decision,
    season: str,
    now: datetime,
    *,
    kind: str,
    workers: int,
    settings: Path | None,
    runner: Runner,
    acquire: Acquire,
    notify: Notify,
    release: Release | None = None,
    run_hours: float = RUN_HOURS,
    clock: Clock = time.monotonic,
    peaks: Peaks = memory_peaks,
) -> int:
    """Start the decided run, measure it, and post its start line, end line and any alarm.

    The marker is written before anything else, so a tick that dies leaves no run to start
    again; the start line follows, so the slot is held before the checkout moves.
    """

    identity = run_id(kind, season, decision.gameweek, now)
    suffix = run_suffix(decision.action, now)
    write_marker(workspace / SCHEDULE_STATE / "started", decision, kind, suffix, now)
    notify(workspace, start_text(identity, decision, now))
    began = clock()

    def second_start_fits() -> bool:
        """Whether a run club news refused at this moment would start once more in time.

        The second start waits for the first tick at or after its time, so it is counted a
        whole tick late: a refusal must never promise a start that no tick can make.
        """

        again = now + timedelta(seconds=clock() - began, minutes=NEWS_AGAIN_MINUTES)
        latest = again + timedelta(minutes=TICK_MINUTES)
        return decision.deadline - latest >= timedelta(hours=run_hours)

    outcome = run_and_release(
        workspace,
        decision,
        season,
        identity,
        suffix,
        kind=kind,
        workers=workers,
        settings=settings,
        runner=runner,
        acquire=acquire,
        notify=notify,
        second_start_fits=second_start_fits,
        release=release,
    )
    seconds = clock() - began
    ended = now + timedelta(seconds=seconds)
    measured = peaks()
    late = (
        late_alarm(identity, decision, outcome, now, ended, run_hours) if outcome.code == 0 else ""
    )
    record_measurement(
        workspace,
        {
            "run_id": identity,
            "action": decision.action,
            "kind": kind,
            "gameweek": decision.gameweek,
            "deadline_utc": utc_text(decision.deadline),
            "workers": workers,
            "cores": os.cpu_count(),
            "started_at_utc": utc_text(now),
            "ended_at_utc": utc_text(ended),
            "duration_seconds": round(seconds),
            "exit_code": outcome.code,
            "stage": outcome.stage,
            "late": bool(late),
            "memory_peak_bytes": measured.unit,
            "swap_peak_bytes": measured.swap,
            "largest_process_bytes": measured.largest,
        },
    )
    once_more = ""
    if (
        decision.action == "final"
        and outcome.stage == "club news"
        and not decision.marker.endswith(AGAIN)
    ):
        refused = write_news_refusal(workspace / SCHEDULE_STATE / "started", decision.marker, ended)
        again = refused + timedelta(minutes=NEWS_AGAIN_MINUTES)
        if decision.deadline - again >= timedelta(hours=run_hours):
            once_more = (
                f" The gate starts the final run once more from {utc_text(again)}, if a run "
                "still fits before the deadline."
            )
    notify(workspace, end_text(identity, outcome, ended, seconds, measured))
    if outcome.code != 0:
        notify(workspace, outcome_alarm(identity, outcome) + once_more)
    elif late:
        notify(workspace, late)
    return outcome.code


def run_and_release(
    workspace: Path,
    decision: Decision,
    season: str,
    identity: str,
    suffix: str,
    *,
    kind: str,
    workers: int,
    settings: Path | None,
    runner: Runner,
    acquire: Acquire,
    notify: Notify,
    second_start_fits: Callable[[], bool],
    release: Release | None,
) -> Outcome:
    """The checkout, the club news, the weekly command and, with a `release`, its release.

    `release` is the one place the release chain of #1249 (#1243, step 3) is called, with the
    run id, after a weekly command that exited 0: `main` passes `weekly_release.release_run`
    with ``--release`` and `None`, so no release, without it (D1).

    Club news that cannot be acquired refuses a final run only while a second start is still
    to come: on its first start, and while `second_start_fits` says one fits before the
    deadline. Otherwise the final run goes on with no club-news capture, as a morning run
    does, and says so here and on #1093: a week must not end with no final run because a
    model did not answer (gameweek 18 of 2026-27, refused twice on 2026-12-29). A morning
    run of the Friday kind is refused as before: the next day's run follows it.
    """

    log = workspace / WEEKLY_LOGS / f"{identity}.log"
    news_log = log.with_name(f"{identity}.club-news.log")
    relative = (WEEKLY_LOGS / log.name).as_posix()
    news = (WEEKLY_LOGS / news_log.name).as_posix()

    def refused(error: ScheduleError) -> Outcome:
        print(f"Refused: {error}")
        print(f"club-news log: {news_log}")
        return Outcome(2, "club news", "was refused (exit 2)", news)

    # The weekly command refuses a revision that is not the fresh origin/develop, so a
    # checkout left behind would never publish: weekly_run.ps1 fast-forwards it first too.
    if runner(["git", "pull", "-q", "--ff-only"], workspace, log) != 0:
        print(f"Refused: the checkout did not fast-forward; read {log}")
        return Outcome(2, "checkout", "was refused (exit 2)", relative)
    capture, without_news = "", False
    if kind == "friday":
        try:
            capture = acquire_club_news(workspace, settings, news_log, acquire)
        except ScheduleError as error:
            second = decision.marker.endswith(AGAIN)
            if decision.action != "final" or (not second and second_start_fits()):
                return refused(error)
            without_news = True
            print("club news: none, acquisition failed; the final run goes on without it")
            print(f"club news: {error}")
            print(f"club-news log: {news_log}")
            notify(workspace, without_news_text(identity, news, second))
    try:
        arguments = weekly_arguments(
            kind,
            season,
            decision.gameweek,
            workers,
            identity,
            suffix,
            capture,
            without_club_news=without_news,
        )
    except ScheduleError as error:
        return refused(error)
    if capture:
        print(f"club news: capture {capture}")
        print(f"club-news log: {news_log}")
    command = [sys.executable, *arguments]
    print(f"starting: {' '.join(command)}")
    print(f"log: {log}")
    code = runner(command, workspace, log)
    if code != 0:
        return Outcome(code, stopped_stage(workspace, identity), f"failed (exit {code})", relative)
    if release is None:
        return Outcome(0)
    code = release(workspace, identity)
    if code != 0:
        released_log = (WEEKLY_LOGS / f"{identity}.release.log").as_posix()
        return Outcome(code, "release", f"stopped (exit {code})", released_log, released=True)
    return Outcome(0, released=True)


def season_end_command(workspace: Path, without_members: bool) -> list[str]:
    """The season-end command on the gate's checkout, as the runbook runs it by hand."""

    command = [sys.executable, "-m", SEASON_END_MODULE, "--workspace", str(workspace)]
    return [*command, "--without-members"] if without_members else command


def taken_capture(log: Path, season: str) -> str | None:
    """The capture id the season-end command's success line names in `log`, if it printed one."""

    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    named = [match[1] for match in SEASON_END_TAKEN.finditer(text) if match[2] == season]
    return named[-1] if named else None


def write_document(path: Path, document: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def season_end_alarm(
    season: str, now: datetime, subject: str, reason: str, log: str = "", daily: bool = False
) -> str:
    where = f" Read `{log}` on the scheduled host." if log else ""
    again = " This alarm is posted once a UTC day while it lasts." if daily else ""
    return alarm_text(
        f"the season-end capture of {season}",
        subject,
        "season end",
        f"At {utc_text(now)}: {reason}.{where} The game serves only its present season, so the "
        'capture must be taken before the next season opens: "The season\'s end" in '
        f"deploy/weekly-schedule/README.md says how to take it by hand.{again}",
    )


def season_end_text(season: str, attempt: Mapping[str, object]) -> str:
    held = (
        "the game's own documents only"
        if attempt["without_members"]
        else "the members' documents and the listed leagues' standings"
    )
    return (
        f"Season-end capture `{attempt['snapshot_id']}` of {season} taken by the gate at "
        f"{attempt['ended_at_utc']}, with {held} (log `{attempt['log']}`). Next, by a person, "
        "as \"The season's end\" in deploy/weekly-schedule/README.md says: check the backup's "
        "copy after the next nightly backup, copy the capture to the PC, settle the forecast "
        "record from it, and stop the gate's timer until the next season."
    )


def season_end_measurement(
    plan: SeasonEnd,
    *,
    started_at: datetime,
    ended_at: datetime,
    code: int,
    stage: str,
    measured: MemoryPeaks,
) -> dict[str, object]:
    """A season-end attempt's line, or an overdue check's, in the measurements runs write.

    The host's watch reads its newest line for its ``run`` alert, so a failed attempt reaches
    a person as a failed run does, and the next one that succeeds ends the alert.
    """

    return {
        "run_id": plan.marker,
        "action": "season-end",
        "kind": "season-end",
        "gameweek": plan.last,
        "deadline_utc": utc_text(plan.deadline),
        "workers": None,
        "cores": os.cpu_count(),
        "started_at_utc": utc_text(started_at),
        "ended_at_utc": utc_text(ended_at),
        "duration_seconds": round((ended_at - started_at).total_seconds()),
        "exit_code": code,
        "stage": stage,
        "late": False,
        "memory_peak_bytes": measured.unit,
        "swap_peak_bytes": measured.swap,
        "largest_process_bytes": measured.largest,
    }


def season_end(
    workspace: Path,
    season: str,
    plan: SeasonEnd,
    now: datetime,
    *,
    dry_run: bool,
    runner: Runner,
    notify: Notify,
    clock: Clock = time.monotonic,
    peaks: Peaks = memory_peaks,
) -> int:
    """A tick after the season's last deadline: wait, take the season-end capture, or report.

    It exits 0, whatever it finds: what fails reaches a person through #1093 and the
    measurements, never through a failed service (the module's description says why). The
    one exception is a record it cannot write, which it reports and exits 2 on, as a refusal.
    """

    print(
        f"gate at {utc_text(now)}: {season} is over, gameweek {plan.last}'s deadline "
        f"{utc_text(plan.deadline)} was its last"
    )
    print(f"season end: {plan.action} ({plan.reason})")
    if plan.action in ("wait", "taken", "retry"):
        return 0
    command = season_end_command(workspace, plan.without_members)
    if dry_run:
        if plan.action == "capture":
            print(f"would run: {' '.join(command)}")
        return 0
    done = season_end_marker(season)
    try:
        if plan.action == "spent":
            log = (WEEKLY_LOGS / f"{plan.marker}.log").as_posix()
            alarm = season_end_alarm(season, now, "stopped", plan.reason, log, daily=True)
            post_once(workspace, f"{done}-spent-{now:%Y-%m-%d}", alarm, notify)
            return 0
        if plan.action == "overdue":
            return season_end_overdue(workspace, season, plan, now, notify=notify, peaks=peaks)
        return season_end_attempt(
            workspace,
            season,
            plan,
            now,
            command,
            runner=runner,
            notify=notify,
            clock=clock,
            peaks=peaks,
        )
    except OSError as error:
        reason = f"the gate could not write its records ({public(str(error), workspace)})"
        print(f"Refused: {reason}")
        alarm = season_end_alarm(season, now, "was refused", reason, daily=True)
        post_once(workspace, f"{done}-refused-{now:%Y-%m-%d}", alarm, notify)
        return 2


def season_end_overdue(
    workspace: Path,
    season: str,
    plan: SeasonEnd,
    now: datetime,
    *,
    notify: Notify,
    peaks: Peaks,
) -> int:
    """The check still missing: once, a log, a marker and a failed line; daily, an alarm."""

    log = workspace / WEEKLY_LOGS / f"{plan.marker}.log"
    relative = (WEEKLY_LOGS / log.name).as_posix()
    if plan.first:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"{utc_text(now)} {plan.reason}\n")
        document = {"season": season, "gameweek": plan.last, "found_at_utc": utc_text(now)}
        write_document(workspace / SCHEDULE_STATE / "started" / f"{plan.marker}.json", document)
        record_measurement(
            workspace,
            season_end_measurement(
                plan, started_at=now, ended_at=now, code=1, stage="season end", measured=peaks()
            ),
        )
    alarm = season_end_alarm(season, now, "is overdue", plan.reason, relative, daily=True)
    post_once(workspace, f"{season_end_marker(season)}-overdue-{now:%Y-%m-%d}", alarm, notify)
    return 0


def season_end_attempt(
    workspace: Path,
    season: str,
    plan: SeasonEnd,
    now: datetime,
    command: Sequence[str],
    *,
    runner: Runner,
    notify: Notify,
    clock: Clock,
    peaks: Peaks,
) -> int:
    """One attempt at the season-end capture, as a run: its marker first, then the pull.

    The checkout is fast-forwarded first, since the command must be the one develop holds. A
    capture counts as taken only once the command exits 0 and its success line names it; the
    taken marker is then written before anything else, so a later failure cannot make a tick
    take the capture again.
    """

    started = workspace / SCHEDULE_STATE / "started"
    log = workspace / WEEKLY_LOGS / f"{plan.marker}.log"
    attempt: dict[str, object] = {
        "season": season,
        "gameweek": plan.last,
        "without_members": plan.without_members,
        "log": (WEEKLY_LOGS / log.name).as_posix(),
        "started_at_utc": utc_text(now),
    }
    write_document(started / f"{plan.marker}.json", attempt)
    began = clock()
    snapshot_id: str | None = None
    if runner(["git", "pull", "-q", "--ff-only"], workspace, log) != 0:
        code, stage, failure = 2, "checkout", "the checkout did not fast-forward"
        print(f"Refused: {failure}; read {log}")
    else:
        print(f"starting: {' '.join(command)}")
        print(f"log: {log}")
        code = runner(command, workspace, log)
        snapshot_id = taken_capture(log, season) if code == 0 else None
        stage, failure = "season end", f"the command exited {code}"
        if code == 0 and snapshot_id is None:
            code, failure = 1, "the command exited 0 but its log names no season-end capture"
    ended = now + timedelta(seconds=clock() - began)
    attempt.update({"ended_at_utc": utc_text(ended), "exit_code": code})
    if snapshot_id is not None:
        # The id is printed and posted before any record: a record that cannot be written
        # must not lose the one line that names the capture.
        attempt["snapshot_id"] = snapshot_id
        print(f"season end: capture {snapshot_id} taken")
        notice = season_end_text(season, attempt)
        post_once(workspace, f"{season_end_marker(season)}-taken", notice, notify)
        write_document(started / f"{season_end_marker(season)}.json", attempt)
        stage = ""
    write_document(started / f"{plan.marker}.json", attempt)
    record_measurement(
        workspace,
        season_end_measurement(
            plan, started_at=now, ended_at=ended, code=code, stage=stage, measured=peaks()
        ),
    )
    if snapshot_id is not None:
        return 0
    tried = len(season_end_attempts(started_markers(started), season))
    then = (
        f"the gate tries again from {utc_text(now + timedelta(hours=SEASON_END_AGAIN_HOURS))}"
        if tried < SEASON_END_ATTEMPTS
        else "that was the last attempt the gate makes"
    )
    reason = f"attempt {tried} of {SEASON_END_ATTEMPTS}: {failure}; {then}"
    print(f"season end: {reason}")
    alarm = season_end_alarm(season, now, "failed", reason, str(attempt["log"]))
    post_once(workspace, plan.marker, alarm, notify)
    return 0


def _instant(text: str) -> datetime:
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError(f"{text!r} names no UTC offset, as in ...T07:05:00Z")
    return parsed.astimezone(UTC)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument(
        "--bootstrap", type=Path, help="a bootstrap-static document to read instead of the FPL API"
    )
    parser.add_argument(
        "--fixtures",
        type=Path,
        help=(
            "a fixtures document to read instead of the FPL API; with --bootstrap and without "
            "this, no fixtures are read and only a finished and checked gameweek is over"
        ),
    )
    parser.add_argument("--now", type=_instant, help="the gate's clock, a UTC instant")
    parser.add_argument("--morning-utc", default=MORNING_UTC)
    parser.add_argument("--final-lead-hours", type=float, default=FINAL_LEAD_HOURS)
    parser.add_argument("--run-hours", type=float, default=RUN_HOURS)
    parser.add_argument(
        "--lead-window-days",
        type=float,
        default=LEAD_WINDOW_DAYS,
        help="inside a fixture gap, morning runs wait until the deadline is this close (D4)",
    )
    parser.add_argument("--morning-kind", choices=("tuesday", "friday"), default=MORNING_KIND)
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument(
        "--club-news-settings",
        type=Path,
        help=f"private club-news settings (or ${SETTINGS_VARIABLE})",
    )
    parser.add_argument(
        "--release",
        action="store_true",
        help=(
            "release a run that exits 0 in the same tick, with no person; on from GW11 "
            "(#1243, 6605005485), before that a run was released after its preview and a yes"
        ),
    )
    parser.add_argument(
        "--backend",
        choices=weekly_release.BACKENDS,
        default="operator",
        help="with --release, who moves the backend once the site is live (weekly_release)",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the decision, write nothing")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    runner: Runner = run_logged,
    acquire: Acquire = club_news_acquire.main,
    read_bootstrap: Callable[[], bytes] = fpl_bootstrap,
    read_fixtures: Callable[[int], bytes] = fpl_fixtures,
    release: Release | None = None,
    notify: Notify = comment_on_slot_issue,
    clock: Clock = time.monotonic,
    peaks: Peaks = memory_peaks,
) -> int:
    """Decide this tick and start its run, and release the run only with ``--release``.

    `runner`, `acquire`, `read_bootstrap`, `read_fixtures`, `release`, `notify`, `clock` and
    `peaks` are seams; `release` is the chain with the backend hook ``--backend`` names unless
    a test passes one.
    """

    arguments = build_parser().parse_args(argv)
    chain = release if release is not None else weekly_release.releaser(arguments.backend)
    workspace = arguments.workspace.resolve()
    now: datetime = arguments.now or datetime.now(UTC)
    state = workspace / SCHEDULE_STATE
    try:
        season = published_season(workspace)
        if arguments.bootstrap is not None:
            bootstrap = arguments.bootstrap.read_bytes()
        elif arguments.dry_run:
            bootstrap = read_bootstrap()  # held in memory: a dry run writes nothing
        else:
            bootstrap = cached_bootstrap(state / "bootstrap.json", now, read_bootstrap)
        check_season(season, bootstrap)
        events = schedule_events(bootstrap)
        markers = started_markers(state / "started")
        settled = scored_gameweeks(bootstrap)

        def decided(played: Collection[int] = frozenset()) -> Decision:
            """This tick's decision, given the gameweeks whose every match is finished."""

            return decide(
                events,
                now,
                season,
                markers,
                settled=settled,
                played=played,
                morning_utc=arguments.morning_utc,
                lead_hours=arguments.final_lead_hours,
                run_hours=arguments.run_hours,
                window_days=arguments.lead_window_days,
            )

        def held_fixtures(gameweek: int) -> bytes:
            return Path(arguments.fixtures).read_bytes()

        ended = plan_season_end(events, now, season, markers, settled)
        tick: Decision | SeasonEnd
        if ended is not None:
            tick = ended  # every deadline has passed: the season-end capture's tick
        elif arguments.fixtures is not None:
            tick = decide_on_matches(decided, held_fixtures)
        elif arguments.bootstrap is not None:
            tick = decided()  # a held bootstrap with no fixtures beside it reads no network
        else:
            tick = decide_on_matches(decided, read_fixtures)
    except (DataError, OSError, ValueError) as error:
        print(f"Refused: {error}")
        if not arguments.dry_run:
            reason = public(str(error), workspace)
            post_once(workspace, f"refused-{now:%Y-%m-%d}", refused_alarm(now, reason), notify)
        return 2

    if isinstance(tick, SeasonEnd):
        return season_end(
            workspace,
            season,
            tick,
            now,
            dry_run=arguments.dry_run,
            runner=runner,
            notify=notify,
            clock=clock,
            peaks=peaks,
        )
    decision = tick
    print(
        f"gate at {utc_text(now)}: {season} gameweek {decision.gameweek}, deadline "
        f"{utc_text(decision.deadline)}, final run from {utc_text(decision.final_start)}"
    )
    print(f"decision: {decision.action} ({decision.reason})")
    if decision.action == "missed":
        if not arguments.dry_run:
            alarm = missed_alarm(decision, season, now, arguments.run_hours)
            post_once(workspace, f"missed-{season}-gw{decision.gameweek:02d}", alarm, notify)
        return 3
    if decision.action == "none":
        return 0
    kind = run_kind(decision.action, arguments.morning_kind)
    if arguments.dry_run:
        identity = run_id(kind, season, decision.gameweek, now)
        preview = weekly_arguments(
            kind,
            season,
            decision.gameweek,
            arguments.workers,
            identity,
            run_suffix(decision.action, now),
            "<club-news capture>" if kind == "friday" else "",
        )
        print(f"would run: {sys.executable} {' '.join(preview)}")
        if arguments.release:
            print(
                f"would release {identity} once it exits 0, with {weekly_release.__name__}, the "
                f"backend moved by its {arguments.backend}"
            )
        return 0
    settings = arguments.club_news_settings or os.environ.get(SETTINGS_VARIABLE)
    return start_run(
        workspace,
        decision,
        season,
        now,
        kind=kind,
        workers=arguments.workers,
        settings=Path(settings) if settings else None,
        runner=runner,
        acquire=acquire,
        notify=notify,
        release=chain if arguments.release else None,
        run_hours=arguments.run_hours,
        clock=clock,
        peaks=peaks,
    )


if __name__ == "__main__":
    raise SystemExit(main())

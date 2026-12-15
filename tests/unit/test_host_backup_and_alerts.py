"""The host's backup and alerts (#1294), read as text and run where they can be.

`deploy/weekly-schedule/squadopt-watch` checks the host every five minutes and tells a person
through ntfy when a check breaks; `squadopt-backup` backs the irreplaceable data up to R2 with
restic each night; `squadopt-alert` sends one alert. These tests run the watch's checks and its
decision on scratch inputs with a fixed clock, so nothing here sends an alert, reads the host or
touches a repository: when a check alerts, repeats and resolves, the backend's five-minute grace,
the 36-hour backup limit, the run's exit and the capture before a deadline. The scripts parse and
name every store the issue lists, the units start them as the issue's times say, and no file
holds a secret.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOST_FILES = ROOT / "deploy" / "weekly-schedule"
WATCH = HOST_FILES / "squadopt-watch"
BACKUP = HOST_FILES / "squadopt-backup"
ALERT = HOST_FILES / "squadopt-alert"
NOW = datetime(2026, 11, 21, 8, 30, tzinfo=UTC)
#: Three deadlines of 2026-27 as the gate caches them, its last one included.
SEASON = {
    "events": [
        {"id": 37, "deadline_time": "2027-05-23T12:30:00Z"},
        {"id": 38, "deadline_time": "2027-05-30T13:30:00Z"},
        {"id": 12, "deadline_time": "2026-11-27T18:30:00Z"},
    ]
}
LAST_DEADLINE = datetime(2027, 5, 30, 13, 30, tzinfo=UTC)
START_THE_TIMER = (
    "The weekly schedule's timer has been off for 3 hours or more, so no run can start. "
    "systemctl start weekly-schedule.timer, once nothing is being released by hand."
)
LEAVE_THE_TIMER = (
    "The weekly schedule's timer is off, and no cached deadline lies ahead: the season is over. "
    "Leave it off until the next season's gameweek 1 is published by hand and its deadline has "
    'passed, then start it: "The season\'s end" in deploy/weekly-schedule/README.md says how. '
    "This reminder comes once a week."
)
#: The newest line of the gate's measurements, for a run that failed.
FAILED_RUN = json.dumps(
    {
        "run_id": "2026-27-gw38-tuesday-20270529T0200Z",
        "exit_code": 1,
        "stage": "weekly run: league",
    }
)
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(
    BASH is None or sys.platform == "win32", reason="the host scripts run under a POSIX bash"
)


def _load() -> ModuleType:
    loader = importlib.machinery.SourceFileLoader("squadopt_watch", str(WATCH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass reads its module's globals while it is made, so the module is registered first.
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


@pytest.fixture
def watch() -> ModuleType:
    return _load()


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_a_check_alerts_once_repeats_daily_and_says_when_it_is_good_again(
    watch: ModuleType,
) -> None:
    bad = watch.Reading("disk", True, "The host's disk is 91% full.")
    state: dict[str, object] = {}
    assert [a.title for a in watch.decide([bad], state, NOW)] == ["SquadOpt disk"]
    assert watch.decide([bad], state, NOW + timedelta(hours=23)) == []
    repeated = watch.decide([bad], state, NOW + timedelta(hours=24))
    assert [(a.title, a.priority) for a in repeated] == [("SquadOpt disk", "high")]
    good = watch.Reading("disk", False, "")
    resolved = watch.decide([good], state, NOW + timedelta(hours=25))
    assert [(a.title, a.priority) for a in resolved] == [("SquadOpt disk: resolved", "default")]
    assert state["disk"] == {}
    assert watch.decide([good], state, NOW + timedelta(hours=26)) == []


def test_the_backend_alerts_only_after_five_minutes_without_ready(watch: ModuleType) -> None:
    def refused(url: str) -> int:
        raise ConnectionRefusedError

    state: dict[str, object] = {}
    reading = watch.read_backend(refused)
    assert reading.bad and "no answer" in reading.text
    assert watch.decide([reading], state, NOW) == []
    assert watch.decide([reading], state, NOW + timedelta(minutes=4)) == []
    assert len(watch.decide([reading], state, NOW + timedelta(minutes=5))) == 1
    assert not watch.read_backend(lambda url: 200).bad
    assert watch.read_backend(lambda url: 503).bad


def test_failed_notifications_retry_without_repeating_successful_checks(
    watch: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watch, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(
        watch,
        "readings",
        lambda now: [watch.Reading("disk", True, "full"), watch.Reading("backup", True, "late")],
    )
    attempts: list[str] = []
    pings: list[str] = []

    def send(alert: Any) -> bool:
        key = alert.key
        attempts.append(key)
        return key != "disk" or attempts.count("disk") > 1

    monkeypatch.setattr(watch, "send", send)
    monkeypatch.setattr(watch, "ping", pings.append)
    monkeypatch.setenv("HC_WATCH_URL", "https://health.invalid/watch")
    assert watch.main(lambda: NOW) == 1
    assert attempts == ["disk", "backup"]
    assert pings == []
    assert watch.main(lambda: NOW + timedelta(minutes=5)) == 0
    assert attempts == ["disk", "backup", "disk"]
    assert pings == ["https://health.invalid/watch"]
    assert watch.main(lambda: NOW + timedelta(minutes=10)) == 0
    assert attempts == ["disk", "backup", "disk"]


def test_a_failed_recovery_notice_is_retried_until_delivered(
    watch: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watch, "STATE", tmp_path / "state.json")
    bad = True
    monkeypatch.setattr(watch, "readings", lambda now: [watch.Reading("disk", bad, "full")])
    attempts: list[str] = []

    def send(alert: Any) -> bool:
        title = alert.title
        attempts.append(title)
        return title != "SquadOpt disk: resolved" or attempts.count(title) > 1

    monkeypatch.setattr(watch, "send", send)
    monkeypatch.setattr(watch, "ping", lambda url: None)
    assert watch.main(lambda: NOW) == 0
    bad = False
    assert watch.main(lambda: NOW + timedelta(minutes=5)) == 1
    assert watch.main(lambda: NOW + timedelta(minutes=10)) == 0
    assert watch.main(lambda: NOW + timedelta(minutes=15)) == 0
    assert attempts == ["SquadOpt disk", "SquadOpt disk: resolved", "SquadOpt disk: resolved"]


def test_notification_failure_does_not_restart_the_backend_grace_period(
    watch: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watch, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(watch, "readings", lambda now: [watch.read_backend(lambda url: 503)])
    attempts: list[str] = []

    def send(alert: Any) -> bool:
        attempts.append(alert.key)
        return len(attempts) > 1

    monkeypatch.setattr(watch, "send", send)
    monkeypatch.setattr(watch, "ping", lambda url: None)
    assert watch.main(lambda: NOW) == 0
    assert attempts == []
    assert watch.main(lambda: NOW + timedelta(minutes=5)) == 1
    assert watch.main(lambda: NOW + timedelta(minutes=6)) == 0
    assert attempts == ["backend", "backend"]


def test_a_new_failed_run_alerts_at_once_and_the_same_one_only_daily(watch: ModuleType) -> None:
    def line(run_id: str, code: int, stage: str = "") -> str:
        return json.dumps({"run_id": run_id, "exit_code": code, "stage": stage})

    first = watch.read_run([line("2026-27-gw10-friday-20261106T0830Z", 0)])
    assert not first.bad
    failed = watch.read_run(
        [line("a", 0), line("2026-27-gw11-tuesday-20261113T0200Z", 1, "weekly run: publish")]
    )
    assert failed.bad and "at stage weekly run: publish" in failed.text
    state: dict[str, object] = {}
    assert len(watch.decide([failed], state, NOW)) == 1
    assert watch.decide([failed], state, NOW + timedelta(hours=1)) == []
    second = watch.read_run([line("2026-27-gw11-tuesday-20261114T0200Z", 1, "weekly run: league")])
    assert len(watch.decide([second], state, NOW + timedelta(hours=2))) == 1
    assert len(watch.decide([second], state, NOW + timedelta(hours=26))) == 1
    assert not watch.read_run([]).bad


def test_a_failed_pre_run_hook_alerts_without_a_run_log_then_recovers(watch, monkeypatch):
    service = "failed"
    monkeypatch.setattr(
        watch.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=service),
    )
    state = {}
    assert [alert.key for alert in watch.decide([watch.read_gate()], state, NOW)] == ["gate"]
    assert watch.decide([watch.read_gate()], state, NOW + timedelta(minutes=15)) == []
    service = "inactive"
    assert [
        alert.title
        for alert in watch.decide([watch.read_gate()], state, NOW + timedelta(minutes=30))
    ] == ["SquadOpt gate: resolved"]


def test_an_unreadable_gate_state_is_not_reported_as_healthy(watch, monkeypatch):
    monkeypatch.setattr(
        watch.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=""),
    )
    assert watch.read_gate().bad


def test_the_backup_is_late_after_36_hours_and_missing_until_one_succeeds(
    watch: ModuleType, tmp_path: Path
) -> None:
    stamp = tmp_path / "last-success"
    assert watch.read_backup(stamp, NOW).bad
    stamp.write_text("2026-11-19T23:35:02Z 1a2b3c4d\n", encoding="utf-8")
    assert not watch.read_backup(stamp, NOW).bad
    late = watch.read_backup(stamp, NOW + timedelta(hours=28))
    assert late.bad and "61 hours old" in late.text


def test_no_capture_since_the_last_deadline_alerts_three_hours_before_the_next(
    watch: ModuleType, tmp_path: Path
) -> None:
    bootstrap = {
        "events": [
            {"id": 10, "deadline_time": "2026-11-06T18:30:00Z"},
            {"id": 11, "deadline_time": "2026-11-21T11:00:00Z"},
        ]
    }
    early = datetime(2026, 11, 21, 7, 59, tzinfo=UTC)
    assert not watch.read_capture(bootstrap, None, early).bad
    stale = datetime(2026, 11, 6, 17, 0, tzinfo=UTC)
    missing = watch.read_capture(bootstrap, stale, NOW)
    assert missing.bad and missing.identity == "2026-11-21T11:00:00Z"
    taken = datetime(2026, 11, 21, 3, 0, tzinfo=UTC)
    assert not watch.read_capture(bootstrap, taken, NOW).bad
    assert watch.read_capture(bootstrap, None, NOW).bad
    snapshots = tmp_path / "snapshots"
    for name, moment in (
        ("fpl-live-20261113T020037Z-aaaaaaaaaaaa", "2026-11-13T02:00:37Z"),
        ("fpl-live-20261121T030012Z-bbbbbbbbbbbb", "2026-11-21T03:00:12Z"),
    ):
        (snapshots / name).mkdir(parents=True)
        metadata = {"captured_at_utc": moment}
        (snapshots / name / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    assert watch.newest_capture(snapshots) == datetime(2026, 11, 21, 3, 0, 12, tzinfo=UTC)


def test_the_timer_and_the_disk_use_their_limits(watch: ModuleType) -> None:
    state: dict[str, object] = {}
    off = watch.read_timer(False)
    assert watch.decide([off], state, NOW) == []
    assert watch.decide([off], state, NOW + timedelta(hours=2, minutes=59)) == []
    assert len(watch.decide([off], state, NOW + timedelta(hours=3))) == 1
    assert len(watch.decide([off], state, NOW + timedelta(hours=27))) == 1
    assert not watch.read_timer(True).bad
    assert watch.read_disk(lambda path: (100, 80, 20)).bad is False
    assert watch.read_disk(lambda path: (100, 81, 19)).bad is True


def _alerts_over(
    watch: ModuleType,
    check: Callable[..., Any],
    bootstrap: dict[str, Any],
    start: datetime,
    days: int,
) -> list[tuple[timedelta, str, str]]:
    """Each alert of one check over every five-minute pass of `days` from `start`."""

    state: dict[str, object] = {}
    sent = []
    for step in range(days * 24 * 12 + 1):
        now = start + timedelta(minutes=5 * step)
        reading = check(off_season=watch.between_seasons(bootstrap, now))
        for alert in watch.decide([reading], state, now):
            sent.append((now - start, alert.priority, alert.text))
    return sent


def test_a_timer_that_is_off_while_a_deadline_lies_ahead_alerts_high_and_daily(
    watch: ModuleType,
) -> None:
    sent = _alerts_over(watch, partial(watch.read_timer, False), SEASON, NOW, 3)
    assert [(after, priority) for after, priority, _ in sent] == [
        (timedelta(days=day, hours=3), "high") for day in range(3)
    ]
    assert {text for _, _, text in sent} == {START_THE_TIMER}


def test_between_seasons_the_timer_s_alert_says_when_to_start_it_and_comes_weekly(
    watch: ModuleType,
) -> None:
    sent = _alerts_over(watch, partial(watch.read_timer, False), SEASON, LAST_DEADLINE, 22)
    assert [(after, priority) for after, priority, _ in sent] == [
        (timedelta(days=day, hours=3), "default") for day in (0, 7, 14, 21)
    ]
    assert {text for _, _, text in sent} == {LEAVE_THE_TIMER}
    assert not watch.read_timer(True, off_season=True).bad


def test_a_run_that_failed_before_the_last_deadline_alerts_weekly_once_it_has_passed(
    watch: ModuleType,
) -> None:
    failed = LAST_DEADLINE - timedelta(hours=20)
    sent = _alerts_over(watch, partial(watch.read_run, [FAILED_RUN]), SEASON, failed, 15)
    # The deadline passing sends nothing by itself: the week counts from the alert before it.
    assert [(after, priority) for after, priority, _ in sent] == [
        (timedelta(days=0), "high"),
        (timedelta(days=7), "default"),
        (timedelta(days=14), "default"),
    ]
    assert len({text for _, _, text in sent}) == 1


def test_the_timer_s_alert_changes_at_once_at_either_end_of_a_season(watch: ModuleType) -> None:
    state: dict[str, object] = {}

    def alerts(bootstrap: dict[str, Any], now: datetime) -> list[tuple[str, str]]:
        off = watch.read_timer(False, off_season=watch.between_seasons(bootstrap, now))
        return [(alert.priority, alert.text) for alert in watch.decide([off], state, now)]

    # Off since the day before the last deadline, so at that deadline the advice turns round.
    assert alerts(SEASON, LAST_DEADLINE - timedelta(hours=20)) == []
    assert alerts(SEASON, LAST_DEADLINE - timedelta(seconds=1)) == [("high", START_THE_TIMER)]
    assert alerts(SEASON, LAST_DEADLINE) == [("default", LEAVE_THE_TIMER)]
    assert alerts(SEASON, LAST_DEADLINE + timedelta(hours=25)) == []
    # The next season's first deadline reaches the cache, and the timer is missed again.
    following = {"events": [{"id": 1, "deadline_time": "2027-08-13T17:30:00Z"}]}
    opened = LAST_DEADLINE + timedelta(hours=25, minutes=5)
    assert alerts(following, opened) == [("high", START_THE_TIMER)]


def test_the_watch_reads_the_run_and_the_timer_with_the_gate_s_cached_deadlines(
    watch: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache, measurements = tmp_path / "bootstrap.json", tmp_path / "measurements.jsonl"
    measurements.write_text(FAILED_RUN + "\n", encoding="utf-8")
    for name, value in (
        ("BOOTSTRAP", cache),
        ("MEASUREMENTS", measurements),
        ("BACKUP_STAMP", tmp_path / "none"),
        ("SNAPSHOTS", tmp_path / "none"),
        ("fetch_status", lambda url: 200),
        ("timer_active", lambda: False),
        ("read_gate", lambda: watch.Reading("gate", False, "")),
    ):
        monkeypatch.setattr(watch, name, value)

    def both(now: datetime) -> tuple[str, set[tuple[timedelta, str]]]:
        """What the timer's alert says, and how it and the failed run's alert come."""

        read = {reading.key: reading for reading in watch.readings(now)}
        run, timer = read["run"], read["timer"]
        assert run.bad and timer.bad
        return timer.text, {(run.repeat, run.priority), (timer.repeat, timer.priority)}

    daily, weekly = (timedelta(days=1), "high"), (timedelta(days=7), "default")
    # With no deadlines to read, both alert as they do while a deadline lies ahead.
    assert both(LAST_DEADLINE) == (START_THE_TIMER, {daily})
    cache.write_text(json.dumps(SEASON), encoding="utf-8")
    assert both(LAST_DEADLINE - timedelta(minutes=5)) == (START_THE_TIMER, {daily})
    assert both(LAST_DEADLINE) == (LEAVE_THE_TIMER, {weekly})


UNREADABLE = [
    {},
    {"events": []},
    {"events": None},
    {"events": [{}]},
    {"events": [{"deadline_time": "bad"}]},
]


@pytest.mark.parametrize("bootstrap", UNREADABLE)
def test_unavailable_deadlines_do_not_report_capture_health(
    watch: ModuleType, bootstrap: dict[str, Any]
) -> None:
    reading = watch.read_capture(bootstrap, NOW, NOW)
    assert reading.bad
    assert reading.identity == "deadline_source_unavailable"
    assert "cannot be checked" in reading.text


@pytest.mark.parametrize("bootstrap", UNREADABLE)
def test_unavailable_deadlines_are_not_taken_for_the_time_between_seasons(
    watch: ModuleType, bootstrap: dict[str, Any]
) -> None:
    off = _alerts_over(watch, partial(watch.read_timer, False), bootstrap, NOW, 1)
    assert off == [(timedelta(hours=3), "high", START_THE_TIMER)]
    failed = _alerts_over(watch, partial(watch.read_run, [FAILED_RUN]), bootstrap, NOW, 2)
    assert [(after, priority) for after, priority, _ in failed] == [
        (timedelta(days=day), "high") for day in range(3)
    ]


def test_a_finished_season_is_distinct_from_unavailable_deadlines(watch: ModuleType) -> None:
    bootstrap = {"events": [{"deadline_time": "2026-11-06T18:30:00Z"}]}
    assert not watch.read_capture(bootstrap, None, NOW).bad


def test_the_watch_reads_every_check_the_issue_lists(watch: ModuleType) -> None:
    keys = {
        "backend": "/ready",
        "disk": "80 %",
        "backup": "36 hours",
        "run": "non-zero exit",
        "timer": "3 hours",
        "capture": "3 hours away",
    }
    doc = watch.__doc__ or ""
    for key, words in keys.items():
        assert f"``{key}``" in doc and words in doc, key
    source = _text(WATCH)
    for key in keys:
        assert f'"{key}"' in source, key


@needs_bash
@pytest.mark.parametrize("script", [BACKUP, ALERT], ids=lambda path: path.name)
def test_both_scripts_parse(script: Path) -> None:
    parsed = subprocess.run([BASH or "bash", "-n", str(script)], capture_output=True, text=True)
    assert parsed.returncode == 0, parsed.stderr
    assert _text(script).splitlines()[0] == "#!/usr/bin/env bash"


def test_the_backup_covers_every_store_the_issue_names_and_keeps_a_stamp() -> None:
    text = _text(BACKUP)
    for store in (
        "data/snapshots",
        "data/handoffs",
        "data/ledger",
        "data/advice_records",
        "data/member_baselines",
        "data/entries",
        "data/runtime",
        "data/logs",
        "artifacts",
        "/releases",
        "/store",
    ):
        assert store in text, store
    assert "--keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune" in text
    assert "--read-data-subset=20%" in text
    assert "ping /fail" in text and 'ping ""' in text
    assert "/var/lib/squadopt/backup/last-success" in text
    assert "/var/lib/squadopt/backup/last-success" in _text(WATCH)


@needs_bash
@pytest.mark.parametrize("baseline", ["absent", "present", "symlink"])
@pytest.mark.parametrize("history", ["absent", "present", "symlink", "uninitialized"])
def test_backup_includes_a_landed_baseline_store_and_refuses_a_link(
    tmp_path: Path, baseline: str, history: str
) -> None:
    weekly, backend = tmp_path / "weekly", tmp_path / "backend"
    for relative in (
        "data/snapshots",
        "data/handoffs",
        "data/ledger",
        "data/advice_records",
        "data/entries",
        "data/runtime",
        "data/logs",
        "artifacts",
    ):
        (weekly / relative).mkdir(parents=True)
    for relative in ("releases", "store"):
        (backend / relative).mkdir(parents=True)
    store = weekly / "data/member_baselines"
    if baseline == "present":
        store.mkdir()
    elif baseline == "symlink":
        outside = tmp_path / "outside"
        outside.mkdir()
        store.symlink_to(outside, target_is_directory=True)
    history_root = tmp_path / "requested-history"
    if history in ("present", "uninitialized"):
        history_root.mkdir()
        if history == "present":
            (history_root / ".snapshot.lock").touch()
    elif history == "symlink":
        history_root.symlink_to(backend, target_is_directory=True)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    scripts = {
        "id": "#!/bin/sh\nprintf '0\\n'\n",
        "python3": f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n',
        "restic": (
            "#!/usr/bin/env python3\nimport json, os, sys, fcntl\n"
            "history = os.environ['SQUADOPT_REQUESTED_HISTORY_ROOT']\n"
            "if sys.argv[1] == 'backup' and os.path.isdir(history):\n"
            "    with open(history + '/.snapshot.lock', 'r+') as lock:\n"
            "        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "        except BlockingIOError: pass\n"
            "        else: sys.exit(17)\n"
            "with open(os.environ['BACKUP_CALLS'], 'a') as out:\n"
            "    out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if sys.argv[1] == 'backup': print(json.dumps({'snapshot_id': 'synthetic'}))\n"
        ),
    }
    for name, source in scripts.items():
        path = binaries / name
        path.write_text(source, encoding="utf-8")
        path.chmod(0o755)
    password = tmp_path / "synthetic-password"
    password.write_text("test only", encoding="utf-8")
    calls = tmp_path / "calls.jsonl"
    environment = {
        "PATH": f"{binaries}:/usr/bin:/bin",
        "SQUADOPT_WEEKLY": str(weekly),
        "SQUADOPT_BACKEND_BASE": str(backend),
        "SQUADOPT_BACKUP_STAMP": str(tmp_path / "stamp"),
        "SQUADOPT_ALERT": "/bin/true",
        "RESTIC_PASSWORD_FILE": str(password),
        "RESTIC_REPOSITORY": "synthetic",
        "AWS_ACCESS_KEY_ID": "synthetic",
        "AWS_SECRET_ACCESS_KEY": "synthetic",
        "BACKUP_CALLS": str(calls),
        "SQUADOPT_REQUESTED_HISTORY_ROOT": str(history_root),
    }
    result = subprocess.run(
        [BASH or "bash", str(BACKUP)], env=environment, capture_output=True, text=True, timeout=15
    )
    if baseline == "symlink" or history in ("symlink", "uninitialized"):
        assert result.returncode == 1
        assert not calls.exists()
        assert not (tmp_path / "stamp").exists()
    else:
        assert result.returncode == 0, result.stderr
        commands = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
        backup = next(arguments for arguments in commands if arguments[0] == "backup")
        assert (str(store) in backup) is (baseline == "present")
        assert (str(history_root) in backup) is (history == "present")
        assert (tmp_path / "stamp").is_file()


@needs_bash
def test_an_alert_with_no_topic_or_a_bad_priority_is_refused(tmp_path: Path) -> None:
    environment = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    bad = subprocess.run(
        [BASH or "bash", str(ALERT), "loud", "t", "x"],
        capture_output=True,
        text=True,
        env=environment,
    )
    assert bad.returncode == 2 and "priority loud" in bad.stderr
    none = subprocess.run(
        [BASH or "bash", str(ALERT), "high", "t", "x"],
        capture_output=True,
        text=True,
        env=environment,
    )
    assert none.returncode == 2 and "no NTFY_TOPIC" in none.stderr


def _directives(path: Path) -> list[tuple[str, str]]:
    lines = [line for line in _text(path).splitlines() if "=" in line and not line.startswith("#")]
    return [tuple(part.strip() for part in line.split("=", 1)) for line in lines]  # type: ignore[misc]


def test_the_units_start_the_two_commands_at_their_times() -> None:
    backup = _directives(HOST_FILES / "squadopt-backup.service")
    assert ("ExecStart", "/usr/local/sbin/squadopt-backup") in backup
    assert ("EnvironmentFile", "/etc/squadopt/backup.env") in backup
    assert ("EnvironmentFile", "-/etc/squadopt/alert.env") in backup
    assert ("Environment", "RESTIC_CACHE_DIR=/var/cache/squadopt-restic") in backup
    assert ("OnCalendar", "*-*-* 23:30:00 UTC") in _directives(HOST_FILES / "squadopt-backup.timer")
    watch = _directives(HOST_FILES / "squadopt-watch.service")
    assert ("ExecStart", "/usr/local/sbin/squadopt-watch") in watch
    assert ("EnvironmentFile", "-/etc/squadopt/alert.env") in watch
    assert ("OnCalendar", "*:0/5") in _directives(HOST_FILES / "squadopt-watch.timer")


@pytest.mark.parametrize(
    "path",
    [WATCH, BACKUP, ALERT, HOST_FILES / "alert.example.env", HOST_FILES / "backup.example.env"],
    ids=lambda path: path.name,
)
def test_no_file_holds_a_secret(path: Path) -> None:
    text = _text(path)
    assert "-----BEGIN" not in text
    for name, value in re.findall(r"^([A-Z_]+)=(.*)$", text, flags=re.MULTILINE):
        if any(word in name for word in ("KEY", "TOKEN", "SECRET", "PASSWORD", "TOPIC", "HC_")):
            assert value.startswith("<") or value.startswith("/etc/"), (name, value)
    assert not {chr(0x2013), chr(0x2014)} & set(text), path

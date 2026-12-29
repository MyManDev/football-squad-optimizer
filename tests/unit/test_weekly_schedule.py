"""`squadopt.platform.weekly_schedule` decides on a schedule whether a weekly run starts (#1243).

The decision table, the missed window, the refusals, the markers and the suffixes of the
PowerShell gate's tests (#1244), run on the Python gate with no PowerShell. `main` runs on a
synthetic workspace and bootstrap with a fake runner, a fake club-news entry and a fake release,
so nothing here reads the network, runs git, starts a weekly run or releases one. The systemd
units that tick the gate on a Linux host (`deploy/weekly-schedule/`) are read as text.
"""

from __future__ import annotations

import inspect
import json
import subprocess
import sys
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from tests.unit.test_application_fixtures_view import capture as fixtures_capture

from squadopt.application.site import build_site
from squadopt.data.errors import DataSourceError
from squadopt.platform import weekly_operations, weekly_release
from squadopt.platform import weekly_schedule as gate
from squadopt.platform.weekly_journal import WeeklyRun, WeeklyStageResult
from squadopt.platform.weekly_publish import WEEKLY_RUNS, PublishNames

DEADLINES = {9: "2026-10-31T11:00:00Z", 10: "2026-11-06T18:30:00Z"}
#: A run's peaks as the host reads them: 5.3 GiB for the whole unit, no swap, 1.2 GiB at most
#: in one process.
PEAKS = gate.MemoryPeaks(unit=5_690_000_000, swap=0, largest=1_288_490_189)
MEMORY = "peak memory 5.3 GiB and 0 MiB of swap for the whole run, 1.2 GiB in its largest process"
HOST_FILES = Path(__file__).resolve().parents[2] / "deploy" / "weekly-schedule"


@pytest.fixture(autouse=True)
def isolated_club_news_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Synthetic schedule tests must not inherit the operator's private model settings."""

    monkeypatch.delenv(gate.SETTINGS_VARIABLE, raising=False)


def _bootstrap(deadlines: dict[int, str], settled: Collection[int] = ()) -> bytes:
    # The bootstrap's shape, with fields the gate does not read beside the ones it does.
    events = [
        {
            "id": week,
            "deadline_time": deadline,
            "finished": week in settled,
            "data_checked": week in settled,
        }
        for week, deadline in sorted(deadlines.items(), reverse=True)
    ]
    return json.dumps({"events": events, "teams": []}).encode()


def _decide(now: str, markers: list[str], lead: float = 4.0) -> list[str]:
    events = gate.schedule_events(_bootstrap(DEADLINES))
    decision = gate.decide(events, datetime.fromisoformat(now), "2026-27", markers, lead_hours=lead)
    return [decision.action, str(decision.gameweek), decision.marker, decision.reason]


MORNING_30, MORNING_31, FINAL_9 = "morning-2026-10-30", "morning-2026-10-31", "final-2026-27-gw09"


@pytest.mark.parametrize(
    "now,markers,expected,reason",
    [
        ("2026-10-30T01:59Z", [], "none 9", "today's morning run starts at 2026-10-30T02:00Z"),
        ("2026-10-30T02:00Z", [], f"morning 9 {MORNING_30}", "today's morning run for gameweek 9"),
        ("2026-10-30T09:00Z", [MORNING_30], "none 9", "today's morning run has already started"),
        (
            "2026-10-30T09:00Z",
            ["morning-2026-10-29"],
            f"morning 9 {MORNING_30}",
            "today's morning run for gameweek 9",
        ),
        ("2026-10-31T02:00Z", [], f"morning 9 {MORNING_31}", "today's morning run for gameweek 9"),
        (
            "2026-10-31T04:00Z",
            [],
            "none 9",
            "the final run starts at 2026-10-31T07:00Z, before a morning run could finish",
        ),
        ("2026-10-31T07:00Z", [MORNING_31], f"final 9 {FINAL_9}", "the final run for gameweek 9"),
        (
            "2026-10-31T07:15Z",
            [MORNING_31, FINAL_9],
            "none 9",
            "the final run for gameweek 9 has already started",
        ),
        (
            "2026-10-31T11:00:01Z",
            [MORNING_31, FINAL_9],
            "none 10",
            "today's morning run has already started",
        ),
        (
            "2026-11-01T02:00Z",
            [MORNING_31, FINAL_9],
            "none 10",
            "gameweek 9 is not over yet; morning runs for gameweek 10 wait for it",
        ),
    ],
)
def test_the_gate_chooses_one_run_per_morning_and_one_final_run_per_gameweek(
    now: str, markers: list[str], expected: str, reason: str
) -> None:
    action, gameweek, marker, said = _decide(now, markers)
    assert (" ".join((action, gameweek, marker)).strip(), said) == (expected, reason)


#: The real fixture gap of 2026-27: GW5 closed on Friday 18 September, GW6 on Saturday 10
#: October, 22 days later.
GAP = {5: "2026-09-18T17:30:00Z", 6: "2026-10-10T10:00:00Z", 7: "2026-10-17T10:00:00Z"}
SETTLED_5, MORNING_18 = "settled-2026-27-gw05", "morning-2026-09-18"
IN_GAP = "a fixture gap: gameweek 6's deadline is more than 9 days away; gameweek 5's settled view"
RESUME = "morning runs resume at 2026-10-02T02:00Z"


@pytest.mark.parametrize(
    "now,settled,markers,expected,reason",
    [
        (
            "2026-09-18T02:00Z",
            False,
            [],
            f"morning 5 {MORNING_18}",
            "today's morning run for gameweek 5",
        ),
        (
            "2026-09-19T02:00Z",
            False,
            [MORNING_18],
            "none 6",
            f"{IN_GAP} waits for it to settle, and {RESUME}",
        ),
        (
            "2026-09-22T02:00Z",
            False,
            [MORNING_18],
            "none 6",
            f"{IN_GAP} waits for it to settle, and {RESUME}",
        ),
        (
            "2026-09-22T09:00Z",
            True,
            [MORNING_18],
            f"morning 6 {SETTLED_5}",
            "the settled view of gameweek 5, once in the fixture gap before gameweek 6",
        ),
        (
            "2026-09-22T09:15Z",
            True,
            [MORNING_18, SETTLED_5],
            "none 6",
            f"{IN_GAP} has already started, and {RESUME}",
        ),
        # Judged at the morning time: at 23:59 the deadline is 8.4 days away, at 02:00 9.3.
        (
            "2026-10-01T23:59Z",
            True,
            [SETTLED_5],
            "none 6",
            f"{IN_GAP} has already started, and {RESUME}",
        ),
        (
            "2026-10-02T02:00Z",
            True,
            [SETTLED_5],
            "morning 6 morning-2026-10-02",
            "today's morning run for gameweek 6",
        ),
        # Inside the window a morning still waits for the gameweek before to settle.
        (
            "2026-10-03T02:00Z",
            False,
            [],
            "none 6",
            "gameweek 5 is not over yet; morning runs for gameweek 6 wait for it",
        ),
        (
            "2026-10-03T02:00Z",
            True,
            [],
            "morning 6 morning-2026-10-03",
            "today's morning run for gameweek 6",
        ),
        (
            "2026-10-10T06:00Z",
            True,
            [SETTLED_5],
            "final 6 final-2026-27-gw06",
            "the final run for gameweek 6",
        ),
    ],
)
def test_inside_a_fixture_gap_the_settled_view_is_published_once_and_mornings_wait(
    now: str, settled: bool, markers: list[str], expected: str, reason: str
) -> None:
    events = gate.schedule_events(_bootstrap(GAP))
    decision = gate.decide(
        events, datetime.fromisoformat(now), "2026-27", markers, settled={5} if settled else set()
    )
    assert gate.LEAD_WINDOW_DAYS == 9
    assert (
        " ".join((decision.action, str(decision.gameweek), decision.marker)).strip(),
        decision.reason,
    ) == (expected, reason)


def test_the_settled_view_of_a_gap_waits_for_the_check_and_a_morning_in_the_window_does_not() -> (
    None
):
    """GW5's matches are all finished and its event is not checked yet.

    The settled view is the only run of the gap, so what it publishes about GW5 waits for
    the check; a morning run inside the window is followed by the next morning's.
    """

    events = gate.schedule_events(_bootstrap(GAP))
    in_gap = gate.decide(
        events, datetime.fromisoformat("2026-09-22T02:00Z"), "2026-27", [MORNING_18], played={5}
    )
    assert (in_gap.action, in_gap.reason) == (
        "none",
        f"{IN_GAP} waits for it to settle, and {RESUME}",
    )
    in_window = gate.decide(
        events, datetime.fromisoformat("2026-10-03T02:00Z"), "2026-27", [], played={5}
    )
    assert (in_window.action, in_window.marker, in_window.unfinished) == (
        "morning",
        "morning-2026-10-03",
        None,
    )


def test_every_tick_across_the_gw5_to_gw6_gap_starts_one_settled_view_and_then_the_week() -> None:
    """Every 15 minutes from GW5's deadline to GW6's, with GW5 settled on 22 September."""

    events = gate.schedule_events(_bootstrap(GAP))
    settled_at = datetime.fromisoformat("2026-09-22T08:00:00Z")
    now, end = datetime.fromisoformat("2026-09-18T17:45:00Z"), datetime.fromisoformat(GAP[6])
    markers: list[str] = []
    started: list[str] = []
    while now < end:
        decision = gate.decide(
            events, now, "2026-27", markers, settled={5} if now >= settled_at else set()
        )
        if decision.action in {"morning", "final"}:
            markers.append(decision.marker)
            started.append(f"{gate.utc_text(now)} {decision.marker}")
        now += timedelta(minutes=15)
    mornings = [f"2026-10-{day:02d}T02:00Z morning-2026-10-{day:02d}" for day in range(2, 11)]
    assert started == [
        f"2026-09-22T08:00Z {SETTLED_5}",
        *mornings,
        "2026-10-10T06:00Z final-2026-27-gw06",
    ]


def test_a_gap_before_the_first_gameweek_waits_and_the_window_is_an_option() -> None:
    events = gate.schedule_events(_bootstrap({1: "2026-08-21T17:30:00Z"}))
    decision = gate.decide(events, datetime.fromisoformat("2026-08-01T02:00:00Z"), "2026-27", [])
    assert (decision.action, decision.reason) == (
        "none",
        "a fixture gap: gameweek 1's deadline is more than 9 days away; morning runs resume at "
        "2026-08-13T02:00Z",
    )
    events = gate.schedule_events(_bootstrap(GAP))
    wide = gate.decide(
        events,
        datetime.fromisoformat("2026-09-25T02:00:00Z"),
        "2026-27",
        [],
        settled={5},
        window_days=22,
    )
    assert (wide.action, wide.marker) == ("morning", "morning-2026-09-25")
    assert gate.build_parser().parse_args([]).lead_window_days == gate.LEAD_WINDOW_DAYS
    with pytest.raises(gate.ScheduleError) as refused:
        gate.decide(events, datetime.fromisoformat(GAP[5]), "2026-27", [], window_days=0)
    assert str(refused.value) == "--lead-window-days must be above 0, not 0."


def test_a_final_window_the_gate_missed_is_reported_not_started() -> None:
    assert _decide("2026-10-31T07:31:00Z", []) == [
        "missed",
        "9",
        "",
        "the final run for gameweek 9 did not start: the deadline is 209 min away and a run "
        "takes about 3.5 h",
    ]


def test_a_lead_shorter_than_a_run_and_a_season_with_no_deadline_ahead_refuse() -> None:
    with pytest.raises(gate.ScheduleError) as short:
        _decide("2026-10-30T02:00:00Z", [], lead=3)
    assert str(short.value) == (
        "A final run 3 h before the deadline cannot be live before it: a run takes about 3.5 h."
    )
    events = gate.schedule_events(_bootstrap({38: "2027-05-23T15:00:00Z"}))
    with pytest.raises(gate.ScheduleError) as over:
        gate.decide(events, datetime.fromisoformat("2027-06-01T00:00:00Z"), "2026-27", [])
    assert (
        str(over.value) == "No gameweek deadline lies ahead of 2027-06-01T00:00Z in the bootstrap."
    )


@pytest.mark.parametrize("morning", ["2:00", "24:00", "02:60", "0200"])
def test_the_morning_time_must_be_hh_mm(morning: str) -> None:
    with pytest.raises(gate.ScheduleError) as refused:
        gate.morning_start(datetime.fromisoformat("2026-10-30T00:00:00Z"), morning)
    assert str(refused.value) == f"--morning-utc must be HH:MM in UTC, not '{morning}'."


def test_events_are_read_in_gameweek_order_with_utc_deadlines() -> None:
    events = gate.schedule_events(_bootstrap(DEADLINES))
    assert [(week, gate.utc_text(deadline)) for week, deadline in events] == [
        (9, "2026-10-31T11:00Z"),
        (10, "2026-11-06T18:30Z"),
    ]
    assert all(deadline.utcoffset() is not None for _, deadline in events)


def test_the_markers_are_the_runs_already_started(tmp_path: Path) -> None:
    started = tmp_path / "started"
    assert gate.started_markers(started) == frozenset()
    started.mkdir()
    for name in ("morning-2026-10-30.json", "final-2026-27-gw09.json", "notes.txt"):
        (started / name).write_text("{}", encoding="utf-8")
    assert gate.started_markers(started) == {"final-2026-27-gw09", "morning-2026-10-30"}


def test_each_run_gets_its_own_suffix_that_the_publisher_accepts() -> None:
    assert (gate.run_kind("final", "tuesday"), gate.run_kind("morning", "tuesday")) == (
        "friday",
        "tuesday",
    )
    suffixes = [
        gate.run_suffix("final", datetime.fromisoformat("2026-10-31T07:00:00Z")),
        gate.run_suffix("morning", datetime.fromisoformat("2026-10-31T02:00:00Z")),
    ]
    assert suffixes == ["final-20261031T0700", "morning-20261031T0200"]
    assert {PublishNames("2026-27", 9, "decision", suffix).branch for suffix in suffixes} == {
        "feature/gw09-decision-site-final-20261031T0700",
        "feature/gw09-decision-site-morning-20261031T0200",
    }


def test_the_weekly_arguments_are_weekly_run_s_and_friday_refuses_the_fixture() -> None:
    assert " ".join(gate.weekly_arguments("friday", "2026-27", 7, 15, "rid", "s", "news")) == (
        "-m squadopt.platform.weekly_operations --season 2026-27 --gameweek 7 "
        "--league-list config/leagues.json --workers 15 --projection component-only "
        "--rotation --rotation-capture news --record-advice --publish "
        "--publish-suffix s --run-id rid"
    )
    # A morning run takes no manager's word: no --rotation, so no example fixture either.
    assert " ".join(gate.weekly_arguments("tuesday", "2026-27", 7, 4, "rid", "s")) == (
        "-m squadopt.platform.weekly_operations --season 2026-27 --gameweek 7 "
        "--league-list config/leagues.json --workers 4 --projection component-only "
        "--record-advice --publish --publish-suffix s --run-id rid"
    )
    with pytest.raises(gate.ScheduleError, match="requires a real club-news capture"):
        gate.weekly_arguments("friday", "2026-27", 7, 15, "rid", "s")
    # A final run whose club news failed says so, and takes no word, as a morning run takes none.
    assert gate.weekly_arguments(
        "friday", "2026-27", 7, 4, "rid", "s", without_club_news=True
    ) == gate.weekly_arguments("tuesday", "2026-27", 7, 4, "rid", "s")


class _Host:
    """The runner, the club-news entry and the #1093 comments, recorded: nothing runs.

    The clock stands still but for the checkout's pull, which takes `minutes`: a run reads
    its start before the pull, and every reading after it is `minutes` later.
    """

    def __init__(
        self,
        news_exit: int = 0,
        weekly_exit: int = 0,
        *,
        config_exit: int = 0,
        pull_exit: int = 0,
        release_exit: int = 7,
        minutes: float = 104,
        journal: bool = False,
    ) -> None:
        self.commands: list[list[str]] = []
        self.news: list[list[str]] = []
        self.released: list[str] = []
        self.posted: list[str] = []
        self.news_exit = news_exit
        self.weekly_exit = weekly_exit
        self.config_exit = config_exit
        self.pull_exit = pull_exit
        self.release_exit = release_exit
        self.journal = journal
        self.minutes = minutes
        self.at = 0.0

    def pull(self) -> int:
        self.at += self.minutes * 60
        return self.pull_exit

    def runner(self, arguments: Sequence[str], cwd: Path, log: Path) -> int:
        self.commands.append(list(arguments))
        if "squadopt.platform.weekly_operations" not in arguments:
            return self.pull()
        if self.journal:
            _failed_journal(cwd, arguments[arguments.index("--run-id") + 1])
        return self.weekly_exit

    def notify(self, workspace: Path, text: str) -> None:
        self.posted.append(text)

    def clock(self) -> float:
        return self.at

    def peaks(self) -> gate.MemoryPeaks:
        return PEAKS

    def release(self, workspace: Path, run_id: str) -> int:
        self.released.append(run_id)
        return self.release_exit

    def acquire(self, arguments: list[str]) -> int:
        self.news.append(arguments)
        print("Capture       club-news-held")
        return self.config_exit if "--check-config" in arguments else self.news_exit


def _workspace(tmp_path: Path) -> Path:
    published = tmp_path / "web" / "public" / "data"
    published.mkdir(parents=True)
    (published / "fixtures.json").write_text(
        json.dumps({"contract_version": "fixtures_v1", "payload": {"season": "2026-27"}}),
        encoding="utf-8",
    )
    (tmp_path / "bootstrap.json").write_bytes(_bootstrap(DEADLINES))
    return tmp_path


def _main(workspace: Path, now: str, host: _Host, *extra: str) -> int:
    arguments = ["--workspace", str(workspace), "--bootstrap", str(workspace / "bootstrap.json")]
    return gate.main(
        [*arguments, "--now", now, *extra],
        runner=host.runner,
        acquire=host.acquire,
        read_bootstrap=lambda: pytest.fail("the network was read"),
        release=host.release,
        notify=host.notify,
        clock=host.clock,
        peaks=host.peaks,
    )


def _failed_journal(workspace: Path, run_id: str) -> None:
    """What a weekly command leaves when its league stage fails: a journal that says so."""

    run = WeeklyRun(workspace / WEEKLY_RUNS, run_id, {"request": {}}, ["capture", "league"])
    captured = workspace / "captured.txt"
    captured.write_text("capture", encoding="utf-8")

    def fails() -> WeeklyStageResult:
        raise RuntimeError("the solver stopped")

    with run.hold():
        run.stage("capture", inputs=[], operation=lambda: WeeklyStageResult((captured,)))
        with pytest.raises(RuntimeError):
            run.stage("league", inputs=[], operation=fails)


def test_a_dry_run_prints_the_run_it_would_start_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host = _Host()
    assert _main(_workspace(tmp_path), "2026-10-31T07:05:00Z", host, "--dry-run") == 0
    gate_line, decision, would = capsys.readouterr().out.splitlines()
    assert gate_line == (
        "gate at 2026-10-31T07:05Z: 2026-27 gameweek 9, deadline 2026-10-31T11:00Z, "
        "final run from 2026-10-31T07:00Z"
    )
    assert decision == "decision: final (the final run for gameweek 9)"
    assert would.startswith("would run: ")
    assert would.endswith(
        "--rotation-capture <club-news capture> --record-advice --publish "
        "--publish-suffix final-20261031T0705 --run-id 2026-27-gw09-friday-20261031T0705Z"
    )
    assert (host.commands, host.news) == ([], [])
    assert not (tmp_path / "data").exists()


def test_a_dry_run_of_a_morning_run_shows_a_command_with_no_manager_s_word(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host = _Host()
    assert _main(_workspace(tmp_path), "2026-10-30T02:00:00Z", host, "--dry-run") == 0
    would = capsys.readouterr().out.splitlines()[-1]
    assert would.endswith(
        "--workers 15 --projection component-only --record-advice --publish "
        "--publish-suffix morning-20261030T0200 --run-id 2026-27-gw09-tuesday-20261030T0200Z"
    )
    assert "--rotation" not in would
    assert (host.commands, host.news) == ([], [])


def test_a_dry_run_exits_three_for_a_missed_window_and_two_for_a_short_lead(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    assert _main(workspace, "2026-10-31T08:00:00Z", _Host(), "--dry-run") == 3
    assert "decision: missed (the final run for gameweek 9 did not start" in capsys.readouterr().out
    assert not (tmp_path / "data").exists()
    host = _Host()
    assert _main(workspace, "2026-10-30T02:00:00Z", host, "--final-lead-hours", "3") == 2
    assert capsys.readouterr().out.strip() == (
        "Refused: A final run 3 h before the deadline cannot be live before it: "
        "a run takes about 3.5 h."
    )
    # A refusal writes nothing but the marker of its one alarm that day.
    alarms = workspace / gate.SCHEDULE_STATE / "alarms"
    assert [path.name for path in (tmp_path / "data").rglob("*") if path.is_file()] == [
        "refused-2026-10-30.json"
    ]
    assert alarms.is_dir() and len(host.posted) == 1


def test_a_start_leaves_its_marker_acquires_news_and_runs_the_weekly_command_once(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    for capture in ("fpl-live-20261030", "fpl-live-20261031"):
        (workspace / "data" / "snapshots" / capture).mkdir(parents=True)
    host = _Host()
    assert _main(workspace, "2026-10-31T07:05:00Z", host) == 0

    marker = workspace / gate.SCHEDULE_STATE / "started" / "final-2026-27-gw09.json"
    assert json.loads(marker.read_text(encoding="utf-8")) == {
        "action": "final",
        "gameweek": 9,
        "deadline_utc": "2026-10-31T11:00Z",
        "kind": "friday",
        "suffix": "final-20261031T0705",
        "started_at_utc": "2026-10-31T07:05Z",
    }
    assert host.news[0] == ["--check-config"]
    assert host.news[1][:2] == ["--roster-snapshot", "fpl-live-20261031"]
    pull, weekly = host.commands
    assert pull == ["git", "pull", "-q", "--ff-only"]
    assert weekly[1:3] == ["-m", "squadopt.platform.weekly_operations"]
    assert "--rotation-capture club-news-held" in " ".join(weekly)
    news_log = workspace / gate.WEEKLY_LOGS / "2026-27-gw09-friday-20261031T0705Z.club-news.log"
    assert "Capture       club-news-held" in news_log.read_text(encoding="utf-8")

    # The next tick finds the marker and starts nothing.
    assert _main(workspace, "2026-10-31T07:20:00Z", host) == 0
    assert len(host.commands) == 2


def test_a_morning_run_takes_no_club_news_and_only_the_final_run_does(tmp_path: Path) -> None:
    # D3 on #1243: the gate's morning kind is tuesday, so a morning run makes no model call.
    assert (gate.MORNING_KIND, gate.build_parser().parse_args([]).morning_kind) == (
        "tuesday",
        "tuesday",
    )
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261030").mkdir(parents=True)
    host = _Host()
    assert _main(workspace, "2026-10-30T02:00:00Z", host) == 0
    assert host.news == []
    _, weekly = host.commands
    assert [argument for argument in weekly if argument.startswith("--rotation")] == []
    assert weekly[-2:] == ["--run-id", "2026-27-gw09-tuesday-20261030T0200Z"]
    assert _main(workspace, "2026-10-31T07:05:00Z", host) == 0
    assert [arguments[0] for arguments in host.news] == ["--check-config", "--roster-snapshot"]
    # The final run's word reads its own club-news capture, never the example fixture.
    final = host.commands[-1]
    at = final.index("--rotation")
    assert final[at : at + 3] == ["--rotation", "--rotation-capture", "club-news-held"]
    assert final.count("--rotation") == 1


def test_the_gate_reads_the_settled_week_from_the_bootstrap_and_starts_its_view_once(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(GAP, settled={4, 5}))
    host = _Host()
    assert _main(workspace, "2026-09-22T09:00:00Z", host) == 0
    marker = workspace / gate.SCHEDULE_STATE / "started" / f"{SETTLED_5}.json"
    assert json.loads(marker.read_text(encoding="utf-8"))["kind"] == "tuesday"
    (_, weekly), news = host.commands, host.news
    assert (weekly[weekly.index("--gameweek") + 1], news) == ("6", [])
    assert _main(workspace, "2026-09-23T02:00:00Z", host) == 0
    assert len(host.commands) == 2


def test_a_failed_acquisition_refuses_before_the_weekly_command(tmp_path: Path) -> None:
    # While a second start is still to come: 8 h before the deadline, with 7 h kept for a run.
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    host = _Host(news_exit=1, minutes=8)
    assert _main(workspace, "2026-10-31T03:00:00Z", host, *HOST_TIMES) == 2
    assert host.commands == [["git", "pull", "-q", "--ff-only"]]


def test_a_morning_run_of_the_friday_kind_is_refused_by_club_news_and_has_no_second_start(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261030").mkdir(parents=True)
    host = _Host(news_exit=1)
    assert _main(workspace, "2026-10-30T02:00:00Z", host, "--morning-kind", "friday") == 2
    assert host.commands == [["git", "pull", "-q", "--ff-only"]]
    started = workspace / gate.SCHEDULE_STATE / "started"
    assert [path.name for path in started.iterdir()] == ["morning-2026-10-30.json"]
    log = "data/logs/weekly/2026-27-gw09-friday-20261030T0200Z.club-news.log"
    assert host.posted[-1].endswith(f"at stage `club news`. Read `{log}` {AGAIN_NEVER}")


@pytest.mark.parametrize(
    "switch,run_exit,released,exit_code",
    [(False, 0, False, 0), (False, 1, False, 1), (True, 1, False, 1), (True, 0, True, 7)],
)
def test_the_gate_releases_only_with_the_switch_and_only_a_run_that_exited_0(
    tmp_path: Path, switch: bool, run_exit: int, released: bool, exit_code: int
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    host = _Host(weekly_exit=run_exit)
    extra = ["--release"] if switch else []
    assert _main(workspace, "2026-10-31T07:05:00Z", host, *extra) == exit_code
    assert len(host.commands) == 2
    assert host.released == (["2026-27-gw09-friday-20261031T0705Z"] if released else [])


def test_the_switch_passes_the_ported_chain_and_is_off_by_default() -> None:
    seam = inspect.signature(gate.main).parameters["release"]
    assert seam.default is None
    parsed = gate.build_parser().parse_args([])
    assert (parsed.release, parsed.backend) == (False, "operator")
    assert weekly_release.releaser(parsed.backend) is weekly_release.release_run
    hooked = weekly_release.releaser(gate.build_parser().parse_args(["--backend", "host"]).backend)
    assert hooked.keywords["move_backend"] is weekly_release.move_backend_on_this_host


def test_a_dry_run_names_the_release_only_with_the_switch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    assert _main(workspace, "2026-10-31T07:05:00Z", _Host(), "--dry-run") == 0
    plain = capsys.readouterr().out.splitlines()
    host = _Host()
    assert _main(workspace, "2026-10-31T07:05:00Z", host, "--dry-run", "--release") == 0
    switched = capsys.readouterr().out.splitlines()
    assert (switched[:3], len(plain), host.released) == (plain, 3, [])
    assert switched[3:] == [
        "would release 2026-27-gw09-friday-20261031T0705Z once it exits 0, with "
        "squadopt.platform.weekly_release, the backend moved by its operator"
    ]
    assert not (tmp_path / "data").exists()


def _directives(path: Path) -> list[tuple[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pairs = [line.split("=", 1) for line in lines if "=" in line and not line.startswith("#")]
    return [(key.strip(), value.strip()) for key, value in pairs]


def test_the_host_units_tick_the_gate_by_its_module_on_a_workspace() -> None:
    service = _directives(HOST_FILES / "weekly-schedule.service")
    timer = _directives(HOST_FILES / "weekly-schedule.timer")
    dry_run = _directives(HOST_FILES / "dry-run.conf")
    workspaces = set()
    for unit, dry in ((service, False), (dry_run, True)):
        (command,) = [value for key, value in unit if key == "ExecStart" and value]
        arguments = command.split()
        assert arguments[1:3] == ["-m", "squadopt.platform.weekly_schedule"], command
        workspace = arguments[arguments.index("--workspace") + 1]
        assert arguments[0] == f"{workspace}/.venv/bin/python"
        # The unit alone releases nothing; release.conf's variable is the switch (#1243,
        # 6605005485), and the dry run's command leaves the variable out.
        assert ("--release" in arguments, "--dry-run" in arguments) == (False, dry), command
        assert ("$WEEKLY_RELEASE" in arguments) == (not dry), command
        # One solver worker per core, from the unit or provision.sh's workers.conf.
        assert " --workers ${WEEKLY_WORKERS}" in command
        # The host's measured times (#1243, 2026-11-04), the same for a dry run as a real one.
        assert " --final-lead-hours 8 --run-hours 7" in command
        workspaces.add(workspace)
    (workspace,) = workspaces
    # The drop-in clears the unit's command before it gives its own.
    assert [key for key, _ in dry_run] == ["ExecStart", "ExecStart"]
    assert {("Type", "oneshot"), ("TimeoutStartSec", "infinity")} <= set(service)
    assert ("WorkingDirectory", workspace) in service
    environment = [value for key, value in service if key == "Environment"]
    assert [key for key, _ in service].count("EnvironmentFile") == 1
    # The club-news settings and any key come from the private file, never from the unit.
    assert all(
        value.split("=", 1)[0]
        in {"PYTHONPATH", "PYTHONUNBUFFERED", "WEEKLY_WORKERS", "WEEKLY_RELEASE"}
        for value in environment
    )
    assert {"WEEKLY_WORKERS=4", "WEEKLY_RELEASE="} <= set(environment)
    # The gate reads the unit's memory peak, and a worker killed for memory fails the run
    # rather than stopping the tick before its end line.
    assert {("MemoryAccounting", "yes"), ("OOMPolicy", "continue")} <= set(service)
    assert {("OnCalendar", "*:0/15"), ("Persistent", "true")} <= set(timer)
    assert ("Unit", "weekly-schedule.service") in timer


def test_the_release_drop_in_switches_the_release_and_the_hosts_backend_on() -> None:
    release = _directives(HOST_FILES / "release.conf")
    assert release == [("Environment", '"WEEKLY_RELEASE=--release --backend host"')]
    arguments = gate.build_parser().parse_args(["--release", "--backend", "host"])
    assert (arguments.release, arguments.backend) == (True, "host")


FINAL_RUN = "2026-27-gw09-friday-20261031T0705Z"
HOLD = "Until its end line here, please merge nothing into develop and start no heavy run."
LIFTED = "The hold on develop and heavy runs is lifted."
STAYS = "The last accepted publication stays live."
AGAIN_NEVER = f"on the scheduled host before anything is run again. {STAYS}"
WAITS = "its site pull request waits for a preview and a yes before its release (D1 on #1243)"


def _started(tmp_path: Path, host: _Host, now: str = "2026-10-31T07:05:00Z", *extra: str) -> int:
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True, exist_ok=True)
    return _main(workspace, now, host, *extra)


def test_a_run_posts_its_start_and_end_on_the_slot_issue(tmp_path: Path) -> None:
    host = _Host()
    assert _started(tmp_path, host) == 0
    assert host.posted == [
        f"Weekly run `{FINAL_RUN}` started at 2026-10-31T07:05Z on the scheduled host: the final "
        f"run for gameweek 9, with club news, deadline 2026-10-31T11:00Z. {HOLD}",
        f"Weekly run `{FINAL_RUN}` ended at 2026-10-31T08:49Z with exit 0: {WAITS}. It took "
        f"1 h 44 min; {MEMORY}. {LIFTED}",
    ]


def test_the_settled_view_in_a_gap_says_so_in_its_start_line(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(GAP, settled={5}))
    host = _Host(minutes=50)
    assert _main(workspace, "2026-09-22T09:00:00Z", host) == 0
    assert host.posted[0] == (
        "Weekly run `2026-27-gw06-tuesday-20260922T0900Z` started at 2026-09-22T09:00Z on the "
        "scheduled host: the morning run for gameweek 6 that publishes the settled view of "
        f"gameweek 5 in a fixture gap, deadline 2026-10-10T10:00Z. {HOLD}"
    )
    assert host.posted[1].endswith(f"It took 50 min; {MEMORY}. {LIFTED}")


@pytest.mark.parametrize(
    "host,stage,verb,log",
    [
        (_Host(pull_exit=1), "checkout", "was refused (exit 2)", f"{FINAL_RUN}.log"),
        (_Host(weekly_exit=1), "weekly run", "failed (exit 1)", f"{FINAL_RUN}.log"),
        (
            _Host(weekly_exit=1, journal=True),
            "weekly run: league",
            "failed (exit 1)",
            f"{FINAL_RUN}.log",
        ),
    ],
)
def test_a_refused_or_failed_run_posts_an_alarm_naming_its_id_and_stage(
    tmp_path: Path, host: _Host, stage: str, verb: str, log: str
) -> None:
    code = 2 if verb.startswith("was refused") else 1
    assert _started(tmp_path, host) == code
    start, end, alarm = host.posted
    assert start.startswith(f"Weekly run `{FINAL_RUN}` started at 2026-10-31T07:05Z")
    assert end == (
        f"Weekly run `{FINAL_RUN}` ended at 2026-10-31T08:49Z with exit {code}: it stopped at "
        f"stage `{stage}`, and the alarm follows. It took 1 h 44 min; {MEMORY}. {LIFTED}"
    )
    assert alarm == (
        f"Alarm: weekly run `{FINAL_RUN}` {verb} at stage `{stage}`. Read "
        f"`data/logs/weekly/{log}` on the scheduled host before anything is run again. {STAYS}"
    )


def test_a_release_that_stops_posts_its_alarm_and_one_that_completes_says_live(
    tmp_path: Path,
) -> None:
    host = _Host(release_exit=1)
    assert _started(tmp_path / "stopped", host, "2026-10-31T07:05:00Z", "--release") == 1
    assert host.posted[2] == (
        f"Alarm: weekly run `{FINAL_RUN}` stopped (exit 1) at stage `release`. Read "
        f"`data/logs/weekly/{FINAL_RUN}.release.log` on the scheduled host: a release that "
        f"stopped after the enqueue is reconciled by hand, never run again. {STAYS}"
    )
    live = _Host(release_exit=0, minutes=200)
    assert _started(tmp_path / "live", live, "2026-10-31T07:05:00Z", "--release") == 0
    assert live.posted[1] == (
        f"Weekly run `{FINAL_RUN}` ended at 2026-10-31T10:25Z with exit 0: its release is "
        f"live. It took 3 h 20 min; {MEMORY}. {LIFTED}"
    )
    assert len(live.posted) == 2


@pytest.mark.parametrize(
    "now,minutes,extra,alarm",
    [
        (
            "2026-10-31T07:05:00Z",
            131,
            (),
            f"Alarm: weekly run `{FINAL_RUN}` is late at stage `weekly run`. It ended at "
            "2026-10-31T09:16Z, after 2026-10-31T09:15Z, the last end that leaves its release "
            f"by hand 1.75 h before the deadline 2026-10-31T11:00Z. {STAYS}",
        ),
        (
            "2026-10-31T07:05:00Z",
            236,
            ("--release",),
            f"Alarm: weekly run `{FINAL_RUN}` is late at stage `release`. It ended at "
            f"2026-10-31T11:01Z, after 2026-10-31T11:00Z, the deadline. {STAYS}",
        ),
        (
            "2026-10-30T02:00:00Z",
            211,
            (),
            "Alarm: weekly run `2026-27-gw09-tuesday-20261030T0200Z` is late at stage `weekly "
            "run`. It ended at 2026-10-30T05:31Z, after 2026-10-30T05:30Z, 3.5 h after its "
            f"start, the time the gate leaves a morning run before a final run. {STAYS}",
        ),
    ],
)
def test_a_run_that_ends_too_late_for_its_budget_posts_an_alarm(
    tmp_path: Path, now: str, minutes: int, extra: tuple[str, ...], alarm: str
) -> None:
    host = _Host(release_exit=0, minutes=minutes)
    assert _started(tmp_path, host, now, *extra) == 0
    assert host.posted[2:] == [alarm]
    # A minute less is in time.
    early = _Host(release_exit=0, minutes=minutes - 1)
    assert _started(tmp_path / "early", early, now, *extra) == 0
    assert len(early.posted) == 2


def test_a_missed_final_run_posts_one_alarm_and_a_dry_run_none(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    host = _Host()
    assert _main(workspace, "2026-10-31T08:00:00Z", host, "--dry-run") == 3
    assert host.posted == []
    assert _main(workspace, "2026-10-31T08:00:00Z", host) == 3
    assert _main(workspace, "2026-10-31T08:15:00Z", host) == 3
    assert host.posted == [
        "Alarm: the final run for gameweek 9 (`final-2026-27-gw09`) was missed at stage `gate`. "
        "At 2026-10-31T08:00Z the deadline 2026-10-31T11:00Z was 180 min away and a run takes "
        f"about 3.5 h, so no run was started. {STAYS}"
    ]
    assert host.commands == []


def test_a_gate_that_cannot_decide_posts_one_alarm_a_day_without_its_paths(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / gate.FIXTURES).write_text("{}", encoding="utf-8")
    host = _Host()
    for now in ("2026-10-30T02:00:00Z", "2026-10-30T02:15:00Z", "2026-10-31T02:00:00Z"):
        assert _main(workspace, now, host) == 2
    assert host.posted == [
        f"Alarm: the weekly schedule gate refused at stage `gate`. At {day}T02:00Z it could not "
        f"decide, so no run could start: {gate.FIXTURES} names no "
        "payload.season. This alarm is posted once a UTC day while the refusal lasts. "
        f"{STAYS}"
        for day in ("2026-10-30", "2026-10-31")
    ]
    assert not any(str(tmp_path) in text for text in host.posted)


#: The season the workspace's site publishes, and the next one, whose deadlines are in the
#: bootstrap from the day the game opens it while the site still publishes the one before.
THIS_SEASON = {1: "2026-08-21T17:30:00Z", 38: "2027-05-23T15:00:00Z"}
NEXT_SEASON = {1: "2027-08-13T17:30:00Z", 2: "2027-08-20T17:30:00Z"}


def _two_seasons(served: str, published: str) -> str:
    return (
        f"The bootstrap is for season {served} and the site data in the gate's checkout for "
        f"season {published}. The gate starts runs once both are for the same season. A new "
        "season's first gameweek is decided and published by hand, and the checkout is pulled "
        "after it."
    )


def test_the_gate_takes_only_a_bootstrap_of_the_season_the_site_publishes() -> None:
    gate.check_season("2026-27", _bootstrap(THIS_SEASON))
    gate.check_season("2027-28", _bootstrap(NEXT_SEASON))
    with pytest.raises(gate.ScheduleError) as opened:
        gate.check_season("2026-27", _bootstrap(NEXT_SEASON))
    assert str(opened.value) == _two_seasons("2027-28", "2026-27")
    # The held copy can be last season's while the game answers nothing to a new season's tick.
    with pytest.raises(gate.ScheduleError) as held:
        gate.check_season("2027-28", _bootstrap(THIS_SEASON))
    assert str(held.value) == _two_seasons("2026-27", "2027-28")


@pytest.mark.parametrize(
    "now",
    [
        # Weeks before the first deadline, a morning inside the window, the final run's time.
        "2027-07-20T02:00:00Z",
        "2027-08-10T02:00:00Z",
        "2027-08-13T13:30:00Z",
    ],
)
def test_a_tick_between_two_seasons_is_refused_by_both_names_and_starts_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], now: str
) -> None:
    workspace, host = _workspace(tmp_path), _Host()
    (workspace / "bootstrap.json").write_bytes(_bootstrap(NEXT_SEASON))
    refusal = _two_seasons("2027-28", "2026-27")

    assert _main(workspace, now, host, "--dry-run") == 2
    assert capsys.readouterr().out == f"Refused: {refusal}\n"
    assert host.posted == [] and not (workspace / "data").exists()

    assert _main(workspace, now, host) == 2
    assert capsys.readouterr().out == f"Refused: {refusal}\n"
    assert (host.commands, host.news) == ([], [])
    assert host.posted == [
        f"Alarm: the weekly schedule gate refused at stage `gate`. At {now[:16]}Z it could not "
        f"decide, so no run could start: {refusal} This alarm is posted once a UTC day while "
        f"the refusal lasts. {STAYS}"
    ]
    # No run counts as started: the one file written is the marker of that alarm.
    written = [path.name for path in (workspace / "data").rglob("*") if path.is_file()]
    assert written == [f"refused-{now[:10]}.json"]


def test_a_new_season_starts_by_hand_and_the_gate_runs_it_once_it_is_published(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The weekly command runs no season's gameweek 1, so no option of the gate could start it.

    A person decides and publishes it, and the site data they publish, written here by the
    site build itself, is what the gate waits for.
    """

    by_hand = ["--season", "2027-28", "--league", "352490", "--dry-run", "--gameweek"]
    assert weekly_operations.main([*by_hand, "1"]) == 1
    assert "the opening week is decided by hand" in capsys.readouterr().err
    # The command takes its season from its argument: a later week can be run by hand as well.
    assert weekly_operations.main([*by_hand, "2"]) == 0

    workspace, host = _workspace(tmp_path), _Host()
    (workspace / "bootstrap.json").write_bytes(_bootstrap(NEXT_SEASON, settled={1}))
    assert _main(workspace, "2027-08-17T02:00:00Z", host) == 2
    assert host.commands == []

    events = [
        {"id": week, "deadline_time": deadline, "finished": False}
        for week, deadline in NEXT_SEASON.items()
    ]
    report = build_site(
        ledger_root=workspace / "data" / "ledger",
        season="2027-28",
        out_dir=workspace / "web" / "public",
        snapshot=fixtures_capture(
            events=events, fixtures=[], captured_at_utc="2027-08-13T15:30:00Z"
        ),
    )
    assert report.fixtures_written

    # The refusal used up nothing: the next tick of the same morning starts gameweek 2's run.
    assert _main(workspace, "2027-08-17T02:15:00Z", host) == 0
    pull, weekly = host.commands
    assert pull == ["git", "pull", "-q", "--ff-only"]
    assert weekly[3:7] == ["--season", "2027-28", "--gameweek", "2"]
    assert weekly_operations.main([*weekly[3:], "--dry-run"]) == 0
    started = workspace / gate.SCHEDULE_STATE / "started"
    assert [path.name for path in started.iterdir()] == ["morning-2027-08-17.json"]


def test_every_comment_is_plain_english_with_no_dash_a_secret_or_a_home_path(
    tmp_path: Path,
) -> None:
    posted: list[str] = []
    for index, host in enumerate(
        (_Host(), _Host(news_exit=1), _Host(weekly_exit=1, journal=True), _Host(minutes=300))
    ):
        _started(tmp_path / str(index), host)
        posted += host.posted
    assert len(posted) == 11
    for text in posted:
        assert not {"\u2013", "\u2014"} & set(text), text
        assert str(Path.home()) not in text and str(tmp_path) not in text, text
        assert "KEY" not in text and "token" not in text.lower(), text


def test_the_slot_issue_comment_goes_through_gh_and_a_failure_never_stops_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []
    answers = [
        subprocess.CompletedProcess([], 0, "https://github.com/o/r/issues/1093#c1\n"),
        subprocess.CompletedProcess([], 4, "gh: To use GitHub CLI, run gh auth login\n"),
    ]

    def run(arguments: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        calls.append((arguments, options))
        return answers.pop(0)

    monkeypatch.setattr(subprocess, "run", run)
    gate.comment_on_slot_issue(tmp_path, "Weekly run `x` started.")
    gate.comment_on_slot_issue(tmp_path, "Weekly run `x` ended.")
    assert [arguments for arguments, _ in calls] == [
        ["gh", "issue", "comment", "1093", "--body-file", "-"]
    ] * 2
    assert [(options["cwd"], options["input"]) for _, options in calls] == [
        (tmp_path, "Weekly run `x` started."),
        (tmp_path, "Weekly run `x` ended."),
    ]
    assert capsys.readouterr().out.splitlines() == [
        "#1093: https://github.com/o/r/issues/1093#c1",
        "#1093: the comment was not posted (gh exited 4): gh: To use GitHub CLI, run gh auth login",
    ]

    def missing(arguments: list[str], **options: object) -> None:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(subprocess, "run", missing)
    gate.comment_on_slot_issue(tmp_path, "Alarm")
    assert "the comment was not posted (gh exited 127)" in capsys.readouterr().out
    assert inspect.signature(gate.main).parameters["notify"].default is gate.comment_on_slot_issue


def test_a_bootstrap_the_game_does_not_answer_is_decided_on_the_held_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "bootstrap.json"
    now = datetime.fromisoformat("2030-01-01T00:00:00Z")

    def unavailable() -> bytes:
        raise DataSourceError("bootstrap-static returned HTTP 503 Service Unavailable.")

    with pytest.raises(DataSourceError):
        gate.cached_bootstrap(cache, now, unavailable)
    cache.write_bytes(b"held")
    assert gate.cached_bootstrap(cache, now, unavailable) == b"held"
    said = capsys.readouterr().out
    assert said.startswith("bootstrap: the read failed (bootstrap-static returned HTTP 503")
    assert gate.cached_bootstrap(cache, now, lambda: b"fresh") == b"fresh"
    assert cache.read_bytes() == b"fresh"


def test_each_run_records_its_duration_and_peak_memory_in_one_json_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host = _Host(minutes=131)
    assert _started(tmp_path, host) == 0
    # The next morning's run needs GW9 settled, or it waits for it and starts nothing.
    (tmp_path / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={9}))
    assert _main(tmp_path, "2026-11-01T02:00:00Z", _Host(pull_exit=1, minutes=2)) == 2
    lines = (tmp_path / gate.MEASUREMENTS).read_text(encoding="utf-8").splitlines()
    first, second = (json.loads(line) for line in lines)
    assert {key: value for key, value in first.items() if key != "cores"} == {
        "run_id": FINAL_RUN,
        "action": "final",
        "kind": "friday",
        "gameweek": 9,
        "deadline_utc": "2026-10-31T11:00Z",
        "workers": 15,
        "started_at_utc": "2026-10-31T07:05Z",
        "ended_at_utc": "2026-10-31T09:16Z",
        "duration_seconds": 7860,
        "exit_code": 0,
        "stage": "",
        "late": True,
        "memory_peak_bytes": 5_690_000_000,
        "swap_peak_bytes": 0,
        "largest_process_bytes": 1_288_490_189,
    }
    assert (second["run_id"], second["exit_code"], second["stage"], second["late"]) == (
        "2026-27-gw10-tuesday-20261101T0200Z",
        2,
        "checkout",
        False,
    )
    # The same line is in the tick's journal.
    assert f"measured: {lines[0]}" in capsys.readouterr().out.splitlines()


def _cgroup(tmp_path: Path, group: str, **files: str) -> tuple[Path, Path]:
    tmp_path.mkdir(parents=True)
    proc = tmp_path / "cgroup"
    proc.write_text(f"0::{group}\n", encoding="utf-8")
    directory = tmp_path / "sys" / group.lstrip("/")
    directory.mkdir(parents=True)
    for name, value in files.items():
        (directory / name.replace("_", ".")).write_text(f"{value}\n", encoding="ascii")
    return proc, tmp_path / "sys"


def test_the_peaks_are_the_service_unit_s_and_a_shell_s_scope_is_not_read(tmp_path: Path) -> None:
    unit = "/system.slice/weekly-schedule.service"
    proc, root = _cgroup(tmp_path / "a", unit, memory_peak="5690000000", memory_swap_peak="0")
    assert gate.unit_peaks(proc, root) == (5_690_000_000, 0)
    proc, root = _cgroup(tmp_path / "b", unit, memory_peak="812000000")
    assert gate.unit_peaks(proc, root) == (812_000_000, None)
    proc, root = _cgroup(tmp_path / "c", "/user.slice/user-1000.slice/session-3.scope")
    assert gate.unit_peaks(proc, root) == (None, None)
    assert gate.unit_peaks(tmp_path / "none", root) == (None, None)
    assert gate.memory_text(gate.MemoryPeaks()) == "peak memory not measured on this host"
    assert gate.memory_text(gate.MemoryPeaks(largest=812 * 2**20)) == (
        "812 MiB in its largest process"
    )


@pytest.mark.skipif(sys.platform == "win32", reason="getrusage is POSIX")
def test_the_largest_process_is_read_in_bytes_once_a_child_has_ended() -> None:
    subprocess.run([sys.executable, "-c", "bytearray(64 * 2**20)"], check=True)
    largest = gate.largest_process()
    assert largest is not None and largest >= 64 * 2**20
    assert inspect.signature(gate.main).parameters["peaks"].default is gate.memory_peaks


#: GW12 of 2026-27 closed on Thursday 27 November, six days after GW11's Saturday deadline:
#: the deadline was inside the window while GW11 was still being played.
MIDWEEK = {11: "2026-11-21T11:00:00Z", 12: "2026-11-27T18:30:00Z"}


@pytest.mark.parametrize(
    "now,settled,played,expected,reason",
    [
        (
            "2026-11-22T02:00Z",
            set(),
            set(),
            "none 12",
            "gameweek 11 is not over yet; morning runs for gameweek 12 wait for it",
        ),
        # Every match finished is enough: the event's check follows hours later.
        (
            "2026-11-24T02:00Z",
            set(),
            {11},
            "morning 12 morning-2026-11-24",
            "today's morning run for gameweek 12",
        ),
        (
            "2026-11-25T02:00Z",
            {11},
            set(),
            "morning 12 morning-2026-11-25",
            "today's morning run for gameweek 12",
        ),
        # The final run starts 8 h before the deadline once the week before is over.
        (
            "2026-11-27T10:30Z",
            {11},
            set(),
            "final 12 final-2026-27-gw12",
            "the final run for gameweek 12",
        ),
        (
            "2026-11-27T10:30Z",
            set(),
            {11},
            "final 12 final-2026-27-gw12",
            "the final run for gameweek 12",
        ),
        # Before that it waits, as long as a 3.5 h run still fits before the deadline.
        (
            "2026-11-27T10:30Z",
            set(),
            set(),
            "none 12",
            "gameweek 11 is not over yet; the final run for gameweek 12 waits for it until "
            "2026-11-27T15:00Z",
        ),
        (
            "2026-11-27T15:00Z",
            {11},
            set(),
            "final 12 final-2026-27-gw12",
            "the final run for gameweek 12",
        ),
        (
            "2026-11-27T15:01Z",
            set(),
            set(),
            "missed 12",
            "the final run for gameweek 12 did not start: gameweek 11 is not over, the deadline "
            "is 209 min away and a run takes about 3.5 h",
        ),
    ],
)
def test_a_run_waits_for_the_gameweek_before_to_be_over(
    now: str, settled: set[int], played: set[int], expected: str, reason: str
) -> None:
    """Each morning between GW11's and GW12's deadlines started a run that stopped at the
    handoff (a mid-gameweek capture) and raised an alarm, from 21 to 23 November 2026."""

    events = gate.schedule_events(_bootstrap(MIDWEEK, settled=settled))
    decision = gate.decide(
        events,
        datetime.fromisoformat(now),
        "2026-27",
        [],
        settled=settled,
        played=played,
        lead_hours=8.0,
    )
    said = " ".join((decision.action, str(decision.gameweek), decision.marker)).strip()
    assert (said, decision.reason) == (expected, reason)


#: The midweek round of 2026-27 as the game published it: GW13 closes on a Tuesday, two days
#: after GW12's last kickoff (Sunday 29 November 16:30Z), and GW14 on a Saturday morning, 39 h
#: after GW13's last kickoff (Thursday 3 December 20:00Z).
MIDWEEK_ROUND = {
    12: "2026-11-27T18:30:00Z",
    13: "2026-12-01T18:30:00Z",
    14: "2026-12-05T11:00:00Z",
    15: "2026-12-12T13:30:00Z",
}


@pytest.mark.parametrize(
    "gw13_played,gw13_checked,starts",
    [
        # The fixture list calls GW13 over on the evening of its last match, here 2 h 30 min
        # after the last kickoff: a run starts on that tick and each morning after it, long
        # before the check, and the final run at its own time.
        (
            "2026-12-03T22:30Z",
            "2026-12-04T17:00Z",
            [
                "2026-11-30T14:00Z morning 13",
                "2026-12-01T02:00Z morning 13",
                "2026-12-01T10:30Z final 13",
                "2026-12-03T22:30Z morning 14",
                "2026-12-04T02:00Z morning 14",
                "2026-12-05T03:00Z final 14",
            ],
        ),
        # A check that comes after the deadline delays nothing once the matches are over.
        (
            "2026-12-03T22:30Z",
            "2026-12-06T09:00Z",
            [
                "2026-11-30T14:00Z morning 13",
                "2026-12-01T02:00Z morning 13",
                "2026-12-01T10:30Z final 13",
                "2026-12-03T22:30Z morning 14",
                "2026-12-04T02:00Z morning 14",
                "2026-12-05T03:00Z final 14",
            ],
        ),
        # Fixtures the gate could not read leave the event's check to decide. GW11 was checked
        # 21 h after its last kickoff; the same for GW13 leaves a morning run on Friday
        # evening and the final run at its own time.
        (
            None,
            "2026-12-04T17:00Z",
            [
                "2026-11-30T14:00Z morning 13",
                "2026-12-01T02:00Z morning 13",
                "2026-12-01T10:30Z final 13",
                "2026-12-04T17:00Z morning 14",
                "2026-12-05T03:00Z final 14",
            ],
        ),
        # Checked after the final run's own start: no morning run fits, and the final run
        # starts on the first tick after the check instead of stopping at the handoff.
        (
            None,
            "2026-12-05T03:40Z",
            [
                "2026-11-30T14:00Z morning 13",
                "2026-12-01T02:00Z morning 13",
                "2026-12-01T10:30Z final 13",
                "2026-12-05T03:45Z final 14",
            ],
        ),
    ],
)
def test_every_tick_of_the_midweek_round_starts_each_run_once_its_week_before_is_over(
    gw13_played: str | None, gw13_checked: str, starts: list[str]
) -> None:
    events = gate.schedule_events(_bootstrap(MIDWEEK_ROUND))
    checked = {
        12: datetime.fromisoformat("2026-11-30T13:00Z"),
        13: datetime.fromisoformat(gw13_checked),
    }
    over = None if gw13_played is None else datetime.fromisoformat(gw13_played)
    markers: set[str] = set()
    started = []
    now = datetime.fromisoformat("2026-11-30T14:00Z")
    while now < datetime.fromisoformat(MIDWEEK_ROUND[14]):
        settled = {week for week, at in checked.items() if now >= at} | {11}
        decision = gate.decide(
            events,
            now,
            "2026-27",
            markers,
            settled=settled,
            played={13} if over is not None and now >= over else set(),
            lead_hours=8.0,
            run_hours=7.0,
        )
        assert decision.action != "missed", decision.reason
        if decision.marker:
            markers.add(decision.marker)
            started.append(f"{now:%Y-%m-%dT%H:%MZ} {decision.action} {decision.gameweek}")
        now += timedelta(minutes=15)
    assert started == starts


def test_a_final_run_missed_while_its_week_before_was_not_over_says_so() -> None:
    events = gate.schedule_events(_bootstrap(MIDWEEK_ROUND))
    now = datetime.fromisoformat("2026-12-05T04:15Z")
    decision = gate.decide(events, now, "2026-27", [], settled={12}, lead_hours=8.0, run_hours=7.0)
    assert decision.action == "missed" and decision.unfinished == 13
    assert gate.missed_alarm(decision, "2026-27", now, 7.0) == (
        "Alarm: the final run for gameweek 14 (`final-2026-27-gw14`) was missed at stage `gate`. "
        "At 2026-12-05T04:15Z gameweek 13 was still not over, the deadline "
        "2026-12-05T11:00Z was 405 min away and a run takes about 7 h, so no run was started. "
        f"{STAYS}"
    )


def _matches(gameweek: int, finished: int, total: int = 10) -> bytes:
    """One gameweek of the game's fixture list, with fields the gate does not read."""

    return json.dumps(
        [
            {
                "id": index + 1,
                "event": gameweek,
                "kickoff_time": "2026-12-03T20:00:00Z",
                "finished": index < finished,
                "finished_provisional": True,
            }
            for index in range(total)
        ]
    ).encode()


def _tick(
    workspace: Path,
    now: str,
    *extra: str,
    fixtures: bytes | Exception | None,
    asked: list[int] | None = None,
    host: _Host | None = None,
) -> int:
    """One tick on the FPL API's seams: the round's bootstrap with GW13 unchecked, and
    `fixtures` as the answer for the week the gate asks about (`None`: it must not ask)."""

    def read_fixtures(gameweek: int) -> bytes:
        if fixtures is None:
            pytest.fail("the fixtures were read")
        if asked is not None:
            asked.append(gameweek)
        if isinstance(fixtures, Exception):
            raise fixtures
        return fixtures

    host = host or _Host()
    return gate.main(
        ["--workspace", str(workspace), "--now", now, "--final-lead-hours", "8", *extra],
        runner=host.runner,
        acquire=host.acquire,
        read_bootstrap=lambda: _bootstrap(MIDWEEK_ROUND, settled={11, 12}),
        read_fixtures=read_fixtures,
        release=host.release,
        notify=host.notify,
        clock=host.clock,
        peaks=host.peaks,
    )


#: 4 December 2026, 09:05Z: every GW13 match finished the evening before, and the bootstrap
#: still said finished false and checked false for it. The gate answered "none" all morning.
FRIDAY = "2026-12-04T09:05:00Z"
WAITS_FOR_13 = "decision: none (gameweek 13 is not over yet; morning runs for gameweek 14 wait"


def test_the_gate_reads_the_week_before_s_matches_and_starts_the_run_before_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, host = _workspace(tmp_path), _Host()
    asked: list[int] = []

    assert _tick(workspace, FRIDAY, "--dry-run", fixtures=_matches(13, 10), asked=asked) == 0
    assert "decision: morning (today's morning run for gameweek 14)" in capsys.readouterr().out
    assert asked == [13]

    assert _tick(workspace, FRIDAY, fixtures=_matches(13, 10), host=host) == 0
    weekly = [command for command in host.commands if "--gameweek" in command]
    assert [command[command.index("--gameweek") + 1] for command in weekly] == ["14"]
    assert (workspace / gate.SCHEDULE_STATE / "started" / "morning-2026-12-04.json").is_file()
    assert inspect.signature(gate.main).parameters["read_fixtures"].default is gate.fpl_fixtures


@pytest.mark.parametrize(
    "fixtures,said",
    [
        (_matches(13, 9), ""),
        (_matches(14, 10), ""),
        (b"[]", "fixtures: gameweek 13 is taken as not over, its matches did not read"),
        (
            DataSourceError("fixtures returned HTTP 503 Service Unavailable."),
            "fixtures: fixtures returned HTTP 503 Service Unavailable.",
        ),
    ],
)
def test_a_week_with_a_match_left_or_fixtures_that_do_not_read_keeps_the_gate_waiting(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fixtures: bytes | Exception, said: str
) -> None:
    workspace, host = _workspace(tmp_path), _Host()

    assert _tick(workspace, FRIDAY, fixtures=fixtures, host=host) == 0
    printed = capsys.readouterr().out
    assert WAITS_FOR_13 in printed and said in printed
    assert (host.commands, host.posted) == ([], [])


def test_the_matches_are_read_only_on_a_tick_whose_answer_turns_on_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    started = workspace / gate.SCHEDULE_STATE / "started"
    started.mkdir(parents=True)
    (started / "morning-2026-12-04.json").write_text("{}", encoding="utf-8")

    # Today's run has already started, and before the morning time nothing starts either way.
    assert _tick(workspace, FRIDAY, "--dry-run", fixtures=None) == 0
    assert "decision: none (today's morning run has already started)" in capsys.readouterr().out
    assert _tick(workspace, "2026-12-05T01:00:00Z", "--dry-run", fixtures=None) == 0
    assert "today's morning run starts at 2026-12-05T02:00Z" in capsys.readouterr().out

    # A held bootstrap with no fixtures beside it reads no network: the check alone decides.
    (workspace / "bootstrap.json").write_bytes(_bootstrap(MIDWEEK_ROUND, settled={11, 12}))
    held = ["--bootstrap", str(workspace / "bootstrap.json"), "--dry-run"]
    assert _tick(workspace, "2026-12-03T23:00:00Z", *held, fixtures=None) == 0
    assert "gameweek 13 is not over yet" in capsys.readouterr().out
    (workspace / "fixtures-gw13.json").write_bytes(_matches(13, 10))
    held += ["--fixtures", str(workspace / "fixtures-gw13.json")]
    assert _tick(workspace, "2026-12-03T23:00:00Z", *held, fixtures=None) == 0
    assert "decision: morning (today's morning run for gameweek 14)" in capsys.readouterr().out


def test_the_fixtures_of_one_gameweek_are_asked_of_the_game_s_fixture_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(gate, "fetch", lambda url: asked.append(url) or b"[]")
    assert gate.fpl_fixtures(13) == b"[]"
    assert asked == ["https://fantasy.premierleague.com/api/fixtures/?event=13"]


#: The host's final run: 8 h before the deadline, with 7 h kept for a run (the unit's flags).
HOST_TIMES = ("--final-lead-hours", "8", "--run-hours", "7")
GW9_FINAL = "final-2026-27-gw09"


@pytest.mark.parametrize(
    "now,markers,expected,reason",
    [
        ("2026-10-31T03:20Z", [], "none 9", "already started"),
        (
            "2026-10-31T03:20Z",
            ["news-refused-20261031T0308Z"],
            "none 9",
            "club news refused the final run for gameweek 9 at 2026-10-31T03:08Z; it starts "
            "once more at 2026-10-31T03:28Z",
        ),
        (
            "2026-10-31T03:30Z",
            ["news-refused-20261031T0308Z"],
            f"final 9 {GW9_FINAL}-again",
            "the final run for gameweek 9, once more: club news refused it at 2026-10-31T03:08Z",
        ),
        ("2026-10-31T03:45Z", ["news-refused-20261031T0308Z", "again"], "none 9", "already"),
        (
            "2026-10-31T04:05Z",
            ["news-refused-20261031T0308Z"],
            "none 9",
            "club news refused the final run for gameweek 9 at 2026-10-31T03:08Z, and a second "
            "start no longer fits before the deadline",
        ),
    ],
)
def test_a_final_run_club_news_refused_starts_once_more_while_a_run_fits(
    now: str, markers: list[str], expected: str, reason: str
) -> None:
    """On 2026-12-01 the model answered none of three clubs and gameweek 13 had no final run."""

    events = gate.schedule_events(_bootstrap(DEADLINES))
    held = [GW9_FINAL, *(f"{GW9_FINAL}-{marker}" for marker in markers)]
    decision = gate.decide(
        events,
        datetime.fromisoformat(now),
        "2026-27",
        held,
        settled={8},
        lead_hours=8.0,
        run_hours=7.0,
    )
    said = " ".join((decision.action, str(decision.gameweek), decision.marker)).strip()
    assert said == expected
    assert reason in decision.reason


def _went_on_without_news(workspace: Path, run: str, weekly: list[str], said: str) -> None:
    """The weekly command of a final run that went on without club news, and its journal."""

    assert weekly[1:3] == ["-m", "squadopt.platform.weekly_operations"]
    assert [argument for argument in weekly if argument.startswith("--rotation")] == []
    assert weekly[-4:] == ["--publish-suffix", f"final-{run[-14:-1]}", "--run-id", run]
    # The weekly command takes a Friday-kind run with no word, as it takes a morning run.
    assert weekly_operations.main([*weekly[3:], "--dry-run"]) == 0
    assert "club news: none, acquisition failed; the final run goes on without it\n" in said
    assert f"club-news log: {workspace / gate.WEEKLY_LOGS / f'{run}.club-news.log'}\n" in said


def test_club_news_refusing_a_final_run_twice_runs_it_without_club_news(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """On 2026-12-29 club news refused gameweek 18's final run twice and the week had none."""

    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={8}))
    started = workspace / "data" / "runtime" / "weekly-schedule" / "started"
    host = _Host(news_exit=1, minutes=8)
    assert _main(workspace, "2026-10-31T03:00:00Z", host, *HOST_TIMES) == 2
    assert sorted(path.name for path in started.iterdir()) == [
        f"{GW9_FINAL}-news-refused-20261031T0308Z.json",
        f"{GW9_FINAL}.json",
    ]
    first = "2026-27-gw09-friday-20261031T0300Z"
    assert host.posted[-1] == (
        f"Alarm: weekly run `{first}` was refused (exit 2) at stage `club news`. Read "
        f"`data/logs/weekly/{first}.club-news.log` {AGAIN_NEVER} The gate starts the final run "
        "once more from 2026-10-31T03:28Z, if a run still fits before the deadline."
    )
    assert host.commands == [["git", "pull", "-q", "--ff-only"]]
    # Too soon: nothing starts, and nothing is posted.
    posted = len(host.posted)
    assert _main(workspace, "2026-10-31T03:15:00Z", host, *HOST_TIMES) == 0
    assert len(host.posted) == posted
    capsys.readouterr()
    # Once more, and no answer again: the week is decided without club news, and says so.
    assert _main(workspace, "2026-10-31T03:30:00Z", host, *HOST_TIMES) == 0
    assert (started / f"{GW9_FINAL}-again.json").is_file()
    assert len(list(started.glob(f"{GW9_FINAL}-news-refused-*.json"))) == 1
    second = "2026-27-gw09-friday-20261031T0330Z"
    _went_on_without_news(workspace, second, host.commands[-1], capsys.readouterr().out)
    start, notice, end = host.posted[posted:]
    assert start.startswith(f"Weekly run `{second}` started at 2026-10-31T03:30Z")
    assert notice == (
        f"Weekly run `{second}` goes on without club news: its acquisition failed on the "
        "second start too. Its pages offer no manager's word, as a morning run's offer none. "
        f"Read `data/logs/weekly/{second}.club-news.log` on the scheduled host."
    )
    assert end == (
        f"Weekly run `{second}` ended at 2026-10-31T03:38Z with exit 0: {WAITS}. It took "
        f"8 min; {MEMORY}. {LIFTED}"
    )
    measured = _measured(workspace)[-1]
    assert (measured["run_id"], measured["exit_code"], measured["stage"]) == (second, 0, "")
    # Nothing starts a third time.
    assert _main(workspace, "2026-10-31T03:45:00Z", host, *HOST_TIMES) == 0
    assert len(host.posted) == posted + 3


@pytest.mark.parametrize("fails", ["news_exit", "config_exit"])
def test_a_first_start_that_leaves_a_second_no_time_goes_on_without_club_news(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fails: str
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={8}))
    started = workspace / "data" / "runtime" / "weekly-schedule" / "started"
    # Refused at 03:26: a second start is due at 03:46, the tick that makes it is the one at
    # 04:00, and seconds past 04:00 a run of 7 h no longer fits the deadline at 11:00.
    host = _Host(minutes=26, release_exit=0)
    setattr(host, fails, 1)
    assert _main(workspace, "2026-10-31T03:00:00Z", host, *HOST_TIMES, "--release") == 0
    assert [path.name for path in started.iterdir()] == [f"{GW9_FINAL}.json"]
    run = "2026-27-gw09-friday-20261031T0300Z"
    _went_on_without_news(workspace, run, host.commands[-1], capsys.readouterr().out)
    # A configuration that fails its check is the same failure: no page was read.
    steps = (
        ["--check-config"] if fails == "config_exit" else ["--check-config", "--roster-snapshot"]
    )
    assert [arguments[0] for arguments in host.news] == steps
    assert host.released == [run]
    _, notice, end = host.posted
    assert notice == (
        f"Weekly run `{run}` goes on without club news: its acquisition failed, and a second "
        "start would no longer fit before the deadline. Its pages offer no manager's word, as "
        f"a morning run's offer none. Read `data/logs/weekly/{run}.club-news.log` on the "
        "scheduled host."
    )
    assert end.startswith(f"Weekly run `{run}` ended at 2026-10-31T03:26Z with exit 0: its release")
    # A minute sooner the second start is due at 03:45, a tick of its own: refused, and its
    # marker left.
    early = _workspace(tmp_path / "early")
    (early / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    (early / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={8}))
    sooner = _Host(minutes=25)
    setattr(sooner, fails, 1)
    assert _main(early, "2026-10-31T03:00:00Z", sooner, *HOST_TIMES, "--release") == 2
    assert sooner.commands == [["git", "pull", "-q", "--ff-only"]]
    assert sorted(path.name for path in (early / gate.SCHEDULE_STATE / "started").iterdir()) == [
        f"{GW9_FINAL}-news-refused-20261031T0325Z.json",
        f"{GW9_FINAL}.json",
    ]
    assert sooner.posted[-1].endswith(
        "once more from 2026-10-31T03:45Z, if a run still fits before the deadline."
    )
    # The tick at 03:45 makes that start, and one at 04:00 would not have.
    events = gate.schedule_events(_bootstrap(DEADLINES))
    held = [GW9_FINAL, f"{GW9_FINAL}-news-refused-20261031T0325Z"]
    for tick, action in (("2026-10-31T03:45:04Z", "final"), ("2026-10-31T04:00:04Z", "none")):
        decision = gate.decide(
            events,
            datetime.fromisoformat(tick),
            "2026-27",
            held,
            settled={8},
            lead_hours=8.0,
            run_hours=7.0,
        )
        assert decision.action == action


def test_an_error_the_acquisition_raises_is_a_refusal_and_not_the_end_of_the_tick(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Left to escape, it ended the tick after the start marker: no second start, no run."""

    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={8}))
    started = workspace / "data" / "runtime" / "weekly-schedule" / "started"
    host = _Host(minutes=8)

    def broken(arguments: list[str]) -> int:
        host.news.append(arguments)
        if "--check-config" in arguments:
            return 0
        print("read 3 pages")
        raise KeyError("candidates")

    host.acquire = broken  # type: ignore[method-assign]
    assert _main(workspace, "2026-10-31T03:00:00Z", host, *HOST_TIMES) == 2
    assert sorted(path.name for path in started.iterdir()) == [
        f"{GW9_FINAL}-news-refused-20261031T0308Z.json",
        f"{GW9_FINAL}.json",
    ]
    first = "2026-27-gw09-friday-20261031T0300Z"
    said = capsys.readouterr().out
    assert "Refused: Club-news acquisition raised KeyError: 'candidates'." in said
    logged = (workspace / gate.WEEKLY_LOGS / f"{first}.club-news.log").read_text(encoding="utf-8")
    assert "read 3 pages\n" in logged
    assert "Traceback (most recent call last)" in logged
    assert "KeyError: 'candidates'" in logged
    # The second start raises too, and the week is decided without club news.
    assert _main(workspace, "2026-10-31T03:30:00Z", host, *HOST_TIMES) == 0
    second = "2026-27-gw09-friday-20261031T0330Z"
    _went_on_without_news(workspace, second, host.commands[-1], capsys.readouterr().out)


def test_a_second_start_runs_the_week_once_club_news_answers(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "data" / "snapshots" / "fpl-live-20261031").mkdir(parents=True)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(DEADLINES, settled={8}))
    host = _Host(news_exit=1, minutes=8)
    assert _main(workspace, "2026-10-31T03:00:00Z", host, *HOST_TIMES) == 2
    host.news_exit = 0
    assert _main(workspace, "2026-10-31T03:30:00Z", host, *HOST_TIMES) == 0
    weekly = [
        command for command in host.commands if "squadopt.platform.weekly_operations" in command
    ]
    assert len(weekly) == 1
    assert "--rotation-capture" in weekly[0]
    assert "the final run for gameweek 9, with club news" in host.posted[-2]
    assert not [text for text in host.posted if "without club news" in text]


# The season's end: after the last deadline the gate waits for the game's check and then takes
# the season-end capture itself, tried again after a failure, and rests once it is taken. Every
# such tick exits 0; what fails reaches a person through #1093 and the measurements.
AFTER_THE_LAST = "2027-05-24T09:15:00Z"
SEASON_END_ID = "fpl-live-20270524T091600Z-0123456789ab"
TAKEN_LINE = (
    f"Season-end capture {SEASON_END_ID} of 2026-27: gameweek 38 finished and checked, the live "
    "documents of gameweeks 1 to 38 read, the standings of 1 league(s)."
)
HAND = (
    "The game serves only its present season, so the capture must be taken before the next "
    'season opens: "The season\'s end" in deploy/weekly-schedule/README.md says how to take it '
    "by hand."
)
DAILY = "This alarm is posted once a UTC day while it lasts."


def _season_end(
    now: str, markers: Collection[str] = (), settled: Collection[int] = (38,)
) -> gate.SeasonEnd | None:
    events = gate.schedule_events(_bootstrap(THIS_SEASON, settled))
    return gate.plan_season_end(
        events, datetime.fromisoformat(now), "2026-27", frozenset(markers), frozenset(settled)
    )


def _attempt(stamp: str) -> str:
    return f"season-end-2026-27-attempt-{stamp}"


def _log(stamp: str) -> str:
    return f"data/logs/weekly/{_attempt(stamp)}.log"


def test_the_season_end_waits_for_the_check_captures_once_and_then_rests() -> None:
    # A deadline ahead: the season's ordinary ticks decide, and no bootstrap deadline at all is
    # left to `decide`, which refuses it.
    assert _season_end("2027-05-23T14:45:00Z") is None
    assert (
        gate.plan_season_end((), datetime.fromisoformat(AFTER_THE_LAST), "2026-27", [], []) is None
    )

    waiting = _season_end(AFTER_THE_LAST, settled=())
    assert waiting is not None
    assert (waiting.action, waiting.last) == ("wait", 38)
    assert waiting.deadline == datetime.fromisoformat("2027-05-23T15:00:00Z")
    assert waiting.reason.startswith("the game does not yet call gameweek 38 finished and checked")

    first = _season_end(AFTER_THE_LAST)
    assert first == gate.SeasonEnd(
        "capture",
        38,
        datetime.fromisoformat("2027-05-23T15:00:00Z"),
        "gameweek 38 is finished and checked: attempt 1 of 12 at the season-end capture",
        marker=_attempt("20270524T0915Z"),
    )

    taken = _season_end("2027-06-02T10:00:00Z", ["season-end-2026-27", _attempt("20270524T0915Z")])
    assert taken is not None and taken.action == "taken"
    # Another season's capture or attempt says nothing about this one.
    other = _season_end(AFTER_THE_LAST, ["season-end-2025-26", "season-end-2025-26-attempt-x"])
    assert other == first


def test_a_check_missing_three_days_after_the_last_deadline_is_overdue() -> None:
    waiting = _season_end("2027-05-26T14:59:00Z", settled=())
    assert waiting is not None and waiting.action == "wait"
    overdue = _season_end("2027-05-26T15:00:00Z", settled=())
    assert overdue is not None
    assert (overdue.action, overdue.marker, overdue.first) == (
        "overdue",
        "season-end-2026-27-overdue",
        True,
    )
    assert "still not finished and checked in the bootstrap the gate decides on, 72 h" in (
        overdue.reason
    )
    later = _season_end("2027-05-27T15:00:00Z", ["season-end-2026-27-overdue"], settled=())
    assert later is not None and (later.action, later.first) == ("overdue", False)
    # Once the check lands the capture starts, however late.
    late = _season_end("2027-06-03T15:00:00Z", ["season-end-2026-27-overdue"])
    assert late is not None and late.action == "capture"


def test_a_failed_season_end_capture_is_tried_every_two_hours_then_without_members() -> None:
    one = [_attempt("20270524T0915Z")]
    waiting = _season_end("2027-05-24T11:00:00Z", one)
    assert waiting is not None and waiting.action == "retry"
    assert waiting.reason == (
        "the season-end capture from 2027-05-24T09:15Z failed; the next attempt from "
        "2027-05-24T11:15Z"
    )
    second = _season_end("2027-05-24T11:15:00Z", one)
    assert second is not None
    assert (second.action, second.without_members) == ("capture", False)
    assert second.marker == _attempt("20270524T1115Z")

    third = _season_end("2027-05-24T13:15:00Z", [*one, _attempt("20270524T1115Z")])
    assert third is not None and (third.action, third.without_members) == ("capture", True)
    assert third.reason.endswith(
        "attempt 3 of 12 at the season-end capture, with the game's own documents only"
    )

    stamps = [f"20270524T{hour:02d}15Z" for hour in range(0, 24, 2)]
    spent = _season_end("2027-05-26T09:00:00Z", [_attempt(stamp) for stamp in stamps])
    assert spent is not None and spent.action == "spent"
    assert spent.marker == _attempt("20270524T2215Z")
    assert spent.reason == (
        "all 12 attempts at the season-end capture failed, the last from 2027-05-24T22:15Z; "
        "the gate tries no more, so take it by hand"
    )


class _SeasonEndHost(_Host):
    """The gate's host after the last deadline: the season-end command writes its success line
    to its log when `capture_exit` is 0, naming `season`, as `capture_season_end` prints it."""

    def __init__(
        self,
        capture_exit: int = 0,
        *,
        named: bool = True,
        season: str = "2026-27",
        pull_exit: int = 0,
    ) -> None:
        super().__init__(pull_exit=pull_exit)
        self.capture_exit = capture_exit
        self.named = named
        self.season = season

    def runner(self, arguments: Sequence[str], cwd: Path, log: Path) -> int:
        self.commands.append(list(arguments))
        if gate.SEASON_END_MODULE not in arguments:
            return self.pull()
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            handle.write("forecast record: gameweek 38 read\n")
            if self.capture_exit == 0 and self.named:
                handle.write(TAKEN_LINE.replace("of 2026-27:", f"of {self.season}:") + "\n")
        return self.capture_exit


def _season_end_workspace(tmp_path: Path, settled: Collection[int] = (38,)) -> Path:
    workspace = _workspace(tmp_path)
    (workspace / "bootstrap.json").write_bytes(_bootstrap(THIS_SEASON, settled))
    return workspace


def _capture_command(workspace: Path, *extra: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "scripts.capture_season_end",
        "--workspace",
        str(workspace),
        *extra,
    ]


def _measured(workspace: Path) -> list[dict[str, object]]:
    path = workspace / gate.MEASUREMENTS
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_after_the_last_deadline_a_tick_waits_for_the_check_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, host = _season_end_workspace(tmp_path, settled=()), _SeasonEndHost()
    assert _main(workspace, AFTER_THE_LAST, host) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        "gate at 2027-05-24T09:15Z: 2026-27 is over, gameweek 38's deadline 2027-05-23T15:00Z "
        "was its last",
        "season end: wait (the game does not yet call gameweek 38 finished and checked; the "
        "season-end capture waits for it)",
    ]
    assert (host.commands, host.posted) == ([], [])
    assert not (workspace / "data").exists()


def test_a_dry_run_names_the_capture_or_the_report_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost()
    assert _main(workspace, AFTER_THE_LAST, host, "--dry-run") == 0
    assert f"would run: {' '.join(_capture_command(workspace))}" in capsys.readouterr().out
    late = _season_end_workspace(tmp_path / "late", settled=())
    assert _main(late, "2027-05-27T09:15:00Z", host, "--dry-run") == 0
    assert "season end: overdue (" in capsys.readouterr().out
    assert (host.commands, host.posted) == ([], [])
    assert not (workspace / "data").exists() and not (late / "data").exists()


def test_the_gate_takes_the_season_end_capture_once_posts_its_id_and_then_rests(
    tmp_path: Path,
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost()
    started = workspace / gate.SCHEDULE_STATE / "started"
    assert _main(workspace, AFTER_THE_LAST, host) == 0
    assert host.commands == [["git", "pull", "-q", "--ff-only"], _capture_command(workspace)]
    log = _log("20270524T0915Z")
    taken = json.loads((started / "season-end-2026-27.json").read_text(encoding="utf-8"))
    assert taken == {
        "season": "2026-27",
        "gameweek": 38,
        "without_members": False,
        "log": log,
        "started_at_utc": "2027-05-24T09:15Z",
        "ended_at_utc": "2027-05-24T10:59Z",
        "exit_code": 0,
        "snapshot_id": SEASON_END_ID,
    }
    attempt = started / f"{_attempt('20270524T0915Z')}.json"
    assert json.loads(attempt.read_text(encoding="utf-8")) == taken
    assert host.posted == [
        f"Season-end capture `{SEASON_END_ID}` of 2026-27 taken by the gate at "
        f"2027-05-24T10:59Z, with the members' documents and the listed leagues' standings (log "
        f'`{log}`). Next, by a person, as "The season\'s end" in deploy/weekly-schedule/'
        "README.md says: check the backup's copy after the next nightly backup, copy the capture "
        "to the PC, settle the forecast record from it, and stop the gate's timer until the next "
        "season."
    ]
    [measured] = _measured(workspace)
    assert {key: measured[key] for key in ("run_id", "action", "exit_code", "stage")} == {
        "run_id": _attempt("20270524T0915Z"),
        "action": "season-end",
        "exit_code": 0,
        "stage": "",
    }

    # Every later tick rests: nothing runs and nothing more is posted or measured.
    for now in ("2027-05-24T09:30:00Z", "2027-06-10T02:00:00Z"):
        assert _main(workspace, now, host) == 0
    assert len(host.commands) == 2 and len(host.posted) == 1 and len(_measured(workspace)) == 1


def test_a_failed_attempt_posts_its_own_alarm_and_the_gate_tries_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost(capture_exit=1)
    started = workspace / gate.SCHEDULE_STATE / "started"
    assert _main(workspace, AFTER_THE_LAST, host) == 0
    assert host.posted == [
        "Alarm: the season-end capture of 2026-27 failed at stage `season end`. At "
        "2027-05-24T09:15Z: attempt 1 of 12: the command exited 1; the gate tries again from "
        f"2027-05-24T11:15Z. Read `{_log('20270524T0915Z')}` on the scheduled host. {HAND} "
        f"{STAYS}"
    ]
    attempt = json.loads(
        (started / f"{_attempt('20270524T0915Z')}.json").read_text(encoding="utf-8")
    )
    assert (attempt["exit_code"], "snapshot_id" in attempt) == (1, False)
    assert not (started / "season-end-2026-27.json").exists()
    assert [(line["exit_code"], line["stage"]) for line in _measured(workspace)] == [
        (1, "season end")
    ]

    # Before the next attempt: the tick runs nothing and posts nothing, and still exits 0.
    capsys.readouterr()
    assert _main(workspace, "2027-05-24T10:00:00Z", host) == 0
    assert "season end: retry (" in capsys.readouterr().out
    assert len(host.commands) == 2 and len(host.posted) == 1

    # Each attempt posts its own alarm; the third takes the game's own documents only.
    assert _main(workspace, "2027-05-24T11:15:00Z", host) == 0
    assert host.commands[-1] == _capture_command(workspace)
    assert "attempt 2 of 12: the command exited 1" in host.posted[-1]
    assert _main(workspace, "2027-05-24T13:15:00Z", host) == 0
    assert host.commands[-1] == _capture_command(workspace, "--without-members")
    assert "attempt 3 of 12: the command exited 1" in host.posted[-1]
    assert _log("20270524T1315Z") in host.posted[-1]

    # An attempt that succeeds ends it: its line is the newest, with exit 0.
    host.capture_exit = 0
    assert _main(workspace, "2027-05-24T15:15:00Z", host) == 0
    assert host.commands[-1] == _capture_command(workspace, "--without-members")
    taken = json.loads((started / "season-end-2026-27.json").read_text(encoding="utf-8"))
    assert (taken["snapshot_id"], taken["without_members"]) == (SEASON_END_ID, True)
    assert "with the game's own documents only" in host.posted[-1]
    assert [line["exit_code"] for line in _measured(workspace)] == [1, 1, 1, 0]


def test_after_twelve_failed_attempts_the_gate_stops_and_posts_once_a_day(
    tmp_path: Path,
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost()
    started = workspace / gate.SCHEDULE_STATE / "started"
    started.mkdir(parents=True)
    for hour in range(0, 24, 2):
        (started / f"{_attempt(f'20270524T{hour:02d}15Z')}.json").write_text("{}", "utf-8")
    assert _main(workspace, "2027-05-25T08:00:00Z", host) == 0
    assert host.posted == [
        "Alarm: the season-end capture of 2026-27 stopped at stage `season end`. At "
        "2027-05-25T08:00Z: all 12 attempts at the season-end capture failed, the last from "
        "2027-05-24T22:15Z; the gate tries no more, so take it by hand. Read "
        f"`{_log('20270524T2215Z')}` on the scheduled host. {HAND} {DAILY} {STAYS}"
    ]
    assert _main(workspace, "2027-05-25T20:00:00Z", host) == 0
    assert len(host.posted) == 1
    assert _main(workspace, "2027-05-26T00:00:00Z", host) == 0
    assert len(host.posted) == 2
    assert host.commands == [] and _measured(workspace) == []


def test_a_check_the_gate_never_sees_is_reported_from_the_copy_it_holds(tmp_path: Path) -> None:
    """The game's answers fail for days: the gate decides on its last copy, which never shows
    the check, and says so three days after the deadline instead of waiting in silence."""

    workspace, host = _season_end_workspace(tmp_path, settled=()), _SeasonEndHost()
    state = workspace / gate.SCHEDULE_STATE
    state.mkdir(parents=True)
    (state / "bootstrap.json").write_bytes(_bootstrap(THIS_SEASON))

    def unreachable() -> bytes:
        raise DataSourceError("Could not reach the game: timed out")

    def tick(now: str) -> int:
        return gate.main(
            ["--workspace", str(workspace), "--now", now],
            runner=host.runner,
            acquire=host.acquire,
            read_bootstrap=unreachable,
            read_fixtures=lambda gameweek: pytest.fail("no fixture list is read"),
            release=host.release,
            notify=host.notify,
            clock=host.clock,
            peaks=host.peaks,
        )

    assert tick("2027-05-25T09:15:00Z") == 0
    assert host.posted == []
    assert tick("2027-05-27T09:15:00Z") == 0
    overdue_log = "data/logs/weekly/season-end-2026-27-overdue.log"
    assert host.posted == [
        "Alarm: the season-end capture of 2026-27 is overdue at stage `season end`. At "
        "2027-05-27T09:15Z: gameweek 38 is still not finished and checked in the bootstrap the "
        "gate decides on, 90 h after its deadline, so the season-end capture cannot start; read "
        "the game's bootstrap and the gate's journal (a read that fails leaves the gate on its "
        f"last copy). Read `{overdue_log}` on the scheduled host. {HAND} {DAILY} {STAYS}"
    ]
    assert (workspace / overdue_log).read_text(encoding="utf-8").startswith("2027-05-27T09:15Z ")
    [line] = _measured(workspace)
    assert (line["run_id"], line["exit_code"]) == ("season-end-2026-27-overdue", 1)
    assert tick("2027-05-27T21:15:00Z") == 0
    assert tick("2027-05-28T00:15:00Z") == 0
    assert len(host.posted) == 2 and len(_measured(workspace)) == 1
    assert host.commands == []


def test_a_record_the_gate_cannot_write_is_refused_and_posted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost()

    def full(path: Path, document: dict[str, object]) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr(gate, "write_document", full)
    assert _main(workspace, AFTER_THE_LAST, host) == 2
    assert host.commands == []
    assert host.posted == [
        "Alarm: the season-end capture of 2026-27 was refused at stage `season end`. At "
        "2027-05-24T09:15Z: the gate could not write its records (No space left on device). "
        f"{HAND} {DAILY} {STAYS}"
    ]


def test_a_taken_capture_is_posted_before_its_marker_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost()
    write = gate.write_document

    def full_at_the_taken_marker(path: Path, document: dict[str, object]) -> None:
        if path.name == "season-end-2026-27.json":
            raise OSError("No space left on device")
        write(path, document)

    monkeypatch.setattr(gate, "write_document", full_at_the_taken_marker)
    assert _main(workspace, AFTER_THE_LAST, host) == 2
    assert host.posted[0].startswith(f"Season-end capture `{SEASON_END_ID}` of 2026-27 taken")
    assert "could not write its records" in host.posted[1]


@pytest.mark.parametrize(
    ("host", "failure"),
    [
        (
            _SeasonEndHost(named=False),
            "the command exited 0 but its log names no season-end capture",
        ),
        (
            _SeasonEndHost(season="2025-26"),
            "the command exited 0 but its log names no season-end capture",
        ),
        (_SeasonEndHost(capture_exit=-9), "the command exited -9"),
    ],
)
def test_a_capture_that_names_no_id_of_this_season_or_dies_is_a_failed_attempt(
    tmp_path: Path, host: _SeasonEndHost, failure: str
) -> None:
    workspace = _season_end_workspace(tmp_path)
    assert _main(workspace, AFTER_THE_LAST, host) == 0
    assert f"attempt 1 of 12: {failure}" in host.posted[0]
    assert not (workspace / gate.SCHEDULE_STATE / "started" / "season-end-2026-27.json").exists()
    assert _measured(workspace)[0]["exit_code"] != 0


def test_a_checkout_that_does_not_move_is_a_failed_attempt_with_no_capture(tmp_path: Path) -> None:
    workspace, host = _season_end_workspace(tmp_path), _SeasonEndHost(pull_exit=1)
    assert _main(workspace, AFTER_THE_LAST, host) == 0
    assert host.commands == [["git", "pull", "-q", "--ff-only"]]
    assert "attempt 1 of 12: the checkout did not fast-forward" in host.posted[0]
    [line] = _measured(workspace)
    assert (line["exit_code"], line["stage"]) == (2, "checkout")

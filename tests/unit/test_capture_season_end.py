"""The season-end capture is taken after the last deadline, once the game has checked the last
gameweek, from the weekly run's stores; and it is read back, as the forecast record reads it,
before it is called that."""

import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from scripts import capture_season_end as season_end

from squadopt.application.capture_entries import forecast_capture_reading
from squadopt.application.entries import ENTRY_REGISTRY_CONTRACT_VERSION
from squadopt.contracts.league_list import LEAGUE_LIST_CONTRACT_VERSION
from squadopt.data.errors import DataError, DataSourceError
from squadopt.data.snapshots import SnapshotMetadata, read_snapshot, write_snapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    FPL_LIVE_SOURCE,
    live_payload,
)
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp
from squadopt.platform import fpl_capture, weekly_schedule

#: The host's league list names one league with the device menu; the second has the default.
LEAGUE_LIST = [
    {"league_id": 352490, "menu": "device", "legacy_advice_records": True},
    {"league_id": 917},
]
LEAGUES = (352490, 917)
SEASON = "2026-27"
WEEKS = 38
OPENING = datetime(2026, 8, 21, 17, 30, tzinfo=UTC)
NEXT_OPENING = datetime(2027, 8, 20, 17, 30, tzinfo=UTC)
BOOTSTRAP_URL = fpl_capture.ENDPOINTS[BOOTSTRAP_PAYLOAD]
WITH_AND_WITHOUT_MEMBERS = pytest.mark.parametrize("options", [(), ("--without-members",)])


def _utc(instant: datetime) -> str:
    return instant.isoformat().replace("+00:00", "Z")


def _deadline(week: int, opening: datetime = OPENING) -> str:
    return _utc(opening + timedelta(weeks=week - 1))


#: Six days after the last deadline: every match is played and the game has had time to check.
AFTER_THE_SEASON = _utc(OPENING + timedelta(weeks=WEEKS - 1, days=6))
#: Five minutes later: the capture is stamped after every read, so later than the pre-check.
STAMPED = _utc(OPENING + timedelta(weeks=WEEKS - 1, days=6, minutes=5))
#: An hour before the last deadline.
BEFORE_THE_LAST_DEADLINE = _utc(OPENING + timedelta(weeks=WEEKS - 1, hours=-1))
#: A day before gameweek 20's deadline, in the middle of the season.
BEFORE_GAMEWEEK_20 = _utc(OPENING + timedelta(weeks=19, days=-1))
#: A month before the next season's first deadline, once the game has moved on to it.
NEXT_SUMMER = _utc(NEXT_OPENING - timedelta(days=31))


def _bootstrap(
    *, finished: bool = True, checked: bool = True, opening: datetime = OPENING, over: bool = True
) -> bytes:
    """A season of 38 weekly deadlines. ``finished`` and ``checked`` describe the last week;
    ``over`` says whether the weeks before it are finished and checked."""

    events = [
        {
            "id": week,
            "deadline_time": _deadline(week, opening),
            "finished": (over and week < WEEKS) or (week == WEEKS and finished),
            "data_checked": (over and week < WEEKS) or (week == WEEKS and checked),
        }
        for week in range(1, WEEKS + 1)
    ]
    teams = [{"id": 1, "code": 3, "name": "Arsenal", "short_name": "ARS"}]
    elements = [
        {
            "id": 1,
            "code": 100,
            "first_name": "A",
            "second_name": "Player",
            "team": 1,
            "element_type": 3,
            "now_cost": 55,
            "status": "a",
            "chance_of_playing_next_round": 100,
            "news": "",
        }
    ]
    return json.dumps({"events": events, "teams": teams, "elements": elements}).encode("utf-8")


def _edited(bootstrap: bytes, edit: Callable[[dict[str, Any]], None]) -> bytes:
    document = json.loads(bootstrap)
    edit(document)
    return json.dumps(document).encode("utf-8")


#: The game once it has moved on: next season's deadlines, none of them passed.
NEXT_SEASON = _bootstrap(finished=False, checked=False, opening=NEXT_OPENING, over=False)

#: A live document the record reads to an outcome: element 1, code 100, scores 6.
LIVE = json.dumps(
    {"elements": [{"id": 1, "stats": {"minutes": 90, "starts": 1, "total_points": 6}}]}
).encode("utf-8")
#: The season's fixture list once it is played: one match a week, every one finished.
FIXTURES = json.dumps(
    [
        {"id": week, "event": week, "finished": True, "kickoff_time": _deadline(week)}
        for week in range(1, WEEKS + 1)
    ]
).encode("utf-8")


def _standings(league: int) -> bytes:
    return json.dumps(
        {
            "league": {"id": league},
            "last_updated_data": AFTER_THE_SEASON,
            "standings": {
                "page": 1,
                "has_next": False,
                "results": [
                    {
                        "entry": 11,
                        "entry_name": "Eleven",
                        "player_name": "Manager",
                        "rank": 1,
                        "rank_sort": 1,
                    }
                ],
            },
        }
    ).encode("utf-8")


def _workspace(tmp_path: Path, *, entries: list[dict[str, Any]] | None = None) -> Path:
    """A weekly checkout's shape: the published season, the league list and an entry registry,
    empty unless ``entries`` are given."""

    workspace = tmp_path / "weekly"
    (workspace / "config").mkdir(parents=True)
    (workspace / "config" / "leagues.json").write_text(
        json.dumps({"contract_version": LEAGUE_LIST_CONTRACT_VERSION, "leagues": LEAGUE_LIST}),
        encoding="utf-8",
    )
    registry = workspace / "data" / "entries" / "registry.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(
        json.dumps({"contract_version": ENTRY_REGISTRY_CONTRACT_VERSION, "entries": entries or []}),
        encoding="utf-8",
    )
    fixtures = workspace / "web" / "public" / "data" / "fixtures.json"
    fixtures.parent.mkdir(parents=True)
    fixtures.write_text(json.dumps({"payload": {"season": SEASON}}), encoding="utf-8")
    return workspace


def _world(bootstraps: list[bytes], requested: list[str]) -> Callable[..., bytes]:
    """The game as the capture reads it; each bootstrap read takes the next of ``bootstraps``
    and the last one is kept. It serves no member's documents."""

    def fake_fetch(url: str, **_: Any) -> bytes:
        requested.append(url)
        if url == BOOTSTRAP_URL:
            return bootstraps.pop(0) if len(bootstraps) > 1 else bootstraps[0]
        if url.endswith("fixtures/"):
            return FIXTURES
        if "/live/" in url:
            return LIVE
        for league in LEAGUES:
            if f"/leagues-classic/{league}/" in url:
                return _standings(league)
        raise AssertionError(f"The test's game serves no {url}.")

    return fake_fetch


def _clock(monkeypatch: pytest.MonkeyPatch, now: str, *, stamp: str | None = None) -> None:
    """``now`` is the command's clock; the capture stamps itself ``stamp``, after its reads."""

    monkeypatch.setattr(season_end, "_now", lambda: now)
    monkeypatch.setattr(fpl_capture, "_utc_now", lambda: stamp or now)


def _no_capture(*_: Any, **__: Any) -> None:
    raise AssertionError("No capture may be taken.")


def _no_read(*_: Any, **__: Any) -> bytes:
    raise AssertionError("Nothing may be read.")


def _run(workspace: Path, *options: str) -> int:
    return season_end.main(["--workspace", str(workspace), *options])


def _season_payloads(**replaced: bytes | None) -> dict[str, bytes]:
    """A whole season-end capture's game documents; a name mapped to None is left out."""

    payloads = {BOOTSTRAP_PAYLOAD: _bootstrap(), FIXTURES_PAYLOAD: FIXTURES}
    payloads.update({live_payload(week): LIVE for week in range(1, WEEKS + 1)})
    for name, content in replaced.items():
        if content is None:
            payloads.pop(name, None)
        else:
            payloads[name] = content
    return payloads


def _writing(
    payloads: Mapping[str, bytes], *, captured_at_utc: str = STAMPED
) -> Callable[..., SnapshotMetadata]:
    """A capture that writes ``payloads`` as one snapshot, whatever the game serves."""

    def capture(snapshot_root: Path, **_: Any) -> SnapshotMetadata:
        return write_snapshot(
            snapshot_root,
            source=FPL_LIVE_SOURCE,
            captured_at_utc=captured_at_utc,
            payloads=dict(payloads),
        )

    return capture


def _only_capture(snapshots: Path) -> str:
    (identifier,) = [path.name for path in snapshots.iterdir()]
    return identifier


def _rejected(capsys: pytest.CaptureFixture[str]) -> str:
    """The error stream of a run whose written capture was refused; the success line, which
    names a capture as the season-end one, must not have been printed."""

    captured = capsys.readouterr()
    assert not any(line.startswith("Season-end capture") for line in captured.out.splitlines())
    return captured.err


def test_the_season_end_capture_holds_every_live_document_and_every_league(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    requested: list[str] = []
    _clock(monkeypatch, AFTER_THE_SEASON, stamp=STAMPED)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], requested))

    assert _run(workspace) == 0

    out = capsys.readouterr().out
    snapshots = workspace / "data" / "snapshots"
    identifier = _only_capture(snapshots)
    assert f"Season-end capture {identifier} of {SEASON}: " in out
    # The weekly gate takes this capture itself and knows it by this line alone.
    taken = [match[1] for match in weekly_schedule.SEASON_END_TAKEN.finditer(out)]
    assert taken == [identifier]
    assert "gameweek 38 finished and checked" in out
    assert "the live documents of gameweeks 1 to 38 read" in out
    assert "the standings of 2 league(s)." in out
    snapshot = read_snapshot(snapshots, identifier)
    assert snapshot.metadata.captured_at_utc == STAMPED
    assert {
        BOOTSTRAP_PAYLOAD,
        FIXTURES_PAYLOAD,
        *(live_payload(week) for week in range(1, WEEKS + 1)),
        *(f"league-{league}-standings.json" for league in LEAGUES),
    } <= set(snapshot.payloads)
    assert "https://fantasy.premierleague.com/api/event/38/live/" in requested
    assert fpl_capture.capture_gameweek(
        snapshot.payloads[BOOTSTRAP_PAYLOAD], as_of_utc=snapshot.metadata.captured_at_utc
    ) == (WEEKS + 1)
    reading = forecast_capture_reading(
        snapshot.payloads, snapshot_id=identifier, captured_at_utc=STAMPED
    )
    assert reading.season == SEASON
    last = reading.outcome(WEEKS)
    assert last is not None
    assert last.checked is True
    assert last.points == {100: 6}


def test_without_members_the_capture_holds_the_games_documents_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Neither the league list nor the entry registry is read, so neither has to be there."""

    workspace = _workspace(tmp_path)
    (workspace / "config" / "leagues.json").unlink()
    (workspace / "data" / "entries" / "registry.json").unlink()
    requested: list[str] = []
    _clock(monkeypatch, AFTER_THE_SEASON, stamp=STAMPED)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], requested))

    assert _run(workspace, "--without-members") == 0

    out = capsys.readouterr().out
    assert "no member documents and no league standings." in out
    snapshots = workspace / "data" / "snapshots"
    snapshot = read_snapshot(snapshots, _only_capture(snapshots))
    assert set(snapshot.payloads) == {
        BOOTSTRAP_PAYLOAD,
        FIXTURES_PAYLOAD,
        *(live_payload(week) for week in range(1, WEEKS + 1)),
    }
    assert not any("leagues-classic" in url or "/entry/" in url for url in requested)


def test_without_members_the_hosts_registry_and_league_list_are_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On the host both files are there and the registry names members; the fallback reads
    no member's document and no league's, which is what it is for."""

    workspace = _workspace(tmp_path, entries=[{"entry_id": 11, "label": "Eleven"}])
    requested: list[str] = []
    _clock(monkeypatch, AFTER_THE_SEASON, stamp=STAMPED)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], requested))

    assert _run(workspace, "--without-members") == 0

    assert "no member documents and no league standings." in capsys.readouterr().out
    assert not any("leagues-classic" in url or "/entry/" in url for url in requested)


@WITH_AND_WITHOUT_MEMBERS
@pytest.mark.parametrize(
    ("now", "week"), [(BEFORE_THE_LAST_DEADLINE, WEEKS), (BEFORE_GAMEWEEK_20, 20)]
)
def test_nothing_is_written_while_a_deadline_lies_ahead(
    options: tuple[str, ...],
    now: str,
    week: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = _workspace(tmp_path)
    requested: list[str] = []
    _clock(monkeypatch, now)
    bootstrap = _bootstrap(finished=False, checked=False, over=week == WEEKS)
    monkeypatch.setattr(fpl_capture, "fetch", _world([bootstrap], requested))
    monkeypatch.setattr(fpl_capture, "capture", _no_capture)

    assert _run(workspace, *options) == 1

    err = capsys.readouterr().err
    assert (
        f"No capture: gameweek {week}'s deadline, {_deadline(week)}, lies ahead. "
        "Nothing was written; run this again later." in err
    )
    assert requested == [BOOTSTRAP_URL]
    assert not (workspace / "data" / "snapshots").exists()


@pytest.mark.parametrize(("finished", "checked"), [(False, False), (True, False), (False, True)])
def test_nothing_is_written_before_the_game_checks_the_last_gameweek(
    finished: bool,
    checked: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = _workspace(tmp_path)
    requested: list[str] = []
    _clock(monkeypatch, AFTER_THE_SEASON)
    bootstrap = _bootstrap(finished=finished, checked=checked)
    monkeypatch.setattr(fpl_capture, "fetch", _world([bootstrap], requested))
    monkeypatch.setattr(fpl_capture, "capture", _no_capture)

    assert _run(workspace) == 1

    err = capsys.readouterr().err
    assert "the game does not yet call gameweek 38 finished and checked" in err
    assert "run this again later." in err
    assert requested == [BOOTSTRAP_URL]
    assert not (workspace / "data" / "snapshots").exists()


def test_once_the_game_serves_the_next_season_the_capture_can_no_longer_be_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    requested: list[str] = []
    _clock(monkeypatch, NEXT_SUMMER)
    monkeypatch.setattr(fpl_capture, "fetch", _world([NEXT_SEASON], requested))
    monkeypatch.setattr(fpl_capture, "capture", _no_capture)

    assert _run(workspace) == 1

    err = capsys.readouterr().err
    assert (
        "No capture: the game now serves season 2027-28, and the workspace publishes 2026-27. "
        "The game serves only its present season, so 2026-27's season-end capture can no "
        "longer be taken. Nothing was written." in err
    )
    assert "run this again later" not in err
    assert requested == [BOOTSTRAP_URL]
    assert not (workspace / "data" / "snapshots").exists()


@pytest.mark.parametrize(
    ("opening", "published", "served"),
    [(OPENING.replace(year=2025), SEASON, "2025-26"), (OPENING, "2027-28", SEASON)],
)
def test_a_game_on_another_season_than_the_published_one_writes_nothing(
    opening: datetime,
    published: str,
    served: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "web" / "public" / "data" / "fixtures.json").write_text(
        json.dumps({"payload": {"season": published}}), encoding="utf-8"
    )
    requested: list[str] = []
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap(opening=opening)], requested))
    monkeypatch.setattr(fpl_capture, "capture", _no_capture)

    assert _run(workspace) == 1

    err = capsys.readouterr().err
    assert (
        f"No capture: the game serves season {served}, and the workspace publishes "
        f"{published}. Nothing was written.\n" in err
    )
    assert "can no longer be taken" not in err
    assert requested == [BOOTSTRAP_URL]


def test_a_failed_bootstrap_read_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)

    def unreachable(url: str, **_: Any) -> bytes:
        raise DataSourceError(f"Could not reach {url}: timed out")

    monkeypatch.setattr(fpl_capture, "fetch", unreachable)
    monkeypatch.setattr(fpl_capture, "capture", _no_capture)

    assert _run(workspace) == 1

    assert f"No capture: Could not reach {BOOTSTRAP_URL}: timed out" in capsys.readouterr().err
    assert not (workspace / "data" / "snapshots").exists()


def test_the_capture_reads_the_weekly_runs_stores_and_its_league_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    seen: dict[str, Any] = {}

    def recording_capture(snapshot_root: Path, **options: Any) -> None:
        seen.update(options, snapshot_root=snapshot_root)
        raise DataError("stopped by the test")

    monkeypatch.setattr(fpl_capture, "capture", recording_capture)

    assert _run(workspace) == 1

    root = workspace.resolve()
    assert seen == {
        "snapshot_root": root / "data" / "snapshots",
        "archive_root": root / "data" / "raw" / "vaastav-fpl",
        "entry_registry": root / "data" / "entries" / "registry.json",
        "league_ids": LEAGUES,
    }
    assert "No season-end capture: stopped by the test" in capsys.readouterr().err


def test_a_write_the_file_system_refuses_is_reported_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))

    def refused_write(*_: Any, **__: Any) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fpl_capture, "capture", refused_write)

    assert _run(workspace) == 1

    assert "No season-end capture: [Errno 13] Permission denied" in capsys.readouterr().err


def test_a_capture_that_writes_nothing_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    monkeypatch.setattr(fpl_capture, "capture", lambda *_, **__: None)

    assert _run(workspace) == 1

    assert "No season-end capture: the capture wrote nothing." in _rejected(capsys)


def test_a_capture_that_reads_back_unchecked_stays_and_is_not_called_the_season_end_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The game's flags are read twice; the written capture's are the ones the record reads."""

    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON, stamp=STAMPED)
    bootstraps = [_bootstrap(), _bootstrap(checked=False)]
    monkeypatch.setattr(fpl_capture, "fetch", _world(bootstraps, []))

    assert _run(workspace) == 1

    err = _rejected(capsys)
    snapshots = workspace / "data" / "snapshots"
    identifier = _only_capture(snapshots)
    assert f"{identifier} was written to {snapshots}" in err
    assert "the game does not yet call gameweek 38 finished and checked" in err
    assert "It stays there; take another one later." in err
    read_snapshot(snapshots, identifier)  # still there, and still whole


def test_a_capture_of_the_next_season_is_not_this_seasons_end_and_no_later_one_can_be(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The game moves on between the pre-check's read and the capture's own."""

    workspace = _workspace(tmp_path)
    stamp = _utc(NEXT_OPENING - timedelta(days=31) + timedelta(minutes=5))
    _clock(monkeypatch, NEXT_SUMMER, stamp=stamp)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap(), NEXT_SEASON], []))

    assert _run(workspace) == 1

    err = _rejected(capsys)
    assert "the game now serves season 2027-28, and the workspace publishes 2026-27" in err
    assert "season-end capture can no longer be taken. It stays there.\n" in err
    assert "take another one later" not in err


def test_a_capture_stamped_before_the_last_deadline_is_not_the_season_end_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The written capture is judged at its own stamp, not at the command's clock."""

    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    capture = _writing(_season_payloads(), captured_at_utc=BEFORE_THE_LAST_DEADLINE)
    monkeypatch.setattr(fpl_capture, "capture", capture)

    assert _run(workspace) == 1

    err = _rejected(capsys)
    assert f"gameweek 38's deadline, {_deadline(WEEKS)}, lies ahead. It stays there" in err


def test_a_capture_whose_checksums_fail_does_not_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    write = _writing(_season_payloads())

    def damaged_capture(snapshot_root: Path, **options: Any) -> SnapshotMetadata:
        written = write(snapshot_root, **options)
        payload = Path(snapshot_root) / written.snapshot_id / "payloads" / live_payload(WEEKS)
        payload.write_bytes(b'{"elements": []}')
        return written

    monkeypatch.setattr(fpl_capture, "capture", damaged_capture)

    assert _run(workspace) == 1

    err = _rejected(capsys)
    snapshots = workspace / "data" / "snapshots"
    identifier = _only_capture(snapshots)
    assert f"{identifier} was written to {snapshots}" in err
    assert "it does not read back (" in err
    assert live_payload(WEEKS) in err
    assert (snapshots / identifier).is_dir()


def test_a_capture_without_a_bootstrap_does_not_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    capture = _writing(_season_payloads(**{BOOTSTRAP_PAYLOAD: None}))
    monkeypatch.setattr(fpl_capture, "capture", capture)

    assert _run(workspace) == 1

    assert f"it does not read back ('{BOOTSTRAP_PAYLOAD}')" in _rejected(capsys)


def test_a_bootstrap_field_of_the_wrong_type_is_reported_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The capture's own summary skips a player of an unknown position, so a null code is
    written; the record's reading of the codes then fails on it."""

    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))

    def null_code(document: dict[str, Any]) -> None:
        stranger = {**document["elements"][0], "id": 2, "code": None, "element_type": 5}
        document["elements"].append(stranger)

    payloads = _season_payloads(**{BOOTSTRAP_PAYLOAD: _edited(_bootstrap(), null_code)})
    monkeypatch.setattr(fpl_capture, "capture", _writing(payloads))

    assert _run(workspace) == 1

    err = _rejected(capsys)
    assert "it does not read back (" in err
    assert "It stays there; take another one later." in err


def test_a_capture_without_every_live_document_is_not_the_season_end_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    left_out: dict[str, bytes | None] = {live_payload(week): None for week in (1, 20, WEEKS)}
    monkeypatch.setattr(fpl_capture, "capture", _writing(_season_payloads(**left_out)))

    assert _run(workspace) == 1

    err = _rejected(capsys)
    assert "it holds no live document for gameweek 1, 20, 38. It stays there" in err
    read_snapshot(workspace / "data" / "snapshots", _only_capture(workspace / "data" / "snapshots"))


@WITH_AND_WITHOUT_MEMBERS
def test_every_live_document_the_record_cannot_read_is_named(
    options: tuple[str, ...],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))
    unreadable = _season_payloads(**{live_payload(week): b"{}" for week in (1, 20, WEEKS)})
    monkeypatch.setattr(fpl_capture, "capture", _writing(unreadable))

    assert _run(workspace, *options) == 1

    captured = capsys.readouterr()
    assert (
        "the forecast record reads no outcome of gameweek 1, 20, 38. It stays there; take "
        "another one later." in captured.err
    )
    assert "forecast record: gameweek 20 keeps its actual column" in captured.out
    assert not any(line.startswith("Season-end capture") for line in captured.out.splitlines())


def test_a_week_the_game_has_not_checked_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every match of gameweek 37 is played, so the record reads it, but the game has not
    checked it: the record would not take it as checked from this capture."""

    workspace = _workspace(tmp_path)
    _clock(monkeypatch, AFTER_THE_SEASON)
    monkeypatch.setattr(fpl_capture, "fetch", _world([_bootstrap()], []))

    def week_37_unchecked(document: dict[str, Any]) -> None:
        document["events"][36]["data_checked"] = False

    bootstrap = _edited(_bootstrap(), week_37_unchecked)
    monkeypatch.setattr(
        fpl_capture, "capture", _writing(_season_payloads(**{BOOTSTRAP_PAYLOAD: bootstrap}))
    )

    assert _run(workspace) == 1

    err = _rejected(capsys)
    assert "it shows gameweek 37 over but not checked. It stays there" in err


def test_a_missing_league_list_stops_before_anything_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "config" / "leagues.json").unlink()
    monkeypatch.setattr(fpl_capture, "fetch", _no_read)

    assert _run(workspace) == 1

    assert "No capture: No league list at" in capsys.readouterr().err


@pytest.mark.parametrize("content", [None, "{x"])
def test_a_workspace_that_publishes_no_season_stops_before_anything_is_read(
    content: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = _workspace(tmp_path)
    fixtures = workspace / "web" / "public" / "data" / "fixtures.json"
    if content is None:
        fixtures.unlink()
    else:
        fixtures.write_text(content, encoding="utf-8")
    monkeypatch.setattr(fpl_capture, "fetch", _no_read)

    assert _run(workspace) == 1

    err = capsys.readouterr().err
    assert err.startswith("No capture: ")
    assert "fixtures.json" in err
    assert not (workspace / "data" / "snapshots").exists()


def test_the_commands_clock_is_the_present_instant_in_utc() -> None:
    """The deadline test reads it; a clock that does not parse would read as the season over."""

    now = season_end._now()

    assert normalize_utc_timestamp(now, label="now") == now
    assert abs((as_instant(now) - datetime.now(UTC)).total_seconds()) < 5

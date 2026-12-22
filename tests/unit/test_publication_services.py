"""Installed publication services use named captures and preserve the public contracts."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import scripts.build_league_site as league_cli
import scripts.build_scoreboard as scoreboard_cli
import tests.unit.test_advice_worker as member_fixture
import tests.unit.test_backend_runtime as handoff_fixture
import tests.unit.test_source_vaastav as archive_fixture
from tests.unit.test_weekly_suggestion_eval import recorded

from squadopt.application import league_publication, league_views, scoreboard
from squadopt.application import weekly_suggestion_eval as review
from squadopt.application.advice_record import record_member_advice
from squadopt.application.league_publication import (
    LeaguePublicationRequest,
    check_device_plan_table,
    league_tree_capture,
    leagues_beside,
    prepare_league_publication,
    prepare_tracked_baselines,
    publish_league,
    remove_device_tables,
    settle_legacy_tree,
    write_device_plan_table,
)
from squadopt.application.ports.advice_records import AdviceRecordFiles
from squadopt.application.site_publication import SitePublicationRequest, publish_site
from squadopt.application.top100_weight import Top100Counts
from squadopt.contracts.league_tree import LeagueDirectoryError, PublishedLeague
from squadopt.data.errors import DataError
from squadopt.data.snapshots import read_snapshot, write_snapshot
from squadopt.data.sources.vaastav import SUPPORTED_SEASONS
from squadopt.live.recommendation import Projection
from squadopt.platform.publication_workers import league_mapper
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS, write_league_directory

NOW = datetime(2026, 8, 27, 10, tzinfo=UTC)


def publication_world(
    tmp_path: Path, *, complete_chip_calendar: bool = False
) -> LeaguePublicationRequest:
    """A capture, archive and handoff generated entirely from synthetic fixture builders."""

    snapshot_root = tmp_path / "snapshots"
    initial_id = member_fixture._capture_with_entries(snapshot_root)
    payloads = dict(read_snapshot(snapshot_root, initial_id).payloads)
    bootstrap = json.loads(payloads["bootstrap-static.json"])
    # The publication path additionally requires the source's final-score marker.
    # The worker fixture does not need it; no score has been confirmed in this fixture.
    for event in bootstrap["events"]:
        event["data_checked"] = False
    # Every real bootstrap states how far each price moved since the season's first
    # deadline; the per-capture device-plan table reads a start price from it.
    for index, element in enumerate(bootstrap["elements"]):
        element.setdefault("cost_change_start", (index % 3) - 1)
        # And each player's season points and ownership share, which the capture's
        # player figures are read from.
        element.setdefault("total_points", index)
        element.setdefault("selected_by_percent", f"{index % 60}.{index % 10}")
    if complete_chip_calendar:
        # Exercise the real capture-to-panel club join, not a projection-derived map.
        # These are synthetic fixtures covering the captured first-half chip windows.
        last = max(chip["stop_event"] for chip in bootstrap["chips"] if chip["start_event"] <= 2)
        deadline = datetime.fromisoformat(bootstrap["events"][-1]["deadline_time"])
        for week in range(4, last + 1):
            bootstrap["events"].append(
                {
                    "id": week,
                    "deadline_time": (deadline + timedelta(weeks=week - 3)).isoformat(),
                    "finished": False,
                    "data_checked": False,
                }
            )
        clubs = [team["id"] for team in bootstrap["teams"]]
        payloads["fixtures.json"] = json.dumps(
            [
                {
                    "id": week * 100 + pair,
                    "event": week,
                    "team_h": clubs[pair],
                    "team_a": clubs[pair + 1],
                    "finished": False,
                    "kickoff_time": None,
                }
                for week in range(2, last + 1)
                for pair in range(0, len(clubs), 2)
            ]
        ).encode("utf-8")
    payloads["bootstrap-static.json"] = json.dumps(bootstrap).encode("utf-8")
    snapshot_id = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc="2026-08-27T09:30:00Z",
        payloads=payloads,
    ).snapshot_id
    handoff = handoff_fixture._handoff(tmp_path / "handoffs", snapshot_id)
    archive = tmp_path / "archive"
    for season in SUPPORTED_SEASONS:
        archive_fixture._archive(
            tmp_path,
            [archive_fixture._gameweek_row(round_=1), archive_fixture._gameweek_row(round_=2)],
            season=season,
        )
    registry = tmp_path / "registry.json"
    registry.write_text(
        json.dumps(
            {
                "contract_version": "entry_registry_v1",
                "entries": [{"entry_id": member_fixture.ENTRY_ID, "label": "Synthetic member"}],
            }
        ),
        encoding="utf-8",
    )
    return LeaguePublicationRequest(
        snapshot_root=snapshot_root,
        snapshot_id=snapshot_id,
        archive_root=archive,
        registry_path=registry,
        out_dir=tmp_path / "site",
        league_id=352490,
        season=member_fixture.SEASON,
        gameweek=2,
        handoff_path=handoff,
        record_root=tmp_path / "records",
        rival_menu=False,
        now=NOW,
    )


def test_old_helpers_reexport_the_installed_owners() -> None:
    assert league_cli.member_points is league_publication.member_points
    assert league_cli.last_scored_gameweek is league_publication.last_scored_gameweek
    assert scoreboard_cli.scoreboard_payload is scoreboard.scoreboard_payload
    assert scoreboard_cli.CohortCapture is scoreboard.CohortCapture
    assert scoreboard_cli.CohortPicks is scoreboard.CohortPicks


def test_preparing_a_named_capture_neither_solves_nor_writes(tmp_path: Path) -> None:
    request = publication_world(tmp_path)
    # The panel is not needed for a dry run. Its absence would fail a real publication.
    request = replace(request, archive_root=tmp_path / "not-present")
    prepared = prepare_league_publication(request, capture_reader=FILE_CAPTURE_READER)
    assert prepared.request.snapshot_id == request.snapshot_id
    assert prepared.inputs.deadline.gameweek == 2
    assert len(prepared.registrations) == 1
    assert not request.out_dir.exists()
    assert request.record_root is not None and not request.record_root.exists()


@pytest.mark.parametrize("previous", [2, 0, None])
def test_preparation_carries_the_captured_previous_rank(
    tmp_path: Path, previous: int | None
) -> None:
    request = publication_world(tmp_path)
    snapshot = read_snapshot(request.snapshot_root, request.snapshot_id)
    payloads = dict(snapshot.payloads)
    payloads["league-352490-standings.json"] = json.dumps(
        {
            "league": {"id": 352490},
            "standings": {
                "has_next": False,
                "results": [
                    {
                        "entry": member_fixture.ENTRY_ID,
                        "entry_name": "Synthetic member",
                        "player_name": "Manager",
                        "rank": 1,
                        "last_rank": previous,
                    }
                ],
            },
        }
    ).encode("utf-8")
    snapshot_id = write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc=snapshot.metadata.captured_at_utc,
        payloads=payloads,
    ).snapshot_id
    prepared = prepare_league_publication(
        replace(request, snapshot_id=snapshot_id), capture_reader=FILE_CAPTURE_READER
    )
    assert prepared.standings[member_fixture.ENTRY_ID].last_rank == (previous or None)
    # This payload states no league name, and none is made up at this level.
    assert prepared.league_name is None


def test_preparation_calls_the_league_by_the_name_its_standings_state(tmp_path: Path) -> None:
    request = publication_world(tmp_path)
    snapshot = read_snapshot(request.snapshot_root, request.snapshot_id)
    payloads = dict(snapshot.payloads)
    payloads["league-352490-standings.json"] = json.dumps(
        {
            "league": {"id": 352490, "name": "  Friends of the solver  "},
            "standings": {
                "has_next": False,
                "results": [
                    {
                        "entry": member_fixture.ENTRY_ID,
                        "entry_name": "Synthetic member",
                        "player_name": "Manager",
                        "rank": 1,
                    }
                ],
            },
        }
    ).encode("utf-8")
    snapshot_id = write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc=snapshot.metadata.captured_at_utc,
        payloads=payloads,
    ).snapshot_id
    prepared = prepare_league_publication(
        replace(request, snapshot_id=snapshot_id), capture_reader=FILE_CAPTURE_READER
    )
    assert prepared.league_name == "Friends of the solver"


def test_installed_member_publication_and_pool_write_the_same_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    record_member_advice = league_views.record_member_advice

    def record_with_forecast(
        root: Path, record: Mapping[str, object], *, advice_records: AdviceRecordFiles
    ) -> Path:
        # Name a missing field before the immutable-record guard refuses a replay.
        assert "chip_forecast" in record, "Serial and pool publications must record chip_forecast"
        return record_member_advice(root, record, advice_records=advice_records)

    monkeypatch.setattr(league_views, "record_member_advice", record_with_forecast)
    request = publication_world(tmp_path, complete_chip_calendar=True)
    first = publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert first.report.rendered_count == 1
    assert first.gameweek == 2 and first.snapshot_id == request.snapshot_id
    assert all(path.is_file() for path in first.output_paths)
    assert any(path.name == "advice.json" for path in first.output_paths)
    assert any(path.name == "manifest.json" for path in first.output_paths)
    tree = request.out_dir / "data/leagues/352490"
    history = tree / "history" / f"{member_fixture.ENTRY_ID}.json"
    assert history in first.output_paths
    # The site's directory lists the league beside its tree.
    directory = request.out_dir / "data/leagues.json"
    assert directory in first.output_paths
    listed = json.loads(directory.read_text(encoding="utf-8"))
    assert listed["contract_version"] == "league_directory_v1"
    table = request.out_dir / "data" / "device" / request.snapshot_id / "device-plan.json"
    assert listed["payload"]["leagues"] == [
        {
            "league_id": 352490,
            "league_name": first.report.league_name,
            "season": first.season,
            "gameweek": first.gameweek,
            "path": "leagues/352490",
            "device_plan": f"device/{request.snapshot_id}/device-plan.json",
            "device_plan_sha256": hashlib.sha256(table.read_bytes()).hexdigest(),
        }
    ]
    assert listed["generated_at_utc"] == "2026-08-27T10:00:00Z"
    # The capture's own table, once beside the trees, in the league views' envelope.
    assert table in first.output_paths
    shared = json.loads(table.read_text(encoding="utf-8"))
    assert shared["contract_version"] == "provisional_league_ui_v1"
    assert shared["generated_at_utc"] == "2026-08-27T10:00:00Z"
    assert shared["payload"]["contract_version"] == "league_device_plan_v2"
    assert "league_id" not in shared["payload"]
    assert shared["payload"]["source_snapshot_id"] == request.snapshot_id
    copy = json.loads((tree / "device-plan.json").read_text(encoding="utf-8"))["payload"]
    assert copy["contract_version"] == "league_device_plan_v1" and copy["league_id"] == 352490
    assert [p["id"] for p in shared["payload"]["players"]] == [p["id"] for p in copy["players"]]
    assert all("element_id" in p and "start_tenths" in p for p in shared["payload"]["players"])
    # The capture's player figures stand beside the table, one row per player of it.
    figures_file = table.with_name("player-figures.json")
    assert figures_file in first.output_paths
    figures = json.loads(figures_file.read_text(encoding="utf-8"))
    assert figures["contract_version"] == "provisional_league_ui_v1"
    assert figures["generated_at_utc"] == "2026-08-27T10:00:00Z"
    assert figures["payload"]["contract_version"] == "player_figures_v1"
    assert figures["payload"]["source_snapshot_id"] == request.snapshot_id
    assert {p["element_id"] for p in shared["payload"]["players"]} <= {
        p["element_id"] for p in figures["payload"]["players"]
    }
    document = json.loads(history.read_text(encoding="utf-8"))
    assert document["payload"]["weeks"][0]["status"] == "unsettled"
    assert document["payload"]["weeks"][0]["advice_generated_at_utc"] == "2026-08-27T10:00:00Z"

    parallel = replace(
        request, out_dir=tmp_path / "parallel", baseline_record_root=tmp_path / "baselines"
    )
    baselines = prepare_tracked_baselines([parallel], capture_reader=FILE_CAPTURE_READER)
    with league_mapper(parallel, workers=2) as mapper:
        second = publish_league(
            parallel,
            mapper=mapper,
            baselines=baselines,
            league_documents=LEAGUE_DOCUMENTS,
            advice_records=ADVICE_RECORDS,
            capture_reader=FILE_CAPTURE_READER,
        )
    assert first.report.files == second.report.files
    for output in (request.out_dir, parallel.out_dir):
        index = output / "data/leagues/352490/advice" / str(member_fixture.ENTRY_ID) / "index.json"
        forecast = json.loads(index.read_text(encoding="utf-8"))["payload"]["chip_forecast"]
        assert forecast["status"] == "available", forecast
        assert forecast["source_snapshot_id"] == request.snapshot_id
        assert forecast["forecast"]["chips"]
    for name in first.report.files:
        assert (tree / name).read_bytes() == (
            parallel.out_dir / "data/leagues/352490" / name
        ).read_bytes()
    assert (
        history.read_bytes()
        == (
            parallel.out_dir / "data/leagues/352490/history" / f"{member_fixture.ENTRY_ID}.json"
        ).read_bytes()
    )


def test_with_top100_counts_the_capture_table_is_the_tree_copy_plus_its_own_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def counts(
        request: LeaguePublicationRequest, inputs: object, projection: Projection
    ) -> tuple[Top100Counts, None, str]:
        ids = [int(str(player)) for player in projection.table.player_id][:3]
        return (
            Top100Counts(
                counts={ids[0]: 60, ids[1]: 30, ids[2]: 1},
                table_sha256="a" * 64,
                cohort_snapshot_id="fpl-top100-x",
                picks_snapshot_id="fpl-elite-picks-x",
                picks_gameweek=1,
            ),
            None,
            "",
        )

    monkeypatch.setattr(league_publication, "load_publication_top100", counts)
    request = publication_world(tmp_path)
    publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    data = request.out_dir / "data"
    table = data / "device" / request.snapshot_id / "device-plan.json"
    shared = json.loads(table.read_text(encoding="utf-8"))["payload"]
    tree = data / "leagues" / "352490" / "device-plan.json"
    copy = json.loads(tree.read_text(encoding="utf-8"))["payload"]
    # Both documents carry the week's Top 100 inputs.
    assert shared["rules"]["top100"]["cohort_snapshot_id"] == "fpl-top100-x"
    assert sorted(p["top100_count"] for p in shared["players"] if p["top100_count"]) == [1, 30, 60]
    # Without its own fields the shared table is the tree's copy without its league, whole.
    for player in shared["players"]:
        del player["element_id"], player["start_tenths"]
    del shared["rules"]["chips"], shared["rules"]["transfers_cap"], shared["contract_version"]
    # The capture's availability is the shared table's alone: a page reads it with the
    # newest status before it solves, and the tree's copy is read by pages from before it.
    assert shared.pop("availability")["contract_version"] == "captured_availability_rule_v1"
    del copy["contract_version"], copy["league_id"]
    assert shared == copy


def test_the_history_counts_only_the_captures_the_published_trees_carried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    request = publication_world(tmp_path)
    assert request.season == "2026-27" and request.record_root is not None
    entry_id = member_fixture.ENTRY_ID
    bootstrap = json.loads(
        read_snapshot(request.snapshot_root, request.snapshot_id).payloads["bootstrap-static.json"]
    )
    deadline_utc = next(event["deadline_time"] for event in bootstrap["events"] if event["id"] == 1)
    deadline = datetime.fromisoformat(deadline_utc.replace("Z", "+00:00"))

    def before(hours: int) -> str:
        return (deadline - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Two gameweek 1 records, both before its deadline: the tree this publication replaces
    # carried the earlier one, and a later run recorded the other and never published it.
    for name, hours in (("published-gw1", 48), ("unpublished-gw1", 24)):
        record_member_advice(
            request.record_root,
            recorded(
                gameweek=1,
                entry_id=entry_id,
                captured=before(hours),
                published=before(hours - 1),
                name=name,
            ),
            advice_records=ADVICE_RECORDS,
        )
    unproven = review.select_record(
        request.record_root,
        season=request.season,
        gameweek=1,
        entry_id=entry_id,
        deadline_utc=deadline_utc,
    )
    assert unproven is not None and unproven["capture"]["snapshot_id"] == "unpublished-gw1"
    league = request.out_dir / "data/leagues/352490"
    page = {"payload": {"gameweek": 1, "source_snapshot_id": "published-gw1"}}
    (league / "entries").mkdir(parents=True)
    (league / "entries" / f"{entry_id}.json").write_text(json.dumps(page), encoding="utf-8")

    publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )

    history = json.loads((league / "history" / f"{entry_id}.json").read_text(encoding="utf-8"))
    weeks = {row["gameweek"]: row for row in history["payload"]["weeks"]}
    # This publication's own page names this week, the replaced tree's page the week before.
    assert weeks[2]["advice_snapshot_id"] == request.snapshot_id
    assert weeks[1]["advice_snapshot_id"] == "published-gw1"


def _legacy_members(league_id: int) -> dict[str, object]:
    return {
        "contract_version": "provisional_league_ui_v1",
        "generated_at_utc": "2026-08-20T10:00:00Z",
        "source_kind": "live",
        "payload": {"league_id": league_id, "members": []},
    }


def _standings_page(league_id: int, *entries: int) -> bytes:
    rows = [
        {"entry": entry, "entry_name": f"Team {entry}", "player_name": "M", "rank": rank}
        for rank, entry in enumerate(entries, start=1)
    ]
    return json.dumps(
        {
            "league": {"id": league_id, "name": f"League {league_id}"},
            "standings": {"has_next": False, "results": rows},
        }
    ).encode("utf-8")


def test_second_league_publishes_empty_histories_without_inventing_records(tmp_path: Path) -> None:
    request = publication_world(tmp_path)
    payloads = dict(read_snapshot(request.snapshot_root, request.snapshot_id).payloads)
    payloads["league-755941-standings.json"] = _standings_page(755941, member_fixture.ENTRY_ID)
    identifier = write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc="2026-08-27T09:30:00Z",
        payloads=payloads,
    ).snapshot_id
    result = publish_league(
        replace(
            request,
            league_id=755941,
            snapshot_id=identifier,
            handoff_path=handoff_fixture._handoff(tmp_path / "second-handoff", identifier),
            record_root=None,
            history_record_root=tmp_path / "empty-records",
            rival_menu=False,
        ),
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    history = request.out_dir / "data/leagues/755941/history" / f"{member_fixture.ENTRY_ID}.json"
    assert history in result.output_paths
    payload = json.loads(history.read_text())["payload"]
    assert payload["league_id"] == 755941 and payload["weeks"] == []
    assert not (tmp_path / "empty-records").exists()


def test_a_second_league_shows_no_week_only_the_recording_league_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The weekly run reads every league's histories from the one records root, whose paths
    name no league. A member of both leagues therefore has a week directory there for each
    week the recording league recorded; none of those weeks is the second league's."""

    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    world = publication_world(tmp_path)
    assert world.record_root is not None
    entry_id = member_fixture.ENTRY_ID
    # One capture serves both leagues, as in the weekly run, and the member is in both.
    payloads = dict(read_snapshot(world.snapshot_root, world.snapshot_id).payloads)
    payloads["league-755941-standings.json"] = _standings_page(755941, entry_id)
    identifier = write_snapshot(
        world.snapshot_root,
        source="fpl-live",
        captured_at_utc="2026-08-27T09:30:00Z",
        payloads=payloads,
    ).snapshot_id
    first = replace(
        world,
        snapshot_id=identifier,
        handoff_path=handoff_fixture._handoff(tmp_path / "shared-handoff", identifier),
    )
    publish_league(
        first,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    records = world.record_root
    assert (records / "2026-27" / "gw02" / f"entry-{entry_id}" / identifier).is_dir()
    leagues = first.out_dir / "data" / "leagues"
    recording = (leagues / "352490" / "history" / f"{entry_id}.json").read_bytes()
    assert [row["gameweek"] for row in json.loads(recording)["payload"]["weeks"]] == [2]

    # The weekly run's request for a league that records nothing: the shared root to read.
    second = replace(first, league_id=755941, record_root=None, history_record_root=records)
    for _ in range(2):  # A rerender reads its own history back and finds nothing dropped.
        publish_league(
            second,
            league_documents=LEAGUE_DOCUMENTS,
            advice_records=ADVICE_RECORDS,
            capture_reader=FILE_CAPTURE_READER,
        )
        history = leagues / "755941" / "history" / f"{entry_id}.json"
        payload = json.loads(history.read_text(encoding="utf-8"))["payload"]
        assert payload["league_id"] == 755941 and payload["weeks"] == []
    assert (leagues / "352490" / "history" / f"{entry_id}.json").read_bytes() == recording


def test_a_league_renders_the_members_its_standings_page_names(tmp_path: Path) -> None:
    """The registry holds every league's members; a league prepares its own, and a league
    none of the registered entries is in is refused before anything is solved."""

    request = publication_world(tmp_path)
    snapshot = read_snapshot(request.snapshot_root, request.snapshot_id)
    payloads = dict(snapshot.payloads)
    payloads["league-7-standings.json"] = _standings_page(7, 424242)
    payloads["league-9-standings.json"] = _standings_page(9, member_fixture.ENTRY_ID, 424242)
    other = write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc=snapshot.metadata.captured_at_utc,
        payloads=payloads,
    ).snapshot_id
    with pytest.raises(DataError, match="None of the registered entries is in league 7"):
        prepare_league_publication(
            replace(request, snapshot_id=other, league_id=7), capture_reader=FILE_CAPTURE_READER
        )
    prepared = prepare_league_publication(
        replace(request, snapshot_id=other, league_id=9), capture_reader=FILE_CAPTURE_READER
    )
    assert [entry.entry_id for entry in prepared.registrations] == [member_fixture.ENTRY_ID]
    assert prepared.league_name == "League 9"
    # The scoreboard lists the league's members the same way.
    board = scoreboard.publish_scoreboard(
        scoreboard.ScoreboardPublicationRequest(
            snapshot_root=request.snapshot_root,
            snapshot_id=other,
            registry_path=request.registry_path,
            ledger_root=tmp_path / "empty-ledger",
            out_dir=request.out_dir,
            league_id=9,
            season=request.season,
            now_utc="2026-08-27T10:00:00Z",
        ),
        league_documents=LEAGUE_DOCUMENTS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert board.target == request.out_dir / "data/leagues/9/scoreboard.json"


def test_a_league_renders_only_the_registered_entries_its_page_names(tmp_path: Path) -> None:
    """With two registered entries and a page naming one, the league prepares that one,
    and its scoreboard lists that one."""

    request = publication_world(tmp_path)
    registry = json.loads(request.registry_path.read_text(encoding="utf-8"))
    registry["entries"].append({"entry_id": 202, "label": "the other league's member"})
    request.registry_path.write_text(json.dumps(registry), encoding="utf-8")
    snapshot = read_snapshot(request.snapshot_root, request.snapshot_id)
    payloads = dict(snapshot.payloads)
    payloads["league-9-standings.json"] = _standings_page(9, member_fixture.ENTRY_ID)
    other = write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc=snapshot.metadata.captured_at_utc,
        payloads=payloads,
    ).snapshot_id
    prepared = prepare_league_publication(
        replace(request, snapshot_id=other, league_id=9), capture_reader=FILE_CAPTURE_READER
    )
    assert [entry.entry_id for entry in prepared.registrations] == [member_fixture.ENTRY_ID]
    board = scoreboard.publish_scoreboard(
        scoreboard.ScoreboardPublicationRequest(
            snapshot_root=request.snapshot_root,
            snapshot_id=other,
            registry_path=request.registry_path,
            ledger_root=tmp_path / "empty-ledger",
            out_dir=request.out_dir,
            league_id=9,
            season=request.season,
            now_utc="2026-08-27T10:00:00Z",
        ),
        league_documents=LEAGUE_DOCUMENTS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert board.document["payload"]["registered_members"] == 1


def _tree(root: Path, league_id: int, capture: str) -> PublishedLeague:
    tree = root / "leagues" / str(league_id)
    (tree / "entries").mkdir(parents=True)
    members = {"payload": {"members": [{"member_kind": "human", "entry_id": 5}]}}
    (tree / "members.json").write_text(json.dumps(members), encoding="utf-8")
    entry = {"payload": {"source_snapshot_id": capture}}
    (tree / "entries" / "5.json").write_text(json.dumps(entry), encoding="utf-8")
    return PublishedLeague(league_id, f"League {league_id}", "2026-27", 2, f"leagues/{league_id}")


def test_a_build_of_one_league_keeps_the_others_of_its_capture_and_refuses_another(
    tmp_path: Path,
) -> None:
    lines = [_tree(tmp_path, 7, "capture-a"), _tree(tmp_path, 9, "capture-a")]
    write_league_directory(tmp_path, [*lines, _published_line(11)], generated_at_utc="x")
    # League 11's tree is gone, so it is not kept; 9 is the league being built.
    assert leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS) == [lines[0]]
    with pytest.raises(DataError, match="two captures"):
        leagues_beside(tmp_path, 9, "capture-b", league_documents=LEAGUE_DOCUMENTS)
    # A line whose device-plan table is another capture's is refused the same way; one
    # whose table is this capture's, with the digest of the bytes on disk, is kept.
    table = tmp_path / "device" / "capture-a" / "device-plan.json"
    table.parent.mkdir(parents=True)
    table.write_bytes(b'{"payload": {"players": []}}\n')
    digest = hashlib.sha256(table.read_bytes()).hexdigest()
    own = replace(
        lines[0], device_plan="device/capture-a/device-plan.json", device_plan_sha256=digest
    )
    write_league_directory(tmp_path, [own, lines[1]], generated_at_utc="x")
    assert leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS) == [own]
    # A table replaced since the line was written, or gone, is not the one the line names.
    table.write_bytes(b'{"payload": {"players": [1]}}\n')
    with pytest.raises(DataError, match="bytes are not the ones its line names"):
        leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS)
    table.unlink()
    with pytest.raises(DataError, match="bytes are not the ones its line names"):
        leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS)
    other = replace(
        lines[0], device_plan="device/capture-b/device-plan.json", device_plan_sha256=digest
    )
    write_league_directory(tmp_path, [other, lines[1]], generated_at_utc="x")
    with pytest.raises(DataError, match="device-plan table of capture capture-b"):
        leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS)
    odd = replace(lines[0], device_plan="elsewhere/device-plan.json", device_plan_sha256=digest)
    write_league_directory(tmp_path, [odd, lines[1]], generated_at_utc="x")
    with pytest.raises(DataError, match="no per-capture table"):
        leagues_beside(tmp_path, 9, "capture-a", league_documents=LEAGUE_DOCUMENTS)


def test_the_capture_s_device_plan_table_is_written_once_and_never_replaced(
    tmp_path: Path,
) -> None:
    payload = {"contract_version": "league_device_plan_v2", "players": [{"id": 1}]}
    stamp = "2026-10-11T10:00:00Z"
    # Each caller names its own way out; the refusal ends with it.
    remedy = "Do what this caller says."
    first = write_device_plan_table(
        tmp_path,
        "cap",
        payload,
        generated_at_utc=stamp,
        remedy=remedy,
        league_documents=LEAGUE_DOCUMENTS,
    )
    assert first == tmp_path / "device" / "cap" / "device-plan.json"
    # The second league of the run finds the table and keeps the first stamp.
    again = write_device_plan_table(
        tmp_path,
        "cap",
        dict(payload),
        generated_at_utc="later",
        remedy=remedy,
        league_documents=LEAGUE_DOCUMENTS,
    )
    assert again == first
    envelope = json.loads(first.read_text(encoding="utf-8"))
    assert envelope["generated_at_utc"] == stamp
    assert envelope["contract_version"] == "provisional_league_ui_v1"
    assert envelope["payload"] == payload
    with pytest.raises(DataError, match=r"written once per capture\. Do what this caller says\.$"):
        write_device_plan_table(
            tmp_path,
            "cap",
            {**payload, "players": []},
            generated_at_utc="later",
            remedy=remedy,
            league_documents=LEAGUE_DOCUMENTS,
        )
    assert json.loads(first.read_text(encoding="utf-8")) == envelope
    # The check alone names the path and refuses the same way, before anything is written.
    assert check_device_plan_table(tmp_path, "cap", payload, remedy=remedy) == first
    assert check_device_plan_table(tmp_path, "other", payload, remedy=remedy) == (
        tmp_path / "device" / "other" / "device-plan.json"
    )
    assert not (tmp_path / "device" / "other").exists()
    with pytest.raises(DataError, match=r"once per capture\. Do what this caller says\.$"):
        check_device_plan_table(tmp_path, "cap", {**payload, "players": []}, remedy=remedy)
    # A table that cannot be read as an envelope is refused the same way, with the remedy.
    for broken in ("", '{"payload": ', "[]", "null", '"text"'):
        first.write_text(broken, encoding="utf-8")
        with pytest.raises(DataError, match=r"once per capture\. Do what this caller says\.$"):
            check_device_plan_table(tmp_path, "cap", payload, remedy=remedy)


def test_a_table_of_another_payload_refuses_the_publication_before_any_member_is_solved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = publication_world(tmp_path)
    table = request.out_dir / "data" / "device" / request.snapshot_id / "device-plan.json"
    table.parent.mkdir(parents=True)
    table.write_text(json.dumps({"payload": {"contract_version": "other"}}), encoding="utf-8")
    solved: list[int] = []

    def no_solve(*args: object, **kwargs: object) -> None:
        solved.append(1)
        raise AssertionError("a member was solved after the table refusal")

    monkeypatch.setattr(league_views, "build_league_views", no_solve)
    monkeypatch.setattr("squadopt.application.league_publication.build_league_views", no_solve)
    with pytest.raises(DataError, match="already holds another device-plan table") as refused:
        publish_league(
            request,
            league_documents=LEAGUE_DOCUMENTS,
            advice_records=ADVICE_RECORDS,
            capture_reader=FILE_CAPTURE_READER,
        )
    # The builder names the weekly run's league list. Removing the table by hand is no way
    # out for it on a site with two or more leagues: a build of one league then refuses
    # every other line whose table is gone.
    assert str(refused.value).endswith(
        "a table is written once per capture. Rebuild every league with the weekly run's "
        "league list, or let the weekly run rebuild the week."
    )
    assert "Remove" not in str(refused.value)
    assert solved == []
    assert not (request.out_dir / "data" / "leagues" / "352490" / "members.json").exists()


def test_the_device_tables_are_removed_with_the_unlisted_trees(tmp_path: Path) -> None:
    for capture in ("cap-a", "cap-b", "cap-c"):
        (tmp_path / "device" / capture).mkdir(parents=True)
        (tmp_path / "device" / capture / "device-plan.json").write_text("{}", encoding="utf-8")
    (tmp_path / "device" / "notes.txt").write_text("kept", encoding="utf-8")
    assert remove_device_tables(tmp_path, keep="cap-b") == ["device/cap-a", "device/cap-c"]
    assert sorted(p.name for p in (tmp_path / "device").iterdir()) == ["cap-b", "notes.txt"]
    # The weekly run keeps none: it writes its own capture's table again.
    assert remove_device_tables(tmp_path) == ["device/cap-b"]
    assert remove_device_tables(tmp_path / "nowhere") == []


def _published_line(league_id: int) -> PublishedLeague:
    return PublishedLeague(league_id, f"League {league_id}", "2026-27", 2, f"leagues/{league_id}")


def test_the_legacy_tree_is_settled_before_any_league_renders(tmp_path: Path) -> None:
    assert settle_legacy_tree(tmp_path, (1,), league_documents=LEAGUE_DOCUMENTS) is None
    legacy = tmp_path / "league"
    legacy.mkdir()
    (legacy / "members.json").write_text("{", encoding="utf-8")
    with pytest.raises(LeagueDirectoryError, match=r"no readable members.json"):
        settle_legacy_tree(tmp_path, (1,), league_documents=LEAGUE_DOCUMENTS)
    (legacy / "members.json").write_text(json.dumps(_legacy_members(5)), encoding="utf-8")
    with pytest.raises(LeagueDirectoryError, match="names league 5"):
        settle_legacy_tree(tmp_path, (1, 2), league_documents=LEAGUE_DOCUMENTS)
    assert settle_legacy_tree(tmp_path, (1, 5), league_documents=LEAGUE_DOCUMENTS) == ("adopted", 5)
    assert (tmp_path / "leagues" / "5" / "members.json").is_file()
    write_league_directory(tmp_path, [_published_line(5)], generated_at_utc="x")
    legacy.mkdir()
    assert settle_legacy_tree(tmp_path, (1,), league_documents=LEAGUE_DOCUMENTS) == (
        "removed",
        None,
    )
    assert not legacy.exists()


def test_a_tree_from_before_the_directory_is_adopted_with_its_histories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first publication into the new layout moves data/league/ to the league's path,
    so the earlier weeks the replaced tree carried stay in the member histories."""

    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    request = publication_world(tmp_path)
    assert request.record_root is not None
    entry_id = member_fixture.ENTRY_ID
    bootstrap = json.loads(
        read_snapshot(request.snapshot_root, request.snapshot_id).payloads["bootstrap-static.json"]
    )
    deadline_utc = next(event["deadline_time"] for event in bootstrap["events"] if event["id"] == 1)
    deadline = datetime.fromisoformat(deadline_utc.replace("Z", "+00:00"))
    captured = (deadline - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    published = (deadline - timedelta(hours=47)).strftime("%Y-%m-%dT%H:%M:%SZ")
    record_member_advice(
        request.record_root,
        recorded(gameweek=1, entry_id=entry_id, captured=captured, published=published, name="gw1"),
        advice_records=ADVICE_RECORDS,
    )
    legacy = request.out_dir / "data" / "league"
    (legacy / "entries").mkdir(parents=True)
    (legacy / "members.json").write_text(json.dumps(_legacy_members(352490)), encoding="utf-8")
    page = {"payload": {"gameweek": 1, "source_snapshot_id": "gw1"}}
    (legacy / "entries" / f"{entry_id}.json").write_text(json.dumps(page), encoding="utf-8")

    result = publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )

    assert result.legacy_tree == "adopted"
    assert not legacy.exists()
    tree = request.out_dir / "data" / "leagues" / "352490"
    history = json.loads((tree / "history" / f"{entry_id}.json").read_text(encoding="utf-8"))
    weeks = {row["gameweek"]: row for row in history["payload"]["weeks"]}
    assert weeks[1]["advice_snapshot_id"] == "gw1"
    assert weeks[2]["advice_snapshot_id"] == request.snapshot_id
    directory = json.loads((request.out_dir / "data/leagues.json").read_text(encoding="utf-8"))
    assert [row["path"] for row in directory["payload"]["leagues"]] == ["leagues/352490"]


def test_a_tree_from_before_the_directory_naming_another_league_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    request = publication_world(tmp_path)
    legacy = request.out_dir / "data" / "league"
    legacy.mkdir(parents=True)
    (legacy / "members.json").write_text(json.dumps(_legacy_members(7)), encoding="utf-8")
    with pytest.raises(LeagueDirectoryError, match="names league 7"):
        publish_league(
            request,
            league_documents=LEAGUE_DOCUMENTS,
            advice_records=ADVICE_RECORDS,
            capture_reader=FILE_CAPTURE_READER,
        )
    assert legacy.is_dir()


def test_a_legacy_tree_beside_a_directory_is_a_leftover_and_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    request = publication_world(tmp_path)
    publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    legacy = request.out_dir / "data" / "league"
    legacy.mkdir(parents=True)
    (legacy / "members.json").write_text(json.dumps(_legacy_members(352490)), encoding="utf-8")
    result = publish_league(
        replace(request, out_dir=request.out_dir),
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert result.legacy_tree == "removed"
    assert not legacy.exists()


def test_scoreboard_service_uses_the_named_capture_and_returns_the_written_path(
    tmp_path: Path,
) -> None:
    request = publication_world(tmp_path)
    # A newer live capture is deliberately unusable; an implicit latest read would fail.
    write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc="2026-08-28T10:00:00Z",
        payloads={"bootstrap-static.json": b"{}"},
    )
    result = scoreboard.publish_scoreboard(
        scoreboard.ScoreboardPublicationRequest(
            snapshot_root=request.snapshot_root,
            snapshot_id=request.snapshot_id,
            registry_path=request.registry_path,
            ledger_root=tmp_path / "empty-ledger",
            out_dir=request.out_dir,
            league_id=request.league_id,
            season=request.season,
            now_utc="2026-08-27T10:00:00Z",
        ),
        league_documents=LEAGUE_DOCUMENTS,
        capture_reader=FILE_CAPTURE_READER,
    )
    assert result.output_paths == (request.out_dir / "data/leagues/352490/scoreboard.json",)
    assert result.snapshot_id == request.snapshot_id
    raw = result.target.read_bytes()
    assert json.loads(raw)["payload"]["source_snapshot_id"] == request.snapshot_id
    assert raw.endswith(b"\n")
    assert result.document["generated_at_utc"] == "2026-08-27T10:00:00Z"


def test_site_publication_pins_its_read_only_status_and_league_to_one_capture(
    tmp_path: Path,
) -> None:
    request = publication_world(tmp_path)
    write_snapshot(
        request.snapshot_root,
        source="fpl-live",
        captured_at_utc="2026-08-28T10:00:00Z",
        payloads={"bootstrap-static.json": b"{}"},
    )
    ledger_root = tmp_path / "empty-ledger"
    result = publish_site(
        SitePublicationRequest(
            snapshot_root=request.snapshot_root,
            snapshot_id=request.snapshot_id,
            ledger_root=ledger_root,
            archive_root=request.archive_root,
            handoff_root=tmp_path / "handoffs",
            summary_root=tmp_path / "summaries",
            log_root=tmp_path / "logs",
            out_dir=request.out_dir,
            season=request.season,
            now_utc="2026-08-27T10:00:00Z",
        ),
        capture_reader=FILE_CAPTURE_READER,
    )
    assert result.snapshot_id == request.snapshot_id
    assert result.report.status_written and result.report.league_written
    assert all(path.is_file() for path in result.output_paths)
    assert len(result.output_paths) == len(result.report.files)
    assert not ledger_root.exists(), "rendering a tick plan must not execute any action"
    assert not (tmp_path / "summaries").exists()


def test_site_publication_rejects_a_pinned_non_live_capture(tmp_path: Path) -> None:
    request = publication_world(tmp_path)
    cohort = write_snapshot(
        request.snapshot_root,
        source="fpl-top100",
        captured_at_utc="2026-08-28T10:00:00Z",
        payloads={"bootstrap-static.json": b"{}"},
    )
    with pytest.raises(DataError, match="not an fpl-live capture"):
        publish_site(
            SitePublicationRequest(
                snapshot_root=request.snapshot_root,
                snapshot_id=cohort.snapshot_id,
                ledger_root=tmp_path / "empty-ledger",
                archive_root=request.archive_root,
                handoff_root=tmp_path / "handoffs",
                summary_root=tmp_path / "summaries",
                log_root=tmp_path / "logs",
                out_dir=request.out_dir,
                season=request.season,
                now_utc="2026-08-27T10:00:00Z",
            ),
            capture_reader=FILE_CAPTURE_READER,
        )
    assert not request.out_dir.exists()


def test_a_tree_s_capture_is_read_from_the_first_member_whose_entry_was_published(
    tmp_path: Path,
) -> None:
    tree = tmp_path / "leagues" / "7"
    (tree / "entries").mkdir(parents=True)
    members = {
        "payload": {
            "members": [
                {"member_kind": "human", "entry_id": 4},
                {"member_kind": "human", "entry_id": 5},
            ]
        }
    }
    (tree / "members.json").write_text(json.dumps(members), encoding="utf-8")
    entry = {"payload": {"source_snapshot_id": "capture-a"}}
    (tree / "entries" / "5.json").write_text(json.dumps(entry), encoding="utf-8")
    # Member 4 was not rendered: a row and no entry document.
    assert league_tree_capture(tree) == "capture-a"

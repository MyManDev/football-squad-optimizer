"""A publication writes the capture's longer windows in their own file, never in the tables."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit import test_publication_services as fixtures

from squadopt.application import league_publication
from squadopt.data.snapshots import read_snapshot, write_snapshot
from squadopt.data.sources.fpl_live import FIXTURES_PAYLOAD
from squadopt.live import read_projection_handoff, write_projection_handoff
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS


@pytest.mark.parametrize("enabled", [True, False], ids=["default", "disabled"])
def test_device_horizon_is_its_own_file_at_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    # A single synthetic completed season suffices for this captured in-season handoff.
    monkeypatch.setattr(fixtures, "SUPPORTED_SEASONS", ("2024-25",))
    request = replace(
        fixtures.publication_world(tmp_path, complete_chip_calendar=True),
        menu="device",
        training_seasons=("2024-25", "2026-27"),
    )
    # The chip-calendar fixture supplies opponents; the horizon also consumes difficulties.
    snapshot = read_snapshot(request.snapshot_root, request.snapshot_id)
    games = json.loads(snapshot.payloads[FIXTURES_PAYLOAD])
    for game in games:
        game.update(provisional_start_time=False, team_a_difficulty=3, team_h_difficulty=3)
    capture = write_snapshot(
        request.snapshot_root,
        source=snapshot.metadata.source,
        captured_at_utc=snapshot.metadata.captured_at_utc,
        payloads={**snapshot.payloads, FIXTURES_PAYLOAD: json.dumps(games).encode()},
    )
    assert request.handoff_path is not None
    handoff = replace(
        read_projection_handoff(request.handoff_path), source_snapshot_id=capture.snapshot_id
    )
    write_projection_handoff(request.handoff_path, handoff)
    request = replace(request, snapshot_id=capture.snapshot_id)
    if enabled:
        assert league_publication.PUBLISH_DEVICE_HORIZON
    else:
        monkeypatch.setattr(league_publication, "PUBLISH_DEVICE_HORIZON", False)
        monkeypatch.setattr(
            league_publication,
            "device_plan_horizon",
            lambda *args: pytest.fail("Disabled device horizons must not be built."),
        )

    league_publication.publish_league(
        request,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
        capture_reader=FILE_CAPTURE_READER,
    )
    data = request.out_dir / "data"
    tree = data / "leagues" / str(request.league_id)
    shared = json.loads((data / "device" / request.snapshot_id / "device-plan.json").read_bytes())
    per_league = json.loads((tree / "device-plan.json").read_bytes())
    (entry_path,) = (tree / "entries").glob("*.json")
    entry = json.loads(entry_path.read_bytes())["payload"]["device_plan"]
    horizon_file = data / "device" / request.snapshot_id / "horizon.json"
    # The tables LIVE pages and the chip calendar download never carry the longer windows.
    assert "horizon" not in shared["payload"]
    assert "horizon" not in per_league["payload"]
    if enabled:
        assert entry["horizon"] == {"windows": [3, 5]}
        horizon = json.loads(horizon_file.read_bytes())["payload"]
        assert horizon["contract_version"] == "league_device_horizon_v1"
        assert horizon["windows"] == [3, 5]
        assert horizon["source_snapshot_id"] == request.snapshot_id
        # Its first week is the table's own week, player for player.
        table = {player["id"]: player for player in shared["payload"]["players"]}
        first = horizon["weeks"][0]
        assert first["gameweek"] == shared["payload"]["gameweek"]
        assert [player["id"] for player in first["players"]] == list(table)
        for player in first["players"]:
            assert player["expected_points"] == table[player["id"]]["expected_points"]
            assert player["coefficients"] == table[player["id"]]["coefficients"]
            assert player["buy_tenths"] == table[player["id"]]["buy_tenths"]
        # Written once per capture: a second league of the same run leaves it as it is.
        before = horizon_file.stat().st_mtime_ns
        league_publication.write_device_horizon(
            data,
            request.snapshot_id,
            {key: value for key, value in horizon.items() if key != "source_snapshot_id"},
            generated_at_utc="2099-01-01T00:00:00Z",
            league_documents=LEAGUE_DOCUMENTS,
        )
        assert horizon_file.stat().st_mtime_ns == before
    else:
        assert "horizon" not in entry
        assert not horizon_file.exists()

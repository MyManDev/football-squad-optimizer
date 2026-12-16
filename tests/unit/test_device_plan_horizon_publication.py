"""The shared device tables grow only when publication of a longer window is enabled."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit import test_publication_services as fixtures

from squadopt.application import league_publication
from squadopt.data.snapshots import read_snapshot, write_snapshot
from squadopt.data.sources.fpl_live import FIXTURES_PAYLOAD
from squadopt.live import read_projection_handoff, write_projection_handoff
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS


@pytest.mark.parametrize("enabled", [False, True], ids=["default", "enabled"])
def test_device_horizon_is_opt_in_at_publication(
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
        monkeypatch.setattr(league_publication, "PUBLISH_DEVICE_HORIZON", True)
    else:
        assert not league_publication.PUBLISH_DEVICE_HORIZON
        monkeypatch.setattr(
            league_publication,
            "device_plan_horizon",
            lambda *args: pytest.fail("Disabled device horizons must not be built."),
        )

    league_publication.publish_league(
        request, league_documents=LEAGUE_DOCUMENTS, capture_reader=FILE_CAPTURE_READER
    )
    data = request.out_dir / "data"
    tree = data / "leagues" / str(request.league_id)
    shared = json.loads((data / "device" / request.snapshot_id / "device-plan.json").read_bytes())
    per_league = json.loads((tree / "device-plan.json").read_bytes())
    (entry_path,) = (tree / "entries").glob("*.json")
    entry = json.loads(entry_path.read_bytes())["payload"]["device_plan"]
    if enabled:
        assert entry["horizon"] == {"windows": [3, 5]}
        assert shared["payload"]["horizon"]["windows"] == [3, 5]
        assert shared["payload"]["horizon"] == per_league["payload"]["horizon"]
    else:
        assert "horizon" not in entry
        assert "horizon" not in shared["payload"]
        assert "horizon" not in per_league["payload"]

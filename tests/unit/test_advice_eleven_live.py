from types import SimpleNamespace

import pandas as pd
import pytest
from scripts import _advice_eleven_live as live


@pytest.mark.parametrize("stated", [False, True])
def test_replay_reports_raw_chances_separately_from_served_chances(tmp_path, monkeypatch, stated):
    capture = "capture"
    directory = tmp_path / "handoffs" / "by-capture" / capture
    directory.mkdir(parents=True)
    (directory / "forecast.json").touch()
    times = {"captured_at_utc": "2026-12-01T01:00:00Z", "deadline_utc": "2026-12-01T02:00:00Z"}
    roster = [10, 20, 30]
    week = SimpleNamespace(xp=dict.fromkeys(roster, 2.0), minutes={10: 0, 20: 0, 30: 57})
    files = SimpleNamespace(
        week=lambda *_: week,
        root=tmp_path,
        metadata=lambda *_: SimpleNamespace(captured_at_utc=times["captured_at_utc"]),
        payload=lambda *_: b"synthetic",
    )
    captured = pd.DataFrame(
        {"player_id": roster, "status": ["d", "i", "a"], "chance_of_playing": [25, 0, pd.NA]}
    )
    inputs = SimpleNamespace(
        deadline=SimpleNamespace(deadline_utc=times["deadline_utc"]), availability=captured
    )
    monkeypatch.setattr(live, "read_inputs", lambda *_, **__: inputs)
    raw = {10: 0.8, 20: 0.0} if stated else None
    handoff = SimpleNamespace(
        appearance_probability=raw, fingerprint="hash", source_snapshot_id=capture
    )
    monkeypatch.setattr(live, "read_projection_handoff", lambda _: handoff)
    scored = pd.DataFrame({"player_id": roster, "expected_points": [2.0, 2.0, 2.0]})
    if stated:
        scored["appearance_probability"] = [0.2, 0.0, float("nan")]
    monkeypatch.setattr(live, "project", lambda *_, **__: SimpleNamespace(table=scored))

    result, stamp, deadline, rows = live._evidence(files, capture, 4, "hash")
    assert result is week
    assert (stamp, deadline) == (times["captured_at_utc"], times["deadline_utc"])
    assert rows[10] == {
        "status": "d",
        "chance_of_playing": 25,
        "appearance_probability": 0.8 if stated else None,
        "served_appearance_probability": 0.2 if stated else None,
        "minutes": 0,
    }
    assert rows[20]["chance_of_playing"] == 0
    assert rows[20]["appearance_probability"] == (0 if stated else None)
    assert rows[30]["chance_of_playing"] is None
    assert (
        rows[30]["appearance_probability"] is None
        and rows[30]["served_appearance_probability"] is None
    )


def test_rejects_a_week_outside_the_paired_live_population_before_reading(tmp_path):
    with pytest.raises(ValueError, match="gameweeks 4 through 13"):
        live.live_decisions(tmp_path, tmp_path, 14)

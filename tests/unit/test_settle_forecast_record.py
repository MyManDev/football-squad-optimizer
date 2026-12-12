"""The forecast record takes a capture's outcomes, the season's last week's among them."""

import json
from pathlib import Path

import pytest
from scripts import settle_forecast_record as settle
from tests.unit.test_application_forecast_record import STAMP, capture, recorded

from squadopt.application.forecast_record import (
    forecast_record_document,
    render_forecast_record,
)


def _record(tmp_path: Path) -> Path:
    path = tmp_path / "forecast-record.json"
    path.write_text(render_forecast_record(forecast_record_document(recorded(), STAMP)), "utf-8")
    return path


def _run(record: Path, *extra: str) -> int:
    return settle.main(["--record", str(record), "--snapshot-id", "fpl-live-end", *extra])


def test_a_checked_capture_settles_the_week_and_writes_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    snapshot = capture(
        "2026-08-28T09:00:00Z",
        over=(1,),
        checked=(1,),
        live={1: {1: 8, 2: 0, 3: 2}},
        name="fpl-live-end",
    )
    monkeypatch.setattr(settle, "read_snapshot", lambda root, identifier: snapshot)
    record = _record(tmp_path)

    assert _run(record, "--dry-run") == 0
    assert "gameweek 1: outcome from fpl-live-end, checked" in capsys.readouterr().out
    assert json.loads(record.read_text("utf-8"))["payload"]["gameweeks"][0]["actual"] is None

    assert _run(record) == 0
    first = json.loads(record.read_text("utf-8"))["payload"]["gameweeks"][0]
    assert first["actual"] == [8, 0, 2, None]
    assert first["actual_checked"] is True
    assert first["actual_snapshot_id"] == "fpl-live-end"
    # The same capture again changes nothing and writes nothing.
    written = record.read_bytes()
    assert _run(record) == 0
    assert record.read_bytes() == written


def test_a_capture_that_cannot_be_read_leaves_the_record_alone(tmp_path: Path) -> None:
    record = _record(tmp_path)
    before = record.read_bytes()
    assert _run(record, "--snapshot-root", str(tmp_path / "no-captures")) == 1
    assert record.read_bytes() == before

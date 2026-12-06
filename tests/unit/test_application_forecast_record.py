"""Synthetic capture-to-record checks for ``data/<season>/forecast-record.json``."""

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from squadopt.application import forecast_record
from squadopt.application.capture_entries import forecast_capture_reading
from squadopt.application.forecast_record import (
    FORECAST_RECORD_FILE,
    check_forecast_record,
    empty_forecast_record,
    forecast_record_document,
    forecast_record_schema,
    render_forecast_record,
    with_forecast,
)
from squadopt.application.settled_publication import _SEASON_AUXILIARIES
from squadopt.application.site import build_site
from squadopt.contracts.league_tree import device_plan_path
from squadopt.data.errors import DataError
from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata, payload_checksum

SEASON = "2026-27"
DEADLINES = {1: "2026-08-21T17:30:00Z", 2: "2026-08-28T17:30:00Z", 3: "2026-09-04T17:30:00Z"}
#: Element id to persistent code. Element 4 joins the game after gameweek 1.
CODES = {1: 101, 2: 102, 3: 103, 4: 104}
STAMP = "2026-09-05T09:00:00Z"


def capture(
    captured_at_utc: str,
    *,
    over: tuple[int, ...] = (),
    checked: tuple[int, ...] = (),
    live: dict[int, dict[int, int]] | None = None,
    name: str | None = None,
    year: str = "2026",
) -> CapturedSnapshot:
    """A capture whose fixture list shows ``over`` finished and whose events show ``checked``.

    ``live`` is gameweek to element id to points, one live document per gameweek.
    """

    events = [
        {
            "id": week,
            "deadline_time": f"{year}{deadline[4:]}",
            "finished": week in checked,
            "data_checked": week in checked,
        }
        for week, deadline in DEADLINES.items()
    ]
    elements = [{"id": element, "code": code} for element, code in CODES.items()]
    fixtures = [
        {"id": week * 10 + match, "event": week, "finished": week in over}
        for week in DEADLINES
        for match in (1, 2)
    ]
    payloads = {
        "bootstrap-static.json": json.dumps({"events": events, "elements": elements}).encode(),
        "fixtures.json": json.dumps(fixtures).encode(),
    }
    for week, points in (live or {}).items():
        payloads[f"event-gw{week:02d}-live.json"] = json.dumps(
            {
                "elements": [
                    {"id": element, "stats": {"minutes": 90, "starts": 1, "total_points": scored}}
                    for element, scored in points.items()
                ]
            }
        ).encode()
    return CapturedSnapshot(
        SnapshotMetadata(
            name or "fpl-live-" + captured_at_utc.replace("-", "").replace(":", ""),
            "fpl-live",
            captured_at_utc,
            "snapshot_v1",
            {key: payload_checksum(body) for key, body in payloads.items()},
            "digest",
        ),
        payloads,
    )


def extend_forecast_record(
    existing: dict[str, Any] | None,
    *,
    season: str,
    snapshot: CapturedSnapshot,
    table: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """One publication from a capture, as the site build makes it."""

    return forecast_record.extend_forecast_record(
        existing,
        season=season,
        capture=forecast_capture_reading(
            snapshot.payloads,
            snapshot_id=snapshot.metadata.snapshot_id,
            captured_at_utc=snapshot.metadata.captured_at_utc,
        ),
        table=table,
    )


def table(
    gameweek: int,
    generated_at_utc: str,
    expected: dict[int, float],
    *,
    snapshot_id: str = "fpl-live-table",
    elements: bool = True,
    season: str = SEASON,
) -> dict[str, Any]:
    """A device-plan table envelope: code to expected points, as the league stage writes it."""

    players = []
    for code, points in expected.items():
        row: dict[str, Any] = {
            "id": code,
            "name": f"Player Number {code}",
            "short_name": f"P{code}",
            "team": "Arsenal" if code % 2 else "Chelsea",
            "position": "MID",
            "buy_tenths": 50,
            "expected_points": points,
        }
        if elements:
            row["element_id"] = code - 100
        players.append(row)
    return {
        "contract_version": "provisional_league_ui_v1",
        "generated_at_utc": generated_at_utc,
        "source_kind": "live",
        "payload": {
            "contract_version": "league_device_plan_v2",
            "season": season,
            "gameweek": gameweek,
            "source_snapshot_id": snapshot_id,
            "players": players,
        },
    }


def week(payload: dict[str, Any], gameweek: int) -> dict[str, Any]:
    return next(row for row in payload["gameweeks"] if row["gameweek"] == gameweek)


def before(deadline: int) -> CapturedSnapshot:
    """A capture taken a day before a gameweek's deadline, with nothing played."""

    return capture(DEADLINES[deadline].replace("T17", "T05"))


def recorded() -> dict[str, Any]:
    """Gameweek 1 forecast for three players, then gameweek 2 with a fourth."""

    first = extend_forecast_record(
        None,
        season=SEASON,
        snapshot=before(1),
        table=table(1, "2026-08-21T06:00:00Z", {101: 4.2504, 102: 0.0, 103: 2.0005}),
    )
    assert first is not None
    second = extend_forecast_record(
        first,
        season=SEASON,
        snapshot=before(2),
        table=table(
            2, "2026-08-28T06:00:00Z", {101: 5.0, 102: 1.5, 104: 3.25}, snapshot_id="fpl-live-b"
        ),
    )
    assert second is not None
    return second


def test_the_record_is_the_committed_closed_contract() -> None:
    schema = json.loads(Path("docs/contracts/forecast_record_v1.schema.json").read_text("utf-8"))
    assert schema == forecast_record_schema()
    document = forecast_record_document(recorded(), STAMP)
    jsonschema.validate(document, schema)
    document["payload"]["gameweeks"][0]["summary"] = 1
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(document, schema)


def test_a_forecast_published_before_the_deadline_is_the_weeks_expected_column() -> None:
    payload = recorded()
    assert [player["id"] for player in payload["players"]] == [101, 102, 103, 104]
    first, second = week(payload, 1), week(payload, 2)
    # The table's own rounding rule, half up, on the scale the table states its objective on.
    assert first["expected_scaled"] == [4250, 0, 2001, None]
    assert first["deadline_utc"] == DEADLINES[1]
    assert first["forecast_generated_at_utc"] == "2026-08-21T06:00:00Z"
    # A player the week's table did not hold has no figure, not a zero.
    assert second["expected_scaled"] == [5000, 1500, None, 3250]
    assert second["forecast_snapshot_id"] == "fpl-live-b"
    assert first["actual"] is None and first["actual_checked"] is False


def test_a_later_forecast_before_the_deadline_replaces_the_column() -> None:
    payload = extend_forecast_record(
        recorded(),
        season=SEASON,
        snapshot=before(2),
        table=table(2, "2026-08-28T12:00:00Z", {101: 6.0, 102: 1.0, 104: 3.0}),
    )
    assert payload is not None
    assert week(payload, 2)["expected_scaled"] == [6000, 1000, None, 3000]
    assert week(payload, 2)["forecast_generated_at_utc"] == "2026-08-28T12:00:00Z"
    # An older table, published again, does not take the column back.
    again = extend_forecast_record(
        payload,
        season=SEASON,
        snapshot=before(2),
        table=table(2, "2026-08-28T06:00:00Z", {101: 5.0, 102: 1.5, 104: 3.25}),
    )
    assert again == payload


@pytest.mark.parametrize("stamp", ["2026-08-28T17:30:00Z", "2026-08-29T09:00:00Z"])
def test_a_run_at_or_after_the_deadline_leaves_the_expected_column(stamp: str) -> None:
    payload = recorded()
    late = extend_forecast_record(
        payload,
        season=SEASON,
        snapshot=before(2),
        table=table(2, stamp, {101: 9.0, 102: 9.0, 104: 9.0}),
    )
    assert late == payload
    # Nor does it write a column that no publication wrote before the deadline.
    never = extend_forecast_record(
        payload,
        season=SEASON,
        snapshot=before(3),
        table=table(3, "2026-09-04T17:30:00Z", {101: 9.0}),
    )
    assert never == payload


def test_the_input_is_not_changed() -> None:
    payload = recorded()
    kept = copy.deepcopy(payload)
    extend_forecast_record(
        payload,
        season=SEASON,
        snapshot=capture(STAMP, over=(1,), live={1: {1: 7, 2: 0, 3: 2}}),
        table=table(3, "2026-09-04T06:00:00Z", {101: 1.0}),
    )
    assert payload == kept


def test_a_week_whose_matches_are_over_takes_its_actual_column() -> None:
    snapshot = capture(
        "2026-08-27T09:00:00Z", over=(1,), live={1: {1: 7, 2: 0, 3: -1}}, name="fpl-live-out"
    )
    payload = extend_forecast_record(recorded(), season=SEASON, snapshot=snapshot, table=None)
    assert payload is not None
    first = week(payload, 1)
    # A player who was listed and scored nothing has the game's zero; the one the live
    # document does not list has no figure.
    assert first["actual"] == [7, 0, -1, None]
    assert first["actual_snapshot_id"] == "fpl-live-out"
    assert first["actual_captured_at_utc"] == "2026-08-27T09:00:00Z"
    assert first["actual_checked"] is False
    assert first["expected_scaled"] == [4250, 0, 2001, None]
    assert week(payload, 2)["actual"] is None
    check_forecast_record(forecast_record_document(payload, STAMP))


def test_the_next_publication_carries_the_checked_figure_and_keeps_it() -> None:
    early = extend_forecast_record(
        recorded(),
        season=SEASON,
        snapshot=capture("2026-08-27T09:00:00Z", over=(1,), live={1: {1: 7, 2: 0, 3: 2}}),
        table=None,
    )
    assert early is not None
    final = extend_forecast_record(
        early,
        season=SEASON,
        snapshot=capture(
            "2026-08-28T09:00:00Z", over=(1,), checked=(1,), live={1: {1: 8, 2: 0, 3: 2}}
        ),
        table=None,
    )
    assert final is not None
    assert week(final, 1)["actual"] == [8, 0, 2, None]
    assert week(final, 1)["actual_checked"] is True
    # Neither an unchecked reading nor an older capture's takes a checked column back.
    for snapshot in (
        capture("2026-08-29T09:00:00Z", over=(1,), live={1: {1: 1, 2: 1, 3: 1}}),
        capture("2026-08-27T12:00:00Z", over=(1,), checked=(1,), live={1: {1: 1, 2: 1, 3: 1}}),
    ):
        assert extend_forecast_record(final, season=SEASON, snapshot=snapshot, table=None) == final


def test_a_week_still_being_played_has_no_actual_column() -> None:
    snapshot = capture("2026-08-23T09:00:00Z", live={1: {1: 7, 2: 0, 3: 2}})
    payload = extend_forecast_record(recorded(), season=SEASON, snapshot=snapshot, table=None)
    assert payload is not None and week(payload, 1)["actual"] is None


def test_a_week_whose_live_document_is_missing_keeps_what_it_has(
    capsys: pytest.CaptureFixture[str],
) -> None:
    payload = extend_forecast_record(
        recorded(),
        season=SEASON,
        snapshot=capture("2026-08-27T09:00:00Z", over=(1,)),
        table=None,
    )
    assert payload is not None and week(payload, 1)["actual"] is None
    assert "gameweek 1 keeps its actual column" in capsys.readouterr().out


def test_a_week_with_no_recorded_forecast_takes_no_actual_column() -> None:
    snapshot = capture(STAMP, over=(1, 2, 3), live={week: {1: 5} for week in (1, 2, 3)})
    payload = extend_forecast_record(recorded(), season=SEASON, snapshot=snapshot, table=None)
    assert payload is not None
    assert [row["gameweek"] for row in payload["gameweeks"]] == [1, 2]
    # And a capture alone starts no record.
    assert extend_forecast_record(None, season=SEASON, snapshot=snapshot, table=None) is None


def test_a_tree_table_with_no_element_takes_it_from_the_capture() -> None:
    payload = empty_forecast_record(SEASON)
    body = table(1, "2026-08-21T06:00:00Z", {101: 1.0}, elements=False)["payload"]
    assert with_forecast(
        payload, body, generated_at_utc="2026-08-21T06:00:00Z", deadline_utc=DEADLINES[1]
    )
    assert payload["players"][0]["element_id"] is None
    filled = extend_forecast_record(payload, season=SEASON, snapshot=before(2), table=None)
    assert filled is not None and filled["players"][0]["element_id"] == 1


def test_a_player_takes_the_latest_tables_club_and_keeps_his_place() -> None:
    payload = recorded()
    moved = table(3, "2026-09-04T06:00:00Z", {102: 2.0, 101: 1.0})
    moved["payload"]["players"][0]["team"] = "Everton"
    after = extend_forecast_record(payload, season=SEASON, snapshot=before(3), table=moved)
    assert after is not None
    assert [player["id"] for player in after["players"]] == [101, 102, 103, 104]
    assert after["players"][1]["team"] == "Everton"
    assert week(after, 3)["expected_scaled"] == [1000, 2000, None, None]


def test_another_seasons_table_capture_or_record_is_refused() -> None:
    with pytest.raises(DataError, match="2025-26"):
        extend_forecast_record(
            recorded(),
            season=SEASON,
            snapshot=before(3),
            table=table(3, "2026-09-04T06:00:00Z", {101: 1.0}, season="2025-26"),
        )
    with pytest.raises(DataError, match="2025-26"):
        extend_forecast_record(
            recorded(), season=SEASON, snapshot=capture(STAMP, year="2025"), table=None
        )
    with pytest.raises(DataError, match="2027-28"):
        extend_forecast_record(recorded(), season="2027-28", snapshot=before(3), table=None)


@pytest.mark.parametrize(
    "damage",
    [
        lambda payload: payload["players"].append(dict(payload["players"][0])),
        lambda payload: payload["gameweeks"].reverse(),
        lambda payload: payload["gameweeks"][0]["expected_scaled"].pop(),
        lambda payload: payload["gameweeks"][0].update(actual=[1, 2, 3, 4]),
        lambda payload: payload["gameweeks"][0].update(actual_checked=True),
        lambda payload: payload.update(points_scale=100),
        lambda payload: payload["gameweeks"][0]["expected_scaled"].__setitem__(0, 4.25),
    ],
)
def test_a_record_that_does_not_hold_together_is_refused(damage: Any) -> None:
    payload = recorded()
    damage(payload)
    with pytest.raises(DataError):
        forecast_record_document(payload, STAMP)


def test_the_text_is_json_with_a_line_per_player_and_per_column() -> None:
    payload = extend_forecast_record(
        recorded(),
        season=SEASON,
        snapshot=capture(STAMP, over=(1,), live={1: {1: 7, 2: 0, 3: 2}}),
        table=None,
    )
    assert payload is not None
    document = forecast_record_document(payload, STAMP)
    text = render_forecast_record(document)
    assert json.loads(text) == document
    assert text.endswith("}\n") and "\r" not in text and "  " not in text
    lines = text.splitlines()
    assert sum(line.startswith('{"id":') for line in lines) == 4
    assert sum(line.startswith('"expected_scaled":[') for line in lines) == 2
    assert '"actual":[7,0,2,null]},' in lines
    # No player and no gameweek yet is still a document.
    empty = forecast_record_document(empty_forecast_record(SEASON), STAMP)
    assert json.loads(render_forecast_record(empty)) == empty


def site(tmp_path: Path, snapshot: CapturedSnapshot | None, stamp: str) -> Any:
    from datetime import datetime

    return build_site(
        ledger_root=tmp_path / "ledger",
        season=SEASON,
        out_dir=tmp_path,
        snapshot=snapshot,
        now=datetime.fromisoformat(stamp.replace("Z", "+00:00")),
    )


def write_table(tmp_path: Path, snapshot: CapturedSnapshot, document: dict[str, Any]) -> None:
    path = tmp_path / "data" / Path(*device_plan_path(snapshot.metadata.snapshot_id).parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def test_the_site_extends_the_record_the_tree_carries(tmp_path: Path) -> None:
    relative = f"{SEASON}/{FORECAST_RECORD_FILE}"
    schema_path = "schema/forecast_record_v1.schema.json"
    target = tmp_path / "data" / relative

    # A capture and no table of it: there is nothing to record, and no file is written.
    report = site(tmp_path, before(1), "2026-08-20T06:00:00Z")
    assert relative not in report.files and not target.exists()
    assert schema_path in report.files and schema_path in _SEASON_AUXILIARIES

    # The league stage wrote the capture's table into the tree: the coming week is recorded.
    friday = before(1)
    write_table(tmp_path, friday, table(1, "2026-08-21T06:00:00Z", {101: 4.25, 102: 0.0}))
    report = site(tmp_path, friday, "2026-08-21T06:05:00Z")
    assert relative in report.files
    body = target.read_bytes()
    assert b"\r\n" not in body
    document = json.loads(body)
    jsonschema.validate(document, forecast_record_schema())
    assert document["generated_at_utc"] == "2026-08-21T06:05:00Z"
    assert week(document["payload"], 1)["expected_scaled"] == [4250, 0]
    index = json.loads((tmp_path / "data" / "index.json").read_text("utf-8"))["payload"]
    assert {relative, schema_path} <= set(index["files"])
    shipped = json.loads((tmp_path / "data" / schema_path).read_text("utf-8"))
    assert shipped == forecast_record_schema()

    # The next week's run fills the played week and adds its own; a run after that
    # deadline, with a table stamped late, changes neither expected column.
    tuesday = capture("2026-08-28T05:00:00Z", over=(1,), checked=(1,), live={1: {1: 9, 2: 1}})
    write_table(tmp_path, tuesday, table(2, "2026-08-28T05:04:00Z", {101: 3.0, 102: 2.0}))
    site(tmp_path, tuesday, "2026-08-28T05:05:00Z")
    late = capture("2026-08-28T18:00:00Z", over=(1,), checked=(1,), live={1: {1: 9, 2: 1}})
    write_table(tmp_path, late, table(3, "2026-09-04T18:00:00Z", {101: 8.0, 102: 8.0}))
    site(tmp_path, late, "2026-09-04T18:01:00Z")
    payload = check_forecast_record(json.loads(target.read_bytes()))
    assert [row["gameweek"] for row in payload["gameweeks"]] == [1, 2]
    assert week(payload, 1)["actual"] == [9, 1] and week(payload, 1)["actual_checked"] is True
    assert week(payload, 2)["expected_scaled"] == [3000, 2000]

    # A build that reads no capture keeps the record and still lists it.
    kept = target.read_bytes()
    report = site(tmp_path, None, "2026-09-05T06:00:00Z")
    assert relative in report.files and target.read_bytes() == kept


def test_a_record_the_site_cannot_read_is_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "data" / SEASON / FORECAST_RECORD_FILE
    target.parent.mkdir(parents=True)
    target.write_text('{"contract_version": "forecast_record_v1"}', encoding="utf-8")
    friday = before(1)
    write_table(tmp_path, friday, table(1, "2026-08-21T06:00:00Z", {101: 4.25}))
    report = site(tmp_path, friday, "2026-08-21T06:05:00Z")
    assert target.read_text("utf-8") == '{"contract_version": "forecast_record_v1"}'
    assert f"{SEASON}/{FORECAST_RECORD_FILE}" in report.files
    assert "No change to 2026-27/forecast-record.json" in capsys.readouterr().out

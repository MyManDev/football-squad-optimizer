"""The optional history rows repeat the archive, without scoring switched plans."""

import copy
import json
from pathlib import Path
from unittest.mock import patch

import jsonschema
import pytest
from tests.unit.test_publication_services import publication_world
from tests.unit.test_weekly_suggestion_eval import SEASON, recorded, snapshot

from squadopt.application import weekly_suggestion_eval as review
from squadopt.application.advice_record import load_member_advice_record, record_member_advice
from squadopt.application.league_publication import publish_league
from squadopt.application.weekly_suggestion_eval import (
    WeekReview,
    _game_named_rows,
    _game_short_names,
    _history_week,
    week_document,
)
from squadopt.platform.history_documents import history_schema
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS

ROOT = Path(__file__).resolve().parents[2]


def test_real_publication_carries_recorded_chip_moves_into_unsettled_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    request = publication_world(tmp_path)
    with patch.object(review, "load_member_advice_record", wraps=load_member_advice_record) as read:
        publish_league(
            request,
            league_documents=LEAGUE_DOCUMENTS,
            advice_records=ADVICE_RECORDS,
            capture_reader=FILE_CAPTURE_READER,
        )
    member_reads = [call for call in read.call_args_list if call.args[3] == 101]
    assert len(member_reads) == 1
    history = json.loads(
        (request.out_dir / "data/leagues/352490/history/101.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(history, history_schema())
    week = history["payload"]["weeks"][0]
    assert week["status"] == "unsettled"
    record = load_member_advice_record(
        request.record_root, request.season, 2, 101, request.snapshot_id
    )
    rows = {row["published_path"]: row for row in week["recorded_plans"]}
    assert rows
    assert all(row["window"] == 1 for row in rows.values())
    assert rows.keys() <= {doc["published_path"] for doc in record["advice"]}
    path = "advice/101/saf-puan/1/chip-bboost.json"
    published = json.loads(
        (request.out_dir / "data/leagues/352490" / path).read_text(encoding="utf-8")
    )["payload"]
    assert rows[path]["chip"] == "bboost"
    assert rows[path]["captain"] == published["captain"]["name"]
    assert rows[path]["moves"] == [
        {
            key: move[key]["name"] if move[key] is not None else None
            for key in ("player_out", "player_in")
        }
        for move in published["moves"]
    ]
    assert rows[path]["expected_points_cost"] == published["expected_points_cost"]
    assert "top100_weight" not in rows[path]


def test_recorded_settings_moves_captain_and_price_are_optional_and_repeat_the_archive(
    tmp_path: Path,
) -> None:
    record = recorded()
    baseline = record["advice"][0]
    baseline.update(published_path="advice/101/saf-puan/1.json", moves=[])
    week = WeekReview(4, "unsettled", "not_settled", advice_snapshot_id="capture-a")
    record_member_advice(tmp_path / "old", record, advice_records=ADVICE_RECORDS)
    expected_week = {
        **week_document(week),
        "recorded_lineup": {
            "starting_xi": baseline["starting_xi"],
            "bench": baseline["bench"],
            "captain": 8,
            "vice_captain": 9,
            "chip": None,
            "transfer_hit_points": 4,
            "moves": [],
        },
    }
    assert _history_week(week, record) == expected_week
    schema = history_schema()["properties"]["payload"]["properties"]["weeks"]["items"]
    lineup_schema = schema["properties"]["recorded_lineup"]
    jsonschema.validate(expected_week["recorded_lineup"], lineup_schema)
    incomplete = {**expected_week["recorded_lineup"], "bench": baseline["bench"][:3]}
    assert list(jsonschema.Draft202012Validator(lineup_schema).iter_errors(incomplete))
    baseline["expected_points_cost"] = 0

    record["advice"] += [
        {
            **baseline,
            "published_path": "advice/101/saf-puan/1/top100-20-hoca-sozu.json",
            "top100_weight": 20,
            "managers_word": True,
            "expected_points_cost": 2.5,
            "expected_points_cost_ceiling": 4,
            "moves": [{"player_out": 1, "player_in": 17}],
        },
        {**baseline, "published_path": "advice/101/saf-puan/1/chip-bboost.json", "chip": "bboost"},
    ]
    before = copy.deepcopy(record)
    record_member_advice(tmp_path / "new", record, advice_records=ADVICE_RECORDS)
    result = _history_week(
        week, load_member_advice_record(tmp_path / "new", SEASON, 4, 101, "capture-a")
    )
    expected = json.loads(
        (ROOT / "web/src/fixtures/recordedPlanRows.json").read_text(encoding="utf-8")
    )
    assert result.pop("recorded_plans") == expected
    assert result == expected_week
    assert record == before
    assert "recorded_plans" not in _history_week(
        WeekReview(5, "unavailable", "missing_advice"), None
    )


def test_a_history_week_names_players_as_the_game_does() -> None:
    """A record keeps the full names it was published with; the history writes the game's
    own name for each player it holds a code for (Ezri Konsa Ngoyo is "Konsa"), and the
    record's name for any other."""

    record = recorded()
    baseline = record["advice"][0]
    baseline.update(
        published_path="advice/101/saf-puan/1.json",
        moves=[{"player_out": 1, "player_in": 2}],
        expected_points_cost=0,
    )
    week = WeekReview(4, "unsettled", "not_settled", advice_snapshot_id="capture-a")
    names = {8: "Captain", 1: "Out", 2: "In"}
    plan = _history_week(week, record, names)["recorded_plans"][0]
    assert plan["captain"] == "Captain"
    assert plan["moves"] == [{"player_out": "Out", "player_in": "In"}]
    plain = _history_week(week, record)["recorded_plans"][0]
    assert plain["captain"] == "Player 8"
    assert plain["moves"] == [{"player_out": "Player 1", "player_in": "Player 2"}]

    rows = {
        "players": [
            {"player_id": 199798, "name": "Ezri Konsa Ngoyo"},
            {"player_id": 1, "name": "Antonín Kinský"},
            {"player_id": 7, "name": "Player 7"},
        ]
    }
    bootstrap = json.dumps(
        {
            "elements": [
                {"code": 199798, "web_name": "Konsa"},
                {"code": 1, "web_name": "Kinsky"},
                {"code": 7, "web_name": " "},
            ]
        }
    ).encode()
    assert [
        row["name"] for row in _game_named_rows(rows, _game_short_names(bootstrap))["players"]
    ] == [
        "Konsa",
        "Kinský",
        "Player 7",
    ]


def test_history_limits_rows_to_one_week_default_rival_and_deduplicates_only_equal_aliases() -> (
    None
):
    record = recorded()
    baseline = record["advice"][0]
    baseline.update(published_path="advice/101/saf-puan/1.json", expected_points_cost=0)
    alias = {
        **baseline,
        "strategy": "ortak-koru",
        "rival_entry_id": 202,
        "published_path": "advice/101/ortak-koru/1.json",
    }
    twin = {**alias, "published_path": "advice/101/ortak-koru/1/vs-202.json"}
    record["advice"] += [
        alias,
        twin,
        {**twin, "rival_entry_id": 303, "published_path": "advice/101/ortak-koru/1/vs-303.json"},
        {**twin, "window": 3, "published_path": "advice/101/ortak-koru/3/vs-202.json"},
        {**baseline, "window": 5, "published_path": "advice/101/saf-puan/5.json"},
    ]
    week = WeekReview(4, "unsettled", "not_settled")
    assert [row["published_path"] for row in _history_week(week, record)["recorded_plans"]] == [
        baseline["published_path"],
        twin["published_path"],
    ]
    twin["advice_sha256"] = "b" * 64
    assert len(_history_week(week, record)["recorded_plans"]) == 3


@pytest.mark.parametrize("bad_plan", [False, True])
def test_invalid_record_degrades_one_member_without_aborting_history_publication(
    tmp_path: Path,
    bad_plan: bool,
) -> None:
    bad = recorded(entry_id=202)
    if bad_plan:
        bad["advice"].append(None)
    else:
        bad["advice"][0]["expected_own_points"] = "invalid"
    for record in (recorded(), bad):
        record_member_advice(tmp_path / "records", record, advice_records=ADVICE_RECORDS)
    anchor = snapshot(tmp_path / "snapshots")
    paths = review.publish_suggestion_histories(
        record_root=tmp_path / "records",
        snapshot_root=tmp_path / "snapshots",
        as_of_snapshot=anchor,
        season=SEASON,
        league_id=352490,
        entry_ids=(101, 202),
        out_dir=tmp_path / "site",
        published={(101, 4): "capture-a", (202, 4): "capture-a"},
        capture_reader=FILE_CAPTURE_READER,
    )
    histories = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert histories[0]["payload"]["weeks"][0]["status"] == "available"
    refused = histories[1]["payload"]["weeks"][0]
    assert refused["reason"] == (None if bad_plan else "invalid_record")
    assert "recorded_plans" not in refused


def test_reproducible_history_schema_accepts_both_shapes_and_refuses_a_null_price() -> None:
    schema = history_schema()
    committed = ROOT / "docs/contracts/weekly_suggestion_history_v1.schema.json"
    assert json.loads(committed.read_text(encoding="utf-8")) == schema
    legacy = json.loads(
        (ROOT / "web/src/fixtures/weeklySuggestionHistory.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(legacy, schema)
    rows = json.loads((ROOT / "web/src/fixtures/recordedPlanRows.json").read_text(encoding="utf-8"))
    legacy["payload"]["weeks"][0]["recorded_plans"] = rows
    jsonschema.validate(legacy, schema)
    rows[0]["expected_points_cost"] = None
    assert list(jsonschema.Draft202012Validator(schema).iter_errors(legacy))


@pytest.mark.parametrize("mode", ["garantici", "agresif", "asiri-agresif"])
def test_history_schema_accepts_legacy_mode_rows_the_publisher_can_emit(mode: str) -> None:
    history = json.loads(
        (ROOT / "web/src/fixtures/weeklySuggestionHistory.json").read_text(encoding="utf-8")
    )
    row = json.loads((ROOT / "web/src/fixtures/recordedPlanRows.json").read_text(encoding="utf-8"))[
        0
    ]
    row.update(strategy=mode, published_path=f"advice/101/{mode}/1.json")
    history["payload"]["weeks"][0]["recorded_plans"] = [row]
    jsonschema.validate(history, history_schema())

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from scripts import measure_forecast_level_repair as runner


def public_record(weeks):
    positions = ["GK", "DEF", "MID", "FWD", "FWD"]
    players = [
        {"id": i, "element_id": i, "name": f"Player {i}", "team": "Club", "position": p}
        for i, p in enumerate(positions, 1)
    ]
    rows = []
    for gw in weeks:
        deadline = datetime(2026, 9, 1, tzinfo=UTC) + timedelta(weeks=gw - 6)
        rows.append(
            {
                "gameweek": gw,
                "deadline_utc": deadline.isoformat(),
                "forecast_snapshot_id": f"decision-{gw}",
                "forecast_generated_at_utc": (deadline - timedelta(days=1)).isoformat(),
                "actual_snapshot_id": f"outcome-{gw}",
                "actual_captured_at_utc": (deadline + timedelta(days=4)).isoformat(),
                "actual_checked": True,
                "expected_scaled": [1000, 2000, 3000, 4000, None],
                "actual": [1, 2, 3, 4, 100],
            }
        )
    return {
        "contract_version": "forecast_record_v1",
        "generated_at_utc": "2027-01-01T00:00:00Z",
        "payload": {
            "season": "2026-27",
            "points_scale": 1000,
            "players": players,
            "gameweeks": rows,
        },
    }


def enrichment(monkeypatch, *, statuses=None):
    statuses = statuses or {}
    calls = []

    def details(*, week, players, **_):
        gw = week["gameweek"]
        calls.append(gw)
        status = statuses.get(gw, "valid")
        by_id = {}
        for i, p in enumerate(players[:4]):
            by_id[p["id"]] = SimpleNamespace(
                position=p["position"],
                mean_prior_minutes=[60, 30, 29, 0][i],
                defcon_forecast=0.4,
                defcon_scored=int(i == 1) * 2,
                appeared=i != 3,
                left_alone=i != 1,
                appearance_probability=[1, 0.25, None, 0][i],
            )
        return SimpleNamespace(
            status=status,
            reason=None if status == "valid" else status,
            model_version="served",
            component_status="added" if gw > 14 else None,
            handoff_fingerprint=f"handoff-{gw}",
            players=by_id,
        )

    monkeypatch.setattr(runner, "forward_week_details", details)
    return calls


def test_final_window_pools_only_four_weeks_and_preserves_nulls(tmp_path, monkeypatch):
    calls = enrichment(monkeypatch)
    document = public_record(range(14, 19))
    document["payload"]["gameweeks"][0]["actual"][0] = 500
    got = runner.measure_forward(document, "final", tmp_path, tmp_path)
    assert calls == list(range(14, 19))
    assert got["classification"] == "within_band"
    assert got["headline"] == dict(
        player_weeks=16,
        expected_scaled=40000,
        expected_points=40.0,
        scored_points=40,
        ratio=1.0,
        groups=4,
        ordered_draws=256,
        interval_90=[1.0, 1.0],
    )
    assert got["gw14_old_version_comparison"]["points"]["scored_points"] == 509
    details = got["details"]
    assert all(g["player_weeks"] == 4 for g in details["by_prior_minutes"].values())
    assert all(g["ratio"] == 1 for g in details["by_position"].values())
    assert details["defensive_contribution"]["forecast_points"] == pytest.approx(6.4)
    assert details["defensive_contribution"]["scored_points"] == 8
    assert details["appearance_left_alone"] == dict(
        eligible=12,
        stated=8,
        missing_probability=4,
        appearances_all=8,
        appearances=4,
        expected_appearances=4,
    )


@pytest.mark.parametrize(
    "incomplete", ["missing_gameweek", "unchecked", "missing_actual", "late_forecast"]
)
def test_final_refuses_before_any_enrichment_on_incomplete_window(
    tmp_path, monkeypatch, incomplete
):
    calls = enrichment(monkeypatch)
    document = public_record(range(14, 19))
    weeks = document["payload"]["gameweeks"]
    if incomplete == "missing_gameweek":
        weeks.pop()
    elif incomplete == "unchecked":
        weeks[-1]["actual_checked"] = False
    elif incomplete == "missing_actual":
        weeks[-1]["actual"][2] = None
    else:
        weeks[-1]["forecast_generated_at_utc"] = weeks[-1]["deadline_utc"]
    with pytest.raises(ValueError):
        runner.measure_forward(document, "final", tmp_path, tmp_path)
    assert calls == []


def test_verified_mismatched_version_voids_its_week_and_full_reading(tmp_path, monkeypatch):
    enrichment(monkeypatch, statuses={16: "void"})
    result = runner.measure_forward(public_record(range(14, 19)), "final", tmp_path, tmp_path)
    assert result["classification"] == "void_four_week_reading"
    assert result["headline"] is None
    assert result["valid_subset_descriptive"]["player_weeks"] == 12
    assert "points" not in result["weeks"][1]
    assert result["verified_weeks"] == [15, 17, 18]


def test_gw14_needs_its_own_evidence_without_affecting_the_four_week_classification(
    tmp_path, monkeypatch
):
    document = public_record(range(14, 19))
    enrichment(monkeypatch, statuses={14: "unavailable"})
    with pytest.raises(ValueError, match="GW14"):
        runner.measure_forward(document, "final", tmp_path, tmp_path)
    enrichment(monkeypatch, statuses={14: "void"})
    result = runner.measure_forward(document, "final", tmp_path, tmp_path)
    assert result["classification"] == "within_band"
    comparison = result["gw14_old_version_comparison"]
    assert comparison["status"] == "void" and "points" not in comparison
    assert "old-version comparison is void" in runner._forward_markdown(result)


def test_missing_handoff_blocks_final_but_keeps_public_historical_replay(tmp_path, monkeypatch):
    enrichment(monkeypatch, statuses={7: "unavailable", 17: "unavailable"})
    with pytest.raises(ValueError, match="GW17"):
        runner.measure_forward(public_record(range(14, 19)), "final", tmp_path, tmp_path)
    result = runner.measure_forward(public_record(range(6, 19)), "replay", tmp_path, tmp_path)
    assert result["headline"]["player_weeks"] == 32
    assert result["details"]["player_weeks_verified"] == 28
    assert result["historical_band"]["ordered_draws_of_four"] == 4096
    assert "GW14" not in runner._forward_markdown(result)


@pytest.mark.parametrize(
    ("actual", "classification"),
    [(967, "outside_band"), (968, "within_band"), (1032, "within_band"), (1033, "outside_band")],
)
def test_band_boundaries_apply_to_the_pooled_point_estimate(
    tmp_path, monkeypatch, actual, classification
):
    enrichment(monkeypatch)
    document = public_record(range(14, 19))
    for week in document["payload"]["gameweeks"]:
        week["expected_scaled"] = [250000, 250000, 250000, 250000, None]
        week["actual"] = [actual, 0, 0, 0, None]
    assert (
        runner.measure_forward(document, "final", tmp_path, tmp_path)["classification"]
        == classification
    )


def test_exact_interval_uses_ratios_of_sums_not_means_of_ratios():
    sample = runner._resampled_ratios(
        [{"scored_points": 0, "expected_points": 1}, {"scored_points": 4, "expected_points": 2}], 2
    )
    assert sample.tolist() == pytest.approx([0, 4 / 3, 4 / 3, 2])


def test_final_refuses_existing_output_before_reading_public_inputs(tmp_path, monkeypatch):
    final_json, final_md = tmp_path / "record.json", tmp_path / "record.md"
    final_json.write_text("existing")
    monkeypatch.setattr(runner, "FINAL_JSON", final_json)
    monkeypatch.setattr(runner, "FINAL_MARKDOWN", final_md)
    args = [
        "--snapshot-root",
        str(tmp_path),
        "--handoff-root",
        str(tmp_path),
        "--forecast-record",
        str(tmp_path / "absent"),
    ]
    with pytest.raises(SystemExit):
        runner.main([*args, "--forward", "final"])
    assert final_json.read_text() == "existing" and not final_md.exists()
    with pytest.raises(SystemExit):
        runner.main(
            [
                *args,
                "--forward",
                "replay",
                "--json-output",
                str(runner.DEFAULT_JSON_OUTPUT),
                "--markdown-output",
                str(tmp_path / "other"),
            ]
        )


def test_final_cli_cannot_select_a_partial_week_range(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "FINAL_JSON", tmp_path / "new.json")
    monkeypatch.setattr(runner, "FINAL_MARKDOWN", tmp_path / "new.md")
    with pytest.raises(SystemExit) as error:
        runner.main(
            [
                "--forward",
                "final",
                "--snapshot-root",
                str(tmp_path),
                "--handoff-root",
                str(tmp_path),
                "--forecast-record",
                str(tmp_path / "not-opened"),
                "--last-gameweek",
                "16",
            ]
        )
    assert error.value.code == 2
    assert not runner.FINAL_JSON.exists() and not runner.FINAL_MARKDOWN.exists()


def test_failed_second_write_removes_only_our_first_output(tmp_path, monkeypatch):
    enrichment(monkeypatch)
    source = tmp_path / "public.json"
    source.write_text(json.dumps(public_record(range(14, 19))))
    monkeypatch.setattr(runner, "FINAL_JSON", tmp_path / "result.json")
    monkeypatch.setattr(runner, "FINAL_MARKDOWN", tmp_path / "result.md")

    def fail(*_):
        raise OSError("test failure")

    def write(doc, path):
        path.write_text(json.dumps(doc))
        return "written"

    monkeypatch.setattr(runner, "write_document_once", write)
    monkeypatch.setattr(runner, "write_bytes_once", fail)
    with pytest.raises(OSError, match="test failure"):
        runner.main(
            [
                "--forward",
                "final",
                "--forecast-record",
                str(source),
                "--snapshot-root",
                str(tmp_path),
                "--handoff-root",
                str(tmp_path),
            ]
        )
    assert not runner.FINAL_JSON.exists() and not runner.FINAL_MARKDOWN.exists()

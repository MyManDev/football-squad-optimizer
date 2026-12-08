"""The crowd transfer runner: the dry run never scores, and the reading waits for GW38."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts import measure_crowd_transfer as runner
from tests.unit.test_crowd_transfer import _outcomes, _week

from squadopt.experiments import crowd_transfer as study


def test_the_crowd_fields_are_shares_of_the_stated_managers() -> None:
    bootstrap = {
        "total_players": 2_000,
        "elements": [
            {
                "code": 501,
                "selected_by_percent": "12.5",
                "transfers_in_event": 300,
                "transfers_out_event": 100,
            },
            {
                "code": 502,
                "selected_by_percent": "0.0",
                "transfers_in_event": 0,
                "transfers_out_event": 40,
            },
        ],
    }
    snapshot = SimpleNamespace(payloads={runner.BOOTSTRAP_PAYLOAD: json.dumps(bootstrap).encode()})
    fields = runner.crowd_fields(snapshot)  # type: ignore[arg-type]
    assert fields.to_dict("records") == [
        {"player_id": 501, "ownership_share": 0.125, "net_transfer_share": 0.1},
        {"player_id": 502, "ownership_share": 0.0, "net_transfer_share": -0.02},
    ]


def test_the_dry_run_decides_without_ever_calling_the_scorer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("The dry run must not score a decision.")

    monkeypatch.setattr(study, "score_frozen_squad_decision", refuse)
    monkeypatch.setattr(runner, "score_week", refuse)
    weeks = [_week(gameweek, gameweek) for gameweek in (6, 7, 8)]
    outcomes = {week.key: _outcomes(week, week.gameweek) for week in weeks[:-1]}
    rows = runner.dry_run_rows(weeks, outcomes, first_target=1, workers=1)
    assert [row["week"] for row in rows] == ["2026-27-gw07", "2026-27-gw08"]
    for row in rows:
        assert set(row["changes"]) == {
            "crowd_calibrated_vs_calibrated",
            "crowd_calibrated_vs_base",
            "calibrated_vs_base",
            "template_vs_base",
        }
        assert row["null_variance_primary"] >= 0.0
    summary = runner.dry_run_summary(rows, scored_weeks=24)
    assert summary["target_weeks"] == 2
    assert summary["all_solves_proved"] is True


def test_the_summary_turns_the_null_spread_into_power() -> None:
    change = {"starters_changed": 1, "squad_players_changed": 1, "captain_changed": False}
    rows = [
        {
            "changes": {"crowd_calibrated_vs_calibrated": change},
            "null_variance_primary": 25.0,
            "solver": {"base": {"proved": True}},
        }
    ] * 3
    summary = runner.dry_run_summary(rows, scored_weeks=24)
    assert summary["null_spread_points"] == pytest.approx(5.0)
    assert summary["power_of_less_than_delta_if_no_gain"] == pytest.approx(
        study.power_against_delta(5.0, 24)
    )
    assert summary["weeks_for_80_percent_power"] == study.weeks_for_power(5.0)


def test_the_registered_reading_waits_for_gw38(tmp_path: Path) -> None:
    record = {
        "contract_version": "forecast_record_v1",
        "payload": {
            "season": "2026-27",
            "points_scale": 1000,
            "players": [],
            "gameweeks": [{"gameweek": 37, "actual_checked": True}],
        },
    }
    path = tmp_path / "forecast-record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    arguments = argparse.Namespace(forecast_record=path, data=tmp_path, workers=1)
    with pytest.raises(SystemExit, match="GW38"):
        runner.run_prospective(arguments)


def test_an_issued_model_outside_the_protocol_voids_the_week() -> None:
    issued = SimpleNamespace(model_version="some_later_model_v9", diagnostics={})
    with pytest.raises(runner.VoidWeek, match="some_later_model_v9"):
        runner._registered(SimpleNamespace(), issued)  # type: ignore[arg-type]

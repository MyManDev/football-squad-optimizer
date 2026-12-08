"""The crowd transfer runner: the dry run never scores, and the reading waits for GW38."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scripts import measure_crowd_transfer as runner
from tests.unit.test_crowd_transfer import _development_week, _outcomes, _week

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
    json.dumps({"rows": rows, "summary": summary})


def test_a_record_holds_no_numpy_scalar_when_it_is_written() -> None:
    record = runner.plain_json(
        {
            "changed": np.bool_(True),
            "rows": [(np.int64(3), np.float64(0.5)), {"proved": np.bool_(False)}],
        }
    )
    assert record == {"changed": True, "rows": [[3, 0.5], {"proved": False}]}
    assert type(record["changed"]) is bool
    json.dumps(record)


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


def test_the_solver_block_counts_rungs_and_names_unproved_solves() -> None:
    decided = study.decide_week(_week(6, 6), None)
    unproved = dataclasses.replace(
        decided.arms[study.BASE], proved=False, longest_solve_seconds=12.5
    )
    second = dataclasses.replace(
        decided, key="2026-27-gw07", gameweek=7, arms={study.BASE: unproved}
    )
    block = runner.solver_block([decided, second])
    assert block["solves"] == 2
    assert block["proved"] == 1
    assert block["unproved"] == ["2026-27-gw07:base"]
    assert block["longest_solve_seconds"] >= 12.5
    assert sum(block["proved_at_rung"].values()) == 1
    assert runner._proof(second) == {study.BASE: None}


def test_a_week_served_by_another_model_binds_through_a_stored_companion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = "fpl-live-20270101T000000Z-000000000000"
    archive = tmp_path / "by-capture" / capture
    archive.mkdir(parents=True)
    stored: dict[str, SimpleNamespace] = {}
    for model in ("some_later_model_v9", runner.REGISTERED_VERSION, runner.COMPONENT_MODEL_VERSION):
        body = model.encode()
        path = archive / f"{hashlib.sha256(body).hexdigest()}.json"
        path.write_bytes(body)
        stored[path.name] = SimpleNamespace(
            model_version=model,
            source_snapshot_id=capture,
            season=runner.PROSPECTIVE_SEASON,
            gameweek=20,
            fingerprint=model,
        )
    monkeypatch.setattr(runner, "read_projection_handoff", lambda path: stored[path.name])
    inputs = SimpleNamespace(snapshot_id=capture, deadline=SimpleNamespace(gameweek=20))
    companion = runner._companion(tmp_path, inputs)  # type: ignore[arg-type]
    # The registered version is preferred to its base when the run stored both.
    assert companion is not None
    assert companion.model_version == runner.REGISTERED_VERSION
    other = SimpleNamespace(snapshot_id="fpl-live-other", deadline=SimpleNamespace(gameweek=20))
    assert runner._companion(tmp_path, other) is None  # type: ignore[arg-type]


def test_a_development_fold_row_follows_the_declared_columns() -> None:
    week = _development_week(6)
    decisions = study.decide_week(week, None, reference_planners=study.REFERENCE_PLANNERS)
    realized = _outcomes(week, 6)
    points = study.score_week(decisions, realized)
    swap = study.score_swap(decisions, week.pool, realized)
    columns = runner.fold_columns()
    assert len(columns) == len(set(columns))
    row = dict(zip(columns, runner.fold_row(week, decisions, points, swap, realized), strict=True))
    assert row["points.base"] == points[study.BASE]
    assert row["points.template_same_week"] == points[study.SAME_WEEK_TEMPLATE]
    # A burn-in fold has no refit, so its refit arms and their columns are null.
    assert row["points.crowd_calibrated"] is None
    assert row["refit.crowd_calibrated.ownership_logit"] is None
    assert row["crowd_terms_changed.starters"] is None
    crossed = swap[study.RIDGE_CONTROL]["same_week"]
    assert row["swap.ridge_control.same_week.planner_eleven_crowd_captain"] == crossed[1]
    assert row["swap.ridge_control.same_week.crowd_eleven_planner_captain"] == crossed[2]
    assert row["proved_at.base"] == decisions.arms[study.BASE].solver_steps[-1][0]
    json.dumps(row)


def test_the_development_mode_writes_its_record_and_report_end_to_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The development reading runs for hours and writes once at the end, so its whole path,
    the record and the report included, is run here on twelve synthetic folds."""

    weeks = []
    for gameweek in range(1, 13):
        week = _development_week(gameweek)
        weeks.append(
            dataclasses.replace(
                week, key=f"2021-22-gw{gameweek:02d}", season="2021-22", gameweek=gameweek
            )
        )
    development = study.DevelopmentWeeks(
        weeks=tuple(weeks),
        outcomes={week.key: _outcomes(week, week.gameweek) for week in weeks},
        identity={"holding_change_correlation": {"2021-22": 0.93}},
    )
    monkeypatch.setattr(runner, "_development", lambda _: development)
    monkeypatch.setattr(runner, "_git_revision", lambda: ("0" * 40, False))
    json_output, markdown_output = tmp_path / "development.json", tmp_path / "development.md"
    arguments = ["development", "--json-output", str(json_output)]
    arguments += ["--markdown-output", str(markdown_output), "--workers", "1"]

    assert runner.main(arguments) == 0

    record = json.loads(json_output.read_text(encoding="utf-8"))
    result = record["result"]
    assert record["mode"] == "development"
    assert len(result["folds"]["rows"]) == len(weeks)
    assert result["reading"]["primary"]["summary"]["weeks"] == len(weeks) - 8
    assert set(result["swap"]) == set(study.SWAP_PLANNERS)
    assert markdown_output.read_text(encoding="utf-8").startswith("# Crowd transfer, development")
    assert runner.main(["verify", "--record", str(json_output)]) == 0

    result["swap"][study.BASE]["lagged"]["eleven"]["mean"] += 0.01
    result["selection_optimism"][study.CALIBRATED]["folds"] += 1
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(record), encoding="utf-8")
    assert runner.main(["verify", "--record", str(tampered)]) == 1


def test_the_verify_mode_recomputes_a_dry_run_summary_from_its_rows(tmp_path: Path) -> None:
    rows = [
        {
            "week": f"2026-27-gw{gameweek:02d}",
            "solver": {"base": {"steps": [], "proved": True}},
            "changes": {
                "crowd_calibrated_vs_calibrated": {
                    "squad_players_changed": gameweek % 3,
                    "starters_changed": gameweek % 2,
                    "captain_changed": gameweek == 8,
                }
            },
            "null_variance_primary": float(gameweek),
        }
        for gameweek in range(7, 15)
    ]
    planned = study.LAST_SCORED_GAMEWEEK - study.FIRST_SCORED_GAMEWEEK + 1
    record = {
        "mode": "dry-run",
        "result": {"season": {"weeks": rows, "summary": runner.dry_run_summary(rows, planned)}},
    }
    path = tmp_path / "dry.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    assert runner.main(["verify", "--record", str(path)]) == 0

    record["result"]["season"]["summary"]["weeks_with_a_changed_captain"] = 2
    path.write_text(json.dumps(record), encoding="utf-8")
    assert runner.main(["verify", "--record", str(path)]) == 1


def test_the_verify_mode_needs_a_record_and_the_solving_modes_their_outputs() -> None:
    with pytest.raises(SystemExit):
        runner.main(["verify"])
    with pytest.raises(SystemExit):
        runner.main(["development", "--json-output", "out.json"])

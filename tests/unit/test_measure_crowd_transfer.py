"""The crowd transfer runner: the dry run never scores, and the reading waits for GW38."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scripts import measure_crowd_transfer as runner
from tests.unit.test_crowd_transfer import _development_week, _outcomes, _week

from squadopt.experiments import crowd_transfer as study

#: The real reader of the dry run's record; the season tests below replace it with one that
#: binds no week, so their weeks need not match the dry run's.
DRY_RUN_BINDINGS = runner.dry_run_bindings


@pytest.fixture(autouse=True)
def _no_dry_run_weeks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "dry_run_bindings", dict)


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


#: The registered code, SHA-256 over its bytes with LF line endings, as the declaration's
#: third amendment lists it. Changing one of these files is a further amendment: list the
#: change in the declaration first, then the new digest here.
REGISTERED_CODE = {
    "scripts/measure_crowd_transfer.py": (
        "aee391a48822164077d8ebb46c957487f54804ba944ca2daba9dcd2e3eece2bd"
    ),
    "src/squadopt/experiments/crowd_transfer.py": (
        "84f2f3b7c0b33999d943dc6dad6a58c379b5e089c22ece69e5296685fb3d88bd"
    ),
    "constraints.txt": "dfc2963862d91cbc8eeb5bb0492d0022da997a26b994bb616eda34d3fbf79b87",
}
#: The registered reading's record. Once it exists, a later change of a dependency cannot
#: touch the reading, so the dependency pin is no longer checked.
READING_RECORD = Path("docs") / "research" / "crowd_transfer.json"


def test_the_registered_version_and_code_are_the_declared_ones() -> None:
    assert runner.REGISTERED_VERSION == "phase_c_control_components_defcon_return_2026_v1"
    assert runner.COMPONENT_MODEL_VERSION == "phase_c_control_components_v1"
    assert set(runner.PINNED_FILES) == set(REGISTERED_CODE)
    root = Path(__file__).resolve().parents[2]
    declaration = (root / "docs" / "research" / "crowd_transfer_prereg.md").read_text(
        encoding="utf-8"
    )
    read = (root / READING_RECORD).exists()
    assert runner.registered_digests(declaration) == REGISTERED_CODE
    for path, digest in REGISTERED_CODE.items():
        assert f"`{path}`" in declaration
        assert f"`{digest}`" in declaration
        if path == "constraints.txt" and read:
            continue
        body = (root / path).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(body).hexdigest() == digest, (
            f"{path} is not the registered code; list the change as an amendment first."
        )


def _public_record(weeks: list[dict[str, object]]) -> runner.PublicRecord:
    return runner.PublicRecord({int(str(week["gameweek"])): week for week in weeks}, [], "0" * 64)


def test_a_week_missing_from_the_public_record_is_void_not_a_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _public_record([{"gameweek": 6}, {"gameweek": 8}])
    monkeypatch.setattr(runner, "bind_week", lambda _, gameweek, *__: _week(gameweek, gameweek))
    weeks, void = runner.bind_season(record, [6, 7, 8], Path("snapshots"), Path("handoffs"))
    assert [week.gameweek for week in weeks] == [6, 8]
    assert void == [{"gameweek": 7, "reason": "not in the public forecast record"}]


def test_an_unnamed_or_missing_capture_voids_the_week(tmp_path: Path) -> None:
    with pytest.raises(runner.VoidWeek, match="names no decision capture"):
        runner._capture(tmp_path, None, "decision")
    with pytest.raises(runner.VoidWeek, match="outcome capture is missing"):
        runner._capture(tmp_path, "fpl-live-20270101T000000Z-000000000000", "outcome")


def test_no_single_matching_handoff_or_a_broken_content_address_voids_the_week(
    tmp_path: Path,
) -> None:
    capture = "fpl-live-20270101T000000Z-000000000000"
    inputs = SimpleNamespace(snapshot_id=capture, deadline=SimpleNamespace(gameweek=20))
    with pytest.raises(runner.VoidWeek, match="0 issued handoffs"):
        runner._issued(tmp_path, inputs, {})  # type: ignore[arg-type]
    archive = tmp_path / "by-capture" / capture
    archive.mkdir(parents=True)
    (archive / f"{'0' * 64}.json").write_bytes(b"{}")
    with pytest.raises(runner.VoidWeek, match="content address"):
        runner._issued(tmp_path, inputs, {})  # type: ignore[arg-type]
    with pytest.raises(runner.VoidWeek, match="content address"):
        runner._companion(tmp_path, inputs)  # type: ignore[arg-type]


def test_an_outcome_that_fails_its_checks_voids_the_week(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unchecked = _public_record([{"gameweek": 20, "actual_checked": False}])
    with pytest.raises(runner.VoidWeek, match="not checked"):
        runner.week_realized(unchecked, 20, tmp_path, {})
    capture = "fpl-live-20270101T000000Z-000000000000"
    week = {"gameweek": 20, "actual_checked": True, "actual_snapshot_id": capture, "actual": [5]}
    record = runner.PublicRecord({20: week}, [{"id": 501}], "0" * 64)
    monkeypatch.setattr(runner, "week_outcomes", lambda *_: {501: {"points": 4, "minutes": 90}})
    cache = {capture: SimpleNamespace()}
    with pytest.raises(runner.VoidWeek, match="differ from the public record"):
        runner.week_realized(record, 20, tmp_path, cache)  # type: ignore[arg-type]


def test_a_week_whose_outcome_fails_neither_trains_nor_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weeks = [_week(gameweek, gameweek) for gameweek in (14, 15, 16)]

    def realized(_: object, gameweek: int, *__: object) -> object:
        if gameweek == 15:
            raise runner.VoidWeek("the public outcome is not checked")
        return _outcomes(weeks[0], gameweek)

    monkeypatch.setattr(runner, "week_realized", realized)
    kept, outcomes, void = runner.settled_weeks(_public_record([]), weeks, Path("snapshots"))
    assert [week.gameweek for week in kept] == [14, 16]
    assert set(outcomes) == {"2026-27-gw14", "2026-27-gw16"}
    assert void == [{"gameweek": 15, "reason": "the public outcome is not checked"}]


def _season_arguments(tmp_path: Path) -> argparse.Namespace:
    gameweeks = [
        {"gameweek": gameweek, "actual_checked": True, "forecast_snapshot_id": None}
        for gameweek in range(6, 39)
    ]
    record = {
        "contract_version": "forecast_record_v1",
        "payload": {
            "season": "2026-27",
            "points_scale": 1000,
            "players": [],
            "gameweeks": gameweeks,
        },
    }
    path = tmp_path / "forecast-record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return argparse.Namespace(forecast_record=path, data=tmp_path, workers=1)


def _refuse(*_: object, **__: object) -> None:
    raise AssertionError("The run must stop before this step.")


def test_a_season_with_no_week_to_score_stops_before_anything_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A wrong data path voids every week; that is a setup error, so it stops the run
    instead of spending the one reading on an undetermined record."""

    monkeypatch.setattr(runner, "scored_rows", _refuse)
    with pytest.raises(SystemExit, match="No week can be scored: 33 of the 33 weeks are void"):
        runner.run_prospective(_season_arguments(tmp_path))


def test_a_lone_settled_week_from_gw15_cannot_be_scored_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bind(_: object, gameweek: int, *__: object) -> object:
        if gameweek != 20:
            raise runner.VoidWeek("the public record names no decision capture")
        return _week(gameweek, gameweek)

    monkeypatch.setattr(runner, "bind_week", bind)
    monkeypatch.setattr(runner, "week_realized", lambda *_: _outcomes(_week(20, 20), 20))
    monkeypatch.setattr(runner, "scored_rows", _refuse)
    with pytest.raises(SystemExit, match="No week can be scored"):
        runner.run_prospective(_season_arguments(tmp_path))


def test_replay_that_fails_in_every_week_of_a_version_stops_before_anything_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Replay code that has moved fails every week served under one version; the run stops
    instead of voiding those weeks."""

    def bind(_: object, gameweek: int, __: object, ___: object, replays: runner.Replays) -> object:
        served = runner.COMPONENT_MODEL_VERSION if gameweek < 15 else runner.REGISTERED_VERSION
        replays.note(gameweek, served, reproduces=gameweek >= 15)
        if gameweek < 15:
            replays.failed.add(gameweek)
            raise runner.VoidWeek("0 issued handoffs reproduce every published value, not one")
        return _week(gameweek, gameweek)

    monkeypatch.setattr(runner, "bind_week", bind)
    monkeypatch.setattr(runner, "settled_weeks", _refuse)
    with pytest.raises(SystemExit, match=runner.COMPONENT_MODEL_VERSION):
        runner.run_prospective(_season_arguments(tmp_path))


def test_a_whole_version_failing_replay_is_told_from_a_week_failing_it() -> None:
    base, registered = runner.COMPONENT_MODEL_VERSION, runner.REGISTERED_VERSION

    def ledger(failed_base_weeks: range, companion_only_week: int | None) -> runner.Replays:
        replays = runner.Replays()
        for gameweek in range(6, 15):
            replays.note(gameweek, base, reproduces=gameweek not in failed_base_weeks)
        replays.failed.update(failed_base_weeks)
        for gameweek in range(15, 39):
            if gameweek == companion_only_week:
                # The served handoff was not stored; only its registered companion was.
                replays.note(gameweek, registered, reproduces=False)
                replays.failed.add(gameweek)
            else:
                replays.note(gameweek, registered, reproduces=True)
        return replays

    assert ledger(range(6, 15), None).broken_versions() == [base]
    assert ledger(range(9, 10), None).broken_versions() == []
    assert ledger(range(0), 20).broken_versions() == []
    empty = runner.Replays(failed={20})
    assert empty.broken_versions() == []


def test_a_build_never_served_in_a_failed_week_voids_it_and_a_lone_version_stops() -> None:
    """The weekly run keeps every handoff it builds for a capture. One it built and never
    served reproduces no week by construction, so a failed week that also stores it is
    void; a failed week that stores one version only stops when that version reproduces no
    week."""

    registered, unserved = runner.REGISTERED_VERSION, "a_build_never_served_v0"
    replays = runner.Replays()
    for gameweek in range(15, 39):
        replays.note(gameweek, registered, reproduces=gameweek != 20)
    replays.note(20, unserved, reproduces=False)
    replays.failed.add(20)
    assert replays.broken_versions() == []
    alone = runner.Replays()
    alone.note(20, unserved, reproduces=False)
    alone.note(20, unserved, reproduces=False)
    alone.failed.add(20)
    assert alone.broken_versions() == [unserved]


def test_every_replay_is_noted_and_a_week_no_handoff_reproduces_is_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = "fpl-live-20270101T000000Z-000000000000"
    archive = tmp_path / "by-capture" / capture
    archive.mkdir(parents=True)
    stored: dict[str, SimpleNamespace] = {}
    for model, points in ((runner.REGISTERED_VERSION, 2.0), (runner.COMPONENT_MODEL_VERSION, 1.5)):
        body = model.encode()
        path = archive / f"{hashlib.sha256(body).hexdigest()}.json"
        path.write_bytes(body)
        stored[path.name] = SimpleNamespace(
            model_version=model,
            source_snapshot_id=capture,
            season=runner.PROSPECTIVE_SEASON,
            gameweek=20,
            fingerprint=model,
            points=points,
        )
    monkeypatch.setattr(runner, "read_projection_handoff", lambda path: stored[path.name])

    def project(_: object, in_season: SimpleNamespace) -> SimpleNamespace:
        table = pd.DataFrame({"player_id": [501], "expected_points": [in_season.points]})
        return SimpleNamespace(table=table)

    monkeypatch.setattr(runner, "project", project)
    inputs = SimpleNamespace(snapshot_id=capture, deadline=SimpleNamespace(gameweek=20))
    replays = runner.Replays()
    issued = runner._issued(tmp_path, inputs, {501: 2000}, replays)  # type: ignore[arg-type]
    assert issued.model_version == runner.REGISTERED_VERSION
    assert replays.as_record() == {
        "stored": {runner.COMPONENT_MODEL_VERSION: [20], runner.REGISTERED_VERSION: [20]},
        "reproduced": {runner.REGISTERED_VERSION: [20]},
        "failed": [],
    }
    with pytest.raises(runner.VoidWeek, match="0 issued handoffs"):
        runner._issued(tmp_path, inputs, {501: 3000}, replays)  # type: ignore[arg-type]
    assert replays.failed == {20}


def test_void_weeks_are_listed_in_the_record_and_the_report_and_the_rest_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bind(_: object, gameweek: int, *__: object) -> object:
        if gameweek in (7, 20):
            raise runner.VoidWeek("the capture was taken after the publication")
        return _week(gameweek, gameweek)

    targets: list[int] = []

    def scored_rows(
        weeks: list[study.DecisionWeek], _: object, *, first_target: int, workers: int
    ) -> tuple[list[object], list[object]]:
        targets.extend(week.gameweek for week in weeks[first_target:])
        return [], []

    monkeypatch.setattr(runner, "bind_week", bind)
    monkeypatch.setattr(runner, "week_realized", lambda *_: _outcomes(_week(6, 6), 6))
    monkeypatch.setattr(runner, "scored_rows", scored_rows)
    result = runner.run_prospective(_season_arguments(tmp_path))
    assert targets == [gameweek for gameweek in range(15, 39) if gameweek != 20]
    reason = "the capture was taken after the publication"
    assert result["void_weeks"] == [
        {"gameweek": 7, "reason": reason},
        {"gameweek": 20, "reason": reason},
    ]
    report = runner._markdown("prospective", result)
    assert "## Void weeks\n\n| Gameweek | Reason |\n| ---: | --- |\n" in report
    assert f"| 7 | {reason} |\n| 20 | {reason} |\n" in report
    assert "## Unscored weeks\n\nNone.\n" in report
    assert "Registered reading: **undetermined** (" in report


def test_the_reading_names_its_tree_and_every_change_to_an_imported_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = runner.REPOSITORY_ROOT
    optimizer = "src/squadopt/optimization/optimizer.py"
    modules = {
        "scripts.measure_crowd_transfer": SimpleNamespace(
            __file__=str(root / "scripts" / "measure_crowd_transfer.py")
        ),
        "squadopt.optimization.optimizer": SimpleNamespace(__file__=str(root / optimizer)),
        "numpy": SimpleNamespace(__file__=str(root.parent / "elsewhere" / "numpy.py")),
    }
    since = runner.AMENDMENT_ONE_COMMIT
    answers = {
        ("ls-files", "-z"): f"scripts/measure_crowd_transfer.py\0{optimizer}\0docs/a.md\0",
        ("diff", "--name-only", since, "c" * 40): f"{optimizer}\ndocs/a.md\n",
        ("log", "--format=%x1e%H%x1f%cI%x1f%s", "--name-only", f"{since}..{'c' * 40}"): (
            f"\x1e{'a' * 40}\x1f2027-05-30T10:00:00+00:00\x1ffix(optimization): a change\n\n"
            f"{optimizer}\ndocs/a.md\n"
            f"\x1e{'b' * 40}\x1f2027-05-29T10:00:00+00:00\x1fdocs: only prose\n\ndocs/a.md\n"
        ),
    }
    monkeypatch.setattr(runner, "_git", lambda *arguments: answers[arguments])
    code = runner.code_changes("c" * 40, modules)
    assert code["commit"] == "c" * 40
    assert code["changes_since"] == since
    assert set(code["pinned_files"]) == set(runner.PINNED_FILES)  # type: ignore[arg-type]
    assert code["imported_files"] == ["scripts/measure_crowd_transfer.py", optimizer]
    assert set(code["imported_digests"]) == set(code["imported_files"])  # type: ignore[arg-type]
    assert code["changed_files"] == [optimizer]
    assert code["commits"] == [
        {
            "commit": "a" * 40,
            "committed_at": "2027-05-30T10:00:00+00:00",
            "subject": "fix(optimization): a change",
            "files": [optimizer],
        }
    ]


def _tree_git(tracked: str, shallow: str = "false") -> object:
    def git(*arguments: str) -> str:
        if arguments[:2] == ("rev-parse", "--is-shallow-repository"):
            return f"{shallow}\n"
        if arguments == ("ls-files", "-z"):
            return tracked
        return ""

    return git


def test_the_reading_stops_on_code_that_is_not_tracked_in_its_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = runner.REPOSITORY_ROOT
    runner_module = SimpleNamespace(__file__=str(root / "scripts" / "measure_crowd_transfer.py"))
    inside = SimpleNamespace(__file__=str(root / "src" / "squadopt" / "a.py"))
    nested = SimpleNamespace(
        __file__=str(root / ".claude" / "worktrees" / "x" / "src" / "squadopt" / "a.py")
    )
    outside = SimpleNamespace(__file__=str(root.parent / "other" / "a.py"))
    tracked = "scripts/measure_crowd_transfer.py\0src/squadopt/a.py\0"
    monkeypatch.setattr(runner, "_git", _tree_git(tracked))
    runner.check_tree({"__main__": runner_module, "squadopt.a": inside, "numpy": outside})
    for module in (outside, nested):
        with pytest.raises(SystemExit, match=r"not tracked in the runner's tree: squadopt\.a\."):
            runner.check_tree({"__main__": runner_module, "squadopt.a": module})
    with pytest.raises(SystemExit, match=r"not tracked in the runner's tree: __main__\."):
        runner.check_tree({"__main__": outside, "squadopt.a": inside})
    other = SimpleNamespace(__file__=str(root / "src" / "squadopt" / "a.py"))
    with pytest.raises(SystemExit, match=r"python -m scripts\.measure_crowd_transfer"):
        runner.check_tree({"__main__": other, "squadopt.a": inside})


def test_a_shallow_repository_or_a_missing_amendment_commit_stops_the_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = runner.REPOSITORY_ROOT
    modules = {
        "__main__": SimpleNamespace(__file__=str(root / "scripts" / "measure_crowd_transfer.py"))
    }
    monkeypatch.setattr(runner, "_git", _tree_git("scripts/measure_crowd_transfer.py\0", "true"))
    with pytest.raises(SystemExit, match=r"git fetch --unshallow.*pull/1650/head"):
        runner.check_tree(modules)
    complete = _tree_git("scripts/measure_crowd_transfer.py\0")

    def missing(*arguments: str) -> str:
        if arguments[0] == "cat-file":
            raise SystemExit("git cat-file failed")
        return complete(*arguments)  # type: ignore[operator, no-any-return]

    monkeypatch.setattr(runner, "_git", missing)
    with pytest.raises(SystemExit, match="does not hold"):
        runner.check_tree(modules)


def _in_runner_order(result: dict[str, Any]) -> dict[str, Any]:
    """The development result with every mapping its readout walks in the runner's order.

    The record is written with sorted keys, so its own order carries no meaning; the runner
    rendered the readout from the result in the order of its constants.
    """

    secondary = result["reading"]["secondary"]
    reading = {
        **result["reading"],
        "secondary": {
            f"{left}_minus_{right}": secondary[f"{left}_minus_{right}"]
            for left, right in study.SECONDARY_CONTRASTS
        },
    }
    swap = {
        planner: {timing: result["swap"][planner][timing] for timing in study.SHARE_TIMINGS}
        for planner in study.SWAP_PLANNERS
    }
    optimism = {name: result["selection_optimism"][name] for name in runner.DECIDED}
    return {**result, "reading": reading, "swap": swap, "selection_optimism": optimism}


def test_the_committed_development_readout_renders_the_committed_record() -> None:
    """The readout changes only by regeneration; hand-written lines go in its note."""

    research = Path(__file__).resolve().parents[2] / "docs" / "research"
    record = json.loads((research / "crowd_transfer_development.json").read_text(encoding="utf-8"))
    readout = (research / "crowd_transfer_development.md").read_bytes().replace(b"\r\n", b"\n")
    assert record["mode"] == "development"
    rendered = runner._markdown("development", _in_runner_order(record["result"]))
    assert rendered.encode("utf-8") == readout


def test_the_pinned_digests_must_equal_the_latest_table_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def table(digest: str) -> str:
        return (
            "### The code that makes the reading\n\n| File | SHA-256 |\n| --- | --- |\n"
            f"| `scripts/measure_crowd_transfer.py` | `{digest * 64}` |\n"
        )

    declaration = tmp_path / "declaration.md"
    declaration.write_text(table("a") + "\n## Amendment\n\n" + table("b"), encoding="utf-8")
    monkeypatch.setattr(runner, "DECLARATION", declaration)
    runner.check_digests({"scripts/measure_crowd_transfer.py": "b" * 64})
    for pinned in ({"scripts/measure_crowd_transfer.py": "a" * 64}, {}):
        with pytest.raises(SystemExit, match=r"scripts/measure_crowd_transfer\.py"):
            runner.check_digests(pinned)


def _stored(root: Path, capture: str, body: bytes, *, address: str | None = None) -> None:
    archive = root / "by-capture" / capture
    archive.mkdir(parents=True, exist_ok=True)
    (archive / f"{address or hashlib.sha256(body).hexdigest()}.json").write_bytes(body)


def test_every_file_the_record_points_at_must_be_there_and_every_week_from_gw15_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = {"fpl-live-a", "fpl-live-out"}

    def read_snapshot(_: Path, identifier: str) -> object:
        if identifier not in held:
            raise runner.DataSourceError(f"no capture {identifier}")
        return SimpleNamespace()

    monkeypatch.setattr(runner, "read_snapshot", read_snapshot)
    _stored(tmp_path, "fpl-live-a", b"{}")
    _stored(tmp_path, "fpl-live-b", b"{}", address="0" * 64)
    record = _public_record(
        [
            {
                "gameweek": 14,
                "forecast_snapshot_id": "fpl-live-a",
                "actual_checked": True,
                "actual_snapshot_id": "fpl-live-out",
            },
            {"gameweek": 15, "forecast_snapshot_id": "fpl-live-b", "actual_checked": False},
            {
                "gameweek": 16,
                "forecast_snapshot_id": "fpl-live-c",
                "actual_checked": True,
                "actual_snapshot_id": "fpl-live-gone",
            },
            # A week the record names no capture for is void, not missing.
            {"gameweek": 17, "forecast_snapshot_id": None, "actual_checked": True},
        ]
    )
    missing = runner.missing_files(record, range(14, 19), tmp_path, tmp_path)
    assert missing == [
        "GW15: the decision capture fpl-live-b is missing or fails its checksums",
        f"GW15: the archived handoff {'0' * 64}.json fails its content address",
        "GW15: the outcome is not checked in the public record",
        "GW16: the decision capture fpl-live-c is missing or fails its checksums",
        "GW16: no handoff is stored for the decision capture fpl-live-c",
        "GW16: the outcome capture fpl-live-gone is missing or fails its checksums",
    ]


def test_a_missing_file_stops_the_reading_before_any_week_is_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "missing_files", lambda *_: ["GW20: no handoff is stored"])
    monkeypatch.setattr(runner, "bind_week", _refuse)
    with pytest.raises(SystemExit, match="nothing is written:\n- GW20: no handoff is stored"):
        runner.run_prospective(_season_arguments(tmp_path))


def test_the_dry_run_record_gives_what_it_bound_and_gw6_the_amendment_binding() -> None:
    bound = DRY_RUN_BINDINGS()
    assert set(bound) == set(range(6, 15))
    assert bound[6] == runner.GAMEWEEK_SIX_BINDING
    assert bound[7]["decision_snapshot_id"] == "fpl-live-20261016T060154Z-b1702d00c8cd"
    assert all(set(fields) == set(runner.BOUND_FIELDS) for fields in bound.values())


def _bound(gameweek: int, fingerprint: str) -> study.DecisionWeek:
    provenance = {
        "decision_snapshot_id": f"capture-{gameweek}",
        "issued_fingerprint": fingerprint,
        "registered_fingerprint": f"registered-{gameweek}",
    }
    return dataclasses.replace(_week(gameweek, gameweek), provenance=provenance)


def test_a_week_the_dry_run_bound_must_bind_as_it_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = {
        gameweek: {
            "decision_snapshot_id": f"capture-{gameweek}",
            "issued_fingerprint": "issued",
            "registered_fingerprint": f"registered-{gameweek}",
        }
        for gameweek in (6, 7, 8)
    }
    weeks = [_bound(6, "issued"), _bound(7, "another")]
    void = [{"gameweek": 8, "reason": "registered term refused"}]
    assert runner.dry_run_drift(weeks, void, expected) == [
        "GW7 gives another issued_fingerprint",
        "GW8 is void: registered term refused",
    ]
    assert runner.dry_run_drift([_bound(6, "issued")], [], {6: expected[6]}) == []
    assert runner.dry_run_drift([], [], {6: expected[6]}) == ["GW6 is not bound"]

    monkeypatch.setattr(runner, "dry_run_bindings", lambda: {6: expected[6]})
    monkeypatch.setattr(runner, "bind_week", lambda _, gameweek, *__: _bound(gameweek, "other"))
    monkeypatch.setattr(runner, "week_realized", lambda *_: _outcomes(_week(6, 6), 6))
    monkeypatch.setattr(runner, "scored_rows", _refuse)
    with pytest.raises(SystemExit, match="- GW6 gives another issued_fingerprint"):
        runner.run_prospective(_season_arguments(tmp_path))


def test_the_real_bind_week_voids_a_week_for_each_timing_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deadline = "2027-01-10T11:00:00Z"
    monkeypatch.setattr(
        runner,
        "read_snapshot",
        lambda _, identifier: SimpleNamespace(
            metadata=SimpleNamespace(snapshot_id=identifier, captured_at_utc="2027-01-09T03:00:00Z")
        ),
    )
    monkeypatch.setattr(
        runner,
        "read_inputs",
        lambda _, season, gameweek: SimpleNamespace(
            snapshot_id="capture",
            deadline=SimpleNamespace(gameweek=gameweek, deadline_utc=deadline),
        ),
    )

    def issued(*_: object) -> object:
        raise runner.VoidWeek("the timing checks passed")

    monkeypatch.setattr(runner, "_issued", issued)

    def week(gameweek: int, published: str | None, stated: str | None) -> dict[str, object]:
        return {
            "gameweek": gameweek,
            "forecast_snapshot_id": f"fpl-live-{gameweek}",
            "forecast_generated_at_utc": published,
            "deadline_utc": stated,
            "expected_scaled": [],
        }

    record = _public_record(
        [
            week(20, None, deadline),
            week(21, "2027-01-09T05:00:00Z", "2027-01-10T12:00:00Z"),
            week(22, "2027-01-09T02:00:00Z", deadline),
            week(23, deadline, deadline),
            week(24, "2027-01-09T05:00:00Z", deadline),
        ]
    )
    weeks, void = runner.bind_season(record, range(20, 25), Path("snapshots"), Path("handoffs"))
    assert weeks == []
    assert void == [
        {"gameweek": 20, "reason": "the public record names no publication time or deadline"},
        {"gameweek": 21, "reason": "the capture's deadline differs from the public record's"},
        {"gameweek": 22, "reason": "the capture was taken after the publication"},
        {"gameweek": 23, "reason": "the publication is not before the deadline"},
        {"gameweek": 24, "reason": "the timing checks passed"},
    ]


def test_one_registered_handoff_binds_the_week_beside_two_of_its_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = "fpl-live-20270101T000000Z-000000000000"
    stored: dict[str, SimpleNamespace] = {}
    builds = (
        (runner.REGISTERED_VERSION, b"registered"),
        (runner.COMPONENT_MODEL_VERSION, b"base one"),
        (runner.COMPONENT_MODEL_VERSION, b"base two"),
    )
    for model, body in builds:
        _stored(tmp_path, capture, body)
        stored[f"{hashlib.sha256(body).hexdigest()}.json"] = SimpleNamespace(
            model_version=model,
            source_snapshot_id=capture,
            season=runner.PROSPECTIVE_SEASON,
            gameweek=20,
            fingerprint=body.decode(),
        )
    monkeypatch.setattr(runner, "read_projection_handoff", lambda path: stored[path.name])
    inputs = SimpleNamespace(snapshot_id=capture, deadline=SimpleNamespace(gameweek=20))
    companion = runner._companion(tmp_path, inputs)  # type: ignore[arg-type]
    assert companion is not None
    assert companion.fingerprint == "registered"


def test_the_prospective_mode_checks_the_tree_first_and_records_its_code_and_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    block = {"commit": "c" * 40, "imported_digests": {"scripts/a.py": "d" * 64}}

    def check_tree() -> None:
        calls.append("check_tree")

    def code_changes(commit: str) -> dict[str, object]:
        calls.append("code_changes")
        return {**block, "pinned_files": {}}

    def bind(_: object, gameweek: int, *__: object) -> object:
        assert calls[:3] == ["check_tree", "code_changes", "check_digests"]
        return _week(gameweek, gameweek)

    monkeypatch.setattr(runner, "_git_revision", lambda: ("c" * 40, False))
    monkeypatch.setattr(runner, "check_tree", check_tree)
    monkeypatch.setattr(runner, "code_changes", code_changes)
    monkeypatch.setattr(runner, "check_digests", lambda _: calls.append("check_digests"))
    monkeypatch.setattr(runner, "bind_week", bind)
    monkeypatch.setattr(runner, "week_realized", lambda *_: _outcomes(_week(6, 6), 6))
    monkeypatch.setattr(runner, "scored_rows", lambda *_, **__: ([], []))
    arguments = _season_arguments(tmp_path)
    output = tmp_path / "reading.json"
    runner.main(
        [
            "prospective",
            "--data",
            str(tmp_path),
            "--forecast-record",
            str(arguments.forecast_record),
            "--json-output",
            str(output),
            "--markdown-output",
            str(tmp_path / "reading.md"),
            "--workers",
            "1",
        ]
    )
    assert calls[0] == "check_tree"
    assert calls[-2:] == ["check_tree", "code_changes"]
    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["code"]["imported_digests"] == block["imported_digests"]
    assert set(record["result"]["replays"]) == {"stored", "reproduced", "failed"}


def test_the_reading_writes_nothing_when_head_moves_or_a_loaded_file_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = {"imported_digests": {"scripts/a.py": "d" * 64}}
    monkeypatch.setattr(runner, "check_tree", lambda: None)
    monkeypatch.setattr(runner, "_git_revision", lambda: ("e" * 40, False))
    with pytest.raises(SystemExit, match="HEAD moved"):
        runner.code_after_run("c" * 40, before)
    monkeypatch.setattr(runner, "_git_revision", lambda: ("c" * 40, True))
    with pytest.raises(SystemExit, match="HEAD moved or the tree changed"):
        runner.code_after_run("c" * 40, before)
    monkeypatch.setattr(runner, "_git_revision", lambda: ("c" * 40, False))
    monkeypatch.setattr(
        runner, "code_changes", lambda _: {"imported_digests": {"scripts/a.py": "f" * 64}}
    )
    with pytest.raises(SystemExit, match=r"changed while the reading ran: scripts/a\.py"):
        runner.code_after_run("c" * 40, before)

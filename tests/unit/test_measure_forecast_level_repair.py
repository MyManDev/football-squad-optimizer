"""The level-repair record on synthetic captures: arms, identities and refusals."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from scripts import measure_forecast_level_repair as runner
from tests.unit.test_defcon_reading import base, capture

from squadopt.application.defcon_component import served_handoff
from squadopt.live import handoff_path_for, write_projection_handoff
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS

WEEKS = (6, 7)
ROOM = {101: 1.0, 102: 0.8, 103: 0.6, 104: 0.5}


def _world(tmp_path: Path, *, repaired: bool = False) -> tuple[Path, Path, str]:
    snapshots = tmp_path / "snapshots"
    handoffs = tmp_path / "handoffs"
    for week in WEEKS:
        snapshot = capture(snapshots, target=week)
        handoff = replace(base(snapshot, target=week), appearance_probability=ROOM)
        if repaired:
            handoff = served_handoff(snapshot, handoff)
        write_projection_handoff(handoff_path_for(handoffs, "2026-27", week), handoff)
    outcome = capture(snapshots, final=True)
    return snapshots, handoffs, outcome.metadata.snapshot_id


def _run(tmp_path: Path, snapshots: Path, handoffs: Path, outcome: str) -> dict[str, object]:
    record = tmp_path / "record.json"
    runner.main(
        [
            "--snapshot-root",
            str(snapshots),
            "--handoff-root",
            str(handoffs),
            "--outcome-snapshot-id",
            outcome,
            "--first-gameweek",
            str(WEEKS[0]),
            "--last-gameweek",
            str(WEEKS[-1]),
            "--json-output",
            str(record),
            "--markdown-output",
            str(tmp_path / "record.md"),
        ]
    )
    document: dict[str, object] = json.loads(record.read_text(encoding="utf-8"))
    return document


def test_the_record_scores_four_arms_from_the_live_path(tmp_path: Path) -> None:
    snapshots, handoffs, outcome = _world(tmp_path)

    record = _run(tmp_path, snapshots, handoffs, outcome)

    assert record["contract_version"] == runner.CONTRACT_VERSION
    assert record["outcome_snapshot_id"] == outcome
    assert isinstance(record["repository_commit"], str)
    arms = record["arms"]
    assert isinstance(arms, dict)
    assert set(arms) == set(runner.ARMS)
    # Four players a week, two weeks. Player 2 is doubtful at one half: the rule halves
    # him, and the repaired arm gives the 0.4 he lost to the two fit outfield players.
    served = 2 * (2.0 + 3.0 * 0.5 + 4.0 + 5.0)
    term = 2 * 2 * (0.8 * 0.5 + 0.6 + 0.5)
    assert arms["served"]["expected_points"] == pytest.approx(served)
    assert arms["term_only"]["expected_points"] == pytest.approx(served + term)
    assert arms["repaired"]["expected_points"] > arms["term_only"]["expected_points"]
    assert arms["return_only"]["expected_points"] > arms["served"]["expected_points"]
    # Every synthetic player scores his own number each week.
    assert arms["served"]["scored_points"] == 2 * (1 + 2 + 3 + 4)
    weeks = record["weeks"]
    assert isinstance(weeks, list)
    assert [week["gameweek"] for week in weeks] == list(WEEKS)
    for week in weeks:
        assert week["base_model_version"] == COMPONENT_MODEL_VERSION
        assert week["repaired_model_version"] == DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
        assert week["appearances_removed"] == pytest.approx(0.4)
        assert week["appearances_returned"] == pytest.approx(0.4, abs=1e-6)
    text = (tmp_path / "record.md").read_text(encoding="utf-8")
    assert "# Forecast level repair" in text
    assert "\u2014" not in text


def test_a_handoff_that_already_carries_the_term_is_refused(tmp_path: Path) -> None:
    snapshots, handoffs, outcome = _world(tmp_path, repaired=True)

    with pytest.raises(SystemExit, match="the term was not added"):
        _run(tmp_path, snapshots, handoffs, outcome)


def test_a_range_that_starts_before_the_season_has_history_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="in-season range"):
        runner.main(
            [
                "--snapshot-root",
                str(tmp_path),
                "--handoff-root",
                str(tmp_path),
                "--outcome-snapshot-id",
                "fpl-live-none",
                "--first-gameweek",
                "1",
                "--last-gameweek",
                "3",
            ]
        )

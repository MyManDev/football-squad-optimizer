"""The chip week choice runner's own parts: its refusals, its solve list and its record."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts import measure_chip_week_choice as runner
from tests.unit.test_chip_week_choice import fold, single_calendar

from squadopt.experiments.chip_week_choice import (
    DEVELOPMENT_SEASONS,
    OPPONENT,
    PERTURBATION_SEEDS,
    VENUE,
    FoldInputs,
)


def draft(counts: dict[int, tuple[int, ...]]) -> runner.FoldDraft:
    players = pd.DataFrame(
        {
            "player_id": [1, 2, 3],
            "name": ["a", "b", "c"],
            "team_id": ["One", "Two", "Two"],
            "position": ["GK", "DEF", "MID"],
            "price_tenths": [45, 50, 60],
            "expected_points": [3.0, 2.0, 4.0],
        }
    )
    weeks = tuple(range(20, 20 + len(next(iter(counts.values())))))
    blank = {club: tuple(() for _ in weeks) for club in counts}
    return runner.FoldDraft(
        season="2023-24",
        gameweek=20,
        weeks=weeks,
        players=players,
        clubs=(1, 2, 2),
        match_counts=counts,
        signals={OPPONENT: blank, VENUE: blank},
    )


def test_a_single_match_window_needs_one_free_hit_solve_and_a_double_its_own() -> None:
    tasks, free_hits = runner.solve_tasks(draft({1: (1, 1, 1, 1), 2: (1, 1, 1, 1)}))
    assert free_hits == ["base"] * 4
    assert len(tasks) == 1 + len(PERTURBATION_SEEDS)
    tasks, free_hits = runner.solve_tasks(draft({1: (1, 2, 1, 2), 2: (1, 1, 0, 1)}))
    assert free_hits == ["base", "week21", "week22", "week21"]
    by_name = {task.key[1]: task.players["expected_points"].tolist() for task in tasks}
    assert by_name["week21"] == [6.0, 2.0, 4.0]
    assert by_name["week22"] == [3.0, 0.0, 0.0]


def test_a_perturbation_is_drawn_once_for_a_seed_season_and_gameweek() -> None:
    forecast = np.asarray([3.0, 0.0, 4.0])
    first = runner.perturbed(forecast, seed=1, season="2023-24", gameweek=20)
    assert (
        first.tolist() == runner.perturbed(forecast, seed=1, season="2023-24", gameweek=20).tolist()
    )
    assert first[1] == 0.0
    assert (
        first.tolist() != runner.perturbed(forecast, seed=2, season="2023-24", gameweek=20).tolist()
    )
    assert (
        first.tolist() != runner.perturbed(forecast, seed=1, season="2022-23", gameweek=20).tolist()
    )


def test_the_locked_season_is_refused_before_the_archive_is_looked_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nowhere"
    seasons = ",".join((*DEVELOPMENT_SEASONS, "2025-26"))
    assert runner.main(["--score", "--archive-root", str(missing), "--seasons", seasons]) == 1
    assert "locked holdout" in capsys.readouterr().out


def test_an_existing_record_is_never_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record = tmp_path / "record.json"
    record.write_text("{}", encoding="utf-8")
    arguments = ["--score", "--archive-root", str(tmp_path), "--json-output", str(record)]
    assert runner.main(arguments) == 1
    assert "never replaced" in capsys.readouterr().out
    assert record.read_text(encoding="utf-8") == "{}"


def synthetic_folds() -> tuple[list[FoldInputs], list[np.ndarray]]:
    folds: list[FoldInputs] = []
    realized: list[np.ndarray] = []
    generator = np.random.default_rng(7)
    for season in DEVELOPMENT_SEASONS:
        for gameweek in (10, 11, 12, 13, 14):
            inputs = fold(
                single_calendar(5),
                season=season,
                gameweek=gameweek,
                forecast=[2.0 + float(value) for value in generator.uniform(0.0, 4.0, 30)],
            )
            folds.append(inputs)
            signal = np.zeros((30, 5))
            for index, (club, position) in enumerate(
                zip(inputs.clubs, inputs.positions, strict=True)
            ):
                kind = 0 if position in ("MID", "FWD") else 1
                for week in range(5):
                    signal[index, week] = inputs.signals[OPPONENT][club][week][0][kind]
            forecast = np.asarray(inputs.forecast)[:, None]
            realized.append(forecast * (1.0 + 0.9 * signal))
    return folds, realized


def test_the_measurement_finds_a_planted_signal_and_its_record_renders() -> None:
    folds, realized = synthetic_folds()
    results = runner.measure(folds, realized)
    assert results["verdict"] == {
        "g1_signal_passes": True,
        "g2_calendar_passes": True,
        "calendar_may_use_the_opponent": True,
    }
    pooled = results["coefficients"][OPPONENT]["all_four_seasons"]
    assert pooled == pytest.approx(dict.fromkeys(pooled, 0.9), abs=1e-6)
    assert len(results["folds"]) == 20
    document = runner._rounded(
        {
            "contract_version": "chip_week_choice_v1",
            "repository_commit": "0" * 40,
            "inputs": {
                "squads_per_fold": 11,
                "squad_solves": 1234,
                "solver_statuses": {"OPTIMAL": 1200, "FEASIBLE": 34},
            },
            **results,
        }
    )
    text = runner.to_markdown(json.loads(json.dumps(document)))
    assert "**The site's chip calendar may value weeks with the opponent arm.**" in text
    assert "| opponent | MID | +0.900 | +0.900 | +0.900 | +0.900 | +0.900 |" in text
    assert "1200 OPTIMAL, 34 FEASIBLE" in text


def test_points_that_ignore_the_opponent_give_the_signal_no_slope() -> None:
    folds, _ = synthetic_folds()
    flat = [np.repeat(np.asarray(inputs.forecast)[:, None], 5, axis=1) for inputs in folds]
    results = runner.measure(folds, flat)
    assert results["verdict"]["calendar_may_use_the_opponent"] is False
    assert results["g2_calendar"]["mean"] == pytest.approx(0.0)

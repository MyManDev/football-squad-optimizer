"""The crowd-gap two-by-two, held to its protocol on synthetic folds.

The protocol (``docs/research/crowd_gap_two_by_two_prereg.md``) fixes the four cells, the
tie-breaks of the crossed armbands, the lagged ownership rule, the split of the gap, the
refusal of the locked season and the clauses of the readings. Each is a test here, on small
synthetic pools, so an edit to the arithmetic fails before it can write a record.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

import pandas as pd
import pytest
from scripts import measure_crowd_gap_two_by_two as runner

from squadopt.evaluation import (
    FrozenSquadDecision,
    build_constrained_ownership_template,
    complete_optimization_decision,
    score_frozen_squad_decision,
)
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments import crowd_gap_two_by_two as crowd_gap
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS, measure_historical_v1_v2
from squadopt.experiments.crowd_gap_two_by_two import (
    BOOTSTRAP_CANDIDATE_ID,
    BOOTSTRAP_SEEDS,
    CAPTAIN,
    CAPTAIN_ON_CROWD_ELEVEN,
    CAPTAIN_ON_SYSTEM_ELEVEN,
    CROWD_ELEVEN_SYSTEM_ARMBAND,
    ELEVEN,
    ELEVEN_UNDER_CROWD_CAPTAIN,
    ELEVEN_UNDER_SYSTEM_CAPTAIN,
    INTERACTION,
    READING_CAPTAIN_PROTOCOL,
    READING_INCONCLUSIVE,
    READING_TEMPLATE_PROTOCOL,
    READING_TIMING_ARTEFACT,
    SYSTEM_ELEVEN_CROWD_ARMBAND,
    TOTAL,
    CellScores,
    CrowdGapError,
    DevelopmentInputs,
    OwnershipTiming,
    armband_order,
    build_fold,
    cell_scores,
    classify_readings,
    decision_time_folds,
    fold_decision_pool,
    fold_estimands,
    fold_ownership,
    fold_realized_outcomes,
    fold_structure,
    identity_precondition,
    iter_fold_blocks,
    load_development_inputs,
    require_development_seasons,
    score_fold_cells,
    summarize_estimand,
    with_armband,
)
from squadopt.optimization import OptimizationConfig, optimize_squad

POSITIONS = (("GK", 4), ("DEF", 12), ("MID", 14), ("FWD", 10))
GAMEWEEKS = (1, 2, 3)
FOLD_GAMEWEEKS = (2, 3)


def _players() -> list[tuple[int, str, int]]:
    players: list[tuple[int, str, int]] = []
    identifier = 0
    for position, count in POSITIONS:
        for _ in range(count):
            identifier += 1
            players.append((identifier, position, 1 + (identifier - 1) % 12))
    return players


def _inputs(seed: int = 7) -> DevelopmentInputs:
    """Four seasons of two folds each, forty players, distinct forecasts and ownership."""

    generator = random.Random(seed)
    residual_rows: list[dict[str, object]] = []
    panel_rows: list[dict[str, object]] = []
    ownership_rows: list[dict[str, object]] = []
    for season in DEVELOPMENT_SEASONS:
        for gameweek in GAMEWEEKS:
            for player_id, position, team_id in _players():
                ownership_rows.append(
                    {
                        "season": season,
                        "gameweek": gameweek,
                        "player_id": player_id,
                        "selected": float(generator.randrange(1_000, 900_000)),
                    }
                )
                if gameweek not in FOLD_GAMEWEEKS:
                    continue
                predicted = round(generator.uniform(-0.5, 8.0), 4)
                minutes = 0 if generator.random() < 0.15 else 90
                realized = 0.0 if minutes == 0 else float(generator.randrange(0, 13))
                residual_rows.append(
                    {
                        "fold_id": f"{season}-gw{gameweek:02d}",
                        "season": season,
                        "gameweek": gameweek,
                        "player_id": player_id,
                        "team_id": team_id,
                        "position": position,
                        "predicted_points": predicted,
                        "realized_points": realized,
                        "residual": realized - predicted,
                    }
                )
                panel_rows.append(
                    {
                        "season": season,
                        "gameweek": gameweek,
                        "player_id": player_id,
                        "name": f"Synthetic {player_id}",
                        "price_tenths": 50,
                        "minutes": minutes,
                    }
                )
    return DevelopmentInputs(
        residuals=pd.DataFrame(residual_rows),
        panel=pd.DataFrame(panel_rows),
        ownership=pd.DataFrame(ownership_rows),
    )


def _block(inputs: DevelopmentInputs, fold_id: str) -> pd.DataFrame:
    return inputs.residuals.loc[inputs.residuals["fold_id"] == fold_id]


def _same_decision(left: FrozenSquadDecision, right: FrozenSquadDecision) -> None:
    assert left.starting_xi == right.starting_xi
    assert left.bench == right.bench
    assert left.captain_id == right.captain_id
    assert left.vice_captain_id == right.vice_captain_id
    assert left.squad["player_id"].tolist() == right.squad["player_id"].tolist()


# --- the uncrossed cells are the existing builders' outputs ---------------------------------


@pytest.mark.parametrize("timing", list(OwnershipTiming))
def test_uncrossed_cells_equal_the_existing_builders(timing: OwnershipTiming) -> None:
    inputs = _inputs()
    config = OptimizationConfig()
    block = _block(inputs, "2021-22-gw03")
    build = build_fold(block, inputs.panel, inputs.ownership, config)
    pool = fold_decision_pool(block, inputs.panel, inputs.ownership, timing)

    projection = pool.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].copy()
    projection["expected_points"] = pool["expected_points"]
    system = complete_optimization_decision(optimize_squad(projection, config))
    template = build_constrained_ownership_template(
        pool.loc[:, ["player_id", "name", "team_id", "position", "price_tenths", "ownership"]],
        config,
    ).decision

    _same_decision(build.cells[timing].system_system, system)
    _same_decision(build.cells[timing].crowd_crowd, template)


def test_the_system_cell_is_one_decision_shared_by_both_timings() -> None:
    inputs = _inputs()
    build = build_fold(
        _block(inputs, "2022-23-gw02"), inputs.panel, inputs.ownership, OptimizationConfig()
    )

    assert (
        build.cells[OwnershipTiming.SAME_WEEK].system_system
        is build.cells[OwnershipTiming.LAGGED].system_system
    )


def test_uncrossed_same_week_scores_equal_the_benchmark_v2_measurement() -> None:
    inputs = _inputs()
    config = OptimizationConfig()
    record = measure_historical_v1_v2(inputs.residuals, inputs.panel, inputs.ownership)
    rows = record["rows"]
    assert isinstance(rows, list)
    by_fold = {str(row["fold_id"]): row for row in rows}

    measured: dict[str, tuple[float, float]] = {}
    for block in iter_fold_blocks(inputs.residuals):
        build = build_fold(block, inputs.panel, inputs.ownership, config)
        realized = fold_realized_outcomes(block, inputs.panel)
        scores = cell_scores(score_fold_cells(build.cells[OwnershipTiming.SAME_WEEK], realized))
        measured[build.fold_id] = (scores.system_system, scores.crowd_crowd)
        assert scores.system_system == by_fold[build.fold_id]["system_v2"]
        assert scores.crowd_crowd == by_fold[build.fold_id]["template_v2"]

    assert len(measured) == 8
    assert identity_precondition(measured, rows)["passed"] is True


# --- the crossed armbands follow the declared rules and tie-breaks --------------------------


@pytest.mark.parametrize("timing", list(OwnershipTiming))
def test_crossed_cells_keep_the_eleven_and_move_only_the_armband(
    timing: OwnershipTiming,
) -> None:
    inputs = _inputs()
    block = _block(inputs, "2023-24-gw03")
    build = build_fold(block, inputs.panel, inputs.ownership, OptimizationConfig())
    pool = build.pools[timing]
    cells = build.cells[timing]
    owned = dict(zip(pool["player_id"].tolist(), pool["ownership"].tolist(), strict=True))
    forecast = dict(zip(pool["player_id"].tolist(), pool["expected_points"].tolist(), strict=True))

    for crossed, base in (
        (cells.system_crowd, cells.system_system),
        (cells.crowd_system, cells.crowd_crowd),
    ):
        assert crossed.starting_xi == base.starting_xi
        assert crossed.bench == base.bench
        assert crossed.squad["player_id"].tolist() == base.squad["player_id"].tolist()

    by_ownership = sorted(cells.system_system.starting_xi, key=lambda p: (-owned[p], p))
    assert cells.system_crowd.captain_id == by_ownership[0]
    assert cells.system_crowd.vice_captain_id == by_ownership[1]
    assert cells.system_crowd.completion_policy == SYSTEM_ELEVEN_CROWD_ARMBAND

    by_forecast = sorted(cells.crowd_crowd.starting_xi, key=lambda p: (-forecast[p], p))
    assert cells.crowd_system.captain_id == by_forecast[0]
    assert cells.crowd_system.vice_captain_id == by_forecast[1]
    assert cells.crowd_system.completion_policy == CROWD_ELEVEN_SYSTEM_ARMBAND


def test_the_lagged_crowd_armband_reads_lagged_ownership() -> None:
    inputs = _inputs()
    block = _block(inputs, "2024-25-gw03")
    build = build_fold(block, inputs.panel, inputs.ownership, OptimizationConfig())
    previous = inputs.ownership.loc[
        (inputs.ownership["season"] == "2024-25") & (inputs.ownership["gameweek"] == 2)
    ]
    owned = dict(zip(previous["player_id"].tolist(), previous["selected"].tolist(), strict=True))
    starters = build.cells[OwnershipTiming.LAGGED].system_system.starting_xi

    expected = sorted(starters, key=lambda p: (-owned[p], p))

    assert build.cells[OwnershipTiming.LAGGED].system_crowd.captain_id == expected[0]
    assert build.cells[OwnershipTiming.LAGGED].system_crowd.vice_captain_id == expected[1]


def test_armband_order_breaks_ties_by_player_id_ascending() -> None:
    values = {30: 5.0, 4: 9.0, 17: 9.0, 2: 5.0, 11: 1.0}

    assert armband_order((30, 4, 17, 2, 11), values) == [4, 17, 2, 30, 11]
    assert armband_order((11, 2, 17, 4, 30), values) == [4, 17, 2, 30, 11]


def test_armband_order_refuses_a_missing_or_non_finite_value() -> None:
    with pytest.raises(CrowdGapError, match="no armband value"):
        armband_order((1, 2), {1: 3.0})
    with pytest.raises(CrowdGapError, match="non-finite"):
        armband_order((1, 2), {1: 3.0, 2: float("nan")})


def test_the_system_armband_rule_reproduces_the_system_pair_on_its_own_eleven() -> None:
    inputs = _inputs()
    block = _block(inputs, "2021-22-gw02")
    build = build_fold(block, inputs.panel, inputs.ownership, OptimizationConfig())
    pool = build.pools[OwnershipTiming.SAME_WEEK]
    forecast = dict(zip(pool["player_id"].tolist(), pool["expected_points"].tolist(), strict=True))
    system = build.cells[OwnershipTiming.SAME_WEEK].system_system

    again = with_armband(system, forecast, policy="check")

    assert again.captain_id == system.captain_id
    assert again.vice_captain_id == system.vice_captain_id


# --- the split of the gap -------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(25))
def test_captain_plus_eleven_is_the_total_on_arbitrary_numbers(seed: int) -> None:
    generator = random.Random(seed)
    scores = CellScores(*(generator.uniform(-40.0, 160.0) for _ in range(4)))

    split = fold_estimands(scores)

    assert math.isclose(split[CAPTAIN] + split[ELEVEN], split[TOTAL], rel_tol=0.0, abs_tol=1e-9)
    assert split[TOTAL] == scores.crowd_crowd - scores.system_system
    assert split[INTERACTION] == pytest.approx(
        scores.crowd_crowd - scores.crowd_system - scores.system_crowd + scores.system_system
    )
    assert split[CAPTAIN] == pytest.approx(
        (split[CAPTAIN_ON_SYSTEM_ELEVEN] + split[CAPTAIN_ON_CROWD_ELEVEN]) / 2.0
    )
    assert split[ELEVEN] == pytest.approx(
        (split[ELEVEN_UNDER_SYSTEM_CAPTAIN] + split[ELEVEN_UNDER_CROWD_CAPTAIN]) / 2.0
    )


@pytest.mark.parametrize("seed", range(25))
def test_the_split_is_exact_on_whole_point_scores(seed: int) -> None:
    generator = random.Random(1_000 + seed)
    scores = CellScores(*(float(generator.randrange(-10, 180)) for _ in range(4)))

    split = fold_estimands(scores)

    assert split[CAPTAIN] + split[ELEVEN] == split[TOTAL]


def test_the_split_reads_each_cell_in_its_declared_place() -> None:
    split = fold_estimands(
        CellScores(system_system=50.0, system_crowd=56.0, crowd_system=53.0, crowd_crowd=61.0)
    )

    assert split[TOTAL] == 11.0
    assert split[CAPTAIN_ON_SYSTEM_ELEVEN] == 6.0
    assert split[CAPTAIN_ON_CROWD_ELEVEN] == 8.0
    assert split[ELEVEN_UNDER_SYSTEM_CAPTAIN] == 3.0
    assert split[ELEVEN_UNDER_CROWD_CAPTAIN] == 5.0
    assert split[CAPTAIN] == 7.0
    assert split[ELEVEN] == 4.0
    assert split[INTERACTION] == 2.0


# --- lagged ownership never reads the target gameweek ---------------------------------------


def _ownership(rows: list[tuple[str, int, int, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["season", "gameweek", "player_id", "selected"])


def test_lagged_ownership_is_the_latest_earlier_round_of_the_same_season() -> None:
    ownership = _ownership(
        [
            ("2021-22", 38, 1, 999.0),
            ("2022-23", 3, 1, 10.0),
            ("2022-23", 5, 1, 20.0),
            ("2022-23", 6, 1, float("nan")),
            ("2022-23", 8, 1, 77.0),
            ("2022-23", 6, 2, 30.0),
            ("2022-23", 8, 2, 88.0),
            ("2022-23", 8, 3, 66.0),
            ("2022-23", 9, 1, 55.0),
        ]
    )

    lagged = fold_ownership(
        ownership, season="2022-23", gameweek=8, timing=OwnershipTiming.LAGGED
    ).set_index("player_id")

    assert lagged.loc[1, "selected"] == 20.0
    assert lagged.loc[1, "ownership_source_gameweek"] == 5
    assert lagged.loc[2, "selected"] == 30.0
    assert lagged.loc[2, "ownership_source_gameweek"] == 6
    assert 3 not in lagged.index


def test_lagged_ownership_does_not_change_when_the_target_and_later_rounds_change() -> None:
    inputs = _inputs()
    poisoned = inputs.ownership.copy()
    late = (poisoned["season"] == "2023-24") & (poisoned["gameweek"] >= 3)
    poisoned.loc[late, "selected"] = poisoned.loc[late, "selected"].rank(ascending=False) * 1e9
    block = _block(inputs, "2023-24-gw03")
    config = OptimizationConfig()

    clean = build_fold(block, inputs.panel, inputs.ownership, config)
    moved = build_fold(block, inputs.panel, poisoned, config)

    pd.testing.assert_frame_equal(
        clean.pools[OwnershipTiming.LAGGED], moved.pools[OwnershipTiming.LAGGED]
    )
    for name, decision in clean.cells[OwnershipTiming.LAGGED].by_name().items():
        _same_decision(decision, moved.cells[OwnershipTiming.LAGGED].by_name()[name])
    assert not clean.pools[OwnershipTiming.SAME_WEEK].equals(moved.pools[OwnershipTiming.SAME_WEEK])
    assert (clean.pools[OwnershipTiming.LAGGED]["ownership_source_gameweek"] < 3).all()


def test_a_player_without_an_earlier_value_gets_zero_and_is_counted() -> None:
    inputs = _inputs()
    ownership = inputs.ownership.loc[
        ~(
            (inputs.ownership["season"] == "2021-22")
            & (inputs.ownership["gameweek"] < 3)
            & (inputs.ownership["player_id"] == 9)
        )
    ]
    block = _block(inputs, "2021-22-gw03")
    build = build_fold(block, inputs.panel, ownership, OptimizationConfig())
    pool = build.pools[OwnershipTiming.LAGGED].set_index("player_id")

    assert pool.loc[9, "ownership"] == 0.0
    assert pd.isna(pool.loc[9, "ownership_source_gameweek"])
    assert fold_structure(build)["lagged_ownership_missing"] == 1
    assert fold_structure(build)["same_week_ownership_missing"] == 0


def test_a_fold_with_no_lagged_ownership_at_all_is_refused() -> None:
    inputs = _inputs()
    ownership = inputs.ownership.loc[inputs.ownership["gameweek"] >= 2]

    with pytest.raises(CrowdGapError, match="no lagged ownership"):
        build_fold(_block(inputs, "2021-22-gw02"), inputs.panel, ownership, OptimizationConfig())


def test_an_older_lagged_value_is_counted_as_older_than_one_round() -> None:
    inputs = _inputs()
    ownership = inputs.ownership.loc[
        ~((inputs.ownership["season"] == "2022-23") & (inputs.ownership["gameweek"] == 2))
    ]
    build = build_fold(
        _block(inputs, "2022-23-gw03"), inputs.panel, ownership, OptimizationConfig()
    )

    structure = fold_structure(build)

    assert structure["lagged_ownership_older_than_one_round"] == structure["pool_players"] == 40
    assert structure["cell_sizes"] == [(15, 11, 4)]


# --- the loader refuses the locked season ---------------------------------------------------


def test_the_loader_refuses_the_locked_season_before_it_opens_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _never(*_: object, **__: object) -> pd.DataFrame:
        raise AssertionError("The archive was touched.")

    monkeypatch.setattr(crowd_gap, "build_panel", _never)
    monkeypatch.setattr(crowd_gap, "load_enrichment_rows", _never)

    with pytest.raises(CrowdGapError, match="locked holdout"):
        load_development_inputs(tmp_path, seasons=(*DEVELOPMENT_SEASONS, "2025-26"))
    with pytest.raises(CrowdGapError, match="locked holdout"):
        load_development_inputs(tmp_path, seasons=("2025-26",))


@pytest.mark.parametrize(
    "seasons",
    [
        ("2021-22", "2022-23", "2023-24"),
        ("2022-23", "2021-22", "2023-24", "2024-25"),
        ("2020-21", *DEVELOPMENT_SEASONS),
        (),
    ],
)
def test_only_the_exact_development_seasons_are_a_population(seasons: tuple[str, ...]) -> None:
    with pytest.raises(CrowdGapError, match="exactly"):
        require_development_seasons(seasons)


def test_the_development_seasons_are_accepted() -> None:
    assert require_development_seasons(DEVELOPMENT_SEASONS) == DEVELOPMENT_SEASONS
    assert "2025-26" not in DEVELOPMENT_SEASONS


def test_the_loader_refuses_frames_that_carry_another_season(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs()
    leaked = pd.concat([inputs.ownership, _ownership([("2025-26", 1, 1, 5.0)])], ignore_index=True)
    monkeypatch.setattr(crowd_gap, "build_panel", lambda *_, **__: inputs.panel)
    monkeypatch.setattr(
        crowd_gap, "build_control_residual_table", lambda *_, **__: inputs.residuals
    )
    monkeypatch.setattr(crowd_gap, "load_enrichment_rows", lambda *_, **__: leaked)

    with pytest.raises(CrowdGapError, match="outside the population"):
        load_development_inputs(tmp_path)


# --- the identity precondition --------------------------------------------------------------


def test_identity_precondition_names_the_folds_that_differ_and_carries_no_score() -> None:
    record = [
        {"fold_id": "2021-22-gw02", "system_v2": 50.0, "template_v2": 61.0},
        {"fold_id": "2021-22-gw03", "system_v2": 44.0, "template_v2": 40.0},
    ]

    passed = identity_precondition(
        {"2021-22-gw02": (50.0, 61.0), "2021-22-gw03": (44.0, 40.0)}, record
    )
    failed = identity_precondition(
        {"2021-22-gw02": (50.0, 62.0), "2021-22-gw03": (43.0, 40.0)}, record
    )
    short = identity_precondition({"2021-22-gw02": (50.0, 61.0)}, record)

    assert passed["passed"] is True
    assert failed["passed"] is False
    assert failed["system_cell_differs"] == ["2021-22-gw03"]
    assert failed["crowd_cell_differs"] == ["2021-22-gw02"]
    assert short["passed"] is False
    assert short["folds_missing_from_run"] == ["2021-22-gw03"]
    assert not any(isinstance(value, float) and value != 0.0 for value in failed.values())


# --- intervals and readings -----------------------------------------------------------------


def _series(mean: float, *, spread: float = 1.0, seed: int = 3) -> list[tuple[str, float]]:
    generator = random.Random(seed)
    values: list[tuple[str, float]] = []
    for season in DEVELOPMENT_SEASONS:
        for _ in range(37):
            values.append((season, mean + generator.uniform(-spread, spread)))
    return values


def test_summary_quotes_the_repository_interval_at_the_three_declared_seeds() -> None:
    values = _series(2.0, spread=6.0)

    summary = summarize_estimand(values)

    intervals = summary["interval_90_by_seed"]
    assert isinstance(intervals, dict)
    assert list(intervals) == [str(seed) for seed in BOOTSTRAP_SEEDS] == ["0", "1", "2"]
    for seed in BOOTSTRAP_SEEDS:
        expected = season_aware_moving_block_interval(
            list(values),
            policy=PromotionPolicy(
                confidence_level=0.90,
                bootstrap_resamples=2_000,
                moving_block_length=4,
                deterministic_seed=seed,
            ),
            candidate_id=BOOTSTRAP_CANDIDATE_ID,
        )
        assert intervals[str(seed)] == list(expected)
    assert len({tuple(interval) for interval in intervals.values()}) == 3
    per_season = summary["per_season"]
    assert isinstance(per_season, dict)
    assert list(per_season) == list(DEVELOPMENT_SEASONS)


def _lagged(
    captain: float,
    eleven: float,
    *,
    captain_guard: float | None = None,
    eleven_guard: float | None = None,
) -> dict[str, dict[str, object]]:
    return {
        CAPTAIN: summarize_estimand(_series(captain, seed=11)),
        ELEVEN: summarize_estimand(_series(eleven, seed=12)),
        TOTAL: summarize_estimand(_series(captain + eleven, seed=13)),
        CAPTAIN_ON_SYSTEM_ELEVEN: summarize_estimand(
            _series(captain if captain_guard is None else captain_guard, seed=14)
        ),
        ELEVEN_UNDER_SYSTEM_CAPTAIN: summarize_estimand(
            _series(eleven if eleven_guard is None else eleven_guard, seed=15)
        ),
    }


def test_reading_a_holds_only_with_its_guard() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    loss = summarize_estimand(_series(0.4, seed=22))

    licensed = classify_readings(_lagged(2.4, 0.2), same_week, loss)
    withheld = classify_readings(_lagged(2.4, 0.2, captain_guard=0.9), same_week, loss)

    assert licensed["readings"] == [READING_CAPTAIN_PROTOCOL]
    assert withheld["readings"] == [READING_INCONCLUSIVE]
    clauses = withheld["clauses"]
    assert isinstance(clauses, dict)
    assert clauses[READING_CAPTAIN_PROTOCOL]["guard_single_contrast_mean_at_least_floor"] is False
    assert licensed["ranks_and_does_not_certify"] == [CAPTAIN, ELEVEN]
    assert licensed["promotes_anything"] is False


def test_readings_a_and_b_are_independent_and_exclude_c() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    loss = summarize_estimand(_series(0.1, seed=22))

    both = classify_readings(_lagged(2.0, 1.9), same_week, loss)
    eleven_only = classify_readings(_lagged(0.3, 4.2), same_week, loss)

    assert both["readings"] == [READING_CAPTAIN_PROTOCOL, READING_TEMPLATE_PROTOCOL]
    assert eleven_only["readings"] == [READING_TEMPLATE_PROTOCOL]
    assert eleven_only["ranks_and_does_not_certify"] == [CAPTAIN]


def test_a_mean_below_the_floor_licenses_nothing_whatever_its_interval() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    loss = summarize_estimand(_series(1.0, seed=22))
    lagged = _lagged(1.4, 1.4)

    result = classify_readings(lagged, same_week, loss)

    assert lagged[CAPTAIN]["lower_end_above_zero_at_every_seed"] is True
    assert result["readings"] == [READING_INCONCLUSIVE]


def test_reading_c_needs_the_lagged_total_under_half_and_a_clear_timing_loss() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    lagged = _lagged(0.4, 0.5)

    artefact = classify_readings(lagged, same_week, summarize_estimand(_series(3.0, seed=22)))
    unclear = classify_readings(
        lagged, same_week, summarize_estimand(_series(0.0, spread=9.0, seed=22))
    )
    kept = classify_readings(
        _lagged(1.2, 1.3), same_week, summarize_estimand(_series(3.0, seed=22))
    )

    assert artefact["readings"] == [READING_TIMING_ARTEFACT]
    assert unclear["readings"] == [READING_INCONCLUSIVE]
    assert kept["readings"] == [READING_INCONCLUSIVE]
    thresholds = artefact["thresholds"]
    assert isinstance(thresholds, dict)
    assert thresholds["timing_artefact_bar_points"] == pytest.approx(
        0.5 * float(str(same_week["mean"]))
    )


def test_an_interval_clear_at_seed_zero_only_is_seed_fragile_and_does_not_hold() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    loss = summarize_estimand(_series(0.4, seed=22))
    lagged = _lagged(2.4, 0.2)
    fragile = dict(lagged[CAPTAIN])
    fragile["lower_end_above_zero_at_every_seed"] = False
    fragile["lower_end_above_zero_at_seed_0"] = True
    lagged[CAPTAIN] = fragile

    result = classify_readings(lagged, same_week, loss)

    assert result["readings"] == [READING_INCONCLUSIVE]
    assert result["seed_fragile_intervals"] == [CAPTAIN]


def test_a_second_negative_season_withholds_a_licence() -> None:
    same_week = summarize_estimand(_series(3.9, seed=21))
    loss = summarize_estimand(_series(0.4, seed=22))
    lagged = _lagged(2.4, 0.2)
    two_down = dict(lagged[CAPTAIN])
    two_down["negative_seasons"] = ["2021-22", "2023-24"]
    one_down = dict(lagged[CAPTAIN])
    one_down["negative_seasons"] = ["2021-22"]

    lagged[CAPTAIN] = two_down
    refused = classify_readings(lagged, same_week, loss)
    lagged[CAPTAIN] = one_down
    allowed = classify_readings(lagged, same_week, loss)

    assert refused["readings"] == [READING_INCONCLUSIVE]
    assert allowed["readings"] == [READING_CAPTAIN_PROTOCOL]


# --- the runner: a dry run scores nothing, a run stops on a failed identity -----------------


def _arguments(tmp_path: Path, record: Path) -> argparse.Namespace:
    return argparse.Namespace(
        archive_root=tmp_path,
        benchmark_record=record,
        json_output=tmp_path / "out.json",
        markdown_output=None,
        dry_run=False,
    )


def test_the_dry_run_builds_cells_and_never_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _inputs()

    def _never(*_: object, **__: object) -> object:
        raise AssertionError("A dry run reached an outcome.")

    monkeypatch.setattr(runner, "load_development_inputs", lambda *_, **__: inputs)
    monkeypatch.setattr(runner, "score_cell", _never)
    monkeypatch.setattr(runner, "score_fold_cells", _never)
    monkeypatch.setattr(runner, "fold_realized_outcomes", _never)
    monkeypatch.setattr(crowd_gap, "score_frozen_squad_decision", _never)

    assert runner.dry_run(_arguments(tmp_path, tmp_path / "unused.json")) == 0

    printed = capsys.readouterr().out
    report = json.loads(printed[printed.index("{") : printed.rindex("}") + 1])
    assert report["folds"] == 8
    assert report["folds_per_season"] == {season: 2 for season in DEVELOPMENT_SEASONS}
    assert report["cell_sizes_squad_eleven_bench"] == [[15, 11, 4]]
    assert report["lagged_ownership_missing_total"] == 0
    assert "realized_points" not in decision_time_folds(inputs.residuals).columns
    assert not list(tmp_path.iterdir())


def _record(tmp_path: Path, inputs: DevelopmentInputs, *, shift: float = 0.0) -> Path:
    document = measure_historical_v1_v2(inputs.residuals, inputs.panel, inputs.ownership)
    measured = document["rows"]
    assert isinstance(measured, list)
    rows = [dict(row) for row in measured]
    rows[3]["template_v2"] = float(rows[3]["template_v2"]) + shift
    path = tmp_path / "benchmark_v2.json"
    path.write_text(
        json.dumps({"repository_commit": "synthetic", "historical": {"rows": rows}}, default=str),
        encoding="utf-8",
    )
    return path


def test_a_run_writes_a_document_whose_split_adds_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs()
    monkeypatch.setattr(runner, "load_development_inputs", lambda *_, **__: inputs)

    document = runner.measure(_arguments(tmp_path, _record(tmp_path, inputs)))

    assert document is not None
    assert document["locked_holdout_accessed"] is False
    assert document["promotes_anything"] is False
    identity = document["identity_precondition"]
    assert isinstance(identity, dict) and identity["passed"] is True
    rows = document["rows"]
    assert isinstance(rows, list) and len(rows) == 8
    for row in rows:
        for timing in OwnershipTiming:
            split = row["estimands"][timing.value]
            assert split[CAPTAIN] + split[ELEVEN] == split[TOTAL]
        scores = row["scores"]
        assert row["timing_loss"] == (
            scores["same_week"]["crowd_eleven_crowd_captain"]
            - scores["lagged"]["crowd_eleven_crowd_captain"]
        )
    estimands = document["estimands"]
    assert isinstance(estimands, dict)
    for timing in OwnershipTiming:
        block = estimands[timing.value]
        assert block[CAPTAIN]["mean"] + block[ELEVEN]["mean"] == pytest.approx(block[TOTAL]["mean"])
    readings = document["readings"]
    assert isinstance(readings, dict)
    assert readings["primary_timing"] == "lagged"
    json.dumps(document)
    markdown = runner.to_markdown(document)
    assert "Reading on the lagged timing" in markdown
    assert chr(0x2014) not in markdown


def test_a_failed_identity_precondition_stops_the_run_before_any_crossed_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _inputs()

    def _never(*_: object, **__: object) -> object:
        raise AssertionError("A crossed cell was scored after a failed identity.")

    monkeypatch.setattr(runner, "load_development_inputs", lambda *_, **__: inputs)
    monkeypatch.setattr(runner, "score_fold_cells", _never)
    monkeypatch.setattr(runner, "summarize_estimand", _never)

    document = runner.measure(_arguments(tmp_path, _record(tmp_path, inputs, shift=1.0)))

    assert document is None
    printed = capsys.readouterr().out
    assert "Identity precondition failed" in printed
    report = json.loads(printed[printed.index("{") : printed.rindex("}") + 1])
    assert report["crowd_cell_differs"] == [sorted(inputs.residuals["fold_id"].unique())[3]]
    assert report["system_cell_differs"] == []


def test_scoring_goes_through_the_existing_official_scorer() -> None:
    inputs = _inputs()
    block = _block(inputs, "2024-25-gw02")
    build = build_fold(block, inputs.panel, inputs.ownership, OptimizationConfig())
    realized = fold_realized_outcomes(block, inputs.panel)
    cells = build.cells[OwnershipTiming.LAGGED]

    scored = score_fold_cells(cells, realized)

    for name, decision in cells.by_name().items():
        assert scored[name] == score_frozen_squad_decision(decision, realized)

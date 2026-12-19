"""The crowd-gap two-by-two, held to its protocol on synthetic folds.

The protocol (``docs/research/crowd_gap_two_by_two_prereg.md``, with its Amendment 1) fixes
the two system arms, the four cells, the tie-breaks of the crossed armbands, the lagged
ownership rule, the ladder a component solve climbs, the split of the gap, the refusal of
the locked season and the clauses of the readings. Each is a test here, on small synthetic
pools, so an edit to the arithmetic fails before it can write a record.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import random
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest
from scripts import measure_crowd_gap_two_by_two as runner

from squadopt.evaluation import (
    EvaluationConfig,
    EvaluationFold,
    FrozenSquadDecision,
    ScoringPolicy,
    build_constrained_ownership_template,
    complete_optimization_decision,
    evaluate_prepared_folds,
    score_frozen_squad_decision,
)
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments import crowd_gap_two_by_two as crowd_gap
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS, measure_historical_v1_v2
from squadopt.experiments.crowd_gap_two_by_two import (
    ARMS,
    BOOTSTRAP_CANDIDATE_ID,
    BOOTSTRAP_SEEDS,
    CAPTAIN,
    CAPTAIN_ON_CROWD_ELEVEN,
    CAPTAIN_ON_SYSTEM_ELEVEN,
    COMPONENT,
    CROWD_ELEVEN_SYSTEM_ARMBAND,
    ELEVEN,
    ELEVEN_UNDER_CROWD_CAPTAIN,
    ELEVEN_UNDER_SYSTEM_CAPTAIN,
    FIRST_SOLVER_STEP,
    FORM_WINDOW_CONTROL,
    INTERACTION,
    LADDER_WALL_CAP_SECONDS,
    PRIMARY_ARM,
    READING_CAPTAIN_PROTOCOL,
    READING_INCONCLUSIVE,
    READING_NO_CROWD_EDGE,
    READING_TEMPLATE_PROTOCOL,
    SOLVER_LADDER,
    SYSTEM_ELEVEN_CROWD_ARMBAND,
    SYSTEM_SYSTEM,
    TOTAL,
    CellScores,
    ComponentInputs,
    CrowdGapError,
    DevelopmentInputs,
    FoldBuild,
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
    form_window_projection,
    handoff_identity,
    identity_precondition,
    iter_fold_blocks,
    load_component_inputs,
    load_development_inputs,
    outcomes_agree,
    reported_comparison,
    require_development_seasons,
    require_same_pool,
    score_fold_cells,
    selection_optimism,
    solve_system_decision,
    summarize_estimand,
    with_armband,
)
from squadopt.optimization import (
    OptimizationConfig,
    OptimizationResult,
    SolverStatus,
    optimize_squad,
)

POSITIONS = (("GK", 4), ("DEF", 12), ("MID", 14), ("FWD", 10))
GAMEWEEKS = (1, 2, 3)
FOLD_GAMEWEEKS = (2, 3)
PROJECTION_COLUMNS = ["player_id", "name", "team_id", "position", "price_tenths"]
RECORD_SOURCE = {"table_sha256": "table", "roster_sha256": "roster", "manifest_sha256": "manifest"}
Solve = Callable[[pd.DataFrame, OptimizationConfig], OptimizationResult]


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


def _component(inputs: DevelopmentInputs, seed: int = 19) -> ComponentInputs:
    """A second forecast on the same pools and outcomes, standing in for the component base."""

    generator = random.Random(seed)
    projections: dict[str, pd.DataFrame] = {}
    realized: dict[str, pd.DataFrame] = {}
    for block in iter_fold_blocks(inputs.residuals):
        fold_id = str(block["fold_id"].iloc[0])
        pool = fold_decision_pool(block, inputs.panel, inputs.ownership, OwnershipTiming.SAME_WEEK)
        projection = pool.loc[:, PROJECTION_COLUMNS].copy()
        projection["expected_points"] = [
            round(generator.uniform(0.0, 9.0), 4) for _ in range(len(projection))
        ]
        projections[fold_id] = projection
        realized[fold_id] = fold_realized_outcomes(block, inputs.panel)
    return ComponentInputs(
        projections=projections,
        realized=realized,
        table_sha256="table",
        roster_sha256="roster",
        manifest_sha256="manifest",
        model_version="synthetic_component",
        producer_repository_commit="synthetic",
    )


def _build(inputs: DevelopmentInputs, component: ComponentInputs, fold_id: str) -> FoldBuild:
    return build_fold(
        _block(inputs, fold_id), inputs.panel, inputs.ownership, component.projections[fold_id]
    )


def _same_decision(left: FrozenSquadDecision, right: FrozenSquadDecision) -> None:
    assert left.starting_xi == right.starting_xi
    assert left.bench == right.bench
    assert left.captain_id == right.captain_id
    assert left.vice_captain_id == right.vice_captain_id
    assert left.squad["player_id"].tolist() == right.squad["player_id"].tolist()


# --- the uncrossed cells are the existing builders' outputs ---------------------------------


@pytest.mark.parametrize("timing", list(OwnershipTiming))
def test_uncrossed_cells_equal_the_existing_builders_in_both_arms(
    timing: OwnershipTiming,
) -> None:
    inputs = _inputs()
    component = _component(inputs)
    config = OptimizationConfig()
    fold_id = "2021-22-gw03"
    build = _build(inputs, component, fold_id)
    pool = fold_decision_pool(_block(inputs, fold_id), inputs.panel, inputs.ownership, timing)

    form_window = complete_optimization_decision(
        optimize_squad(form_window_projection(pool), config)
    )
    base = complete_optimization_decision(optimize_squad(component.projections[fold_id], config))
    template = build_constrained_ownership_template(
        pool.loc[:, [*PROJECTION_COLUMNS, "ownership"]], config
    ).decision

    _same_decision(build.cells[FORM_WINDOW_CONTROL][timing].system_system, form_window)
    _same_decision(build.cells[COMPONENT][timing].system_system, base)
    for arm in ARMS:
        _same_decision(build.cells[arm][timing].crowd_crowd, template)


def test_a_system_cell_is_shared_by_both_timings_and_the_crowd_cell_by_both_arms() -> None:
    inputs = _inputs()
    build = _build(inputs, _component(inputs), "2022-23-gw02")

    for arm in ARMS:
        assert (
            build.cells[arm][OwnershipTiming.SAME_WEEK].system_system
            is build.cells[arm][OwnershipTiming.LAGGED].system_system
        )
    for timing in OwnershipTiming:
        assert build.cells[COMPONENT][timing].crowd_crowd is build.crowds[timing]
        assert build.cells[FORM_WINDOW_CONTROL][timing].crowd_crowd is build.crowds[timing]
    assert PRIMARY_ARM == COMPONENT


def test_form_window_uncrossed_scores_equal_the_benchmark_v2_measurement() -> None:
    inputs = _inputs()
    component = _component(inputs)
    record = measure_historical_v1_v2(inputs.residuals, inputs.panel, inputs.ownership)
    rows = record["rows"]
    assert isinstance(rows, list)
    by_fold = {str(row["fold_id"]): row for row in rows}

    measured: dict[str, tuple[float, float]] = {}
    for block in iter_fold_blocks(inputs.residuals):
        fold_id = str(block["fold_id"].iloc[0])
        build = _build(inputs, component, fold_id)
        realized = fold_realized_outcomes(block, inputs.panel)
        cells = build.cells[FORM_WINDOW_CONTROL][OwnershipTiming.SAME_WEEK]
        scores = cell_scores(score_fold_cells(cells, realized))
        measured[fold_id] = (scores.system_system, scores.crowd_crowd)
        assert scores.system_system == by_fold[fold_id]["system_v2"]
        assert scores.crowd_crowd == by_fold[fold_id]["template_v2"]

    assert len(measured) == 8
    assert identity_precondition(measured, rows)["passed"] is True


def test_component_uncrossed_score_equals_the_prepared_fold_evaluator() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2023-24-gw02"
    build = _build(inputs, component, fold_id)
    realized = component.realized[fold_id]
    evaluated = evaluate_prepared_folds(
        [
            EvaluationFold(
                fold_id=fold_id,
                projections=component.projections[fold_id],
                realized_points=realized,
            )
        ],
        EvaluationConfig(scoring_policy=ScoringPolicy.OFFICIAL_AUTOSUB_CAPTAIN_V2),
    )

    scored = score_fold_cells(build.cells[COMPONENT][OwnershipTiming.SAME_WEEK], realized)

    assert scored[SYSTEM_SYSTEM].total_points == evaluated.folds[0].realized_squad_points


# --- the crossed armbands follow the declared rules and tie-breaks --------------------------


@pytest.mark.parametrize("arm", ARMS)
@pytest.mark.parametrize("timing", list(OwnershipTiming))
def test_crossed_cells_keep_the_eleven_and_move_only_the_armband(
    arm: str, timing: OwnershipTiming
) -> None:
    inputs = _inputs()
    build = _build(inputs, _component(inputs), "2023-24-gw03")
    pool = build.pools[timing]
    cells = build.cells[arm][timing]
    owned = dict(zip(pool["player_id"].tolist(), pool["ownership"].tolist(), strict=True))
    forecast = build.systems[arm].forecast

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


def test_each_arm_crosses_the_crowd_eleven_with_its_own_forecast() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2024-25-gw02"
    build = _build(inputs, component, fold_id)
    pool = build.pools[OwnershipTiming.SAME_WEEK]

    assert build.systems[COMPONENT].forecast == dict(
        zip(
            component.projections[fold_id]["player_id"].tolist(),
            component.projections[fold_id]["expected_points"].tolist(),
            strict=True,
        )
    )
    assert build.systems[FORM_WINDOW_CONTROL].forecast == dict(
        zip(pool["player_id"].tolist(), pool["expected_points"].tolist(), strict=True)
    )
    assert build.systems[COMPONENT].forecast != build.systems[FORM_WINDOW_CONTROL].forecast


def test_the_lagged_crowd_armband_reads_lagged_ownership() -> None:
    inputs = _inputs()
    build = _build(inputs, _component(inputs), "2024-25-gw03")
    previous = inputs.ownership.loc[
        (inputs.ownership["season"] == "2024-25") & (inputs.ownership["gameweek"] == 2)
    ]
    owned = dict(zip(previous["player_id"].tolist(), previous["selected"].tolist(), strict=True))

    for arm in ARMS:
        cells = build.cells[arm][OwnershipTiming.LAGGED]
        expected = sorted(cells.system_system.starting_xi, key=lambda p: (-owned[p], p))
        assert cells.system_crowd.captain_id == expected[0]
        assert cells.system_crowd.vice_captain_id == expected[1]


def test_armband_order_breaks_ties_by_player_id_ascending() -> None:
    values = {30: 5.0, 4: 9.0, 17: 9.0, 2: 5.0, 11: 1.0}

    assert armband_order((30, 4, 17, 2, 11), values) == [4, 17, 2, 30, 11]
    assert armband_order((11, 2, 17, 4, 30), values) == [4, 17, 2, 30, 11]


def test_armband_order_refuses_a_missing_or_non_finite_value() -> None:
    with pytest.raises(CrowdGapError, match="no armband value"):
        armband_order((1, 2), {1: 3.0})
    with pytest.raises(CrowdGapError, match="non-finite"):
        armband_order((1, 2), {1: 3.0, 2: float("nan")})


@pytest.mark.parametrize("arm", ARMS)
def test_the_system_armband_rule_reproduces_the_system_pair_on_its_own_eleven(arm: str) -> None:
    inputs = _inputs()
    build = _build(inputs, _component(inputs), "2021-22-gw02")
    system = build.systems[arm]

    again = with_armband(system.decision, system.forecast, policy="check")

    assert again.captain_id == system.decision.captain_id
    assert again.vice_captain_id == system.decision.vice_captain_id


# --- the solver ladder of the component arm -------------------------------------------------


def _scripted_solver(statuses: list[SolverStatus]) -> tuple[Solve, list[OptimizationConfig]]:
    calls: list[OptimizationConfig] = []

    def solve(projection: pd.DataFrame, config: OptimizationConfig) -> OptimizationResult:
        calls.append(config)
        result = optimize_squad(projection, OptimizationConfig())
        return dataclasses.replace(result, solver_status=statuses[len(calls) - 1])

    return solve, calls


def _projection() -> pd.DataFrame:
    inputs = _inputs()
    return _component(inputs).projections["2021-22-gw02"]


def test_a_solve_proved_at_once_does_not_climb_the_ladder() -> None:
    solve, calls = _scripted_solver([SolverStatus.OPTIMAL])

    system = solve_system_decision(_projection(), ladder=SOLVER_LADDER, solve=solve)

    assert system.solver_steps == ((FIRST_SOLVER_STEP, "OPTIMAL"),)
    assert system.proved is True
    assert calls == [OptimizationConfig()]


def test_an_unproved_solve_climbs_until_the_first_rung_that_proves_it() -> None:
    solve, calls = _scripted_solver(
        [SolverStatus.FEASIBLE, SolverStatus.FEASIBLE, SolverStatus.OPTIMAL]
    )

    system = solve_system_decision(_projection(), ladder=SOLVER_LADDER, solve=solve)

    assert system.solver_steps == (
        (FIRST_SOLVER_STEP, "FEASIBLE"),
        ("deterministic_5", "FEASIBLE"),
        ("deterministic_20", "OPTIMAL"),
    )
    assert system.proved is True
    assert [config.solver_deterministic_time_limit for config in calls] == [None, 5.0, 20.0]
    assert [config.solver_time_limit_seconds for config in calls[1:]] == [
        LADDER_WALL_CAP_SECONDS,
        LADDER_WALL_CAP_SECONDS,
    ]


def test_a_solve_never_proved_keeps_the_top_rung_incumbent_and_says_so() -> None:
    solve, calls = _scripted_solver([SolverStatus.FEASIBLE] * 5)

    system = solve_system_decision(_projection(), ladder=SOLVER_LADDER, solve=solve)

    assert SOLVER_LADDER == (5.0, 20.0, 80.0, 320.0)
    assert [label for label, _ in system.solver_steps] == [
        FIRST_SOLVER_STEP,
        "deterministic_5",
        "deterministic_20",
        "deterministic_80",
        "deterministic_320",
    ]
    assert system.proved is False
    assert len(calls) == 5
    assert len(system.decision.starting_xi) == 11


def test_the_form_window_arm_is_solved_once_and_the_component_arm_climbs() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2022-23-gw03"
    solve, calls = _scripted_solver(
        [SolverStatus.FEASIBLE, SolverStatus.FEASIBLE, SolverStatus.OPTIMAL]
    )

    build = build_fold(
        _block(inputs, fold_id),
        inputs.panel,
        inputs.ownership,
        component.projections[fold_id],
        solve=solve,
    )

    assert build.systems[FORM_WINDOW_CONTROL].solver_steps == ((FIRST_SOLVER_STEP, "FEASIBLE"),)
    assert build.systems[FORM_WINDOW_CONTROL].proved is False
    assert build.systems[COMPONENT].solver_steps == (
        (FIRST_SOLVER_STEP, "FEASIBLE"),
        ("deterministic_5", "OPTIMAL"),
    )
    structure = fold_structure(build)
    solver = structure["solver"]
    assert isinstance(solver, dict)
    assert solver[COMPONENT] == {
        "steps": [[FIRST_SOLVER_STEP, "FEASIBLE"], ["deterministic_5", "OPTIMAL"]],
        "final_status": "OPTIMAL",
        "proved": True,
    }
    assert len(calls) == 3


def test_a_solve_without_any_solution_is_refused() -> None:
    def solve(projection: pd.DataFrame, config: OptimizationConfig) -> OptimizationResult:
        result = optimize_squad(projection, OptimizationConfig())
        return dataclasses.replace(result, solver_status=SolverStatus.UNKNOWN)

    with pytest.raises(CrowdGapError, match="no feasible system squad"):
        solve_system_decision(_projection(), ladder=(5.0,), solve=solve)


# --- both arms decide on the same pool and are scored on the same outcomes ------------------


def test_a_component_roster_that_is_not_the_fold_pool_is_refused() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2021-22-gw02"
    pool = fold_decision_pool(
        _block(inputs, fold_id), inputs.panel, inputs.ownership, OwnershipTiming.SAME_WEEK
    )
    projection = component.projections[fold_id]
    repriced = projection.assign(price_tenths=projection["price_tenths"] + 1)

    require_same_pool(pool, projection)
    with pytest.raises(CrowdGapError, match="different players"):
        require_same_pool(pool, projection.iloc[1:])
    with pytest.raises(CrowdGapError, match="price_tenths"):
        require_same_pool(pool, repriced)
    with pytest.raises(CrowdGapError, match="Fold 2021-22-gw02"):
        build_fold(_block(inputs, fold_id), inputs.panel, inputs.ownership, repriced)


def test_outcomes_agree_reads_points_and_minutes_per_player() -> None:
    inputs = _inputs()
    realized = fold_realized_outcomes(_block(inputs, "2021-22-gw02"), inputs.panel)
    shuffled = realized.sample(frac=1.0, random_state=3)
    moved = realized.copy()
    moved.loc[moved.index[0], "total_points"] += 1.0

    assert outcomes_agree(realized, shuffled) is True
    assert outcomes_agree(realized, moved) is False
    assert outcomes_agree(realized, realized.iloc[1:]) is False


def test_handoff_identity_compares_the_three_digests_with_the_record() -> None:
    component = _component(_inputs())

    same = handoff_identity(component, RECORD_SOURCE)
    other = handoff_identity(component, {**RECORD_SOURCE, "roster_sha256": "another"})

    assert same["passed"] is True
    assert other["passed"] is False
    assert other["matches_record"] == {
        "table_sha256": True,
        "roster_sha256": False,
        "manifest_sha256": True,
    }


def test_selection_optimism_is_forecast_minus_realized_of_starters_and_captain() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2023-24-gw03"
    build = _build(inputs, component, fold_id)
    realized = component.realized[fold_id]
    points = dict(
        zip(realized["player_id"].tolist(), realized["total_points"].tolist(), strict=True)
    )

    for arm in ARMS:
        system = build.systems[arm]
        optimism = selection_optimism(system, realized)
        starters = system.decision.starting_xi
        captain = system.decision.captain_id
        assert optimism["mean_forecast_minus_realized_per_starter"] == pytest.approx(
            sum(system.forecast[p] - points[p] for p in starters) / 11
        )
        assert optimism["captain_forecast_minus_realized"] == pytest.approx(
            system.forecast[captain] - points[captain]
        )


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
    component = _component(inputs)
    fold_id = "2023-24-gw03"
    poisoned = inputs.ownership.copy()
    late = (poisoned["season"] == "2023-24") & (poisoned["gameweek"] >= 3)
    poisoned.loc[late, "selected"] = poisoned.loc[late, "selected"].rank(ascending=False) * 1e9
    block = _block(inputs, fold_id)

    clean = build_fold(block, inputs.panel, inputs.ownership, component.projections[fold_id])
    moved = build_fold(block, inputs.panel, poisoned, component.projections[fold_id])

    pd.testing.assert_frame_equal(
        clean.pools[OwnershipTiming.LAGGED], moved.pools[OwnershipTiming.LAGGED]
    )
    for arm in ARMS:
        moved_cells = moved.cells[arm][OwnershipTiming.LAGGED].by_name()
        for name, decision in clean.cells[arm][OwnershipTiming.LAGGED].by_name().items():
            _same_decision(decision, moved_cells[name])
    assert not clean.pools[OwnershipTiming.SAME_WEEK].equals(moved.pools[OwnershipTiming.SAME_WEEK])
    assert (clean.pools[OwnershipTiming.LAGGED]["ownership_source_gameweek"] < 3).all()


def test_a_player_without_an_earlier_value_gets_zero_and_is_counted() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2021-22-gw03"
    ownership = inputs.ownership.loc[
        ~(
            (inputs.ownership["season"] == "2021-22")
            & (inputs.ownership["gameweek"] < 3)
            & (inputs.ownership["player_id"] == 9)
        )
    ]
    build = build_fold(
        _block(inputs, fold_id), inputs.panel, ownership, component.projections[fold_id]
    )
    pool = build.pools[OwnershipTiming.LAGGED].set_index("player_id")

    assert pool.loc[9, "ownership"] == 0.0
    assert pd.isna(pool.loc[9, "ownership_source_gameweek"])
    assert fold_structure(build)["lagged_ownership_missing"] == 1
    assert fold_structure(build)["same_week_ownership_missing"] == 0


def test_a_fold_with_no_lagged_ownership_at_all_is_refused() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2021-22-gw02"
    ownership = inputs.ownership.loc[inputs.ownership["gameweek"] >= 2]

    with pytest.raises(CrowdGapError, match="no lagged ownership"):
        build_fold(_block(inputs, fold_id), inputs.panel, ownership, component.projections[fold_id])


def test_an_older_lagged_value_is_counted_as_older_than_one_round() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2022-23-gw03"
    ownership = inputs.ownership.loc[
        ~((inputs.ownership["season"] == "2022-23") & (inputs.ownership["gameweek"] == 2))
    ]
    build = build_fold(
        _block(inputs, fold_id), inputs.panel, ownership, component.projections[fold_id]
    )

    structure = fold_structure(build)

    assert structure["lagged_ownership_older_than_one_round"] == structure["pool_players"] == 40
    assert structure["cell_sizes"] == [(15, 11, 4)]


# --- the loaders refuse the locked season ---------------------------------------------------


def _never_touched(*_: object, **__: object) -> pd.DataFrame:
    raise AssertionError("The archive or the handoff was touched.")


def test_the_loader_refuses_the_locked_season_before_it_opens_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crowd_gap, "build_panel", _never_touched)
    monkeypatch.setattr(crowd_gap, "load_enrichment_rows", _never_touched)

    with pytest.raises(CrowdGapError, match="locked holdout"):
        load_development_inputs(tmp_path, seasons=(*DEVELOPMENT_SEASONS, "2025-26"))
    with pytest.raises(CrowdGapError, match="locked holdout"):
        load_development_inputs(tmp_path, seasons=("2025-26",))


def test_the_component_loader_refuses_the_locked_season_before_it_opens_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crowd_gap, "build_walk_forward_folds", _never_touched)

    with pytest.raises(CrowdGapError, match="locked holdout"):
        load_component_inputs(
            tmp_path / "table.csv",
            tmp_path / "roster.csv",
            tmp_path / "manifest.json",
            pd.DataFrame(),
            read_handoff=_never_touched,
            seasons=(*DEVELOPMENT_SEASONS, "2025-26"),
        )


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


# --- the preconditions ----------------------------------------------------------------------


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


def test_the_component_comparison_reports_and_does_not_gate() -> None:
    record = [
        {"fold_id": "2021-22-gw02", "component_realized_score": 60.0},
        {"fold_id": "2021-22-gw03", "component_realized_score": 48.0},
        {"fold_id": "2021-22-gw04", "component_realized_score": 71.0},
    ]

    report = reported_comparison(
        {"2021-22-gw02": 60.0, "2021-22-gw03": 51.0, "2021-22-gw04": 70.0},
        record,
        score_field="component_realized_score",
    )
    other_folds = reported_comparison(
        {"2021-22-gw02": 60.0}, record, score_field="component_realized_score"
    )

    assert report["fold_ids_match"] is True
    assert report["folds_compared"] == 3
    assert report["folds_that_differ"] == 2
    assert report["differing_fold_ids"] == ["2021-22-gw03", "2021-22-gw04"]
    assert report["max_absolute_difference"] == 3.0
    assert report["mean_difference_run_minus_record"] == pytest.approx(2.0 / 3.0)
    assert other_folds["fold_ids_match"] is False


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
    spread: float = 1.0,
) -> dict[str, dict[str, object]]:
    return {
        CAPTAIN: summarize_estimand(_series(captain, seed=11, spread=spread)),
        ELEVEN: summarize_estimand(_series(eleven, seed=12, spread=spread)),
        TOTAL: summarize_estimand(_series(captain + eleven, seed=13, spread=spread)),
        CAPTAIN_ON_SYSTEM_ELEVEN: summarize_estimand(
            _series(captain if captain_guard is None else captain_guard, seed=14)
        ),
        ELEVEN_UNDER_SYSTEM_CAPTAIN: summarize_estimand(
            _series(eleven if eleven_guard is None else eleven_guard, seed=15)
        ),
    }


def test_reading_a_holds_only_with_its_guard() -> None:
    licensed = classify_readings(_lagged(2.4, 0.2))
    withheld = classify_readings(_lagged(2.4, 0.2, captain_guard=0.9))

    assert licensed["readings"] == [READING_CAPTAIN_PROTOCOL]
    assert withheld["readings"] == [READING_INCONCLUSIVE]
    clauses = withheld["clauses"]
    assert isinstance(clauses, dict)
    assert clauses[READING_CAPTAIN_PROTOCOL]["guard_single_contrast_mean_at_least_floor"] is False
    assert licensed["ranks_and_does_not_certify"] == [CAPTAIN, ELEVEN]
    assert licensed["promotes_anything"] is False
    assert licensed["arm"] == COMPONENT
    assert licensed["primary_timing"] == "lagged"


def test_readings_a_and_b_are_independent_and_exclude_c() -> None:
    both = classify_readings(_lagged(2.0, 1.9))
    eleven_only = classify_readings(_lagged(-3.0, 4.2))

    assert both["readings"] == [READING_CAPTAIN_PROTOCOL, READING_TEMPLATE_PROTOCOL]
    assert eleven_only["readings"] == [READING_TEMPLATE_PROTOCOL]
    assert eleven_only["ranks_and_does_not_certify"] == [CAPTAIN]
    clauses = eleven_only["clauses"]
    assert isinstance(clauses, dict)
    assert clauses[READING_NO_CROWD_EDGE] == {
        "neither_licence_holds": False,
        "lagged_total_mean_below_floor": True,
    }


def test_reading_c_holds_when_no_licence_does_and_the_lagged_total_is_below_the_floor() -> None:
    behind = classify_readings(_lagged(-0.4, -2.5))
    small = classify_readings(_lagged(0.6, 0.6))

    assert behind["readings"] == [READING_NO_CROWD_EDGE]
    assert small["readings"] == [READING_NO_CROWD_EDGE]
    thresholds = behind["thresholds"]
    assert isinstance(thresholds, dict)
    assert thresholds["licence_floor_points"] == 1.5


def test_reading_d_is_what_is_left() -> None:
    unlicensed = classify_readings(_lagged(1.2, 1.3))
    wide = _lagged(2.4, 0.2, spread=40.0, captain_guard=2.4)
    wide[TOTAL] = summarize_estimand(_series(5.0, seed=13))
    noisy = classify_readings(wide)

    assert unlicensed["readings"] == [READING_INCONCLUSIVE]
    assert wide[CAPTAIN]["lower_end_above_zero_at_every_seed"] is False
    assert noisy["readings"] == [READING_INCONCLUSIVE]


def test_an_interval_clear_at_seed_zero_only_is_seed_fragile_and_does_not_hold() -> None:
    lagged = _lagged(2.4, 0.2)
    fragile = dict(lagged[CAPTAIN])
    fragile["lower_end_above_zero_at_every_seed"] = False
    fragile["lower_end_above_zero_at_seed_0"] = True
    lagged[CAPTAIN] = fragile

    result = classify_readings(lagged)

    assert result["readings"] == [READING_INCONCLUSIVE]
    assert result["seed_fragile_intervals"] == [CAPTAIN]


def test_a_second_negative_season_withholds_a_licence() -> None:
    lagged = _lagged(2.4, 0.2)
    two_down = dict(lagged[CAPTAIN])
    two_down["negative_seasons"] = ["2021-22", "2023-24"]
    one_down = dict(lagged[CAPTAIN])
    one_down["negative_seasons"] = ["2021-22"]

    lagged[CAPTAIN] = two_down
    refused = classify_readings(lagged)
    lagged[CAPTAIN] = one_down
    allowed = classify_readings(lagged)

    assert refused["readings"] == [READING_INCONCLUSIVE]
    assert allowed["readings"] == [READING_CAPTAIN_PROTOCOL]


# --- the runner: a dry run scores nothing, a run stops on a failed precondition -------------


def _arguments(tmp_path: Path, record: Path, component_record: Path) -> argparse.Namespace:
    return argparse.Namespace(
        archive_root=tmp_path,
        handoff_dir=tmp_path,
        benchmark_record=record,
        component_record=component_record,
        json_output=tmp_path / "out.json",
        markdown_output=None,
        workers=1,
        dry_run=False,
    )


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


def _component_record(
    tmp_path: Path,
    inputs: DevelopmentInputs,
    *,
    source: dict[str, str] | None = None,
    score: float = 50.0,
) -> Path:
    folds = [
        {"fold_id": fold_id, "component_realized_score": score}
        for fold_id in sorted(inputs.residuals["fold_id"].unique())
    ]
    path = tmp_path / "phase_c_component_evaluation.json"
    path.write_text(
        json.dumps(
            {
                "source": RECORD_SOURCE if source is None else source,
                "decision_comparison": {"folds": folds},
            }
        ),
        encoding="utf-8",
    )
    return path


def _patch_loaders(
    monkeypatch: pytest.MonkeyPatch, inputs: DevelopmentInputs, component: ComponentInputs
) -> None:
    monkeypatch.setattr(runner, "load_development_inputs", lambda *_, **__: inputs)
    monkeypatch.setattr(runner, "load_component_inputs", lambda *_, **__: component)


def _never(*_: object, **__: object) -> object:
    raise AssertionError("An outcome was reached where none may be.")


def test_the_dry_run_builds_cells_and_never_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _inputs()
    _patch_loaders(monkeypatch, inputs, _component(inputs))
    monkeypatch.setattr(runner, "score_cell", _never)
    monkeypatch.setattr(runner, "score_fold_cells", _never)
    monkeypatch.setattr(runner, "fold_realized_outcomes", _never)
    monkeypatch.setattr(runner, "selection_optimism", _never)
    monkeypatch.setattr(crowd_gap, "score_frozen_squad_decision", _never)
    arguments = _arguments(
        tmp_path / "none", tmp_path / "unused.json", _component_record(tmp_path, inputs)
    )
    before = sorted(path.name for path in tmp_path.iterdir())

    assert runner.dry_run(arguments) == 0

    printed = capsys.readouterr().out
    report = json.loads(printed[printed.index("{") : printed.rindex("}") + 1])
    assert report["folds"] == 8
    assert report["folds_per_season"] == dict.fromkeys(DEVELOPMENT_SEASONS, 2)
    assert report["cell_sizes_squad_eleven_bench"] == [[15, 11, 4]]
    assert report["cells_per_fold"] == 16
    assert report["lagged_ownership_missing_total"] == 0
    assert report["solver"][COMPONENT]["final_status_counts"] == {"OPTIMAL": 8}
    assert report["solver"][COMPONENT]["unproved_folds"] == []
    assert report["handoff"]["passed"] is True
    assert "realized_points" not in decision_time_folds(inputs.residuals).columns
    assert sorted(path.name for path in tmp_path.iterdir()) == before


def test_a_run_writes_a_document_whose_split_adds_up_in_both_arms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs()
    component = _component(inputs)
    _patch_loaders(monkeypatch, inputs, component)

    document = runner.measure(
        _arguments(tmp_path, _record(tmp_path, inputs), _component_record(tmp_path, inputs))
    )

    assert document is not None
    assert document["locked_holdout_accessed"] is False
    assert document["promotes_anything"] is False
    assert document["primary_arm"] == COMPONENT
    preconditions = document["preconditions"]
    assert isinstance(preconditions, dict)
    assert preconditions["benchmark_v2_identity"]["passed"] is True
    assert preconditions["component_handoff"]["passed"] is True
    rows = document["rows"]
    assert isinstance(rows, list) and len(rows) == 8
    for row in rows:
        for arm in ARMS:
            for timing in OwnershipTiming:
                split = row["estimands"][arm][timing.value]
                assert split[CAPTAIN] + split[ELEVEN] == split[TOTAL]
        scores = row["scores"]
        for timing in OwnershipTiming:
            assert (
                scores[COMPONENT][timing.value]["crowd_eleven_crowd_captain"]
                == scores[FORM_WINDOW_CONTROL][timing.value]["crowd_eleven_crowd_captain"]
            )
        for arm in ARMS:
            assert scores[arm]["same_week"][SYSTEM_SYSTEM] == scores[arm]["lagged"][SYSTEM_SYSTEM]
        assert row["timing_loss"] == (
            scores[COMPONENT]["same_week"]["crowd_eleven_crowd_captain"]
            - scores[COMPONENT]["lagged"]["crowd_eleven_crowd_captain"]
        )
    arms = document["arms"]
    assert isinstance(arms, dict)
    assert list(arms) == [COMPONENT, FORM_WINDOW_CONTROL]
    for arm in ARMS:
        for timing in OwnershipTiming:
            block = arms[arm]["estimands"][timing.value]
            assert block[CAPTAIN]["mean"] + block[ELEVEN]["mean"] == pytest.approx(
                block[TOTAL]["mean"]
            )
        assert set(arms[arm]["selection_optimism"]) == {
            "mean_forecast_minus_realized_per_starter",
            "mean_captain_forecast_minus_realized",
        }
    comparison = arms[COMPONENT]["comparison_with_phase_c_component_evaluation"]
    assert comparison["folds_compared"] == 8
    assert arms[COMPONENT]["proved_folds_only"] is None
    readings = document["readings"]
    assert isinstance(readings, dict)
    assert readings["arm"] == COMPONENT
    solver = document["solver"]
    assert isinstance(solver, dict)
    assert solver["first_step"]["applies_to"] == "both arms"
    assert solver["template_step"]["label"] == "deterministic_320"
    assert solver["template_step"]["solver_deterministic_time_limit"] == 320.0
    assert (solver["process_workers"], solver["search_workers"], solver["solver_seed"]) == (1, 1, 0)
    json.dumps(document)
    markdown = runner.to_markdown(document)
    assert "Reading on the component arm under lagged ownership" in markdown
    assert markdown.index("Component system (primary)") < markdown.index("Form-window control")
    assert "The step for the ownership template was `deterministic_320`" in markdown
    assert "every solve on 1 search worker at seed 0" in markdown
    # One worker builds the folds in the main process, as build_all does, not in a pool.
    assert "The folds were built in the main process, every solve" in markdown
    assert "worker processes" not in markdown
    assert chr(0x2014) not in markdown


def test_the_committed_readout_renders_the_committed_record() -> None:
    research = Path(__file__).resolve().parents[2] / "docs" / "research"
    record = json.loads((research / "crowd_gap_two_by_two.json").read_text(encoding="utf-8"))
    readout = (research / "crowd_gap_two_by_two.md").read_text(encoding="utf-8")

    assert readout == runner.to_markdown(record)
    # The recorded run predates the template's own budget: its template took the first step's
    # ten seconds of wall clock, as its readout says.
    assert (
        "the first step for both arms and the ownership template was `default_wall_clock`, "
        "10 s of wall clock and no work limit" in readout
    )


def test_a_failed_identity_precondition_stops_the_run_before_any_crossed_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _inputs()
    _patch_loaders(monkeypatch, inputs, _component(inputs))
    monkeypatch.setattr(runner, "score_fold_cells", _never)
    monkeypatch.setattr(runner, "summarize_estimand", _never)
    monkeypatch.setattr(runner, "selection_optimism", _never)

    document = runner.measure(
        _arguments(
            tmp_path, _record(tmp_path, inputs, shift=1.0), _component_record(tmp_path, inputs)
        )
    )

    assert document is None
    printed = capsys.readouterr().out
    assert "Identity precondition failed" in printed
    report = json.loads(printed[printed.index("{") : printed.rindex("}") + 1])
    assert report["crowd_cell_differs"] == [sorted(inputs.residuals["fold_id"].unique())[3]]
    assert report["system_cell_differs"] == []


def test_a_handoff_that_is_not_the_one_recorded_stops_the_run_before_any_solve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs()
    _patch_loaders(monkeypatch, inputs, _component(inputs))
    monkeypatch.setattr(runner, "build_all", _never)
    other = _component_record(
        tmp_path, inputs, source={**RECORD_SOURCE, "table_sha256": "another table"}
    )

    with pytest.raises(CrowdGapError, match="No other projection is substituted"):
        runner.measure(_arguments(tmp_path, _record(tmp_path, inputs), other))


def test_outcomes_that_differ_between_the_arms_stop_the_run_before_any_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2022-23-gw02"
    moved = component.realized[fold_id].copy()
    moved.loc[moved.index[0], "total_points"] += 2.0
    tampered = dataclasses.replace(component, realized={**component.realized, fold_id: moved})
    _patch_loaders(monkeypatch, inputs, tampered)
    monkeypatch.setattr(runner, "score_cell", _never)

    with pytest.raises(CrowdGapError, match="realized outcomes differ in 1 folds"):
        runner.measure(
            _arguments(tmp_path, _record(tmp_path, inputs), _component_record(tmp_path, inputs))
        )


def test_scoring_goes_through_the_existing_official_scorer() -> None:
    inputs = _inputs()
    component = _component(inputs)
    fold_id = "2024-25-gw02"
    build = _build(inputs, component, fold_id)
    realized = component.realized[fold_id]

    for arm in ARMS:
        cells = build.cells[arm][OwnershipTiming.LAGGED]
        scored = score_fold_cells(cells, realized)
        for name, decision in cells.by_name().items():
            assert scored[name] == score_frozen_squad_decision(decision, realized)


# --- the committed record --------------------------------------------------------------------


def _full_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    inputs = _inputs()
    _patch_loaders(monkeypatch, inputs, _component(inputs))
    document = runner.measure(
        _arguments(tmp_path, _record(tmp_path, inputs), _component_record(tmp_path, inputs))
    )
    assert document is not None
    loaded = json.loads(json.dumps(document))
    assert isinstance(loaded, dict)
    return loaded


def test_a_committed_record_reproduces_its_summaries_from_its_fold_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = _full_record(tmp_path, monkeypatch)
    assert runner.disagreements(full) == []
    assert runner.descriptive_disagreements(full) == []

    committed = json.loads(json.dumps(runner.slim_record(full, source_sha256="0" * 64)))

    assert "rows" not in committed
    assert committed["fold_table"]["columns"] == runner.slim_columns()
    assert runner.disagreements(committed) == []
    kept = runner.record_rows(committed)
    assert [row["fold_id"] for row in kept] == [row["fold_id"] for row in full["rows"]]
    for row, full_row in zip(kept, full["rows"], strict=True):
        assert row["scores"] == full_row["scores"]
    assert committed["slimmed_from"]["sha256_lf"] == "0" * 64
    assert len(json.dumps(committed)) < len(json.dumps(full))


def test_an_edited_summary_or_score_is_named_and_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = _full_record(tmp_path, monkeypatch)
    committed = json.loads(json.dumps(runner.slim_record(full, source_sha256="0" * 64)))

    edited = json.loads(json.dumps(committed))
    edited["arms"][COMPONENT]["estimands"]["lagged"][TOTAL]["mean"] += 0.5
    assert f"arms.{COMPONENT}.estimands.lagged.{TOTAL}.mean" in runner.disagreements(edited)

    rescored = json.loads(json.dumps(full))
    rescored["rows"][0]["scores"][COMPONENT]["lagged"][SYSTEM_SYSTEM] += 1.0
    with pytest.raises(CrowdGapError, match="does not reproduce"):
        runner.slim_record(rescored, source_sha256="0" * 64)
    with pytest.raises(CrowdGapError, match="full record"):
        runner.slim_record(committed, source_sha256="0" * 64)


def test_the_record_modes_write_once_and_read_no_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = _full_record(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "load_development_inputs", _never)
    monkeypatch.setattr(runner, "load_component_inputs", _never)
    source = tmp_path / "full.json"
    source.write_text(json.dumps(full, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output = tmp_path / "committed" / "record.json"

    assert runner.main(["--slim-from", str(source), "--json-output", str(output)]) == 0
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "had SHA-256" in markdown
    assert runner.main(["--verify", str(output)]) == 0
    assert runner.main(["--slim-from", str(source), "--json-output", str(output)]) == 1

    edited = json.loads(output.read_text(encoding="utf-8"))
    edited["timing_loss"]["mean"] += 1.0
    changed = tmp_path / "edited.json"
    changed.write_text(json.dumps(edited), encoding="utf-8")
    assert runner.main(["--verify", str(changed)]) == 1

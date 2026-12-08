"""The crowd transfer study's arithmetic, on synthetic weeks the real planner can solve."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from squadopt.evaluation import FrozenSquadDecision
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments import crowd_transfer as study
from squadopt.optimization import OptimizationConfig, OptimizationResult, optimize_squad
from squadopt.optimization.models import SolverStatus

TEAMS = 8
SHAPE = (("GK", 1), ("DEF", 2), ("MID", 2), ("FWD", 1))


def _pool(seed: int, *, base_scale: float = 1.0) -> pd.DataFrame:
    random = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for team in range(TEAMS):
        for position, count in SHAPE:
            for _ in range(count):
                player = len(rows) + 1
                rows.append(
                    {
                        "player_id": player,
                        "name": f"Player {player}",
                        "team_id": f"Team {team}",
                        "position": position,
                        "price_tenths": int(random.integers(40, 66)),
                        "base_points": float(random.uniform(0.5, 6.0)) * base_scale,
                        "ownership_share": float(random.uniform(0.001, 0.6)),
                        "net_transfer_share": float(random.uniform(-0.02, 0.02)),
                    }
                )
    return pd.DataFrame(rows)


def _week(gameweek: int, seed: int) -> study.DecisionWeek:
    return study.DecisionWeek(
        key=f"2026-27-gw{gameweek:02d}",
        season="2026-27",
        gameweek=gameweek,
        pool=_pool(seed),
    )


def _outcomes(week: study.DecisionWeek, seed: int) -> pd.DataFrame:
    random = np.random.default_rng(1000 + seed)
    terms = study.crowd_terms(week.pool)
    points = (
        0.5
        + 0.8 * week.pool["base_points"].to_numpy()
        + 0.3 * terms["ownership_logit"].to_numpy()
        + random.normal(0.0, 0.5, len(week.pool))
    )
    return pd.DataFrame(
        {
            "player_id": week.pool["player_id"],
            "total_points": np.rint(np.clip(points, 0.0, None)).astype(int),
            "minutes": 90,
        }
    )


def test_the_crowd_terms_are_finite_at_the_edges_of_the_share() -> None:
    pool = _pool(0).iloc[:3].copy()
    pool["ownership_share"] = [0.0, 0.5, 1.0]
    pool["net_transfer_share"] = [0.0, 0.01, -0.01]
    terms = study.crowd_terms(pool)
    floor = math.log(study.OWNERSHIP_FLOOR / (1.0 - study.OWNERSHIP_FLOOR))
    assert terms["ownership_logit"].tolist() == pytest.approx([floor, 0.0, -floor])
    assert terms["transfer_flow"].tolist() == pytest.approx(
        [0.0, math.asinh(1.0), -math.asinh(1.0)]
    )


def test_a_pool_outside_the_protocol_is_refused() -> None:
    pool = _pool(0)
    pool.loc[0, "ownership_share"] = 1.5
    with pytest.raises(study.CrowdTransferError, match="ownership share"):
        study.validate_pool(pool, label="synthetic")
    with pytest.raises(study.CrowdTransferError, match="lacks"):
        study.validate_pool(_pool(0).drop(columns=["net_transfer_share"]), label="synthetic")


def test_the_refit_recovers_exact_coefficients_and_holds_zero_bases() -> None:
    pool = _pool(3)
    terms = study.crowd_terms(pool)
    intercepts = {"GK": 0.2, "DEF": 0.4, "MID": 0.6, "FWD": 0.8}
    rows = pool.loc[:, ["player_id", "position", "base_points"]].copy()
    rows = rows.merge(terms, on="player_id")
    rows["total_points"] = (
        rows["position"].map(intercepts)
        + 0.9 * rows["base_points"]
        + 0.25 * rows["ownership_logit"]
        - 0.1 * rows["transfer_flow"]
    )
    rows["week"] = "w1"
    crowd = study.fit_calibration(rows, with_crowd=True)
    assert crowd.slope == pytest.approx(0.9)
    assert crowd.crowd == pytest.approx({"ownership_logit": 0.25, "transfer_flow": -0.1})
    assert crowd.intercepts == pytest.approx(intercepts)
    plain = study.fit_calibration(rows, with_crowd=False)
    assert plain.crowd == {}
    zeroed = pool.copy()
    zeroed.loc[0, "base_points"] = 0.0
    assert study.calibrated_points(crowd, zeroed).iloc[0] == 0.0
    assert bool((study.calibrated_points(crowd, zeroed) >= 0.0).all())


def test_a_refit_that_cannot_identify_the_crowd_terms_is_refused() -> None:
    pool = _pool(4)
    pool["ownership_share"] = 0.1
    pool["net_transfer_share"] = 0.0
    rows = pool.loc[:, ["player_id", "position", "base_points"]].merge(
        study.crowd_terms(pool), on="player_id"
    )
    rows["total_points"] = rows["base_points"]
    rows["week"] = "w1"
    with pytest.raises(study.CrowdTransferError, match="identify"):
        study.fit_calibration(rows, with_crowd=True)


def test_walk_forward_hands_each_target_only_earlier_weeks() -> None:
    weeks = [_week(gameweek, gameweek) for gameweek in (6, 7, 8, 9)]
    # The last week's outcome is never needed, so it is left out on purpose.
    outcomes = {week.key: _outcomes(week, week.gameweek) for week in weeks[:-1]}
    seen = {
        target.key: sorted(set(training["week"]))
        for target, training in study.walk_forward(weeks, outcomes, first_target=2)
    }
    assert seen == {
        "2026-27-gw08": ["2026-27-gw06", "2026-27-gw07"],
        "2026-27-gw09": ["2026-27-gw06", "2026-27-gw07", "2026-27-gw08"],
    }
    with pytest.raises(study.CrowdTransferError, match="no settled outcome"):
        list(study.walk_forward(weeks, {}, first_target=1))


def test_a_week_is_refused_its_own_rows() -> None:
    week = _week(6, 6)
    rows = study.calibration_rows(week, _outcomes(week, 6))
    with pytest.raises(study.CrowdTransferError, match="the week itself"):
        study.decide_week(week, rows)


def _status(result: OptimizationResult, status: SolverStatus) -> OptimizationResult:
    return OptimizationResult(
        solver_status=status,
        selected_squad=result.selected_squad,
        starting_xi=result.starting_xi,
        bench=result.bench,
        captain=result.captain,
        total_cost_tenths=result.total_cost_tenths,
        projected_score=result.projected_score,
        objective_value=result.objective_value,
        diagnostics=result.diagnostics,
    )


def test_the_ladder_stops_at_the_first_proof_and_keeps_the_top_incumbent() -> None:
    projection = study.arm_projection(_pool(5), _pool(5)["base_points"])
    limits: list[float | None] = []

    def proved_on_the_second_rung(
        frame: pd.DataFrame, config: OptimizationConfig
    ) -> OptimizationResult:
        limits.append(config.solver_deterministic_time_limit)
        assert config.deterministic_seed == study.SOLVER_SEED
        status = SolverStatus.OPTIMAL if len(limits) == 2 else SolverStatus.FEASIBLE
        return _status(optimize_squad(frame, config), status)

    arm = study.solve_arm(projection, solve=proved_on_the_second_rung)
    assert limits == [5.0, 20.0]
    assert arm.proved

    def never_proved(frame: pd.DataFrame, config: OptimizationConfig) -> OptimizationResult:
        return _status(optimize_squad(frame, config), SolverStatus.FEASIBLE)

    arm = study.solve_arm(projection, solve=never_proved)
    assert not arm.proved
    assert [step for step, _ in arm.solver_steps] == [
        f"deterministic_{limit:g}" for limit in study.SOLVER_LADDER
    ]


def test_decide_week_builds_every_column_and_the_template() -> None:
    weeks = [_week(gameweek, gameweek) for gameweek in (6, 7, 8)]
    outcomes = {week.key: _outcomes(week, week.gameweek) for week in weeks[:-1]}
    target, training = next(iter(study.walk_forward(weeks, outcomes, first_target=2)))
    decisions = study.decide_week(target, training)
    assert set(decisions.arms) == set(study.FORECAST_ARMS)
    assert set(decisions.calibrations) == {study.CALIBRATED, study.CROWD_CALIBRATED}
    assert decisions.proved
    for arm in decisions.arms.values():
        assert len(arm.decision.starting_xi) == 11
        assert len(arm.decision.squad) == 15
    burn_in = study.decide_week(weeks[0], None)
    assert set(burn_in.arms) == {study.BASE}
    assert burn_in.calibrations == {}


def _decision(starters: list[int], captain: int) -> FrozenSquadDecision:
    squad = pd.DataFrame({"player_id": [*starters, 90, 91, 92, 93], "position": "MID"})
    return FrozenSquadDecision(
        squad=squad,
        starting_xi=tuple(starters),
        bench=(90, 91, 92, 93),
        captain_id=captain,
        vice_captain_id=starters[1],
    )


def test_the_null_variance_counts_swapped_starters_and_the_armband() -> None:
    first = _decision(list(range(1, 12)), captain=1)
    second = _decision([*range(1, 11), 12], captain=2)
    variances = dict.fromkeys(range(1, 13), 4.0)
    # Player 11 out and 12 in weigh one each; the armband moves from 1 to 2, one each.
    assert study.null_difference_variance(first, second, variances) == pytest.approx(16.0)
    assert study.decision_change(first, second) == {
        "squad_players_changed": 1,
        "starters_changed": 1,
        "captain_changed": True,
    }


def _summary(mean: float, intervals: list[tuple[float, float]]) -> dict[str, object]:
    return {
        "mean": mean,
        "interval_90_by_seed": {
            str(seed): list(interval)
            for seed, interval in zip(study.BOOTSTRAP_SEEDS, intervals, strict=True)
        },
    }


def test_the_three_readings_follow_the_declared_predicates() -> None:
    at_least = _summary(2.0, [(0.1, 3.9), (0.2, 3.8), (0.05, 4.0)])
    assert study.classify_contrast(at_least) == study.READING_AT_LEAST_DELTA
    less = _summary(0.2, [(-1.0, 1.4), (-1.1, 1.3), (-0.9, 1.49)])
    assert study.classify_contrast(less) == study.READING_LESS_THAN_DELTA
    one_seed_short = _summary(0.2, [(-1.0, 1.4), (-1.1, 1.6), (-0.9, 1.49)])
    assert study.classify_contrast(one_seed_short) == study.READING_UNDETERMINED
    positive_below_delta = _summary(1.2, [(0.1, 2.3), (0.2, 2.2), (0.1, 2.4)])
    assert study.classify_contrast(positive_below_delta) == study.READING_UNDETERMINED


def test_too_few_weeks_and_solver_disagreement_leave_the_reading_open() -> None:
    weeks = [("2026-27", value) for value in (0.5, -0.5, 1.0, -1.0, 0.0)]
    short = study.registered_reading(weeks, weeks)
    assert short == {"reading": study.READING_UNDETERMINED, "reason": study.REASON_TOO_FEW_WEEKS}
    steady = [("2026-27", value) for value in [0.0, 0.2, -0.2, 0.1, -0.1] * 4]
    reading = study.registered_reading(steady, steady)
    assert reading == {"reading": study.READING_LESS_THAN_DELTA, "reason": None}
    proved = [("2026-27", 9.0), ("2026-27", 11.0)]
    disagree = study.registered_reading(steady, proved)
    assert disagree == {"reading": study.READING_UNDETERMINED, "reason": study.REASON_SOLVER}


def test_power_uses_the_reading_level() -> None:
    critical = 1.6448536269514722
    expected = 0.5 * (1.0 + math.erf((1.5 / (5.0 / math.sqrt(24.0)) - critical) / math.sqrt(2.0)))
    assert study.power_against_delta(5.0, 24) == pytest.approx(expected)
    weeks = study.weeks_for_power(5.0)
    assert study.power_against_delta(5.0, weeks) >= study.RULE_POWER
    assert study.power_against_delta(5.0, weeks - 1) < study.RULE_POWER


def _archive(root: Path, season: str) -> None:
    directory = root / "data" / season
    (directory / "gws").mkdir(parents=True)
    rows: list[tuple[int, int, int, int, int]] = []
    for element in range(1, 21):
        # Twenty players held by fifteen squads each: twenty managers in round one.
        rows.append((element, 1, 100 + element, 15, 2 if element == 1 else 0))
        # Eighteen squads each in round two: twenty-four managers.
        rows.append((element, 2, 200 + element, 18, 0))
        if element > 10:
            # A blank round for the first ten players, which lists only half the holdings.
            rows.append((element, 3, 300 + element, 18, 0))
    frame = pd.DataFrame(
        rows, columns=["element", "round", "fixture", "selected", "transfers_balance"]
    )
    frame.to_csv(directory / "gws" / "merged_gw.csv", index=False)
    pd.DataFrame({"id": range(1, 21), "code": range(101, 121)}).to_csv(
        directory / "players_raw.csv", index=False
    )


def test_archive_shares_use_the_running_manager_count(tmp_path: Path) -> None:
    _archive(tmp_path, "2021-22")
    crowd = study.archive_crowd_rows(tmp_path, ["2021-22"])
    first = crowd.loc[(crowd["gameweek"] == 1) & (crowd["player_id"] == 101)].iloc[0]
    assert first["ownership_share"] == pytest.approx(15 / 20)
    assert first["net_transfer_share"] == pytest.approx(2 / 20)
    blank = crowd.loc[crowd["gameweek"] == 3, "ownership_share"]
    # The blank round's own holdings would say twelve managers; the running count keeps 24.
    assert blank.tolist() == pytest.approx([18 / 24] * 10)
    lagged = study.lagged_crowd(crowd, season="2021-22", gameweek=4)
    sources = dict(zip(lagged["player_id"], lagged["crowd_source_gameweek"], strict=True))
    assert sources[101] == 2
    assert sources[111] == 3


def test_the_locked_season_is_refused_before_any_file_is_read(tmp_path: Path) -> None:
    with pytest.raises(study.CrowdTransferError, match="locked"):
        study.archive_crowd_rows(tmp_path, ["2025-26"])


def test_a_rung_that_reaches_the_wall_guard_is_not_proved() -> None:
    projection = study.arm_projection(_pool(5), _pool(5)["base_points"])

    def optimal_at_the_guard(frame: pd.DataFrame, config: OptimizationConfig) -> OptimizationResult:
        result = optimize_squad(frame, config)
        slow = {**result.diagnostics, "solve_time_seconds": study.LADDER_WALL_CAP_SECONDS}
        return OptimizationResult(
            solver_status=SolverStatus.OPTIMAL,
            selected_squad=result.selected_squad,
            starting_xi=result.starting_xi,
            bench=result.bench,
            captain=result.captain,
            total_cost_tenths=result.total_cost_tenths,
            projected_score=result.projected_score,
            objective_value=result.objective_value,
            diagnostics=slow,
        )

    arm = study.solve_arm(projection, solve=optimal_at_the_guard)
    assert arm.solver_steps == (("deterministic_5", "OPTIMAL"),)
    assert arm.longest_solve_seconds == study.LADDER_WALL_CAP_SECONDS
    assert not arm.proved


def test_a_same_week_share_adds_a_second_template_that_is_scored() -> None:
    week = _week(6, 6)
    reversed_share = week.pool["ownership_share"].to_numpy()[::-1].copy()
    pool = week.pool.assign(**{study.SAME_WEEK_SHARE: reversed_share})
    same = study.DecisionWeek(key=week.key, season=week.season, gameweek=6, pool=pool)
    decisions = study.decide_week(same, None)
    assert set(decisions.other_templates) == {study.SAME_WEEK_TEMPLATE}
    assert study.decide_week(week, None).other_templates == {}
    points = study.score_week(decisions, _outcomes(same, 6))
    assert set(points) == {study.BASE, study.TEMPLATE, study.SAME_WEEK_TEMPLATE}
    # The arms read the lagged share only: the same-week column changes no forecast.
    assert study.crowd_terms(same.pool).equals(study.crowd_terms(week.pool))


def test_the_holding_change_correlation_reads_consecutive_rounds_only() -> None:
    crowd = pd.DataFrame(
        {
            "season": "2021-22",
            "gameweek": [1, 2, 3, 1, 2, 3, 1, 2, 4],
            "player_id": [1, 1, 1, 2, 2, 2, 3, 3, 3],
            "selected": [10, 15, 12, 20, 18, 25, 5, 9, 30],
            "transfers_balance": [0, 5, -3, 0, -2, 7, 0, 4, 100],
        }
    )
    # Every change between consecutive rounds equals the later round's net transfers; the
    # jump from round two to four is not consecutive and is left out.
    assert study.holding_change_correlation(crowd) == pytest.approx({"2021-22": 1.0})


def test_the_swap_parts_add_up_to_the_gap() -> None:
    # Cells in order: planner eleven and armband, planner eleven with the crowd's armband,
    # crowd eleven with the planner's armband, crowd eleven and armband.
    parts = study.swap_parts([10.0, 13.0, 7.0, 12.0])
    assert parts == pytest.approx({"total": 2.0, "eleven": -2.0, "captain": 4.0})
    assert parts["eleven"] + parts["captain"] == pytest.approx(parts["total"])


def test_the_armband_order_breaks_ties_by_player_id_and_refuses_a_missing_value() -> None:
    assert study.armband_order([3, 1, 2], {1: 5.0, 2: 5.0, 3: 5.0}) == [1, 2, 3]
    assert study.armband_order([3, 1, 2], {1: 1.0, 2: 5.0, 3: 2.0}) == [2, 3, 1]
    with pytest.raises(study.CrowdTransferError, match="no armband value"):
        study.armband_order([1, 2], {1: 1.0})


def test_the_crossed_cells_keep_each_eleven_and_swap_only_the_armband() -> None:
    planner = _decision(list(range(1, 12)), captain=11)
    crowd = _decision(list(range(6, 17)), captain=6)
    arm = study.ArmDecision(
        decision=planner,
        forecast={player: float(player) for player in range(1, 20)},
        solver_steps=(("deterministic_5", "OPTIMAL"),),
        proved=True,
    )
    shares = {player: 1.0 / player for player in range(1, 20)}
    cells = study.swap_cells(arm, crowd, shares)
    assert cells[0] is planner
    assert cells[3] is crowd
    assert [cell.starting_xi for cell in cells] == [
        planner.starting_xi,
        planner.starting_xi,
        crowd.starting_xi,
        crowd.starting_xi,
    ]
    assert [cell.bench for cell in cells[1:3]] == [planner.bench, crowd.bench]
    # The planner's eleven under the crowd's rule takes its two most-held starters ...
    assert (cells[1].captain_id, cells[1].vice_captain_id) == (1, 2)
    # ... and the crowd's eleven under the planner's rule the two it rates highest.
    assert (cells[2].captain_id, cells[2].vice_captain_id) == (16, 15)


def _development_week(seed: int) -> study.DecisionWeek:
    week = _week(6, seed)
    base = week.pool["base_points"].to_numpy()
    pool = week.pool.assign(
        **{
            study.SAME_WEEK_SHARE: week.pool["ownership_share"].to_numpy()[::-1].copy(),
            f"{study.RIDGE_CONTROL}_points": base[::-1].copy(),
            f"{study.FORM_WINDOW_CONTROL}_points": 0.5 * base + 1.0,
        }
    )
    return study.DecisionWeek(
        key=week.key,
        season=week.season,
        gameweek=week.gameweek,
        pool=pool,
        provenance={"players_without_earlier_round": 0},
    )


def test_the_swap_is_scored_for_every_planner_and_both_share_timings() -> None:
    week = _development_week(6)
    decisions = study.decide_week(week, None, reference_planners=study.REFERENCE_PLANNERS)
    realized = _outcomes(week, 6)
    points = study.score_week(decisions, realized)
    swap = study.score_swap(decisions, week.pool, realized)
    assert set(swap) == set(study.SWAP_PLANNERS)
    templates = {"lagged": study.TEMPLATE, "same_week": study.SAME_WEEK_TEMPLATE}
    for planner, timings in swap.items():
        assert set(timings) == set(study.SHARE_TIMINGS)
        for timing, cells in timings.items():
            assert len(cells) == len(study.SWAP_CELLS)
            # The uncrossed cells are the planner's own squad and the template itself.
            assert (cells[0], cells[3]) == (points[planner], points[templates[timing]])
            parts = study.swap_parts(cells)
            assert parts["eleven"] + parts["captain"] == pytest.approx(parts["total"])


def test_the_reading_settings_are_the_declared_ones() -> None:
    # The declaration fixes these; a change here is an amendment, not a refactor.
    assert study.CONTRACT_VERSION == "crowd_transfer_v1"
    assert study.BOOTSTRAP_CANDIDATE_ID == "crowd_transfer_v1"
    assert study.BOOTSTRAP_SEEDS == (0, 1, 2)
    assert study.BOOTSTRAP_RESAMPLES == 2_000
    assert study.BOOTSTRAP_BLOCK_LENGTH == 4
    assert study.BOOTSTRAP_CONFIDENCE == 0.90
    assert study.DELTA_POINTS == 1.5
    assert study.MIN_SCORED_WEEKS == 16
    assert (study.FIRST_SCORED_GAMEWEEK, study.LAST_SCORED_GAMEWEEK) == (15, 38)
    assert study.PRIMARY_CONTRAST == (study.CROWD_CALIBRATED, study.CALIBRATED)


def test_each_interval_is_the_repository_interval_at_the_declared_settings() -> None:
    random = np.random.default_rng(11)
    values = [("2025-26", float(value)) for value in random.normal(0.8, 6.0, 9)] + [
        ("2026-27", float(value)) for value in random.normal(0.8, 6.0, 15)
    ]
    summary = study.summarize_contrast(values)
    intervals = summary["interval_90_by_seed"]
    assert isinstance(intervals, dict)
    assert set(intervals) == {"0", "1", "2"}
    for seed in (0, 1, 2):
        policy = PromotionPolicy(
            confidence_level=0.90,
            bootstrap_resamples=2_000,
            moving_block_length=4,
            deterministic_seed=seed,
        )
        lower, upper = season_aware_moving_block_interval(
            values, policy=policy, candidate_id="crowd_transfer_v1"
        )
        assert intervals[str(seed)] == [lower, upper]
    assert summary["mean"] == pytest.approx(sum(value for _, value in values) / len(values))


def test_the_reading_holds_its_bounds_at_the_edges() -> None:
    # A mean of exactly the margin with every lower end above zero is at least the margin.
    exactly = _summary(1.5, [(0.01, 2.9), (0.02, 3.0), (0.03, 2.8)])
    assert study.classify_contrast(exactly) == study.READING_AT_LEAST_DELTA
    # A mean above the margin with one seed's lower end at or below zero decides nothing.
    for lower in (0.0, -0.01):
        one_seed_at_zero = _summary(2.0, [(0.1, 3.9), (lower, 3.8), (0.05, 4.0)])
        assert study.classify_contrast(one_seed_at_zero) == study.READING_UNDETERMINED
    # A mean just below the margin is not at least the margin, however high the lower ends.
    below = _summary(1.4999, [(0.5, 2.5), (0.6, 2.4), (0.5, 2.6)])
    assert study.classify_contrast(below) == study.READING_UNDETERMINED
    # An upper end exactly at the margin is not below it.
    upper_at_delta = _summary(0.2, [(-1.0, 1.4), (-1.1, 1.5), (-0.9, 1.49)])
    assert study.classify_contrast(upper_at_delta) == study.READING_UNDETERMINED

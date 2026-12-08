"""The crowd transfer study's arithmetic, on synthetic weeks the real planner can solve."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from squadopt.evaluation import FrozenSquadDecision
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

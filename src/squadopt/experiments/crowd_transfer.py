"""Does the crowd's choice before a deadline add realized points to an exact squad planner?

The protocol is ``docs/research/crowd_transfer_prereg.md``; every rule in this module is a
sentence there. For one decision week the module turns the planner's own forecast and two
crowd quantities recorded before the deadline, the share of managers holding each player
and the week's net transfers into him, into three forecast columns:

* ``base``, the planner's forecast as served;
* ``calibrated``, the base refitted by least squares on earlier weeks, one intercept per
  position and one slope;
* ``crowd_calibrated``, the same refit with the two crowd terms added.

Each column is solved afresh by the exact planner from the opening budget under one
deterministic solver ladder, and the crowd's most-owned legal squad is built beside them as
a descriptive reference. The primary contrast is ``crowd_calibrated`` minus ``calibrated``:
the two differ only in the crowd terms.

Decision-time inputs and realized outcomes are kept apart. The decision functions read
earlier weeks' outcomes only as calibration rows, and the dry run builds every decision
without calling the scorer, so it cannot print a point. The reading is a set of predicates
over computed numbers, never a literal.

Measurement only. Nothing here changes a served forecast or an optimizer default, and the
development loader refuses the locked 2025-26 season before a file is opened.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import NormalDist, fmean, median, stdev
from typing import Final

import numpy as np
import pandas as pd

from squadopt.backtest import build_walk_forward_folds, make_ridge_projection_builder
from squadopt.contracts import identifier_sort_key
from squadopt.data.sources.vaastav import (
    GAMEWEEK_FILE,
    ROSTER_FILE,
    attach_player_code,
    build_panel,
    season_directory,
)
from squadopt.evaluation import (
    FrozenSquadDecision,
    PhaseCComponentHandoff,
    build_constrained_ownership_template,
    complete_optimization_decision,
    prepare_phase_c_component_folds,
    score_frozen_squad_decision,
)
from squadopt.evaluation.benchmarks import OwnershipTemplateResult
from squadopt.evaluation.live_series import DetectionPolicy, detectable_effect
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS
from squadopt.experiments.control_residuals import build_control_residual_table
from squadopt.experiments.policy_objective import PolicyObjectiveConfig
from squadopt.features import CrossSeasonConfig
from squadopt.optimization import OptimizationConfig, OptimizationResult, optimize_squad

CONTRACT_VERSION: Final = "crowd_transfer_v1"
PROTOCOL: Final = "docs/research/crowd_transfer_prereg.md"

PROSPECTIVE_SEASON: Final = "2026-27"
FIRST_TRAINING_GAMEWEEK: Final = 6
FIRST_SCORED_GAMEWEEK: Final = 15
LAST_SCORED_GAMEWEEK: Final = 38
MIN_SCORED_WEEKS: Final = 16

HISTORY_SEASON: Final = "2020-21"
LOCKED_HOLDOUT_SEASON: Final = "2025-26"
DEVELOPMENT_BURN_IN_FOLDS: Final = 8

BASE: Final = "base"
CALIBRATED: Final = "calibrated"
CROWD_CALIBRATED: Final = "crowd_calibrated"
TEMPLATE: Final = "template"
FORECAST_ARMS: Final = (BASE, CALIBRATED, CROWD_CALIBRATED)

RIDGE_CONTROL: Final = "ridge_control"
FORM_WINDOW_CONTROL: Final = "form_window_control"
REFERENCE_PLANNERS: Final = (RIDGE_CONTROL, FORM_WINDOW_CONTROL)

PRIMARY_CONTRAST: Final = (CROWD_CALIBRATED, CALIBRATED)
SECONDARY_CONTRASTS: Final = (
    (CROWD_CALIBRATED, BASE),
    (CALIBRATED, BASE),
    (TEMPLATE, BASE),
)

DELTA_POINTS: Final = 1.5
POSITIONS: Final = ("GK", "DEF", "MID", "FWD")
OWNERSHIP_FLOOR: Final = 0.0005
SQUAD_SIZE: Final = 15
CROWD_TERMS: Final = ("ownership_logit", "transfer_flow")
#: A development pool may carry the archive's same-round share beside the lagged one; the
#: template is then built on it as well, as the ceiling of what the share's timing is worth.
SAME_WEEK_SHARE: Final = "same_week_ownership_share"
SAME_WEEK_TEMPLATE: Final = "template_same_week"

#: The swap's four squads for one planner and one share timing, in this order: the
#: planner's eleven or the crowd's, each under the planner's armband rule or the crowd's.
SWAP_CELLS: Final = (
    "planner_eleven_planner_captain",
    "planner_eleven_crowd_captain",
    "crowd_eleven_planner_captain",
    "crowd_eleven_crowd_captain",
)
SWAP_PARTS: Final = ("total", "eleven", "captain")
#: The planners the swap is read for, and the two share timings of a development fold.
SWAP_PLANNERS: Final = (BASE, *REFERENCE_PLANNERS)
SHARE_TIMINGS: Final = ("lagged", "same_week")
PLANNER_ELEVEN_CROWD_ARMBAND: Final = "crowd_transfer_planner_eleven_crowd_armband_v1"
CROWD_ELEVEN_PLANNER_ARMBAND: Final = "crowd_transfer_crowd_eleven_planner_armband_v1"

SOLVER_LADDER: Final = (5.0, 20.0, 80.0, 320.0)
LADDER_WALL_CAP_SECONDS: Final = 3_600.0
PROVED_STATUS: Final = "OPTIMAL"
SOLVER_SEED: Final = 0

BOOTSTRAP_SEEDS: Final = (0, 1, 2)
BOOTSTRAP_RESAMPLES: Final = 2_000
BOOTSTRAP_BLOCK_LENGTH: Final = 4
BOOTSTRAP_CONFIDENCE: Final = 0.90
BOOTSTRAP_CANDIDATE_ID: Final = CONTRACT_VERSION
RULE_POWER: Final = 0.80

VARIANCE_BIN_EDGES: Final = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, math.inf)

READING_AT_LEAST_DELTA: Final = "crowd_adds_at_least_delta"
READING_LESS_THAN_DELTA: Final = "crowd_adds_less_than_delta"
READING_UNDETERMINED: Final = "undetermined"
REASON_TOO_FEW_WEEKS: Final = "too_few_weeks"
REASON_SOLVER: Final = "unproved_weeks_change_the_reading"
REASON_INTERVALS: Final = "intervals_cover_both_sides"

POOL_COLUMNS: Final = (
    "player_id",
    "name",
    "team_id",
    "position",
    "price_tenths",
    "base_points",
    "ownership_share",
    "net_transfer_share",
)
PROJECTION_COLUMNS: Final = ("player_id", "name", "team_id", "position", "price_tenths")
OUTCOME_COLUMNS: Final = ("player_id", "total_points", "minutes")

Solve = Callable[[pd.DataFrame, OptimizationConfig], OptimizationResult]
BuildTemplate = Callable[[pd.DataFrame, OptimizationConfig], OwnershipTemplateResult]


class CrowdTransferError(Exception):
    """An input or a fit the protocol does not admit."""


@dataclass(frozen=True)
class DecisionWeek:
    """Everything known before one deadline, and nothing after it.

    ``pool`` holds `POOL_COLUMNS`, one row per player: the planner's forecast in
    ``base_points``, the share of managers holding the player in ``ownership_share`` and the
    week's net transfers into him as a share of managers in ``net_transfer_share``. A
    development week may also carry the forecasts of the reference planners, as
    ``<planner>_points`` columns.
    """

    key: str
    season: str
    gameweek: int
    pool: pd.DataFrame
    provenance: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_pool(self.pool, label=self.key)


@dataclass(frozen=True)
class Calibration:
    """One least-squares refit of the base forecast, with or without the crowd terms."""

    with_crowd: bool
    intercepts: Mapping[str, float]
    slope: float
    crowd: Mapping[str, float]
    rows: int
    training_weeks: tuple[str, ...]

    def as_record(self) -> dict[str, object]:
        return {
            "with_crowd": self.with_crowd,
            "intercepts": dict(self.intercepts),
            "slope": self.slope,
            "crowd": dict(self.crowd),
            "rows": self.rows,
            "training_weeks": len(self.training_weeks),
            "first_training_week": self.training_weeks[0],
            "last_training_week": self.training_weeks[-1],
        }


@dataclass(frozen=True)
class ArmDecision:
    """One forecast column's solved squad, the column itself and the ladder it climbed."""

    decision: FrozenSquadDecision
    forecast: Mapping[object, float]
    solver_steps: tuple[tuple[str, str], ...]
    proved: bool
    longest_solve_seconds: float = 0.0


@dataclass(frozen=True)
class WeekDecisions:
    """Every decision of one week, built from decision-time inputs only."""

    key: str
    season: str
    gameweek: int
    arms: Mapping[str, ArmDecision]
    template: FrozenSquadDecision
    calibrations: Mapping[str, Calibration]
    other_templates: Mapping[str, FrozenSquadDecision] = field(default_factory=dict)

    @property
    def proved(self) -> bool:
        """Whether every forecast column of the week was proved; reference planners aside."""

        return all(self.arms[name].proved for name in FORECAST_ARMS if name in self.arms)


def validate_pool(pool: pd.DataFrame, *, label: str) -> None:
    """Refuse a pool the protocol cannot read, before anything is fitted or solved."""

    missing = [column for column in POOL_COLUMNS if column not in pool.columns]
    if missing:
        raise CrowdTransferError(f"{label}: the pool lacks {missing!r}.")
    if pool.empty or bool(pool["player_id"].duplicated().any()):
        raise CrowdTransferError(f"{label}: the pool is empty or repeats a player.")
    if not set(pool["position"].unique()) <= set(POSITIONS):
        raise CrowdTransferError(f"{label}: the pool has an unknown position.")
    numbers = pool.loc[:, ["base_points", "ownership_share", "net_transfer_share"]]
    if not bool(np.isfinite(numbers.to_numpy(dtype="float64")).all()):
        raise CrowdTransferError(f"{label}: the pool has a missing or infinite number.")
    if bool((pool["base_points"] < 0.0).any()):
        raise CrowdTransferError(f"{label}: a base forecast is negative.")
    share = pool["ownership_share"]
    if bool(((share < 0.0) | (share > 1.0)).any()):
        raise CrowdTransferError(f"{label}: an ownership share is outside [0, 1].")
    if bool((pool["net_transfer_share"].abs() > 1.0).any()):
        raise CrowdTransferError(f"{label}: a net transfer share is outside [-1, 1].")


def crowd_terms(pool: pd.DataFrame) -> pd.DataFrame:
    """The two crowd terms of the protocol, one row per pool player, in pool order.

    ``ownership_logit`` is the log-odds of the holding share, the share first held inside
    [0.0005, 0.9995] so an unheld player has a finite value. ``transfer_flow`` is the inverse
    hyperbolic sine of the net transfers in percentage points of managers, which is close to
    linear near zero and logarithmic in the tails.
    """

    share = np.clip(
        pool["ownership_share"].to_numpy(dtype="float64"), OWNERSHIP_FLOOR, 1.0 - OWNERSHIP_FLOOR
    )
    flow = 100.0 * pool["net_transfer_share"].to_numpy(dtype="float64")
    return pd.DataFrame(
        {
            "player_id": pool["player_id"].to_numpy(),
            "ownership_logit": np.log(share / (1.0 - share)),
            "transfer_flow": np.arcsinh(flow),
        }
    )


def calibration_rows(week: DecisionWeek, realized: pd.DataFrame) -> pd.DataFrame:
    """One settled week's fitting rows: every player with a positive base and an outcome."""

    _require_outcomes(realized, label=week.key)
    frame = (
        week.pool.loc[:, ["player_id", "position", "base_points"]]
        .merge(crowd_terms(week.pool), on="player_id", how="inner", validate="one_to_one")
        .merge(
            realized.loc[:, ["player_id", "total_points"]],
            on="player_id",
            how="inner",
            validate="one_to_one",
        )
    )
    frame = frame.loc[frame["base_points"] > 0.0].copy()
    frame["week"] = week.key
    return frame.reset_index(drop=True)


def _design(frame: pd.DataFrame, *, with_crowd: bool) -> np.ndarray:
    columns = [(frame["position"] == position).to_numpy(dtype="float64") for position in POSITIONS]
    columns.append(frame["base_points"].to_numpy(dtype="float64"))
    if with_crowd:
        columns.extend(frame[term].to_numpy(dtype="float64") for term in CROWD_TERMS)
    return np.column_stack(columns)


def fit_calibration(rows: pd.DataFrame, *, with_crowd: bool) -> Calibration:
    """Least squares of realized points on position intercepts, the base and, if asked, the
    crowd terms; no other term, no weights and no shrinkage."""

    if rows.empty:
        raise CrowdTransferError("A calibration needs at least one settled week.")
    design = _design(rows, with_crowd=with_crowd)
    if int(np.linalg.matrix_rank(design)) != design.shape[1]:
        raise CrowdTransferError("The calibration rows do not identify every coefficient.")
    target = rows["total_points"].to_numpy(dtype="float64")
    coefficients, *_ = np.linalg.lstsq(design, target, rcond=None)
    values = [float(value) for value in coefficients]
    return Calibration(
        with_crowd=with_crowd,
        intercepts=dict(zip(POSITIONS, values[: len(POSITIONS)], strict=True)),
        slope=values[len(POSITIONS)],
        crowd=(
            dict(zip(CROWD_TERMS, values[len(POSITIONS) + 1 :], strict=True)) if with_crowd else {}
        ),
        rows=len(rows),
        training_weeks=tuple(dict.fromkeys(rows["week"].tolist())),
    )


def calibrated_points(calibration: Calibration, pool: pd.DataFrame) -> pd.Series:
    """The refit forecast of every pool player, in pool order.

    A player whose base forecast is zero keeps zero, so availability stays the base's in
    every arm, and the refit is held at zero from below.
    """

    terms = crowd_terms(pool)
    values = pool["position"].map(calibration.intercepts).to_numpy(dtype="float64")
    values = values + calibration.slope * pool["base_points"].to_numpy(dtype="float64")
    for term, coefficient in calibration.crowd.items():
        values = values + coefficient * terms[term].to_numpy(dtype="float64")
    values = np.where(pool["base_points"].to_numpy(dtype="float64") > 0.0, values, 0.0)
    return pd.Series(np.clip(values, 0.0, None), index=pool.index, name="expected_points")


def arm_projection(pool: pd.DataFrame, points: pd.Series) -> pd.DataFrame:
    """The optimizer's projection table for one forecast column."""

    projection = pool.loc[:, list(PROJECTION_COLUMNS)].copy()
    projection["expected_points"] = points.to_numpy(dtype="float64")
    return projection.reset_index(drop=True)


def ladder_configs(ladder: Sequence[float] = SOLVER_LADDER) -> list[tuple[str, OptimizationConfig]]:
    """The protocol's solver budgets, each a deterministic work limit at solver seed 0."""

    if not ladder or list(ladder) != sorted(ladder):
        raise CrowdTransferError("The solver ladder must be a non-empty rising sequence.")
    return [
        (
            f"deterministic_{limit:g}",
            OptimizationConfig(
                solver_time_limit_seconds=LADDER_WALL_CAP_SECONDS,
                solver_deterministic_time_limit=limit,
                deterministic_seed=SOLVER_SEED,
            ),
        )
        for limit in ladder
    ]


def solve_arm(
    projection: pd.DataFrame,
    *,
    ladder: Sequence[float] = SOLVER_LADDER,
    solve: Solve = optimize_squad,
) -> ArmDecision:
    """Solve one column's squad, climbing the ladder until the solve is proved.

    The decision kept is the last one solved: the proved one where a rung proves it, the top
    rung's incumbent where none does. The column and the steps travel with it. The budget is
    the work limit; the wall-clock cap is a guard, and a column any of whose rungs reached it
    counts as unproved, so no decision that counts as proved depends on the machine's speed.
    """

    steps: list[tuple[str, str]] = []
    kept: OptimizationResult | None = None
    longest = 0.0
    for label, config in ladder_configs(ladder):
        result = solve(projection, config)
        status = result.solver_status.value
        steps.append((label, status))
        longest = max(longest, float(str(result.diagnostics.get("solve_time_seconds", 0.0))))
        if result.has_solution and result.captain is not None:
            kept = result
        if status == PROVED_STATUS:
            break
    if kept is None:
        raise CrowdTransferError("A forecast column has no feasible squad.")
    forecast = dict(
        zip(
            projection["player_id"].tolist(),
            (float(value) for value in projection["expected_points"].tolist()),
            strict=True,
        )
    )
    return ArmDecision(
        decision=complete_optimization_decision(kept),
        forecast=forecast,
        solver_steps=tuple(steps),
        proved=steps[-1][1] == PROVED_STATUS and longest < LADDER_WALL_CAP_SECONDS,
        longest_solve_seconds=longest,
    )


def template_decision(
    pool: pd.DataFrame,
    *,
    build: BuildTemplate = build_constrained_ownership_template,
) -> FrozenSquadDecision:
    """The crowd's most-owned legal squad on the week's holding shares, at the top budget."""

    frame = pool.loc[:, list(PROJECTION_COLUMNS)].copy()
    frame["ownership"] = 100.0 * pool["ownership_share"].to_numpy(dtype="float64")
    _, config = ladder_configs()[-1]
    return build(frame.reset_index(drop=True), config).decision


def decide_week(
    week: DecisionWeek,
    training: pd.DataFrame | None,
    *,
    ladder: Sequence[float] = SOLVER_LADDER,
    solve: Solve = optimize_squad,
    build: BuildTemplate = build_constrained_ownership_template,
    reference_planners: Sequence[str] = (),
) -> WeekDecisions:
    """Fit both refits on earlier weeks' rows and solve every column of one week.

    ``training`` must hold rows of weeks before ``week`` only; a row of the week itself is
    refused. Without rows (a burn-in week) only the base, the reference planners and the
    template are built.
    """

    columns: dict[str, pd.Series] = {BASE: week.pool["base_points"].astype("float64")}
    calibrations: dict[str, Calibration] = {}
    if training is not None:
        if week.key in set(training["week"]):
            raise CrowdTransferError(f"{week.key}: the calibration rows include the week itself.")
        calibrations[CALIBRATED] = fit_calibration(training, with_crowd=False)
        calibrations[CROWD_CALIBRATED] = fit_calibration(training, with_crowd=True)
        for name, calibration in calibrations.items():
            columns[name] = calibrated_points(calibration, week.pool)
    for planner in reference_planners:
        column = f"{planner}_points"
        if column not in week.pool.columns:
            raise CrowdTransferError(f"{week.key}: the pool lacks {column!r}.")
        columns[planner] = week.pool[column].astype("float64").clip(lower=0.0)
    arms = {
        name: solve_arm(arm_projection(week.pool, values), ladder=ladder, solve=solve)
        for name, values in columns.items()
    }
    other_templates: dict[str, FrozenSquadDecision] = {}
    if SAME_WEEK_SHARE in week.pool.columns:
        same_week = week.pool.assign(ownership_share=week.pool[SAME_WEEK_SHARE])
        other_templates[SAME_WEEK_TEMPLATE] = template_decision(same_week, build=build)
    return WeekDecisions(
        key=week.key,
        season=week.season,
        gameweek=week.gameweek,
        arms=arms,
        template=template_decision(week.pool, build=build),
        calibrations=calibrations,
        other_templates=other_templates,
    )


def walk_forward(
    weeks: Sequence[DecisionWeek],
    outcomes: Mapping[str, pd.DataFrame],
    *,
    first_target: int,
) -> Iterator[tuple[DecisionWeek, pd.DataFrame]]:
    """Each target week from index ``first_target`` on, with the rows of every earlier week.

    ``weeks`` is in decision order. The rows handed with a target are built from the weeks
    before it and nothing else, so a target's own outcome never reaches its decisions.
    """

    if first_target < 1 or first_target >= len(weeks):
        raise CrowdTransferError("The first target needs at least one earlier week.")
    keys = [week.key for week in weeks]
    if len(set(keys)) != len(keys):
        raise CrowdTransferError("A week appears twice in the decision order.")
    rows: list[pd.DataFrame] = []
    for index, week in enumerate(weeks):
        if index >= first_target:
            yield week, pd.concat(rows, ignore_index=True)
        if index + 1 == len(weeks):
            break  # The last week's outcome trains nothing and is never read here.
        if week.key not in outcomes:
            raise CrowdTransferError(f"{week.key}: an earlier week has no settled outcome.")
        rows.append(calibration_rows(week, outcomes[week.key]))


def lineup_weights(decision: FrozenSquadDecision) -> dict[object, int]:
    """Each named starter counts once and the captain twice; the bench counts nothing."""

    weights = dict.fromkeys(decision.starting_xi, 1)
    weights[decision.captain_id] = weights.get(decision.captain_id, 0) + 1
    return weights


def decision_change(first: FrozenSquadDecision, second: FrozenSquadDecision) -> dict[str, object]:
    """How far two decisions of one week are apart, before any outcome."""

    return {
        "squad_players_changed": len(
            set(first.squad["player_id"].tolist()) - set(second.squad["player_id"].tolist())
        ),
        "starters_changed": len(set(first.starting_xi) - set(second.starting_xi)),
        "captain_changed": bool(first.captain_id != second.captain_id),
    }


def armband_order(starters: Sequence[object], values: Mapping[object, float]) -> list[object]:
    """Starters by value, highest first, ties by player id ascending."""

    ranked: list[tuple[float, tuple[int, str], object]] = []
    for player in starters:
        if player not in values:
            raise CrowdTransferError(f"Starter {player!r} has no armband value.")
        value = float(values[player])
        if not math.isfinite(value):
            raise CrowdTransferError(f"Starter {player!r} has a non-finite armband value.")
        ranked.append((-value, identifier_sort_key(player), player))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [player for _, _, player in ranked]


def with_armband(
    decision: FrozenSquadDecision, values: Mapping[object, float], *, policy: str
) -> FrozenSquadDecision:
    """The same squad, eleven and bench with the armband pair re-chosen by ``values``."""

    order = armband_order(decision.starting_xi, values)
    return FrozenSquadDecision(
        squad=decision.squad,
        starting_xi=decision.starting_xi,
        bench=decision.bench,
        captain_id=order[0],
        vice_captain_id=order[1],
        completion_policy=policy,
    )


def swap_cells(
    planner: ArmDecision, template: FrozenSquadDecision, shares: Mapping[object, float]
) -> tuple[FrozenSquadDecision, ...]:
    """The swap's four squads in `SWAP_CELLS` order.

    The crossed two keep a squad, eleven and bench and re-choose only the armband pair: the
    planner's eleven takes its two most-held starters, the crowd's eleven the two the
    planner's column rates highest. The template's own pair is its two most-held starters,
    so each armband rule is the same rule on both elevens.
    """

    return (
        planner.decision,
        with_armband(planner.decision, shares, policy=PLANNER_ELEVEN_CROWD_ARMBAND),
        with_armband(template, planner.forecast, policy=CROWD_ELEVEN_PLANNER_ARMBAND),
        template,
    )


def swap_parts(points: Sequence[float]) -> dict[str, float]:
    """Crowd minus planner, and its eleven and captain parts, from the four squads' points.

    Each part averages its effect over the two orders in which the swap can be walked, so
    the two parts add up to the total in every week.
    """

    planner_planner, planner_crowd, crowd_planner, crowd_crowd = (float(value) for value in points)
    return {
        "total": crowd_crowd - planner_planner,
        "eleven": ((crowd_planner - planner_planner) + (crowd_crowd - planner_crowd)) / 2.0,
        "captain": ((planner_crowd - planner_planner) + (crowd_crowd - crowd_planner)) / 2.0,
    }


def score_swap(
    decisions: WeekDecisions, pool: pd.DataFrame, realized: pd.DataFrame
) -> dict[str, dict[str, list[float]]]:
    """The official points of every planner's four swap squads under both share timings.

    Needs a development pool, which carries the same round's share beside the lagged one,
    and the week's same-round template.
    """

    _require_outcomes(realized, label=decisions.key)
    players = pool["player_id"].tolist()
    shares = {
        "lagged": dict(zip(players, pool["ownership_share"].tolist(), strict=True)),
        "same_week": dict(zip(players, pool[SAME_WEEK_SHARE].tolist(), strict=True)),
    }
    templates = {
        "lagged": decisions.template,
        "same_week": decisions.other_templates[SAME_WEEK_TEMPLATE],
    }
    return {
        planner: {
            timing: [
                float(score_frozen_squad_decision(cell, realized).total_points)
                for cell in swap_cells(decisions.arms[planner], templates[timing], shares[timing])
            ]
            for timing in SHARE_TIMINGS
        }
        for planner in SWAP_PLANNERS
    }


def variance_table(rows: pd.DataFrame) -> dict[tuple[str, int], float]:
    """Variance of realized points within a position and a bin of the base forecast.

    The bins are `VARIANCE_BIN_EDGES`; a bin with fewer than two rows is left out and read
    at its position's pooled variance by `player_variance`.
    """

    table: dict[tuple[str, int], float] = {}
    bins = np.digitize(rows["base_points"].to_numpy(dtype="float64"), VARIANCE_BIN_EDGES[1:-1])
    for position in POSITIONS:
        at = rows["position"].to_numpy() == position
        points = rows["total_points"].to_numpy(dtype="float64")
        if int(at.sum()) >= 2:
            table[(position, -1)] = float(np.var(points[at], ddof=1))
        for index in range(len(VARIANCE_BIN_EDGES) - 1):
            inside = at & (bins == index)
            if int(inside.sum()) >= 2:
                table[(position, index)] = float(np.var(points[inside], ddof=1))
    return table


def player_variance(
    table: Mapping[tuple[str, int], float], pool: pd.DataFrame
) -> dict[object, float]:
    """Each pool player's variance from `variance_table`, by position and base bin."""

    bins = np.digitize(pool["base_points"].to_numpy(dtype="float64"), VARIANCE_BIN_EDGES[1:-1])
    variances: dict[object, float] = {}
    for player_id, position, index in zip(
        pool["player_id"].tolist(), pool["position"].tolist(), bins.tolist(), strict=True
    ):
        value = table.get((position, int(index)), table.get((position, -1)))
        if value is None:
            raise CrowdTransferError(f"No variance for position {position!r}.")
        variances[player_id] = value
    return variances


def null_difference_variance(
    first: FrozenSquadDecision,
    second: FrozenSquadDecision,
    variances: Mapping[object, float],
) -> float:
    """Variance of the points difference of two decisions if the crowd added nothing.

    Players are taken as independent given the forecasts, starters weigh one, captains two
    and the bench nothing; automatic substitution is ignored. It is a planning number for
    the power statement and is never read as an outcome.
    """

    left = lineup_weights(first)
    right = lineup_weights(second)
    return float(
        sum(
            (left.get(player, 0) - right.get(player, 0)) ** 2 * variances[player]
            for player in set(left) | set(right)
        )
    )


def _require_outcomes(realized: pd.DataFrame, *, label: str) -> None:
    missing = [column for column in OUTCOME_COLUMNS if column not in realized.columns]
    if missing:
        raise CrowdTransferError(f"{label}: the outcomes lack {missing!r}.")
    if bool(realized["player_id"].duplicated().any()):
        raise CrowdTransferError(f"{label}: an outcome repeats a player.")


def score_week(decisions: WeekDecisions, realized: pd.DataFrame) -> dict[str, float]:
    """Every decision of one week under the official scorer, keyed by arm and planner."""

    _require_outcomes(realized, label=decisions.key)
    scored = {
        name: float(score_frozen_squad_decision(arm.decision, realized).total_points)
        for name, arm in decisions.arms.items()
    }
    scored[TEMPLATE] = float(score_frozen_squad_decision(decisions.template, realized).total_points)
    for name, template in decisions.other_templates.items():
        scored[name] = float(score_frozen_squad_decision(template, realized).total_points)
    return scored


def selection_optimism(arm: ArmDecision, realized: pd.DataFrame) -> dict[str, float]:
    """The column's forecast minus realized points, over its named starters and its captain.

    Positive means the column promised more than happened to the players it chose.
    """

    points = dict(
        zip(
            realized["player_id"].tolist(),
            (float(value) for value in realized["total_points"].tolist()),
            strict=True,
        )
    )
    starters = arm.decision.starting_xi
    captain = arm.decision.captain_id
    return {
        "per_starter": fmean(arm.forecast[player] - points[player] for player in starters),
        "captain": arm.forecast[captain] - points[captain],
    }


def summarize_contrast(values: Sequence[tuple[str, float]]) -> dict[str, object]:
    """Mean, spread and the three declared intervals of one paired weekly difference.

    ``values`` pairs each week's season with the week's difference, in decision order. The
    interval is the repository's season-aware moving-block bootstrap at the protocol's
    settings, once per declared seed; the detectable effect is quoted at the reading's own
    level, a two-sided 90% interval with 80% power.
    """

    if len(values) < 2:
        raise CrowdTransferError("A contrast needs at least two weeks.")
    numbers = [value for _, value in values]
    by_season: dict[str, list[float]] = {}
    for season, value in values:
        by_season.setdefault(season, []).append(value)
    intervals: dict[str, list[float]] = {}
    for seed in BOOTSTRAP_SEEDS:
        policy = PromotionPolicy(
            confidence_level=BOOTSTRAP_CONFIDENCE,
            bootstrap_resamples=BOOTSTRAP_RESAMPLES,
            moving_block_length=BOOTSTRAP_BLOCK_LENGTH,
            deterministic_seed=seed,
        )
        lower, upper = season_aware_moving_block_interval(
            list(values), policy=policy, candidate_id=BOOTSTRAP_CANDIDATE_ID
        )
        intervals[str(seed)] = [lower, upper]
    deviation = stdev(numbers)
    return {
        "weeks": len(numbers),
        "mean": fmean(numbers),
        "median": median(numbers),
        "standard_deviation": deviation,
        "positive_weeks": sum(1 for value in numbers if value > 0.0),
        "negative_weeks": sum(1 for value in numbers if value < 0.0),
        "per_season": {
            season: {"weeks": len(items), "mean": fmean(items)}
            for season, items in sorted(by_season.items())
        },
        "interval_90_by_seed": intervals,
        "detectable_effect_at_rule_level": detectable_effect(
            deviation,
            len(numbers),
            policy=DetectionPolicy(confidence_level=BOOTSTRAP_CONFIDENCE, power=RULE_POWER),
        ),
    }


def classify_contrast(summary: Mapping[str, object], *, delta: float = DELTA_POINTS) -> str:
    """The protocol's three readings of the primary contrast against ``delta``.

    At least ``delta``: the mean is at least ``delta`` and the lower end is above zero at
    every seed. Less than ``delta``: the upper end is below ``delta`` at every seed.
    Anything else, and the impossible case where both hold, is undetermined.
    """

    intervals = summary["interval_90_by_seed"]
    if not isinstance(intervals, Mapping) or len(intervals) != len(BOOTSTRAP_SEEDS):
        raise CrowdTransferError("The summary lacks its declared intervals.")
    lowers = [float(interval[0]) for interval in intervals.values()]
    uppers = [float(interval[1]) for interval in intervals.values()]
    mean = float(str(summary["mean"]))
    at_least = mean >= delta and all(value > 0.0 for value in lowers)
    less_than = all(value < delta for value in uppers)
    if at_least and not less_than:
        return READING_AT_LEAST_DELTA
    if less_than and not at_least:
        return READING_LESS_THAN_DELTA
    return READING_UNDETERMINED


def registered_reading(
    every_week: Sequence[tuple[str, float]],
    proved_weeks: Sequence[tuple[str, float]],
    *,
    delta: float = DELTA_POINTS,
    min_weeks: int = MIN_SCORED_WEEKS,
) -> dict[str, object]:
    """The one registered reading of the primary contrast, with the reason it carries.

    Every scored week enters. The reading stands only when the weeks whose solves were all
    proved read the same; fewer than ``min_weeks`` scored weeks read as undetermined.
    """

    if len(every_week) < min_weeks:
        return {"reading": READING_UNDETERMINED, "reason": REASON_TOO_FEW_WEEKS}
    reading = classify_contrast(summarize_contrast(every_week), delta=delta)
    if len(proved_weeks) != len(every_week):
        proved = (
            classify_contrast(summarize_contrast(proved_weeks), delta=delta)
            if len(proved_weeks) >= 2
            else READING_UNDETERMINED
        )
        if proved != reading:
            return {"reading": READING_UNDETERMINED, "reason": REASON_SOLVER}
    reason = REASON_INTERVALS if reading == READING_UNDETERMINED else None
    return {"reading": reading, "reason": reason}


def power_against_delta(
    spread: float, weeks: int, *, delta: float = DELTA_POINTS, true_gain: float = 0.0
) -> float:
    """Chance that the upper end falls below ``delta`` when the true gain is ``true_gain``.

    A normal approximation at the reading's level: the upper end of a two-sided 90%
    interval is the mean plus 1.645 standard errors.
    """

    if spread <= 0.0 or weeks < 2:
        raise CrowdTransferError("Power needs a positive spread and at least two weeks.")
    normal = NormalDist()
    critical = normal.inv_cdf(1.0 - (1.0 - BOOTSTRAP_CONFIDENCE) / 2.0)
    error = spread / math.sqrt(weeks)
    return normal.cdf((delta - true_gain) / error - critical)


def weeks_for_power(
    spread: float, *, delta: float = DELTA_POINTS, power: float = RULE_POWER
) -> int:
    """Weeks needed for `power_against_delta` to reach ``power`` when the crowd adds nothing."""

    if spread <= 0.0 or delta <= 0.0:
        raise CrowdTransferError("Weeks for power need a positive spread and delta.")
    normal = NormalDist()
    critical = normal.inv_cdf(1.0 - (1.0 - BOOTSTRAP_CONFIDENCE) / 2.0)
    return math.ceil(((critical + normal.inv_cdf(power)) * spread / delta) ** 2)


# --- development weeks ----------------------------------------------------------------------


def require_development_seasons(seasons: Sequence[str]) -> tuple[str, ...]:
    """The development seasons, refused if the locked season or an unknown one is named."""

    chosen = tuple(seasons)
    if LOCKED_HOLDOUT_SEASON in chosen:
        raise CrowdTransferError("The locked 2025-26 season is not read.")
    unknown = sorted(set(chosen) - set(DEVELOPMENT_SEASONS))
    if unknown or not chosen:
        raise CrowdTransferError(f"Unexpected development seasons {unknown!r}.")
    return chosen


def archive_crowd_rows(archive_root: Path, seasons: Sequence[str]) -> pd.DataFrame:
    """Holding shares and net transfer shares per player and round, from the raw archive.

    The archive records how many squads held each player and the round's transfer balance,
    with no timestamp. Every squad holds fifteen players, so a round's manager count is the
    sum of its holdings over fifteen. A blank round lists fewer players and would understate
    it, so the count used is the season's running maximum, and both quantities are divided
    by it.
    """

    pieces: list[pd.DataFrame] = []
    for season in require_development_seasons(seasons):
        directory = season_directory(archive_root, season)
        gameweeks = pd.read_csv(directory / GAMEWEEK_FILE, dtype=str, keep_default_na=False)
        roster = pd.read_csv(directory / ROSTER_FILE, dtype=str, keep_default_na=False)
        frame = gameweeks.loc[:, ["element", "round", "fixture", "selected", "transfers_balance"]]
        frame = frame.drop_duplicates(subset=["element", "fixture", "round"], keep="first").copy()
        for column in ("element", "round", "selected", "transfers_balance"):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame = frame.dropna(subset=["element", "round", "selected", "transfers_balance"])
        frame["element"] = frame["element"].astype("int64")
        frame["round"] = frame["round"].astype("int64")
        roster = roster.loc[:, ["id", "code"]].apply(pd.to_numeric, errors="coerce").dropna()
        roster = roster.astype("int64")
        joined = attach_player_code(frame, roster)
        rounds = (
            joined.groupby(["player_code", "round"], as_index=False, sort=True)
            .agg(selected=("selected", "first"), transfers_balance=("transfers_balance", "first"))
            .rename(columns={"player_code": "player_id", "round": "gameweek"})
        )
        holdings = rounds.groupby("gameweek", sort=True)["selected"].sum() / SQUAD_SIZE
        managers = rounds["gameweek"].map(holdings.cummax())
        rounds["ownership_share"] = (rounds["selected"] / managers).clip(0.0, 1.0)
        rounds["net_transfer_share"] = (rounds["transfers_balance"] / managers).clip(-1.0, 1.0)
        rounds["season"] = season
        pieces.append(
            rounds.loc[
                :,
                [
                    "season",
                    "gameweek",
                    "player_id",
                    "ownership_share",
                    "net_transfer_share",
                    "selected",
                    "transfers_balance",
                ],
            ]
        )
    return pd.concat(pieces, ignore_index=True)


def holding_change_correlation(crowd: pd.DataFrame) -> dict[str, float]:
    """Per season, the correlation of a player's change in holdings between consecutive
    rounds with the later round's net transfers.

    A value near one says a round's recorded holdings already include that round's
    transfers, so they were recorded after its deadline and only the lagged round is
    available before it.
    """

    result: dict[str, float] = {}
    for season, rows in crowd.sort_values(["season", "player_id", "gameweek"]).groupby("season"):
        previous = rows.groupby("player_id")["selected"].shift(1)
        consecutive = rows["gameweek"] - rows.groupby("player_id")["gameweek"].shift(1) == 1
        change = (rows["selected"] - previous)[consecutive]
        result[str(season)] = float(change.corr(rows.loc[consecutive, "transfers_balance"]))
    return result


def lagged_crowd(crowd: pd.DataFrame, *, season: str, gameweek: int) -> pd.DataFrame:
    """Each player's latest round strictly before ``gameweek`` in ``season``, and its round.

    The selection on ``gameweek < target`` comes first, so the target round and every later
    round are out of reach of the rest of the function.
    """

    earlier = crowd.loc[(crowd["season"] == season) & (crowd["gameweek"] < gameweek)]
    latest = (
        earlier.sort_values(["player_id", "gameweek"], kind="stable")
        .groupby("player_id", sort=True)
        .tail(1)
    )
    return latest.rename(columns={"gameweek": "crowd_source_gameweek"}).loc[
        :, ["player_id", "ownership_share", "net_transfer_share", "crowd_source_gameweek"]
    ]


@dataclass(frozen=True)
class DevelopmentWeeks:
    """The development folds as decision weeks, their outcomes and the inputs' identity."""

    weeks: tuple[DecisionWeek, ...]
    outcomes: Mapping[str, pd.DataFrame]
    identity: Mapping[str, object]


def load_development_weeks(
    archive_root: Path,
    table_path: Path,
    roster_path: Path,
    manifest_path: Path,
    *,
    read_handoff: Callable[[Path, Path, Path], PhaseCComponentHandoff],
    seasons: Sequence[str] = DEVELOPMENT_SEASONS,
) -> DevelopmentWeeks:
    """The 147 development folds with the component base, both reference planners and the
    crowd's latest earlier round.

    The component base is the frozen Phase C handoff, read by ``read_handoff`` (the frozen v1
    reader, which the caller supplies from the platform), composed with the ridge control as
    its evaluation record composes it; the ridge control's own projection and the form-window
    control's are carried beside it. A player with no earlier round has a zero holding share
    and zero net transfers, and the week says how many.
    """

    development = require_development_seasons(seasons)
    panel = build_panel(archive_root, seasons=(HISTORY_SEASON, *development))
    if set(panel["season"].unique()) - {HISTORY_SEASON, *development}:
        raise CrowdTransferError("The panel holds a season the protocol does not read.")
    residuals = build_control_residual_table(
        panel, PolicyObjectiveConfig(development_seasons=development)
    )
    handoff = read_handoff(table_path, roster_path, manifest_path)
    controls = build_walk_forward_folds(
        panel,
        seasons=development,
        projection_builder=make_ridge_projection_builder(cross_season=CrossSeasonConfig()),
    )
    ridge = {fold.fold_id: fold.projections for fold in controls}
    folds = prepare_phase_c_component_folds(handoff, controls)
    crowd = archive_crowd_rows(archive_root, development)
    weeks: list[DecisionWeek] = []
    outcomes: dict[str, pd.DataFrame] = {}
    for fold in folds:
        season, gameweek = _fold_season_gameweek(fold.fold_id)
        base = fold.projections.loc[:, [*PROJECTION_COLUMNS, "expected_points"]].rename(
            columns={"expected_points": "base_points"}
        )
        base["base_points"] = base["base_points"].astype("float64").clip(lower=0.0)
        ridge_points = (
            ridge[fold.fold_id]
            .loc[:, ["player_id", "expected_points"]]
            .rename(columns={"expected_points": f"{RIDGE_CONTROL}_points"})
        )
        block = residuals.loc[
            (residuals["season"] == season) & (residuals["gameweek"] == gameweek),
            ["player_id", "predicted_points"],
        ].rename(columns={"predicted_points": f"{FORM_WINDOW_CONTROL}_points"})
        lagged = lagged_crowd(crowd, season=season, gameweek=gameweek)
        same = crowd.loc[
            (crowd["season"] == season) & (crowd["gameweek"] == gameweek),
            ["player_id", "ownership_share"],
        ].rename(columns={"ownership_share": SAME_WEEK_SHARE})
        pool = (
            base.merge(ridge_points, on="player_id", how="left", validate="one_to_one")
            .merge(block, on="player_id", how="left", validate="one_to_one")
            .merge(lagged, on="player_id", how="left", validate="one_to_one")
            .merge(same, on="player_id", how="left", validate="one_to_one")
        )
        planners = [f"{name}_points" for name in REFERENCE_PLANNERS]
        if bool(pool[planners].isna().any().any()):
            raise CrowdTransferError(f"{fold.fold_id}: a reference planner misses a player.")
        missing = int(pool["ownership_share"].isna().sum())
        pool["ownership_share"] = pool["ownership_share"].fillna(0.0)
        pool["net_transfer_share"] = pool["net_transfer_share"].fillna(0.0)
        pool[SAME_WEEK_SHARE] = pool[SAME_WEEK_SHARE].fillna(0.0)
        weeks.append(
            DecisionWeek(
                key=fold.fold_id,
                season=season,
                gameweek=gameweek,
                pool=pool.drop(columns=["crowd_source_gameweek"]),
                provenance={"players_without_earlier_round": missing},
            )
        )
        outcomes[fold.fold_id] = fold.realized_points.loc[:, list(OUTCOME_COLUMNS)].copy()
    return DevelopmentWeeks(
        weeks=tuple(weeks),
        outcomes=outcomes,
        identity={
            "component_table_sha256": handoff.table_sha256,
            "component_roster_sha256": handoff.roster_sha256,
            "component_manifest_sha256": handoff.manifest_sha256,
            "component_model_version": handoff.model_version,
            "seasons": list(development),
            "folds": len(weeks),
            "holding_change_correlation": holding_change_correlation(crowd),
        },
    )


def _fold_season_gameweek(fold_id: str) -> tuple[str, int]:
    season, _, gameweek = fold_id.rpartition("-gw")
    if season not in DEVELOPMENT_SEASONS or not gameweek.isdigit():
        raise CrowdTransferError(f"Unexpected fold {fold_id!r}.")
    return season, int(gameweek)

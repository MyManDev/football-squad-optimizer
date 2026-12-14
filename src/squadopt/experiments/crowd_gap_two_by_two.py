"""Where the crowd's gap to a system sits: eleven or captain, same-week or lagged ownership.

`benchmark_v2` measured the feasible ownership template against an older control, and
`phase_c_component_evaluation` scored the Phase C component base on the same folds. This
module splits the template's gap to each of those two systems. For one fold and one system
arm it builds four complete decisions, the two uncrossed ones the existing builders already
produce and the two that cross them (the system's eleven under the crowd's armband, the
crowd's eleven under the system's), under two ownership timings: the archive's value for the
target gameweek, and the latest value strictly before it. The existing builders and the
existing official scorer do the work; what is new here is the crossing, the lag, the solver
ladder of the component arm and the arithmetic of the split.

The protocol is `docs/research/crowd_gap_two_by_two_prereg.md`, with its Amendment 1. Every
rule in this module is a sentence there: the two system arms, the tie-breaks of the crossed
armbands, what a missing lagged value means, the ladder a component solve climbs until it is
proved, the estimands, the three bootstrap seeds and the clauses of the four readings. The
readings are predicates over computed numbers and never literals.

Decision-time inputs and realized outcomes are handled by separate functions on purpose. A
dry run builds every cell from decision-time inputs and never calls the scorer, so it cannot
print a point.

Measurement only. Nothing here promotes a rule or changes an optimizer default, and the
locked 2025-26 season is refused by the loaders before a file is opened.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from statistics import fmean, median, stdev
from typing import Final

import pandas as pd

from squadopt.backtest import build_walk_forward_folds, make_ridge_projection_builder
from squadopt.contracts import identifier_sort_key
from squadopt.data.sources.vaastav import build_panel
from squadopt.evaluation import (
    EvaluationValidationError,
    FrozenSquadDecision,
    PhaseCComponentHandoff,
    RealizedSquadScore,
    build_constrained_ownership_template,
    complete_optimization_decision,
    prepare_phase_c_component_folds,
    score_frozen_squad_decision,
)
from squadopt.evaluation.live_series import detectable_effect
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS
from squadopt.experiments.control_residuals import build_control_residual_table
from squadopt.experiments.policy_objective import PolicyObjectiveConfig
from squadopt.experiments.residual_signal_scan import load_enrichment_rows
from squadopt.features import CrossSeasonConfig
from squadopt.optimization import OptimizationConfig, OptimizationResult, optimize_squad

CONTRACT_VERSION: Final = "crowd_gap_two_by_two_v1"
PROTOCOL: Final = "docs/research/crowd_gap_two_by_two_prereg.md"
HISTORY_SEASON: Final = "2020-21"
LOCKED_HOLDOUT_SEASON: Final = "2025-26"

#: The two system arms. The component base is primary; the `benchmark_v2` system, the
#: deterministic form-window control, is secondary and descriptive.
COMPONENT: Final = "component"
FORM_WINDOW_CONTROL: Final = "form_window_control"
ARMS: Final = (COMPONENT, FORM_WINDOW_CONTROL)
PRIMARY_ARM: Final = COMPONENT

#: A component solve not proved under `OptimizationConfig()` climbs these deterministic work
#: limits and stops at the first that proves it. The wall clock is a cap far above them.
SOLVER_LADDER: Final = (5.0, 20.0, 80.0, 320.0)
LADDER_WALL_CAP_SECONDS: Final = 3_600.0
FIRST_SOLVER_STEP: Final = "default_wall_clock"
#: The first step's settings, `OptimizationConfig()`: the ten-second wall clock with no work
#: limit that `benchmark_v2` ran under. They are named once, here, so the solve and the
#: record's report of its limits read the same settings.
FIRST_STEP_CONFIG: Final = OptimizationConfig()
#: The ownership template's one step: the ladder's top work limit under its wall cap, named
#: here for the same reason as the first step's.
TEMPLATE_SOLVER_STEP: Final = f"deterministic_{SOLVER_LADDER[-1]:g}"
TEMPLATE_CONFIG: Final = OptimizationConfig(
    solver_time_limit_seconds=LADDER_WALL_CAP_SECONDS,
    solver_deterministic_time_limit=SOLVER_LADDER[-1],
)
PROVED_STATUS: Final = "OPTIMAL"

SYSTEM_ELEVEN_CROWD_ARMBAND: Final = "crowd_gap_system_eleven_crowd_armband_v1"
CROWD_ELEVEN_SYSTEM_ARMBAND: Final = "crowd_gap_crowd_eleven_system_armband_v1"

#: The index's noise floor for a paired decision-side comparison, points a gameweek.
LICENCE_FLOOR_POINTS: Final = 1.5
#: The index's minimum detectable effect for a paired decision comparison on these 147 folds
#: (`measurement_instrument`). A mean below it ranks and does not certify.
DETECTABLE_EFFECT_POINTS: Final = 3.488499
MAX_NEGATIVE_SEASONS: Final = 1

BOOTSTRAP_SEEDS: Final = (0, 1, 2)
BOOTSTRAP_RESAMPLES: Final = 2_000
BOOTSTRAP_BLOCK_LENGTH: Final = 4
BOOTSTRAP_CONFIDENCE: Final = 0.90
BOOTSTRAP_CANDIDATE_ID: Final = CONTRACT_VERSION

SYSTEM_SYSTEM: Final = "system_eleven_system_captain"
SYSTEM_CROWD: Final = "system_eleven_crowd_captain"
CROWD_SYSTEM: Final = "crowd_eleven_system_captain"
CROWD_CROWD: Final = "crowd_eleven_crowd_captain"
CELLS: Final = (SYSTEM_SYSTEM, SYSTEM_CROWD, CROWD_SYSTEM, CROWD_CROWD)

TOTAL: Final = "total"
CAPTAIN: Final = "captain"
ELEVEN: Final = "eleven"
INTERACTION: Final = "interaction"
CAPTAIN_ON_SYSTEM_ELEVEN: Final = "captain_on_system_eleven"
CAPTAIN_ON_CROWD_ELEVEN: Final = "captain_on_crowd_eleven"
ELEVEN_UNDER_SYSTEM_CAPTAIN: Final = "eleven_under_system_captain"
ELEVEN_UNDER_CROWD_CAPTAIN: Final = "eleven_under_crowd_captain"
ESTIMANDS: Final = (
    TOTAL,
    CAPTAIN,
    ELEVEN,
    INTERACTION,
    CAPTAIN_ON_SYSTEM_ELEVEN,
    CAPTAIN_ON_CROWD_ELEVEN,
    ELEVEN_UNDER_SYSTEM_CAPTAIN,
    ELEVEN_UNDER_CROWD_CAPTAIN,
)
PRIMARY_ESTIMANDS: Final = (CAPTAIN, ELEVEN)

READING_CAPTAIN_PROTOCOL: Final = "a_captain_rule_protocol_licensed"
READING_TEMPLATE_PROTOCOL: Final = "b_template_distance_protocol_licensed"
READING_NO_CROWD_EDGE: Final = "c_no_crowd_edge_line_closed"
READING_INCONCLUSIVE: Final = "d_inconclusive"

_POOL_COLUMNS: Final = (
    "player_id",
    "name",
    "team_id",
    "position",
    "price_tenths",
    "expected_points",
    "ownership",
    "ownership_source_gameweek",
)
_PROJECTION_COLUMNS: Final = ("player_id", "name", "team_id", "position", "price_tenths")
_TEMPLATE_COLUMNS: Final = (*_PROJECTION_COLUMNS, "ownership")
_SAME_POOL_COLUMNS: Final = ("team_id", "position", "price_tenths")

Solve = Callable[[pd.DataFrame, OptimizationConfig], OptimizationResult]


class CrowdGapError(Exception):
    """The measurement cannot go on without breaking its protocol."""


class OwnershipTiming(StrEnum):
    """When the ownership a cell is built from was recorded, relative to the decision."""

    SAME_WEEK = "same_week"
    LAGGED = "lagged"


TIMINGS: Final = (OwnershipTiming.SAME_WEEK, OwnershipTiming.LAGGED)
PRIMARY_TIMING: Final = OwnershipTiming.LAGGED


@dataclass(frozen=True, slots=True)
class DevelopmentInputs:
    """The three frames one run reads, all confined to the development seasons."""

    residuals: pd.DataFrame
    panel: pd.DataFrame
    ownership: pd.DataFrame


@dataclass(frozen=True, slots=True)
class ComponentInputs:
    """The component arm's per-fold projections and outcomes, with the handoff's identity."""

    projections: Mapping[str, pd.DataFrame]
    realized: Mapping[str, pd.DataFrame]
    table_sha256: str
    roster_sha256: str
    manifest_sha256: str
    model_version: str
    producer_repository_commit: str


@dataclass(frozen=True, slots=True)
class SystemDecision:
    """One arm's decision for one fold, the forecast it was made on and how it was solved.

    ``solver_steps`` pairs each step the solve took with the status it returned there, in
    order; ``proved`` says whether the scored decision is a proved optimum.
    """

    decision: FrozenSquadDecision
    forecast: Mapping[object, float]
    solver_steps: tuple[tuple[str, str], ...]
    proved: bool


@dataclass(frozen=True, slots=True)
class FoldCells:
    """The four complete decisions of one fold for one arm under one ownership timing."""

    system_system: FrozenSquadDecision
    system_crowd: FrozenSquadDecision
    crowd_system: FrozenSquadDecision
    crowd_crowd: FrozenSquadDecision

    def by_name(self) -> dict[str, FrozenSquadDecision]:
        return {
            SYSTEM_SYSTEM: self.system_system,
            SYSTEM_CROWD: self.system_crowd,
            CROWD_SYSTEM: self.crowd_system,
            CROWD_CROWD: self.crowd_crowd,
        }


@dataclass(frozen=True, slots=True)
class FoldBuild:
    """Everything decided before the outcome for one fold: pools, systems, crowds and cells."""

    fold_id: str
    season: str
    gameweek: int
    pools: Mapping[OwnershipTiming, pd.DataFrame]
    systems: Mapping[str, SystemDecision]
    crowds: Mapping[OwnershipTiming, FrozenSquadDecision]
    cells: Mapping[str, Mapping[OwnershipTiming, FoldCells]]


@dataclass(frozen=True, slots=True)
class CellScores:
    """The official score of each of the four cells in one fold under one timing."""

    system_system: float
    system_crowd: float
    crowd_system: float
    crowd_crowd: float


def require_development_seasons(seasons: Sequence[str]) -> tuple[str, ...]:
    """Return the seasons only if they are exactly the development seasons, in order.

    The population is `benchmark_v2`'s, so no subset, superset or other order is a valid
    request. The locked holdout is named in its own refusal, so a reader of a failed run
    sees which rule stopped it.
    """

    requested = tuple(str(season) for season in seasons)
    if LOCKED_HOLDOUT_SEASON in requested:
        raise CrowdGapError(
            f"{LOCKED_HOLDOUT_SEASON} is the locked holdout and is not read by this measurement."
        )
    if requested != DEVELOPMENT_SEASONS:
        raise CrowdGapError(
            f"The population is exactly {list(DEVELOPMENT_SEASONS)!r}; got {list(requested)!r}."
        )
    return requested


def _require_only(frame: pd.DataFrame, allowed: Sequence[str], label: str) -> None:
    present = {str(season) for season in frame["season"].unique()}
    outside = sorted(present - set(allowed))
    if outside:
        raise CrowdGapError(f"{label} carries seasons outside the population: {outside!r}.")


def load_development_inputs(
    archive_root: Path,
    *,
    seasons: Sequence[str] = DEVELOPMENT_SEASONS,
) -> DevelopmentInputs:
    """Load the folds, the panel and the ownership rows as the `benchmark_v2` runner does.

    The seasons are checked before the archive is touched. The panel adds 2020-21 as
    history only; the residual folds and the ownership rows are the development seasons
    and nothing else, and each frame is checked after loading.
    """

    development = require_development_seasons(seasons)
    history = (HISTORY_SEASON, *development)
    panel = build_panel(archive_root, seasons=history)
    residuals = build_control_residual_table(
        panel, PolicyObjectiveConfig(development_seasons=development)
    )
    ownership = load_enrichment_rows(archive_root, development).loc[
        :, ["season", "gameweek", "player_id", "selected"]
    ]
    _require_only(panel, history, "The panel")
    _require_only(residuals, development, "The fold table")
    _require_only(ownership, development, "The ownership rows")
    return DevelopmentInputs(residuals=residuals, panel=panel, ownership=ownership)


def load_component_inputs(
    table_path: Path,
    roster_path: Path,
    manifest_path: Path,
    panel: pd.DataFrame,
    *,
    read_handoff: Callable[[Path, Path, Path], PhaseCComponentHandoff],
    seasons: Sequence[str] = DEVELOPMENT_SEASONS,
) -> ComponentInputs:
    """Compose the component base's per-fold projections as its evaluation record does.

    ``read_handoff`` is the frozen v1 reader, which the caller supplies from the platform: it
    verifies the handoff's digests, schema and chronology and refuses any trace of the
    locked season. The ridge control folds are built on the same panel and
    supply the projection of the handoff's direct-control rows, and
    `prepare_phase_c_component_folds` composes one projection table per fold. Nothing is
    fitted or changed here.
    """

    development = require_development_seasons(seasons)
    handoff = read_handoff(table_path, roster_path, manifest_path)
    _require_only(handoff.rows, development, "The component handoff")
    controls = build_walk_forward_folds(
        panel,
        seasons=development,
        projection_builder=make_ridge_projection_builder(cross_season=CrossSeasonConfig()),
    )
    folds = prepare_phase_c_component_folds(handoff, controls)
    return ComponentInputs(
        projections={fold.fold_id: fold.projections for fold in folds},
        realized={fold.fold_id: fold.realized_points for fold in folds},
        table_sha256=handoff.table_sha256,
        roster_sha256=handoff.roster_sha256,
        manifest_sha256=handoff.manifest_sha256,
        model_version=handoff.model_version,
        producer_repository_commit=handoff.repository_commit,
    )


def handoff_identity(
    component: ComponentInputs,
    record_source: Mapping[str, object],
) -> dict[str, object]:
    """Whether the handoff read is the one the component evaluation record names."""

    read = {
        "table_sha256": component.table_sha256,
        "roster_sha256": component.roster_sha256,
        "manifest_sha256": component.manifest_sha256,
    }
    matches = {name: record_source.get(name) == digest for name, digest in read.items()}
    return {
        **read,
        "model_version": component.model_version,
        "producer_repository_commit": component.producer_repository_commit,
        "matches_record": matches,
        "passed": all(matches.values()),
    }


def decision_time_folds(residuals: pd.DataFrame) -> pd.DataFrame:
    """The fold table without its realized columns, for a run that must not see a point."""

    return residuals.drop(columns=["realized_points", "residual"], errors="ignore")


def fold_ownership(
    ownership: pd.DataFrame,
    *,
    season: str,
    gameweek: int,
    timing: OwnershipTiming,
) -> pd.DataFrame:
    """One ownership value per player for a fold, with the round it was recorded in.

    Same-week: the row of the target gameweek, as `benchmark_v2` reads it. Lagged: the row
    of the latest round strictly before the target gameweek, in the same season, that
    carries a recorded value for the player. The lagged branch selects on
    ``gameweek < target`` before anything else, so the target round and every later round
    are out of reach of the rest of the function.
    """

    rows = ownership.loc[ownership["season"] == season, ["gameweek", "player_id", "selected"]]
    if timing is OwnershipTiming.SAME_WEEK:
        chosen = rows.loc[rows["gameweek"] == gameweek]
    else:
        earlier = rows.loc[(rows["gameweek"] < gameweek) & rows["selected"].notna()]
        chosen = (
            earlier.sort_values(["player_id", "gameweek"], kind="stable")
            .groupby("player_id", sort=True)
            .tail(1)
        )
    return (
        chosen.rename(columns={"gameweek": "ownership_source_gameweek"})
        .loc[:, ["player_id", "selected", "ownership_source_gameweek"]]
        .reset_index(drop=True)
    )


def _fold_key(block: pd.DataFrame) -> tuple[str, int]:
    seasons = block["season"].unique()
    gameweeks = block["gameweek"].unique()
    if len(seasons) != 1 or len(gameweeks) != 1:
        raise CrowdGapError("A fold block must hold exactly one season and one gameweek.")
    season = str(seasons[0])
    if season not in DEVELOPMENT_SEASONS:
        raise CrowdGapError(f"Unexpected fold season {season!r}.")
    return season, int(gameweeks[0])


def fold_decision_pool(
    block: pd.DataFrame,
    panel: pd.DataFrame,
    ownership: pd.DataFrame,
    timing: OwnershipTiming,
) -> pd.DataFrame:
    """The fold's player pool with everything known before the decision, and nothing after.

    Rows keep the order of the fold block and ``expected_points`` is the form-window
    control's projection, clipped at zero, exactly as `measure_historical_v1_v2` hands it
    to the optimizer. A player with no ownership value under the timing is given zero, the
    `benchmark_v2` convention, and the pool says so in ``ownership_source_gameweek``
    (missing).
    """

    season, gameweek = _fold_key(block)
    context = panel.loc[
        (panel["season"] == season) & (panel["gameweek"] == gameweek),
        ["player_id", "name", "price_tenths"],
    ]
    owned = fold_ownership(ownership, season=season, gameweek=gameweek, timing=timing)
    pool = (
        block.loc[:, ["player_id", "team_id", "position", "predicted_points"]]
        .merge(context, on="player_id", how="left", validate="one_to_one")
        .merge(owned, on="player_id", how="left", validate="one_to_one")
    )
    if bool(pool[["name", "price_tenths"]].isna().any().any()):
        raise CrowdGapError(f"Fold {season}-gw{gameweek:02d} has incomplete panel context.")
    pool["ownership"] = pool["selected"].fillna(0.0)
    pool["expected_points"] = pool["predicted_points"].clip(lower=0.0)
    return pool.loc[:, list(_POOL_COLUMNS)].reset_index(drop=True)


def fold_realized_outcomes(block: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Realized points and minutes of the fold's pool, in the scorer's column names.

    Kept apart from `fold_decision_pool` so a caller that must not read an outcome never
    has one in hand.
    """

    season, gameweek = _fold_key(block)
    minutes = panel.loc[
        (panel["season"] == season) & (panel["gameweek"] == gameweek),
        ["player_id", "minutes"],
    ]
    realized = block.loc[:, ["player_id", "realized_points"]].merge(
        minutes, on="player_id", how="left", validate="one_to_one"
    )
    if bool(realized["minutes"].isna().any()):
        raise CrowdGapError(f"Fold {season}-gw{gameweek:02d} has players without minutes.")
    return realized.rename(columns={"realized_points": "total_points"})


def outcomes_agree(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    """Whether two realized-outcome frames hold the same points and minutes per player."""

    columns = ["player_id", "total_points", "minutes"]
    first = left.loc[:, columns].sort_values("player_id", kind="stable").reset_index(drop=True)
    second = right.loc[:, columns].sort_values("player_id", kind="stable").reset_index(drop=True)
    if len(first) != len(second):
        return False
    return all(
        first[column].astype("float64").equals(second[column].astype("float64"))
        for column in columns
    )


def form_window_projection(pool: pd.DataFrame) -> pd.DataFrame:
    """The projection table `benchmark_v2` hands the optimizer, from the decision pool."""

    projection = pool.loc[:, list(_PROJECTION_COLUMNS)].copy()
    projection["expected_points"] = pool["expected_points"]
    return projection


def require_same_pool(pool: pd.DataFrame, component_projection: pd.DataFrame) -> None:
    """Refuse a component projection that is not on the fold's own players and prices."""

    left = pool.set_index("player_id").sort_index()
    right = component_projection.set_index("player_id").sort_index()
    if not left.index.equals(right.index):
        raise CrowdGapError("The component roster and the fold pool hold different players.")
    for column in _SAME_POOL_COLUMNS:
        if not bool((left[column] == right[column]).all()):
            raise CrowdGapError(f"The component roster and the fold pool differ in {column!r}.")
    if bool(right["expected_points"].isna().any()):
        raise CrowdGapError("The component projection has players without a forecast.")


def solve_system_decision(
    projection: pd.DataFrame,
    *,
    ladder: Sequence[float] = (),
    solve: Solve = optimize_squad,
) -> SystemDecision:
    """Solve one arm's squad, climbing the ladder until the solve is proved.

    The first step is `OptimizationConfig()`, the settings `benchmark_v2` ran under. A solve
    not proved there is repeated under each deterministic work limit of ``ladder`` in turn
    and stops at the first that proves it. The decision kept is the last one solved, so it
    is the proved one where a step proved it and the top rung's incumbent where none did.
    """

    steps: list[tuple[str, str]] = []
    configs: list[tuple[str, OptimizationConfig]] = [(FIRST_SOLVER_STEP, FIRST_STEP_CONFIG)]
    configs += [
        (
            f"deterministic_{limit:g}",
            OptimizationConfig(
                solver_time_limit_seconds=LADDER_WALL_CAP_SECONDS,
                solver_deterministic_time_limit=limit,
            ),
        )
        for limit in ladder
    ]
    kept: OptimizationResult | None = None
    for label, config in configs:
        result = solve(projection, config)
        status = result.solver_status.value
        steps.append((label, status))
        if result.has_solution and result.captain is not None:
            kept = result
        if status == PROVED_STATUS:
            break
    if kept is None:
        raise CrowdGapError("The fold has no feasible system squad.")
    forecast = dict(
        zip(
            projection["player_id"].tolist(),
            (float(value) for value in projection["expected_points"].tolist()),
            strict=True,
        )
    )
    return SystemDecision(
        decision=complete_optimization_decision(kept),
        forecast=forecast,
        solver_steps=tuple(steps),
        proved=steps[-1][1] == PROVED_STATUS,
    )


def build_crowd_decision(pool: pd.DataFrame) -> FrozenSquadDecision:
    """The feasible ownership template on the pool's ownership, as `benchmark_v2` builds it.

    The builder accepts only a proved optimum, and its solves run on one search worker at
    seed 0, so a budget decides whether a template proves, not which template it is. The
    budget, `TEMPLATE_CONFIG`, is the ladder's top work limit rather than
    `OptimizationConfig()`'s ten seconds of wall clock, which a loaded machine can run out of
    before the tie-break proves. The run recorded on 2026-11-21 predates this budget and built
    the template under the first step's ten seconds.
    """

    return build_constrained_ownership_template(
        pool.loc[:, list(_TEMPLATE_COLUMNS)], TEMPLATE_CONFIG
    ).decision


def armband_order(starters: Sequence[object], values: Mapping[object, float]) -> list[object]:
    """Starters by value descending, ties by player id ascending.

    The one order both crossed armbands use: ownership for the crowd's armband, the arm's
    forecast for the system's. A starter without a finite value is a refusal.
    """

    ranked: list[tuple[float, tuple[int, str], object]] = []
    for player_id in starters:
        if player_id not in values:
            raise CrowdGapError(f"Starter {player_id!r} has no armband value.")
        value = float(values[player_id])
        if not math.isfinite(value):
            raise CrowdGapError(f"Starter {player_id!r} has a non-finite armband value.")
        ranked.append((-value, identifier_sort_key(player_id), player_id))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [player_id for _, _, player_id in ranked]


def with_armband(
    decision: FrozenSquadDecision,
    values: Mapping[object, float],
    *,
    policy: str,
) -> FrozenSquadDecision:
    """The same squad, eleven and bench with the armband pair re-chosen by ``values``."""

    order = armband_order(decision.starting_xi, values)
    if len(order) < 2:
        raise CrowdGapError("An armband pair needs at least two starters.")
    return FrozenSquadDecision(
        squad=decision.squad,
        starting_xi=decision.starting_xi,
        bench=decision.bench,
        captain_id=order[0],
        vice_captain_id=order[1],
        completion_policy=policy,
    )


def _column_map(pool: pd.DataFrame, column: str) -> dict[object, float]:
    return dict(zip(pool["player_id"].tolist(), pool[column].tolist(), strict=True))


def build_fold_cells(
    pool: pd.DataFrame,
    system: SystemDecision,
    crowd: FrozenSquadDecision,
) -> FoldCells:
    """The four cells of one fold for one arm under the ownership the pool carries.

    The uncrossed cells are the existing builders' outputs untouched. The crossed cells
    keep a squad, eleven and bench and change only the armband pair: the system's eleven
    takes its two most-owned starters, the crowd's eleven the two the arm forecasts highest.
    """

    return FoldCells(
        system_system=system.decision,
        system_crowd=with_armband(
            system.decision, _column_map(pool, "ownership"), policy=SYSTEM_ELEVEN_CROWD_ARMBAND
        ),
        crowd_system=with_armband(crowd, system.forecast, policy=CROWD_ELEVEN_SYSTEM_ARMBAND),
        crowd_crowd=crowd,
    )


def build_fold_from_pools(
    fold_id: str,
    season: str,
    gameweek: int,
    pools: Mapping[OwnershipTiming, pd.DataFrame],
    component_projection: pd.DataFrame,
    *,
    ladder: Sequence[float] = SOLVER_LADDER,
    solve: Solve = optimize_squad,
) -> FoldBuild:
    """Build both arms' cells under both timings for one fold, from decision-time inputs.

    A system decision does not read ownership, so each arm is solved once and shared by
    both timings; the crowd's template is solved once per timing and shared by both arms.
    The form-window arm is solved under `OptimizationConfig()` alone, as `benchmark_v2`
    solved it, and the component arm climbs ``ladder``. A lagged pool in which no player
    has a value is a refusal: the fold would have a template built from nothing.
    """

    same_week = pools[OwnershipTiming.SAME_WEEK]
    lagged = pools[OwnershipTiming.LAGGED]
    if not bool(lagged["ownership_source_gameweek"].notna().any()):
        raise CrowdGapError(f"Fold {fold_id} has no lagged ownership for any player.")
    try:
        require_same_pool(same_week, component_projection)
        systems = {
            FORM_WINDOW_CONTROL: solve_system_decision(
                form_window_projection(same_week), solve=solve
            ),
            COMPONENT: solve_system_decision(component_projection, ladder=ladder, solve=solve),
        }
        crowds = {timing: build_crowd_decision(pools[timing]) for timing in TIMINGS}
        cells = {
            arm: {
                timing: build_fold_cells(pools[timing], systems[arm], crowds[timing])
                for timing in TIMINGS
            }
            for arm in ARMS
        }
    except (CrowdGapError, EvaluationValidationError) as error:
        raise CrowdGapError(f"Fold {fold_id}: {error}") from error
    return FoldBuild(
        fold_id=fold_id,
        season=season,
        gameweek=gameweek,
        pools=dict(pools),
        systems=systems,
        crowds=crowds,
        cells=cells,
    )


def fold_pools(
    block: pd.DataFrame,
    panel: pd.DataFrame,
    ownership: pd.DataFrame,
) -> tuple[str, str, int, dict[OwnershipTiming, pd.DataFrame]]:
    """The fold's id, season, gameweek and its decision pool under each timing."""

    season, gameweek = _fold_key(block)
    fold_id = str(block["fold_id"].iloc[0])
    pools = {timing: fold_decision_pool(block, panel, ownership, timing) for timing in TIMINGS}
    return fold_id, season, gameweek, pools


def build_fold(
    block: pd.DataFrame,
    panel: pd.DataFrame,
    ownership: pd.DataFrame,
    component_projection: pd.DataFrame,
    *,
    ladder: Sequence[float] = SOLVER_LADDER,
    solve: Solve = optimize_squad,
) -> FoldBuild:
    """`fold_pools` then `build_fold_from_pools`, for one fold block."""

    fold_id, season, gameweek, pools = fold_pools(block, panel, ownership)
    return build_fold_from_pools(
        fold_id, season, gameweek, pools, component_projection, ladder=ladder, solve=solve
    )


def iter_fold_blocks(folds: pd.DataFrame) -> Iterator[pd.DataFrame]:
    """The fold table's blocks in fold-id order, the order `benchmark_v2` walks them in."""

    for _, block in folds.groupby("fold_id", sort=True):
        yield block


def fold_structure(build: FoldBuild) -> dict[str, object]:
    """Structural facts of one built fold. No outcome is reachable from a `FoldBuild`."""

    lagged = build.pools[OwnershipTiming.LAGGED]
    same_week = build.pools[OwnershipTiming.SAME_WEEK]
    source = lagged["ownership_source_gameweek"]
    sizes = {
        (len(decision.squad), len(decision.starting_xi), len(decision.bench))
        for arm_cells in build.cells.values()
        for cells in arm_cells.values()
        for decision in cells.by_name().values()
    }
    return {
        "fold_id": build.fold_id,
        "season": build.season,
        "gameweek": build.gameweek,
        "pool_players": len(lagged),
        "solver": {
            arm: {
                "steps": [list(step) for step in system.solver_steps],
                "final_status": system.solver_steps[-1][1],
                "proved": system.proved,
            }
            for arm, system in build.systems.items()
        },
        "cell_sizes": sorted(sizes),
        "same_week_ownership_missing": int(same_week["ownership_source_gameweek"].isna().sum()),
        "lagged_ownership_missing": int(source.isna().sum()),
        "lagged_ownership_older_than_one_round": int((source < build.gameweek - 1).sum()),
    }


def fold_decision_counts(build: FoldBuild) -> dict[str, dict[str, object]]:
    """How the cells of one fold relate to each other, before any outcome.

    Per arm and timing: whether the two uncrossed cells share a captain, whether the crowd's
    captain is in the system's eleven, whether a crossed armband lands on the eleven's own
    captain (so that single captain contrast can differ only through the vice-captain), and
    how many starters and squad players the two sides share. Between timings: how far the
    lagged template is from the same-week one.
    """

    counts: dict[str, dict[str, object]] = {}
    for arm, arm_cells in build.cells.items():
        per_timing: dict[str, object] = {}
        for timing, cells in arm_cells.items():
            system = cells.system_system
            crowd = cells.crowd_crowd
            system_eleven = set(system.starting_xi)
            crowd_eleven = set(crowd.starting_xi)
            per_timing[timing.value] = {
                "same_captain": bool(system.captain_id == crowd.captain_id),
                "crowd_captain_in_system_eleven": bool(crowd.captain_id in system_eleven),
                "system_eleven_crowd_armband_is_system_captain": bool(
                    cells.system_crowd.captain_id == system.captain_id
                ),
                "crowd_eleven_system_armband_is_crowd_captain": bool(
                    cells.crowd_system.captain_id == crowd.captain_id
                ),
                "shared_starters": len(system_eleven & crowd_eleven),
                "shared_squad_players": len(
                    set(system.squad["player_id"].tolist()) & set(crowd.squad["player_id"].tolist())
                ),
            }
        counts[arm] = per_timing
    same_week = build.crowds[OwnershipTiming.SAME_WEEK]
    lagged = build.crowds[OwnershipTiming.LAGGED]
    counts["between_timings"] = {
        "template_shared_starters": len(set(same_week.starting_xi) & set(lagged.starting_xi)),
        "template_same_captain": bool(same_week.captain_id == lagged.captain_id),
    }
    return counts


def score_cell(decision: FrozenSquadDecision, realized: pd.DataFrame) -> RealizedSquadScore:
    """The existing official scorer, unchanged."""

    return score_frozen_squad_decision(decision, realized)


def score_fold_cells(cells: FoldCells, realized: pd.DataFrame) -> dict[str, RealizedSquadScore]:
    """Score the four cells of one fold with the official scorer, keyed by cell name."""

    return {name: score_cell(decision, realized) for name, decision in cells.by_name().items()}


def cell_scores(scored: Mapping[str, RealizedSquadScore]) -> CellScores:
    """The four totals of one fold, from the scorer's results."""

    return CellScores(
        system_system=scored[SYSTEM_SYSTEM].total_points,
        system_crowd=scored[SYSTEM_CROWD].total_points,
        crowd_system=scored[CROWD_SYSTEM].total_points,
        crowd_crowd=scored[CROWD_CROWD].total_points,
    )


def cell_outcome_diagnostics(
    decision: FrozenSquadDecision,
    score: RealizedSquadScore,
    realized: pd.DataFrame,
) -> dict[str, object]:
    """Zero-minute starters, autosub points and vice-captain recovery of one scored cell."""

    minutes = dict(zip(realized["player_id"].tolist(), realized["minutes"].tolist(), strict=True))
    return {
        "zero_minute_starters": sum(
            1 for player_id in decision.starting_xi if minutes[player_id] == 0
        ),
        "autosub_points": float(score.autosub_points),
        "vice_captain_recovered": bool(
            score.captain_bonus_player_id == decision.vice_captain_id
            and score.captain_bonus_player_id != decision.captain_id
        ),
    }


def selection_optimism(system: SystemDecision, realized: pd.DataFrame) -> dict[str, float]:
    """Forecast minus realized points of an arm's own starters and of its captain.

    The starters are the named eleven of the arm's uncrossed cell, before any automatic
    substitution, and the captain counts once. Positive means the arm forecast more than
    happened.
    """

    points = dict(
        zip(
            realized["player_id"].tolist(),
            (float(value) for value in realized["total_points"].tolist()),
            strict=True,
        )
    )
    starters = system.decision.starting_xi
    captain = system.decision.captain_id
    return {
        "mean_forecast_minus_realized_per_starter": fmean(
            system.forecast[player_id] - points[player_id] for player_id in starters
        ),
        "captain_forecast_minus_realized": system.forecast[captain] - points[captain],
    }


def fold_estimands(scores: CellScores) -> dict[str, float]:
    """The split of one fold's gap, crowd minus system.

    The captain and eleven effects are each the average of the effect over the two orders
    in which the two-by-two can be walked, so they add up to the total in every fold.
    """

    captain_on_system = scores.system_crowd - scores.system_system
    captain_on_crowd = scores.crowd_crowd - scores.crowd_system
    eleven_under_system = scores.crowd_system - scores.system_system
    eleven_under_crowd = scores.crowd_crowd - scores.system_crowd
    return {
        TOTAL: scores.crowd_crowd - scores.system_system,
        CAPTAIN: (captain_on_system + captain_on_crowd) / 2.0,
        ELEVEN: (eleven_under_system + eleven_under_crowd) / 2.0,
        INTERACTION: captain_on_crowd - captain_on_system,
        CAPTAIN_ON_SYSTEM_ELEVEN: captain_on_system,
        CAPTAIN_ON_CROWD_ELEVEN: captain_on_crowd,
        ELEVEN_UNDER_SYSTEM_CAPTAIN: eleven_under_system,
        ELEVEN_UNDER_CROWD_CAPTAIN: eleven_under_crowd,
    }


def identity_precondition(
    measured: Mapping[str, tuple[float, float]],
    record_rows: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """Compare the uncrossed same-week cells with the `benchmark_v2` record, fold by fold.

    ``measured`` maps a fold id to its (form-window system, crowd) scores. The fold ids must
    be the record's, and both scores must equal the record's ``system_v2`` and
    ``template_v2`` with a maximum absolute difference of zero. The result names the folds
    that differ and carries no score.
    """

    recorded = {str(row["fold_id"]): row for row in record_rows}
    missing = sorted(set(recorded) - set(measured))
    unexpected = sorted(set(measured) - set(recorded))
    system_differs: list[str] = []
    crowd_differs: list[str] = []
    for fold_id in sorted(set(recorded) & set(measured)):
        system, crowd = measured[fold_id]
        row = recorded[fold_id]
        if system != float(str(row["system_v2"])):
            system_differs.append(fold_id)
        if crowd != float(str(row["template_v2"])):
            crowd_differs.append(fold_id)
    passed = not (missing or unexpected or system_differs or crowd_differs)
    return {
        "passed": passed,
        "record_folds": len(recorded),
        "measured_folds": len(measured),
        "folds_missing_from_run": missing,
        "folds_not_in_record": unexpected,
        "system_cell_differs": system_differs,
        "crowd_cell_differs": crowd_differs,
        "max_absolute_difference_required": 0.0,
    }


def reported_comparison(
    measured: Mapping[str, float],
    record_folds: Sequence[Mapping[str, object]],
    *,
    score_field: str,
) -> dict[str, object]:
    """How one arm's uncrossed scores compare with an earlier record's, without a gate.

    The fold ids must be the record's; that part is a refusal the caller acts on. The
    scores are compared and the count of differing folds and the largest difference are
    reported.
    """

    recorded = {str(row["fold_id"]): float(str(row[score_field])) for row in record_folds}
    if set(recorded) != set(measured):
        return {
            "fold_ids_match": False,
            "folds_missing_from_run": sorted(set(recorded) - set(measured)),
            "folds_not_in_record": sorted(set(measured) - set(recorded)),
        }
    differing = sorted(fold_id for fold_id in recorded if measured[fold_id] != recorded[fold_id])
    return {
        "fold_ids_match": True,
        "folds_compared": len(recorded),
        "folds_that_differ": len(differing),
        "differing_fold_ids": differing,
        "max_absolute_difference": max(
            (abs(measured[fold_id] - recorded[fold_id]) for fold_id in differing), default=0.0
        ),
        "mean_difference_run_minus_record": fmean(
            measured[fold_id] - recorded[fold_id] for fold_id in recorded
        ),
    }


def summarize_estimand(values: Sequence[tuple[str, float]]) -> dict[str, object]:
    """Mean, spread, season means and the three declared intervals of one estimand.

    ``values`` pairs each fold's season with the fold's value, in fold order. The interval
    is the repository's season-aware moving-block bootstrap at the protocol's settings,
    once per declared base seed.
    """

    if len(values) < 2:
        raise CrowdGapError("An estimand needs at least two folds.")
    numbers = [value for _, value in values]
    by_season: dict[str, list[float]] = {}
    for season, value in values:
        by_season.setdefault(season, []).append(value)
    seasons = {
        season: {"folds": len(items), "mean": fmean(items)}
        for season, items in sorted(by_season.items())
    }
    negative = sorted(season for season, entry in seasons.items() if entry["mean"] < 0.0)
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
    lower_ends = [interval[0] for interval in intervals.values()]
    mean = fmean(numbers)
    deviation = stdev(numbers)
    return {
        "folds": len(numbers),
        "mean": mean,
        "median": median(numbers),
        "standard_deviation": deviation,
        "per_season": seasons,
        "negative_seasons": negative,
        "interval_90_by_seed": intervals,
        "lower_end_above_zero_at_every_seed": all(value > 0.0 for value in lower_ends),
        "lower_end_above_zero_at_seed_0": intervals[str(BOOTSTRAP_SEEDS[0])][0] > 0.0,
        "detectable_effect_at_own_spread": detectable_effect(deviation, len(numbers)),
        "below_index_detectable_effect": abs(mean) < DETECTABLE_EFFECT_POINTS,
    }


def _mean(summary: Mapping[str, object]) -> float:
    return float(str(summary["mean"]))


def _negative_seasons(summary: Mapping[str, object]) -> int:
    seasons = summary["negative_seasons"]
    if not isinstance(seasons, list):
        raise CrowdGapError("An estimand summary must list its negative seasons.")
    return len(seasons)


def _licence_clauses(
    primary: Mapping[str, object],
    guard: Mapping[str, object],
) -> dict[str, bool]:
    return {
        "mean_at_least_floor": _mean(primary) >= LICENCE_FLOOR_POINTS,
        "interval_lower_end_above_zero_at_every_seed": bool(
            primary["lower_end_above_zero_at_every_seed"]
        ),
        "negative_in_at_most_one_season": _negative_seasons(primary) <= MAX_NEGATIVE_SEASONS,
        "guard_single_contrast_mean_at_least_floor": _mean(guard) >= LICENCE_FLOOR_POINTS,
    }


def classify_readings(lagged: Mapping[str, Mapping[str, object]]) -> dict[str, object]:
    """The protocol's four readings, as predicates over the component arm's lagged summaries.

    ``lagged`` maps estimand names to the primary arm's summaries under lagged ownership.
    Readings (a) and (b) are read independently; (c) holds when neither does and the mean
    lagged total is below the floor; (d) is what is left. An interval clause that holds at
    seed 0 and not at every seed is reported as seed-fragile and does not hold.
    """

    captain = _licence_clauses(lagged[CAPTAIN], lagged[CAPTAIN_ON_SYSTEM_ELEVEN])
    eleven = _licence_clauses(lagged[ELEVEN], lagged[ELEVEN_UNDER_SYSTEM_CAPTAIN])
    captain_holds = all(captain.values())
    eleven_holds = all(eleven.values())
    no_edge = {
        "neither_licence_holds": not (captain_holds or eleven_holds),
        "lagged_total_mean_below_floor": _mean(lagged[TOTAL]) < LICENCE_FLOOR_POINTS,
    }
    readings: list[str] = []
    if captain_holds:
        readings.append(READING_CAPTAIN_PROTOCOL)
    if eleven_holds:
        readings.append(READING_TEMPLATE_PROTOCOL)
    if all(no_edge.values()):
        readings.append(READING_NO_CROWD_EDGE)
    if not readings:
        readings.append(READING_INCONCLUSIVE)
    seed_fragile = sorted(
        name
        for name in PRIMARY_ESTIMANDS
        if bool(lagged[name]["lower_end_above_zero_at_seed_0"])
        and not bool(lagged[name]["lower_end_above_zero_at_every_seed"])
    )
    return {
        "readings": readings,
        "arm": PRIMARY_ARM,
        "primary_timing": PRIMARY_TIMING.value,
        "clauses": {
            READING_CAPTAIN_PROTOCOL: captain,
            READING_TEMPLATE_PROTOCOL: eleven,
            READING_NO_CROWD_EDGE: no_edge,
        },
        "seed_fragile_intervals": seed_fragile,
        "ranks_and_does_not_certify": sorted(
            name
            for name in PRIMARY_ESTIMANDS
            if bool(lagged[name]["below_index_detectable_effect"])
        ),
        "thresholds": {
            "licence_floor_points": LICENCE_FLOOR_POINTS,
            "index_detectable_effect_points": DETECTABLE_EFFECT_POINTS,
            "max_negative_seasons": MAX_NEGATIVE_SEASONS,
        },
        "promotes_anything": False,
    }


__all__ = [
    "ARMS",
    "BOOTSTRAP_BLOCK_LENGTH",
    "BOOTSTRAP_CANDIDATE_ID",
    "BOOTSTRAP_CONFIDENCE",
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEEDS",
    "CAPTAIN",
    "CAPTAIN_ON_CROWD_ELEVEN",
    "CAPTAIN_ON_SYSTEM_ELEVEN",
    "CELLS",
    "COMPONENT",
    "CONTRACT_VERSION",
    "CROWD_CROWD",
    "CROWD_ELEVEN_SYSTEM_ARMBAND",
    "CROWD_SYSTEM",
    "DETECTABLE_EFFECT_POINTS",
    "ELEVEN",
    "ELEVEN_UNDER_CROWD_CAPTAIN",
    "ELEVEN_UNDER_SYSTEM_CAPTAIN",
    "ESTIMANDS",
    "FIRST_SOLVER_STEP",
    "FIRST_STEP_CONFIG",
    "FORM_WINDOW_CONTROL",
    "HISTORY_SEASON",
    "INTERACTION",
    "LADDER_WALL_CAP_SECONDS",
    "LICENCE_FLOOR_POINTS",
    "LOCKED_HOLDOUT_SEASON",
    "MAX_NEGATIVE_SEASONS",
    "PRIMARY_ARM",
    "PRIMARY_ESTIMANDS",
    "PRIMARY_TIMING",
    "PROTOCOL",
    "PROVED_STATUS",
    "READING_CAPTAIN_PROTOCOL",
    "READING_INCONCLUSIVE",
    "READING_NO_CROWD_EDGE",
    "READING_TEMPLATE_PROTOCOL",
    "SOLVER_LADDER",
    "SYSTEM_CROWD",
    "SYSTEM_ELEVEN_CROWD_ARMBAND",
    "SYSTEM_SYSTEM",
    "TEMPLATE_CONFIG",
    "TEMPLATE_SOLVER_STEP",
    "TIMINGS",
    "TOTAL",
    "CellScores",
    "ComponentInputs",
    "CrowdGapError",
    "DevelopmentInputs",
    "FoldBuild",
    "FoldCells",
    "OwnershipTiming",
    "SystemDecision",
    "armband_order",
    "build_crowd_decision",
    "build_fold",
    "build_fold_cells",
    "build_fold_from_pools",
    "cell_outcome_diagnostics",
    "cell_scores",
    "classify_readings",
    "decision_time_folds",
    "fold_decision_counts",
    "fold_decision_pool",
    "fold_estimands",
    "fold_ownership",
    "fold_pools",
    "fold_realized_outcomes",
    "fold_structure",
    "form_window_projection",
    "handoff_identity",
    "identity_precondition",
    "iter_fold_blocks",
    "load_component_inputs",
    "load_development_inputs",
    "outcomes_agree",
    "reported_comparison",
    "require_development_seasons",
    "require_same_pool",
    "score_cell",
    "score_fold_cells",
    "selection_optimism",
    "solve_system_decision",
    "summarize_estimand",
    "with_armband",
]

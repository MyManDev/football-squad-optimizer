"""Where the crowd's edge sits: eleven or captain, under same-week and lagged ownership.

`benchmark_v2` measured that the feasible ownership template outscores the system's squad
over the development folds. This module splits that gap. For one fold it builds four
complete decisions, the two `benchmark_v2` already scores and the two that cross them
(the system's eleven under the crowd's armband, the crowd's eleven under the system's),
under two ownership timings: the archive's value for the target gameweek, and the latest
value strictly before it. The existing builders and the existing official scorer do the
work; what is new here is the crossing, the lag and the arithmetic of the split.

The protocol is `docs/research/crowd_gap_two_by_two_prereg.md`. Every rule in this module is
a sentence there: the tie-breaks of the crossed armbands, what a missing lagged value means,
the estimands, the three bootstrap seeds and the clauses of the four readings. The readings
are predicates over computed numbers and never literals.

Decision-time inputs and realized outcomes are built by separate functions on purpose. A
dry run builds every cell from `fold_decision_pool` alone and never calls
`fold_realized_outcomes` or the scorer, so it cannot print a point.

Measurement only. Nothing here promotes a rule or changes an optimizer default, and the
locked 2025-26 season is refused by the loader before a file is opened.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from statistics import fmean, median, stdev
from typing import Final

import pandas as pd

from squadopt.contracts import identifier_sort_key
from squadopt.data.sources.vaastav import build_panel
from squadopt.evaluation import (
    EvaluationValidationError,
    FrozenSquadDecision,
    RealizedSquadScore,
    build_constrained_ownership_template,
    complete_optimization_decision,
    score_frozen_squad_decision,
)
from squadopt.evaluation.live_series import detectable_effect
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS
from squadopt.experiments.control_residuals import build_control_residual_table
from squadopt.experiments.policy_objective import PolicyObjectiveConfig
from squadopt.experiments.residual_signal_scan import load_enrichment_rows
from squadopt.optimization import OptimizationConfig, optimize_squad

CONTRACT_VERSION: Final = "crowd_gap_two_by_two_v1"
PROTOCOL: Final = "docs/research/crowd_gap_two_by_two_prereg.md"
HISTORY_SEASON: Final = "2020-21"
LOCKED_HOLDOUT_SEASON: Final = "2025-26"

SYSTEM_ELEVEN_CROWD_ARMBAND: Final = "crowd_gap_system_eleven_crowd_armband_v1"
CROWD_ELEVEN_SYSTEM_ARMBAND: Final = "crowd_gap_crowd_eleven_system_armband_v1"

#: The index's noise floor for a paired decision-side comparison, points a gameweek.
LICENCE_FLOOR_POINTS: Final = 1.5
#: The index's minimum detectable effect for a paired decision comparison on these 147 folds
#: (`measurement_instrument`). A mean below it ranks and does not certify.
DETECTABLE_EFFECT_POINTS: Final = 3.488499
#: "Mostly" a timing artefact: the lagged total keeps less than this share of the same-week one.
TIMING_ARTEFACT_SHARE: Final = 0.5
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
READING_TIMING_ARTEFACT: Final = "c_timing_artefact_line_closed"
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
class FoldCells:
    """The four complete decisions of one fold under one ownership timing."""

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
    """Everything decided before the outcome for one fold: pools and cells per timing."""

    fold_id: str
    season: str
    gameweek: int
    system_solver_status: str
    pools: Mapping[OwnershipTiming, pd.DataFrame]
    cells: Mapping[OwnershipTiming, FoldCells]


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

    Rows keep the order of the fold block and the projection is the control's, clipped at
    zero, exactly as `measure_historical_v1_v2` hands it to the optimizer. A player with no
    ownership value under the timing is given zero, the `benchmark_v2` convention, and the
    pool says so in ``ownership_source_gameweek`` (missing).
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


def build_system_decision(
    pool: pd.DataFrame,
    config: OptimizationConfig,
) -> tuple[FrozenSquadDecision, str]:
    """The system's decision as `benchmark_v2` scores it, and its solver status."""

    projection = pool.loc[:, list(_PROJECTION_COLUMNS)].copy()
    projection["expected_points"] = pool["expected_points"]
    result = optimize_squad(projection, config)
    if not result.has_solution or result.captain is None:
        raise CrowdGapError("The fold has no feasible system squad.")
    return complete_optimization_decision(result), result.solver_status.value


def build_crowd_decision(pool: pd.DataFrame, config: OptimizationConfig) -> FrozenSquadDecision:
    """The feasible ownership template on the pool's ownership, as `benchmark_v2` builds it."""

    return build_constrained_ownership_template(
        pool.loc[:, list(_TEMPLATE_COLUMNS)], config
    ).decision


def armband_order(starters: Sequence[object], values: Mapping[object, float]) -> list[object]:
    """Starters by value descending, ties by player id ascending.

    The one order both crossed armbands use: ownership for the crowd's armband, the
    system's forecast for the system's. A starter without a finite value is a refusal.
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
    system: FrozenSquadDecision,
    config: OptimizationConfig,
) -> FoldCells:
    """The four cells of one fold under the ownership the pool carries.

    The uncrossed cells are the existing builders' outputs untouched. The crossed cells
    keep a squad, eleven and bench and change only the armband pair.
    """

    crowd = build_crowd_decision(pool, config)
    return FoldCells(
        system_system=system,
        system_crowd=with_armband(
            system, _column_map(pool, "ownership"), policy=SYSTEM_ELEVEN_CROWD_ARMBAND
        ),
        crowd_system=with_armband(
            crowd, _column_map(pool, "expected_points"), policy=CROWD_ELEVEN_SYSTEM_ARMBAND
        ),
        crowd_crowd=crowd,
    )


def build_fold(
    block: pd.DataFrame,
    panel: pd.DataFrame,
    ownership: pd.DataFrame,
    config: OptimizationConfig,
) -> FoldBuild:
    """Build both timings' cells for one fold from decision-time inputs only.

    The system decision does not read ownership, so it is solved once and shared by both
    timings. A lagged pool in which no player has a value is a refusal: the fold would
    have a template built from nothing.
    """

    season, gameweek = _fold_key(block)
    fold_id = str(block["fold_id"].iloc[0])
    pools = {timing: fold_decision_pool(block, panel, ownership, timing) for timing in TIMINGS}
    lagged = pools[OwnershipTiming.LAGGED]
    if not bool(lagged["ownership_source_gameweek"].notna().any()):
        raise CrowdGapError(f"Fold {fold_id} has no lagged ownership for any player.")
    try:
        system, status = build_system_decision(pools[OwnershipTiming.SAME_WEEK], config)
        cells = {timing: build_fold_cells(pools[timing], system, config) for timing in TIMINGS}
    except (CrowdGapError, EvaluationValidationError) as error:
        raise CrowdGapError(f"Fold {fold_id}: {error}") from error
    return FoldBuild(
        fold_id=fold_id,
        season=season,
        gameweek=gameweek,
        system_solver_status=status,
        pools=pools,
        cells=cells,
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
        for cells in build.cells.values()
        for decision in cells.by_name().values()
    }
    return {
        "fold_id": build.fold_id,
        "season": build.season,
        "gameweek": build.gameweek,
        "pool_players": len(lagged),
        "system_solver_status": build.system_solver_status,
        "cell_sizes": sorted(sizes),
        "same_week_ownership_missing": int(same_week["ownership_source_gameweek"].isna().sum()),
        "lagged_ownership_missing": int(source.isna().sum()),
        "lagged_ownership_older_than_one_round": int((source < build.gameweek - 1).sum()),
    }


def fold_decision_counts(build: FoldBuild) -> dict[str, dict[str, object]]:
    """How the cells of one fold relate to each other, before any outcome.

    Per timing: whether the two uncrossed cells share a captain, whether the crowd's
    captain is in the system's eleven, whether a crossed armband lands on the eleven's own
    captain (so that single captain contrast is zero by construction), and how many
    starters and squad players the two sides share. Between timings: how far the lagged
    template is from the same-week one.
    """

    counts: dict[str, dict[str, object]] = {}
    for timing, cells in build.cells.items():
        system = cells.system_system
        crowd = cells.crowd_crowd
        system_eleven = set(system.starting_xi)
        crowd_eleven = set(crowd.starting_xi)
        counts[timing.value] = {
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
    same_week = build.cells[OwnershipTiming.SAME_WEEK].crowd_crowd
    lagged = build.cells[OwnershipTiming.LAGGED].crowd_crowd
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

    ``measured`` maps a fold id to its (system, crowd) scores. The fold ids must be the
    record's, and both scores must equal the record's ``system_v2`` and ``template_v2``
    with a maximum absolute difference of zero. The result names the folds that differ
    and carries no score.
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


def classify_readings(
    lagged: Mapping[str, Mapping[str, object]],
    same_week_total: Mapping[str, object],
    timing_loss: Mapping[str, object],
) -> dict[str, object]:
    """The protocol's four readings, as predicates over the summaries.

    ``lagged`` maps estimand names to their lagged-timing summaries. Readings (a) and (b)
    are read independently; (c) is read only when neither holds; (d) is what is left. A
    clause that holds at seed 0 and not at every seed is reported as seed-fragile and does
    not hold.
    """

    captain = _licence_clauses(lagged[CAPTAIN], lagged[CAPTAIN_ON_SYSTEM_ELEVEN])
    eleven = _licence_clauses(lagged[ELEVEN], lagged[ELEVEN_UNDER_SYSTEM_CAPTAIN])
    captain_holds = all(captain.values())
    eleven_holds = all(eleven.values())
    lagged_total = _mean(lagged[TOTAL])
    same_week_mean = _mean(same_week_total)
    artefact = {
        "neither_licence_holds": not (captain_holds or eleven_holds),
        "lagged_total_below_half_of_same_week_total": (
            same_week_mean > 0.0 and lagged_total < TIMING_ARTEFACT_SHARE * same_week_mean
        ),
        "timing_loss_interval_lower_end_above_zero_at_every_seed": bool(
            timing_loss["lower_end_above_zero_at_every_seed"]
        ),
        "timing_loss_negative_in_at_most_one_season": (
            _negative_seasons(timing_loss) <= MAX_NEGATIVE_SEASONS
        ),
    }
    artefact_holds = all(artefact.values())
    readings: list[str] = []
    if captain_holds:
        readings.append(READING_CAPTAIN_PROTOCOL)
    if eleven_holds:
        readings.append(READING_TEMPLATE_PROTOCOL)
    if artefact_holds:
        readings.append(READING_TIMING_ARTEFACT)
    if not readings:
        readings.append(READING_INCONCLUSIVE)
    seed_fragile = sorted(
        name
        for name, summary in (
            (CAPTAIN, lagged[CAPTAIN]),
            (ELEVEN, lagged[ELEVEN]),
            ("timing_loss", timing_loss),
        )
        if bool(summary["lower_end_above_zero_at_seed_0"])
        and not bool(summary["lower_end_above_zero_at_every_seed"])
    )
    return {
        "readings": readings,
        "primary_timing": PRIMARY_TIMING.value,
        "clauses": {
            READING_CAPTAIN_PROTOCOL: captain,
            READING_TEMPLATE_PROTOCOL: eleven,
            READING_TIMING_ARTEFACT: artefact,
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
            "timing_artefact_share": TIMING_ARTEFACT_SHARE,
            "timing_artefact_bar_points": TIMING_ARTEFACT_SHARE * same_week_mean,
            "max_negative_seasons": MAX_NEGATIVE_SEASONS,
        },
        "promotes_anything": False,
    }


__all__ = [
    "BOOTSTRAP_BLOCK_LENGTH",
    "BOOTSTRAP_CANDIDATE_ID",
    "BOOTSTRAP_CONFIDENCE",
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEEDS",
    "CAPTAIN",
    "CAPTAIN_ON_CROWD_ELEVEN",
    "CAPTAIN_ON_SYSTEM_ELEVEN",
    "CELLS",
    "CONTRACT_VERSION",
    "CROWD_CROWD",
    "CROWD_ELEVEN_SYSTEM_ARMBAND",
    "CROWD_SYSTEM",
    "DETECTABLE_EFFECT_POINTS",
    "ELEVEN",
    "ELEVEN_UNDER_CROWD_CAPTAIN",
    "ELEVEN_UNDER_SYSTEM_CAPTAIN",
    "ESTIMANDS",
    "HISTORY_SEASON",
    "INTERACTION",
    "LICENCE_FLOOR_POINTS",
    "LOCKED_HOLDOUT_SEASON",
    "MAX_NEGATIVE_SEASONS",
    "PRIMARY_ESTIMANDS",
    "PRIMARY_TIMING",
    "PROTOCOL",
    "READING_CAPTAIN_PROTOCOL",
    "READING_INCONCLUSIVE",
    "READING_TEMPLATE_PROTOCOL",
    "READING_TIMING_ARTEFACT",
    "SYSTEM_CROWD",
    "SYSTEM_ELEVEN_CROWD_ARMBAND",
    "SYSTEM_SYSTEM",
    "TIMINGS",
    "TIMING_ARTEFACT_SHARE",
    "TOTAL",
    "CellScores",
    "CrowdGapError",
    "DevelopmentInputs",
    "FoldBuild",
    "FoldCells",
    "OwnershipTiming",
    "armband_order",
    "build_crowd_decision",
    "build_fold",
    "build_fold_cells",
    "build_system_decision",
    "cell_outcome_diagnostics",
    "cell_scores",
    "classify_readings",
    "decision_time_folds",
    "fold_decision_counts",
    "fold_decision_pool",
    "fold_estimands",
    "fold_ownership",
    "fold_realized_outcomes",
    "fold_structure",
    "identity_precondition",
    "iter_fold_blocks",
    "load_development_inputs",
    "require_development_seasons",
    "score_cell",
    "score_fold_cells",
    "summarize_estimand",
    "with_armband",
]

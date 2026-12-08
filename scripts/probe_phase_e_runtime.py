"""Outcome-free Phase E runtime, diversity and coverage probe (E2).

This is the E2 probe of ``docs/phase_e_candidate_selection_prereg.md``. It measures what the
candidate generator and the fixed selector cost and how they behave on real decision pools,
and it consults no realized outcome of any probed decision point:

- a live decision point contributes the projection the decide phase itself used;
- a historical fold contributes its full decision roster, rebuilt from the same walk-forward
  control projection the binding Phase D run used, with the decision gameweek's realized
  columns blanked before the projection builder sees them, and the Phase C handoff's
  ``control_expected_points`` on top; the outcome readers the E3 evaluation needs
  (``realized_points_at``, ``prepare_phase_c_component_folds``) are never called here;
- the residual pool the sampler draws from is built from folds strictly before the target,
  so past residual observations are used and target outcomes are not.

The frozen candidate count is decided by the preregistered rule and only when the full E2
pool set was probed under its exact identities; a smaller or partial run reports what it
measured and freezes nothing.

The production calibration pin (``squadopt.application.phase_e.PHASE_E_CALIBRATED_VERSIONS``)
is passed to the selector as it stands. While it is empty every production selection falls
back before any scenario is scored, so that early fallback's runtime is recorded as what it is
and scoring runtime is measured directly. Repeatability and seed sensitivity, which need a
selection that reaches the scenarios, use a probe-only pin equal to the draw's own provenance.
That override is labelled on every record, is not the production pin and claims no calibration.

``--phase-c-contract development_v2`` explicitly reads the three-SHA-pinned equal-weight
Phase C v2 reference with the conditional sampler. Its history and direct-control eligibility
are computed from outcome-free pools; ``--all-development-folds`` establishes that complete
population, while ``--fold`` is a partial pilot that cannot freeze K. Development provenance
is retained and the experiment-only selection helper measures its probe pin; the production
selector continues to refuse development draws. This path emits its own v2 contract and
cannot reuse a v1 checkpoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Final

import numpy as np
import pandas as pd
from scripts import run_component_squad_calibration as binding
from scripts._experiment_cli import (
    DEFAULT_ARCHIVE_ROOT,
    REPOSITORY_ROOT,
    artifact_metadata,
    measurement_optimization_config,
    write_json,
)
from scripts._phase_e_checkpoints import (
    CheckpointError,
    CheckpointStore,
    jsonable,
    utc_now,
    write_status,
)
from scripts._phase_e_development import select_development_candidate
from scripts._phase_e_inputs import PhaseDBindingEvidence, load_phase_d_binding
from scripts.run_component_squad_calibration import (
    BINDING_FOLD_COUNT,
    DIRECT_CONTROL_ABSTENTIONS,
    HISTORY_BURN_IN_FOLDS,
    HISTORY_SEASONS,
)

from squadopt.application.phase_e import PHASE_E_CALIBRATED_VERSIONS
from squadopt.backtest import (
    make_ridge_projection_builder,
    rows_through,
    walk_forward_decision_points,
)
from squadopt.data import DataError
from squadopt.data.snapshots import read_snapshot
from squadopt.data.sources.vaastav import build_panel
from squadopt.evaluation.component_handoff import PhaseCComponentHandoff
from squadopt.features import CrossSeasonConfig
from squadopt.live.recommendation import project, read_inputs, read_projection_handoff
from squadopt.optimization import (
    OptimizationConfig,
    OptimizationResult,
    SolverStatus,
    SquadCandidateSet,
    decision_signature,
    generate_squad_candidates,
    optimize_squad,
)
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff
from squadopt.prediction import (
    PredictionProvenance,
    PredictionSnapshot,
    prepare_optimizer_projection,
)
from squadopt.prediction.components import COMPONENT_MODEL_ROUTE, DIRECT_CONTROL_ROUTE
from squadopt.scenarios import (
    ScenarioConfig,
    ScenarioTarget,
    ScenarioValidationError,
    integer_mean_cvar,
    score_component_scenario_decision,
    select_phase_e_candidate,
)
from squadopt.scenarios.components import (
    COMPONENT_SCENARIO_CONTRACT_VERSION,
    ComponentScenarioDraw,
    ComponentScenarioInputs,
    ComponentScenarioProvenance,
    ConditionalResidualConfig,
    paired_conditional_residuals,
    sample_component_scenarios,
)
from squadopt.scenarios.selection import (
    PHASE_E_CANDIDATE_COUNTS,
    PHASE_E_RISK_WEIGHT,
    PHASE_E_SCENARIO_COUNT,
    PHASE_E_TAIL_COUNT,
    PHASE_E_WEIGHT_SCALE,
)

PROBE_CONTRACT_VERSION: Final = "phase_e_runtime_probe_v2"
# A run under any sampler other than the frozen foundation sampler is a development probe: it
# carries its own contract version so the binding E3 loader and the E4 hook cannot read it.
DEVELOPMENT_PROBE_CONTRACT_VERSION: Final = "phase_e_runtime_probe_development_v1"
DEVELOPMENT_V2_PROBE_CONTRACT_VERSION: Final = "phase_e_runtime_probe_development_v2"
SAMPLER_CHOICES: Final = ("foundation", "conditional")
BLAS_THREAD_VARIABLES: Final = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
PREREGISTRATION: Final = "docs/phase_e_candidate_selection_prereg.md"
PREREGISTRATION_VERSION: Final = "phase_e_development_k_amendment_v1"
SENSITIVITY_SEEDS: Final = (1, 2, 3, 4)
BUDGET_SECONDS: Final = 120.0
E2_LIVE_LABELS: Final = ("2026-27-gw01", "2026-27-gw02", "2026-27-gw03")
E2_FOLD_COUNT: Final = BINDING_FOLD_COUNT
POOL_COLUMNS: Final = (
    "player_id",
    "name",
    "team_id",
    "position",
    "price_tenths",
    "expected_points",
)
COMPONENT_INPUT_COLUMNS: Final = (
    "player_id",
    "team_id",
    "position",
    "fixture_count",
    "appearance_probability",
    "expected_minutes_if_appearance",
    "raw_expected_points_if_appearance",
    "composition_route",
    "evidence_status",
)
REALIZED_COLUMNS: Final = ("total_points", "minutes")
LIVE_DRAW_UNAVAILABLE: Final = (
    "no component scenario inputs exist for a live gameweek: the Phase C component handoff "
    "covers development folds only, so no draw, scoring or selection can be measured here"
)
OUTCOME_POLICY: Final = (
    "live pools are the decide phase's own projections; fold pools are rebuilt from the "
    "walk-forward control projection with the decision gameweek's total_points and minutes "
    "blanked before the builder runs, plus the handoff's control_expected_points; residual "
    "pools use folds strictly before the target; realized_points_at and "
    "prepare_phase_c_component_folds are not called"
)
DEFAULT_SNAPSHOT_ROOT: Final = REPOSITORY_ROOT / "data" / "snapshots"

DrawFactory = Callable[[int], ComponentScenarioDraw]
Record = dict[str, Any]


class ProbeError(ValueError):
    """Raised when a probe input is missing or inconsistent; nothing is invented instead."""


@dataclass(frozen=True, slots=True)
class DecisionPoint:
    """One pool to probe.

    ``draw_factory`` maps a scenario seed to the one shared draw every candidate of this
    decision is scored on; ``None`` means no draw exists here and ``draw_unavailable_reason``
    says why. ``covered_player_ids`` is the set a draw covers, known before drawing, or
    ``None`` when unknown.
    """

    label: str
    kind: str
    pool: pd.DataFrame
    draw_factory: DrawFactory | None = None
    draw_unavailable_reason: str | None = None
    covered_player_ids: frozenset[int] | None = None
    source: Record | None = None
    development_only: bool = False

    def __post_init__(self) -> None:
        if self.kind not in ("live", "fold"):
            raise ProbeError(f"kind must be 'live' or 'fold', got {self.kind!r}.")
        missing = [name for name in POOL_COLUMNS if name not in self.pool.columns]
        if missing:
            raise ProbeError(f"{self.label}: pool is missing {missing!r}.")
        if (self.draw_factory is None) == (self.draw_unavailable_reason is None):
            raise ProbeError(f"{self.label}: exactly one of draw_factory or its reason is set.")


# --------------------------------------------------------------------------------------
# The sampler a run draws with
# --------------------------------------------------------------------------------------


def sampler_record(conditional_residuals: ConditionalResidualConfig | None) -> Record:
    """The sampler stated in every artifact, checkpoint identity and draw identity."""

    if conditional_residuals is None:
        return {
            "contract_version": COMPONENT_SCENARIO_CONTRACT_VERSION,
            "residual_selection": "fold_uniform",
            "conditional_residual_fraction": None,
            "conditional_residual_minimum_rows": None,
        }
    return {
        "contract_version": conditional_residuals.contract_version,
        "residual_selection": "conditional_neighbourhood",
        "conditional_residual_fraction": conditional_residuals.fraction,
        "conditional_residual_minimum_rows": conditional_residuals.minimum_rows,
    }


def probe_contract_version(
    conditional_residuals: ConditionalResidualConfig | None, *, phase_c_contract: str = "v1"
) -> str:
    if phase_c_contract == "development_v2":
        return DEVELOPMENT_V2_PROBE_CONTRACT_VERSION
    return (
        PROBE_CONTRACT_VERSION
        if conditional_residuals is None
        else DEVELOPMENT_PROBE_CONTRACT_VERSION
    )


def pool_digest(pool: pd.DataFrame) -> str:
    """A digest of the decision pool a probe measures: the same players, prices and points.

    Row order does not matter; every value does, with expected points compared bit for bit.
    """

    frame = pool.loc[:, list(POOL_COLUMNS)].sort_values("player_id", kind="stable")
    rows = [
        {
            "player_id": str(row["player_id"]),
            "name": str(row["name"]),
            "team_id": str(row["team_id"]),
            "position": str(row["position"]),
            "price_tenths": int(row["price_tenths"]),
            "expected_points": float(row["expected_points"]).hex(),
        }
        for _, row in frame.iterrows()
    ]
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def draw_sampler_version(draw: ComponentScenarioDraw) -> str:
    """The sampler contract a draw declares; a draw without the key is the foundation one."""

    return str(
        draw.scenarios.diagnostics.get(
            "component_sampler_contract_version", draw.inputs.contract_version
        )
    )


def conditional_from_arguments(
    sampler: str, fraction: float | None, minimum_rows: int | None
) -> ConditionalResidualConfig | None:
    """The opt-in candidate sampler, or None for the frozen foundation sampler."""

    if sampler not in SAMPLER_CHOICES:
        raise ProbeError(f"--sampler must be one of {list(SAMPLER_CHOICES)}, got {sampler!r}.")
    if sampler == "foundation":
        if fraction is not None or minimum_rows is not None:
            raise ProbeError("conditional residual settings need --sampler conditional.")
        return None
    if fraction is None or minimum_rows is None:
        raise ProbeError(
            "--sampler conditional needs both --conditional-residual-fraction and "
            "--conditional-residual-minimum-rows."
        )
    return ConditionalResidualConfig(fraction=fraction, minimum_rows=minimum_rows)


# --------------------------------------------------------------------------------------
# One decision point
# --------------------------------------------------------------------------------------


def _ids(frame: pd.DataFrame) -> set[object]:
    return set(frame["player_id"].tolist())


def _candidate_record(
    rank: int, candidate: OptimizationResult, control: OptimizationResult
) -> Record:
    squad, eleven, captain = decision_signature(candidate)
    control_squad, control_eleven, control_captain = decision_signature(control)
    diagnostics = candidate.diagnostics
    return {
        "rank": rank,
        "squad_ids": [str(value) for value in squad],
        "eleven_ids": [str(value) for value in eleven],
        "captain_id": str(captain),
        "solver_status": candidate.solver_status.value,
        "tiebreak_attempted": diagnostics.get("tiebreak_attempted"),
        "tiebreak_completed": diagnostics.get("tiebreak_completed"),
        "solve_seconds": diagnostics.get("solve_time_seconds"),
        "objective": candidate.objective_value,
        "deterministic_gap": (
            None
            if control.objective_value is None or candidate.objective_value is None
            else control.objective_value - candidate.objective_value
        ),
        "squad_overlap": len(set(squad) & set(control_squad)),
        "eleven_overlap": len(set(eleven) & set(control_eleven)),
        "same_captain": bool(captain == control_captain),
        "bench_only_difference": bool(
            squad != control_squad and eleven == control_eleven and captain == control_captain
        ),
    }


def _diversity(candidates: Sequence[OptimizationResult], pool_size: int) -> Record:
    signatures = [decision_signature(candidate) for candidate in candidates]
    control = signatures[0]
    union: set[object] = set()
    for squad, _, _ in signatures:
        union.update(squad)
    objectives = [candidate.objective_value for candidate in candidates]
    last = objectives[-1]
    first = objectives[0]
    return {
        "distinct_signatures": len(set(signatures)),
        "distinct_squads": len({squad for squad, _, _ in signatures}),
        "distinct_elevens": len({eleven for _, eleven, _ in signatures}),
        "distinct_captains": len({captain for _, _, captain in signatures}),
        "bench_only_candidates": sum(
            bool(squad != control[0] and eleven == control[1] and captain == control[2])
            for squad, eleven, captain in signatures[1:]
        ),
        "player_union_size": len(union),
        "pool_size": pool_size,
        "delta_k": None if first is None or last is None else first - last,
    }


def _generate(
    pool: pd.DataFrame, config: OptimizationConfig, count: int
) -> tuple[SquadCandidateSet, float]:
    started = perf_counter()
    generated = generate_squad_candidates(pool, config, candidate_count=count)
    return generated, perf_counter() - started


def _same_decisions(first: SquadCandidateSet, second: SquadCandidateSet) -> bool:
    if (
        first.complete != second.complete
        or first.termination_status is not second.termination_status
    ):
        return False
    if len(first.candidates) != len(second.candidates):
        return False
    if not first.control.has_solution:
        return not second.control.has_solution
    return [decision_signature(c) for c in first.candidates] == [
        decision_signature(c) for c in second.candidates
    ] and [c.objective_value for c in first.candidates] == [
        c.objective_value for c in second.candidates
    ]


def _coverage(candidates: Sequence[OptimizationResult], covered: set[object]) -> list[bool]:
    return [_ids(candidate.selected_squad) <= covered for candidate in candidates]


def _score(
    candidates: Sequence[OptimizationResult], draw: ComponentScenarioDraw, covered: Sequence[bool]
) -> tuple[list[Record], float]:
    records: list[Record] = []
    total = 0.0
    for rank, (candidate, is_covered) in enumerate(zip(candidates, covered, strict=True)):
        if not is_covered:
            records.append({"rank": rank, "covered": False})
            continue
        started = perf_counter()
        scored = score_component_scenario_decision(candidate, draw)
        elapsed = perf_counter() - started
        total += elapsed
        utility = integer_mean_cvar(scored.total_points)
        records.append(
            {
                "rank": rank,
                "covered": True,
                "scoring_seconds": elapsed,
                "mean": utility.mean,
                "cvar": utility.cvar,
                "utility_int": utility.utility_int,
            }
        )
    return records, total


def _select(
    candidates: SquadCandidateSet,
    draw: ComponentScenarioDraw,
    pins: tuple[tuple[str, str], ...],
    *,
    development_only: bool = False,
) -> Record:
    started = perf_counter()
    selection = (
        select_development_candidate(candidates, draw, calibrated_versions=pins)
        if development_only
        else select_phase_e_candidate(
            candidates.candidates,
            draw,
            candidate_count_requested=candidates.candidate_count_requested,
            candidate_set_complete=candidates.complete,
            calibrated_versions=pins,
        )
    )
    return {
        "status": selection.selection_status.value,
        "selected_candidate_rank": selection.selected_candidate_rank,
        "candidate_count_proven": selection.candidate_count_proven,
        "candidate_count_scored": selection.candidate_count_scored,
        "utilities_int": [record.utility_int for record in selection.diagnostics],
        "seconds": perf_counter() - started,
    }


def _draw_identity(draw: ComponentScenarioDraw) -> Record:
    return {
        "scenario_fingerprint": draw.scenarios.scenario_fingerprint,
        "component_fingerprint": draw.component_fingerprint,
        "scenario_count": len(draw.scenarios.scenario_ids),
        "covered_player_count": int(draw.scenarios.scenario_points.shape[1]),
        "deterministic_seed": draw.scenarios.config.deterministic_seed,
        "component_sampler_contract_version": draw_sampler_version(draw),
        "residual_selection": draw.scenarios.diagnostics.get("residual_selection"),
        **(
            {"development_contract": draw.inputs.provenance.development_contract}
            if draw.inputs.provenance.development_contract is not None
            else {}
        ),
    }


def _probe_scoring(
    point: DecisionPoint,
    candidates: SquadCandidateSet,
    *,
    sensitivity_seeds: Sequence[int],
    warnings: list[str],
) -> Record:
    assert point.draw_factory is not None
    started = perf_counter()
    draw = point.draw_factory(0)
    draw_seconds = perf_counter() - started
    draw_columns: set[object] = {int(value) for value in draw.scenarios.scenario_points.columns}
    if point.covered_player_ids is not None and set(point.covered_player_ids) != draw_columns:
        warnings.append(
            f"{point.label}: the draw covers {len(draw_columns)} players but "
            f"{len(point.covered_player_ids)} were expected from the component rows."
        )
    covered = _coverage(candidates.candidates, draw_columns)
    scored, scoring_seconds = _score(candidates.candidates, draw, covered)

    production = _select(candidates, draw, PHASE_E_CALIBRATED_VERSIONS)
    # The selector identifies a draw by the sampler it declares, so the probe-only pin must
    # name that sampler: a foundation-shaped pin would send every candidate-sampler draw into
    # the not-calibrated fallback before any scenario was scored.
    probe_pin = ((draw.inputs.provenance.model_version, draw_sampler_version(draw)),)
    diagnostic = _select(candidates, draw, probe_pin, development_only=point.development_only)

    repeated_draw = point.draw_factory(0)
    repeated_selection = _select(
        candidates, repeated_draw, probe_pin, development_only=point.development_only
    )
    draw_repeat_identical = _draw_identity(repeated_draw) == _draw_identity(draw)
    selection_repeat_identical = (
        repeated_selection["status"] == diagnostic["status"]
        and repeated_selection["selected_candidate_rank"] == diagnostic["selected_candidate_rank"]
        and repeated_selection["utilities_int"] == diagnostic["utilities_int"]
    )

    by_seed: dict[str, Record] = {"0": diagnostic}
    changes = 0
    for seed in sensitivity_seeds:
        seeded = _select(
            candidates, point.draw_factory(seed), probe_pin, development_only=point.development_only
        )
        by_seed[str(seed)] = seeded
        if seeded["selected_candidate_rank"] != diagnostic["selected_candidate_rank"]:
            changes += 1

    return {
        "draw": _draw_identity(draw),
        "draw_seconds": draw_seconds,
        "candidates": scored,
        "candidates_covered": sum(covered),
        "candidates_eliminated": len(covered) - sum(covered),
        "control_covered": covered[0],
        "scoring_seconds_total": scoring_seconds,
        "selector_production": {
            **production,
            "pin": [list(pair) for pair in PHASE_E_CALIBRATED_VERSIONS],
            "note": (
                "production pin as declared; a fallback before scoring is an early return "
                "and its seconds are not scenario scoring time"
            ),
        },
        "selector_probe_pin": {
            **diagnostic,
            "pin": [list(pair) for pair in probe_pin],
            "note": (
                "probe-only pin equal to the draw's own provenance and declared sampler, used "
                "to reach the scenarios for repeatability and seed sensitivity; not the "
                "production pin and no calibration claim"
            ),
        },
        "draw_repeat_identical": draw_repeat_identical,
        "selection_repeat_identical": selection_repeat_identical,
        "seed_sensitivity": {
            "seeds": [0, *sensitivity_seeds],
            "selected_rank_by_seed": {
                seed: record["selected_candidate_rank"] for seed, record in by_seed.items()
            },
            "status_by_seed": {seed: record["status"] for seed, record in by_seed.items()},
            "selected_rank_changes": changes,
        },
    }


def probe_decision_point(
    point: DecisionPoint,
    *,
    candidate_counts: Sequence[int],
    sensitivity_seeds: Sequence[int] = SENSITIVITY_SEEDS,
    config: OptimizationConfig | None = None,
    scoring: bool = True,
) -> Record:
    """Probe one pool for every candidate count and return its JSON-ready record."""

    # The measurement limit when no caller names one (#590, #621).
    settings = measurement_optimization_config() if config is None else config
    warnings: list[str] = []
    runs: list[Record] = []
    pool = point.pool.loc[:, list(POOL_COLUMNS)].copy(deep=True)
    for count in candidate_counts:
        first, generation_seconds = _generate(pool, settings, count)
        second, repeat_seconds = _generate(pool, settings, count)
        control = first.control
        all_optimal = first.complete and all(
            candidate.solver_status is SolverStatus.OPTIMAL for candidate in first.candidates
        )
        run: Record = {
            "candidate_count": count,
            "generation_seconds": generation_seconds,
            "generation_seconds_repeat": repeat_seconds,
            "generation_repeat_identical": _same_decisions(first, second),
            "complete": first.complete,
            "termination_status": first.termination_status.value,
            "all_optimal": all_optimal,
            "candidates_found": len(first.candidates),
            "candidates": [],
            "diversity": None,
            "scoring": None,
            "scoring_unavailable_reason": None,
            "budget_seconds": None,
            "within_budget": None,
        }
        if not control.has_solution:
            # A named failure, kept in the artifact: the rule reads it as unproven and the
            # budget as not evaluable, and nothing later indexes a missing field.
            run["scoring_unavailable_reason"] = (
                f"the control could not be solved ({control.solver_status.value})"
            )
            runs.append(run)
            continue
        run["candidates"] = [
            _candidate_record(rank, candidate, control)
            for rank, candidate in enumerate(first.candidates)
        ]
        run["diversity"] = _diversity(first.candidates, len(pool))
        if point.covered_player_ids is not None:
            covered = _coverage(first.candidates, set(point.covered_player_ids))
            run["coverage_before_draw"] = {
                "candidates_covered": sum(covered),
                "candidates_eliminated": len(covered) - sum(covered),
                "control_covered": covered[0],
            }
        if not scoring:
            run["scoring_unavailable_reason"] = "scoring was not requested for this run"
        elif point.draw_factory is None:
            run["scoring_unavailable_reason"] = point.draw_unavailable_reason
        else:
            run["scoring"] = _probe_scoring(
                point, first, sensitivity_seeds=sensitivity_seeds, warnings=warnings
            )
            run["budget_seconds"] = generation_seconds + float(
                run["scoring"]["scoring_seconds_total"]
            )
            run["within_budget"] = run["budget_seconds"] <= BUDGET_SECONDS
        runs.append(run)
    return {
        "label": point.label,
        "kind": point.kind,
        "pool_size": len(pool),
        "draw_available": point.draw_factory is not None,
        "draw_unavailable_reason": point.draw_unavailable_reason,
        "runs": runs,
        "warnings": warnings,
        **({"source": point.source} if point.source is not None else {}),
    }


# --------------------------------------------------------------------------------------
# The preregistered candidate-count rule
# --------------------------------------------------------------------------------------


def _unique_matches(labels: Sequence[str], expected: Sequence[str] | None) -> bool:
    return (
        expected is not None
        and len(set(labels)) == len(labels)
        and sorted(labels) == sorted(expected)
    )


def candidate_count_rule(
    decision_points: Sequence[Record],
    candidate_counts: Sequence[int],
    *,
    expected_live_labels: Sequence[str] = E2_LIVE_LABELS,
    expected_fold_ids: Sequence[str] | None = None,
    phase_c_contract: str = "v1",
) -> Record:
    """Freeze historical K on the complete population; retain three live pool diagnostics.

    Every pool needs all three K records. Only historical folds enter the scoring budget
    and repeatability gate. V1 requires 137 folds; explicit v2 uses its computed eligible
    population. This rule establishes no prospective live readiness.
    """

    live_labels = [str(point["label"]) for point in decision_points if point["kind"] == "live"]
    fold_labels = [str(point["label"]) for point in decision_points if point["kind"] == "fold"]
    identities_complete = (
        _unique_matches(live_labels, expected_live_labels)
        and len(expected_live_labels) == 3
        and expected_fold_ids is not None
        and (
            bool(expected_fold_ids)
            if phase_c_contract == "development_v2"
            else len(expected_fold_ids) == E2_FOLD_COUNT
        )
        and _unique_matches(fold_labels, expected_fold_ids)
        and len(decision_points) == len(live_labels) + len(fold_labels)
    )
    counts_complete = sorted(set(candidate_counts)) == sorted(PHASE_E_CANDIDATE_COUNTS) and all(
        sorted(run["candidate_count"] for run in point["runs"]) == sorted(PHASE_E_CANDIDATE_COUNTS)
        for point in decision_points
    )

    per_count: dict[str, Record] = {}
    passing: list[int] = []
    for count in sorted(set(candidate_counts)):
        runs = [
            run
            for point in decision_points
            if point["kind"] == "fold"
            for run in point["runs"]
            if run["candidate_count"] == count
        ]
        optimal = bool(runs) and all(bool(run.get("all_optimal")) for run in runs)
        repeatable = bool(runs) and all(
            bool(run.get("generation_repeat_identical"))
            and (
                isinstance(run.get("scoring"), dict)
                and (
                    bool(run["scoring"].get("draw_repeat_identical"))
                    and bool(run["scoring"].get("selection_repeat_identical"))
                )
            )
            for run in runs
        )
        budgets = [run.get("within_budget") for run in runs]
        if runs and all(value is not None for value in budgets):
            budget = "within" if all(bool(value) for value in budgets) else "exceeded"
        else:
            budget = "not_evaluable"
        passes: bool | None = (
            None if budget == "not_evaluable" else optimal and repeatable and budget == "within"
        )
        if passes:
            passing.append(count)
        per_count[str(count)] = {
            "pools": len(runs),
            "all_optimal_and_complete": optimal,
            "repeatable": repeatable,
            "budget": budget,
            "passes": passes,
        }

    smallest = min(PHASE_E_CANDIDATE_COUNTS)
    smallest_passes = per_count.get(str(smallest), {}).get("passes")
    evaluable = bool(decision_points) and all(
        entry["passes"] is not None for entry in per_count.values()
    )
    k_on_probed = None if smallest_passes is not True else max(passing)
    if not identities_complete or not counts_complete:
        frozen = None
        reason = (
            f"E2 pool set incomplete: {len(live_labels)} live decision point(s) against "
            f"{list(expected_live_labels)} and {len(fold_labels)} fold(s) against "
            f"{'unknown' if expected_fold_ids is None else len(expected_fold_ids)} expected, "
            f"candidate counts {sorted(set(candidate_counts))} against "
            f"{list(PHASE_E_CANDIDATE_COUNTS)}; nothing is frozen from a partial probe"
        )
    elif not evaluable:
        frozen = None
        reason = (
            "E2 pool set complete but not evaluable on every historical fold (scoring or budget "
            "unavailable somewhere); nothing is frozen"
        )
    elif smallest_passes is not True:
        frozen = None
        reason = f"K={smallest} failed the rule on the E2 pool set; Phase E is not enabled"
    else:
        frozen = k_on_probed
        reason = "largest K proven, repeatable and within budget on every historical E2 fold"
    return {
        "preregistration_version": PREREGISTRATION_VERSION,
        "gating_population": (
            "phase_c_development_v2_eligible_folds_only"
            if phase_c_contract == "development_v2"
            else "binding_development_folds_only"
        ),
        "live_readiness_established": False,
        "candidate_counts": sorted(set(candidate_counts)),
        "required_candidate_counts": list(PHASE_E_CANDIDATE_COUNTS),
        "per_candidate_count": per_count,
        "live_labels": live_labels,
        "expected_live_labels": list(expected_live_labels),
        "fold_labels": fold_labels,
        "expected_fold_count": None if expected_fold_ids is None else len(expected_fold_ids),
        "pool_set_complete": identities_complete and counts_complete,
        "k_passing_on_probed_pools": k_on_probed,
        "frozen_k": frozen,
        "frozen_k_reason": reason,
    }


# --------------------------------------------------------------------------------------
# Real inputs: historical folds and live decision points
# --------------------------------------------------------------------------------------


def _target(fold_id: str) -> ScenarioTarget:
    season, separator, gameweek = fold_id.rpartition("-gw")
    if not separator:
        raise ProbeError(f"Invalid fold id {fold_id!r}.")
    return ScenarioTarget(season=season, gameweek=int(gameweek))


def outcome_free_control_projection(
    panel: pd.DataFrame,
    decision: Any,
    builder: Callable[[pd.DataFrame, Any], PredictionSnapshot | pd.DataFrame],
) -> pd.DataFrame:
    """The walk-forward control projection with the decision gameweek's outcomes blanked.

    ``rows_through`` is the builder's normal view: rows up to and including the decision
    gameweek, which carries that gameweek's pre-match columns. Its realized columns are set to
    missing here before the builder runs, so the projection cannot read them even by accident,
    and no realized reader is called at all.
    """

    visible = rows_through(panel, decision).copy(deep=True)
    current = (visible["season"].astype("string") == str(decision.season)) & (
        visible["gameweek"] == decision.gameweek
    )
    for column in REALIZED_COLUMNS:
        if column in visible.columns:
            visible.loc[current, column] = np.nan
    built = builder(visible, decision)
    table = built.validated_copy().table if isinstance(built, PredictionSnapshot) else built
    if not isinstance(table, pd.DataFrame):
        raise ProbeError(f"{decision.fold_id}: the projection builder returned no table.")
    return table.loc[:, ["player_id", "expected_points"]].copy(deep=True)


def fold_projection_roster(
    rows: pd.DataFrame, roster: pd.DataFrame, fold_id: str, control_projection: pd.DataFrame
) -> pd.DataFrame:
    """The fold's full decision roster: Phase C component points, control points elsewhere.

    This is the projection half of ``prepare_phase_c_component_folds``, without its realized
    half. A direct-control row has no component prediction and takes the control's expected
    points, exactly as the binding run's pool did; no player is removed.
    """

    current = rows.loc[rows["fold_id"].astype("string") == fold_id]
    names = roster.loc[
        roster["fold_id"].astype("string") == fold_id,
        ["player_id", "name", "team_id", "position", "price_tenths"],
    ].copy(deep=True)
    fallback = control_projection.loc[:, ["player_id", "expected_points"]]
    if fallback.empty or bool(fallback["player_id"].duplicated().any()):
        raise ProbeError(f"{fold_id}: the control projection is empty or duplicated.")
    merged = current.loc[:, ["player_id", "control_expected_points"]].merge(
        fallback, on="player_id", how="left", validate="one_to_one"
    )
    if bool(merged["expected_points"].isna().any()) or len(merged) != len(fallback):
        raise ProbeError(f"{fold_id}: the control projection does not cover the handoff roster.")
    points = merged["control_expected_points"].fillna(merged["expected_points"])
    projections = names.copy(deep=True)
    projections["expected_points"] = projections["player_id"].map(
        dict(zip(merged["player_id"], points, strict=True))
    )
    if bool(projections["expected_points"].isna().any()):
        raise ProbeError(f"{fold_id}: unresolved expected points on the decision roster.")
    return projections.loc[:, list(POOL_COLUMNS)].reset_index(drop=True)


def fold_pool_and_inputs(
    rows: pd.DataFrame, projections: pd.DataFrame, fold_id: str
) -> tuple[pd.DataFrame, pd.DataFrame, frozenset[int]]:
    """Return the fold's full pool, its component-row scenario inputs and the covered ids.

    ``rows`` are the Phase C handoff rows of this fold and ``projections`` the fold's decision
    roster with expected points. Only projection and component columns are read; no target or
    realized column is carried anywhere.
    """

    pool = projections.loc[:, list(POOL_COLUMNS)].copy(deep=True)
    current = rows.loc[rows["fold_id"].astype("string") == fold_id]
    component = current.loc[
        current["composition_route"].astype("string") == COMPONENT_MODEL_ROUTE,
        [
            "player_id",
            "fixture_count",
            "appearance_probability",
            "expected_minutes_if_appearance",
            "raw_expected_points_if_appearance",
            "composition_route",
            "evidence_status",
        ],
    ]
    joined = (
        component.merge(pool, on="player_id", how="inner", validate="one_to_one")
        .sort_values("player_id", kind="stable")
        .reset_index(drop=True)
    )
    if len(joined) != len(component):
        raise ProbeError(
            f"{fold_id}: {len(component) - len(joined)} component row(s) have no roster entry."
        )
    return pool, joined, frozenset(int(value) for value in joined["player_id"])


def _fold_point(
    handoff: PhaseCComponentHandoff,
    fold_id: str,
    projections: pd.DataFrame,
    *,
    conditional_residuals: ConditionalResidualConfig | None = None,
) -> DecisionPoint:
    pool, joined, covered = fold_pool_and_inputs(handoff.rows, projections, fold_id)
    target = _target(fold_id)
    settings = ScenarioConfig()
    history = handoff.rows.loc[handoff.rows["fold_id"].astype("string") < fold_id]
    try:
        residuals = paired_conditional_residuals(
            history, target=target, min_history_folds=settings.min_history_folds
        )
    except ScenarioValidationError as error:
        return DecisionPoint(
            label=fold_id,
            kind="fold",
            pool=pool,
            draw_unavailable_reason=f"no residual pool: {error}",
            covered_player_ids=covered,
        )
    snapshot = prepare_optimizer_projection(
        joined.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]],
        joined.loc[:, ["player_id", "expected_points"]],
        PredictionProvenance(
            model_name=handoff.model_version,
            model_version=handoff.model_version,
            feature_contract_version=handoff.feature_contract_version,
            training_cutoff=fold_id,
            training_data_fingerprint=handoff.table_sha256,
        ),
    )
    table = joined.loc[:, list(COMPONENT_INPUT_COLUMNS)]

    def factory(seed: int) -> ComponentScenarioDraw:
        inputs = ComponentScenarioInputs(
            table=table,
            provenance=ComponentScenarioProvenance(
                phase_c_table_sha=handoff.table_sha256,
                roster_sha=handoff.roster_sha256,
                model_version=handoff.model_version,
                feature_contract_version=handoff.feature_contract_version,
                target_contract_version=handoff.target_contract_version,
                dataset_contract_version=handoff.dataset_contract_version,
                season=target.season,
                target_gameweek=target.gameweek,
                deterministic_seed=seed,
                development_contract=handoff.development_contract,
            ),
        )
        return sample_component_scenarios(
            inputs,
            snapshot,
            residuals,
            target,
            ScenarioConfig(deterministic_seed=seed),
            conditional_residuals=conditional_residuals,
        )

    return DecisionPoint(
        label=fold_id,
        kind="fold",
        pool=pool,
        draw_factory=factory,
        covered_player_ids=covered,
        development_only=handoff.development_contract is not None,
    )


def binding_fold_ids(handoff: PhaseCComponentHandoff) -> tuple[str, ...]:
    """The preregistered 137-fold population, derived exactly as the binding runner does."""

    ordered = tuple(str(value) for value in handoff.rows["fold_id"].drop_duplicates())
    eligible = tuple(
        fold_id
        for fold_id in ordered[len(HISTORY_BURN_IN_FOLDS) :]
        if fold_id not in DIRECT_CONTROL_ABSTENTIONS
    )
    if len(eligible) != BINDING_FOLD_COUNT:
        raise ProbeError(
            f"the handoff yields {len(eligible)} binding folds, not {BINDING_FOLD_COUNT}."
        )
    return eligible


def fold_history_seasons(handoff: PhaseCComponentHandoff) -> tuple[str, ...]:
    if handoff.development_contract is None:
        return HISTORY_SEASONS
    seasons = {str(value) for value in handoff.rows["season"].dropna().unique()}
    outside = seasons - set(binding.DEVELOPMENT_HISTORY_SEASONS[1:])
    if outside:
        raise ProbeError(f"development handoff seasons outside the v2 scope: {sorted(outside)!r}.")
    return (
        binding.DEVELOPMENT_HISTORY_SEASONS[0],
        *(season for season in binding.DEVELOPMENT_HISTORY_SEASONS[1:] if season in seasons),
    )


def prepare_development_population(
    handoff: PhaseCComponentHandoff,
    archive_root: Path,
    *,
    requested: Sequence[str] | None,
) -> tuple[dict[str, pd.DataFrame], int, Record]:
    """Apply D v2 eligibility to outcome-free control pools, without scoring outcomes.

    A pilot prepares only its requested folds and never claims the full eligible population.
    For each decision the history test receives strictly earlier rows; even eligibility does
    not inspect that decision's observed appearance, minutes or points.
    """

    ordered = tuple(sorted(str(value) for value in handoff.rows["fold_id"].drop_duplicates()))
    history_eligible: list[str] = []
    burn_in: list[str] = []
    for fold_id in ordered:
        history = handoff.rows.loc[handoff.rows["fold_id"].astype("string") < fold_id]
        excluded, eligible = binding._development_population(
            history, (fold_id,), min_history_folds=ScenarioConfig().min_history_folds
        )
        burn_in.extend(excluded)
        history_eligible.extend(eligible)
    if requested is not None:
        if not requested or len(set(requested)) != len(requested):
            raise ProbeError("--fold must name distinct development fold ids.")
        invalid = sorted(set(requested) - set(history_eligible))
        if invalid:
            raise ProbeError(f"--fold names unknown or history-ineligible folds: {invalid!r}.")
    selected = (
        history_eligible
        if requested is None
        else [fold_id for fold_id in history_eligible if fold_id in requested]
    )
    projections, panel_rows = prepare_fold_projections(handoff, selected, archive_root)
    direct_control: list[str] = []
    eligible_ids: list[str] = []
    for fold_id in selected:
        result = optimize_squad(projections[fold_id], measurement_optimization_config())
        if not result.has_solution:
            raise ProbeError(
                f"{fold_id}: development eligibility control could not be solved "
                f"({result.solver_status.value}); the population is unresolved."
            )
        selected_rows = handoff.rows.loc[
            handoff.rows["fold_id"].eq(fold_id)
            & handoff.rows["player_id"].isin(result.selected_squad["player_id"])
        ]
        if bool(selected_rows["composition_route"].eq(DIRECT_CONTROL_ROUTE).any()):
            direct_control.append(fold_id)
        else:
            eligible_ids.append(fold_id)
    population: Record = {
        "all_fold_ids": list(ordered),
        "history_burn_in_fold_ids": burn_in,
        "history_eligible_fold_ids": history_eligible,
        "eligible_fold_ids": eligible_ids,
        "direct_control_abstentions": direct_control,
        "eligibility_complete": requested is None,
    }
    return {fold: projections[fold] for fold in eligible_ids}, panel_rows, population


def prepare_fold_projections(
    handoff: PhaseCComponentHandoff, fold_ids: Sequence[str], archive_root: Path
) -> tuple[dict[str, pd.DataFrame], int]:
    """Outcome-free decision rosters per fold: plain frames a worker process can receive."""

    history_seasons = fold_history_seasons(handoff)
    panel = build_panel(archive_root, seasons=history_seasons)
    decisions = {
        decision.fold_id: decision
        for decision in walk_forward_decision_points(panel, seasons=history_seasons[1:])
    }
    builder = make_ridge_projection_builder(cross_season=CrossSeasonConfig())
    projections: dict[str, pd.DataFrame] = {}
    for fold_id in fold_ids:
        if fold_id not in decisions:
            raise ProbeError(f"fold {fold_id!r} has no walk-forward decision point.")
        control = outcome_free_control_projection(panel, decisions[fold_id], builder)
        projections[fold_id] = fold_projection_roster(
            handoff.rows, handoff.roster, fold_id, control
        )
    return projections, len(panel)


def fold_decision_points(
    handoff: PhaseCComponentHandoff,
    fold_ids: Sequence[str],
    archive_root: Path,
    *,
    conditional_residuals: ConditionalResidualConfig | None = None,
) -> tuple[list[DecisionPoint], int]:
    """Build fold pools from outcome-free control projections and the Phase C handoff."""

    projections, panel_rows = prepare_fold_projections(handoff, fold_ids, archive_root)
    points = [
        _fold_point(
            handoff, fold_id, projections[fold_id], conditional_residuals=conditional_residuals
        )
        for fold_id in fold_ids
    ]
    return points, panel_rows


def live_point_from_capture(
    snapshot_root: Path,
    spec: str,
    *,
    component_handoff: PhaseCComponentHandoff | None = None,
    archive_root: Path = DEFAULT_ARCHIVE_ROOT,
    binding_evidence: PhaseDBindingEvidence | None = None,
) -> DecisionPoint:
    """``SEASON:GAMEWEEK:SNAPSHOT_ID:HANDOFF_PATH``: the decide phase's own projection."""

    parts = spec.split(":", 3)
    if len(parts) != 4:
        raise ProbeError(
            f"--live-decision needs SEASON:GAMEWEEK:SNAPSHOT_ID:HANDOFF, got {spec!r}."
        )
    season, gameweek, snapshot_id, handoff_path = parts
    snapshot = read_snapshot(snapshot_root, snapshot_id)
    inputs = read_inputs(snapshot, season=season, gameweek=int(gameweek))
    handoff = read_projection_handoff(Path(handoff_path))
    if component_handoff is not None:
        from scripts._phase_e_live import live_component_decision

        if (handoff.season, handoff.gameweek) != (season, int(gameweek)):
            raise ProbeError("The requested live decision differs from the projection handoff.")
        if binding_evidence is None:
            raise ProbeError("Live components require Phase D binding evidence.")
        return live_component_decision(
            snapshot,
            handoff,
            component_handoff,
            archive_root,
            binding_evidence=binding_evidence,
        )
    table = project(inputs, in_season=handoff).table
    return DecisionPoint(
        label=f"{season}-gw{int(gameweek):02d}",
        kind="live",
        pool=table.loc[:, list(POOL_COLUMNS)].copy(deep=True),
        draw_unavailable_reason=LIVE_DRAW_UNAVAILABLE,
    )


def live_point_from_csv(spec: str) -> DecisionPoint:
    """``LABEL=PATH``: a recorded decision pool, such as a ledger's ``projections.csv``."""

    label, separator, path = spec.partition("=")
    if not separator or not label.strip() or not path.strip():
        raise ProbeError(f"--live-pool needs LABEL=PATH, got {spec!r}.")
    frame = pd.read_csv(path, float_precision="round_trip")
    missing = [name for name in POOL_COLUMNS if name not in frame.columns]
    if missing:
        raise ProbeError(f"{path}: pool is missing {missing!r}.")
    return DecisionPoint(
        label=label.strip(),
        kind="live",
        pool=frame.loc[:, list(POOL_COLUMNS)].copy(deep=True),
        draw_unavailable_reason=LIVE_DRAW_UNAVAILABLE,
    )


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--table", type=Path, help="Phase C component OOF table")
    parser.add_argument("--roster", type=Path, help="Phase C decision roster")
    parser.add_argument("--manifest", type=Path, help="Phase C component manifest")
    parser.add_argument("--phase-c-contract", choices=binding.PHASE_C_CONTRACTS, default="v1")
    for name in ("table", "roster", "manifest"):
        parser.add_argument(f"--expected-{name}-sha256", help="pin the Phase C v2 A reference")
    parser.add_argument("--archive-root", type=Path, default=DEFAULT_ARCHIVE_ROOT)
    parser.add_argument("--fold", action="append", default=[], help="fold id to probe; repeatable")
    parser.add_argument(
        "--all-binding-folds", action="store_true", help="probe the 137-fold population"
    )
    parser.add_argument(
        "--all-development-folds",
        action="store_true",
        help="probe every eligible fold of the pinned Phase C development_v2 handoff",
    )
    parser.add_argument("--snapshot-root", type=Path, default=DEFAULT_SNAPSHOT_ROOT)
    parser.add_argument("--binding", type=Path, help="calibrated Phase D evidence for live draws")
    parser.add_argument(
        "--live-components",
        action="store_true",
        help="rebuild GW2/GW3 draws from original captures and the frozen Phase C handoff",
    )
    parser.add_argument(
        "--live-decision",
        action="append",
        default=[],
        help="SEASON:GAMEWEEK:SNAPSHOT_ID:HANDOFF_PATH",
    )
    parser.add_argument("--live-pool", action="append", default=[], help="LABEL=PATH to a pool CSV")
    parser.add_argument(
        "--candidate-counts", type=int, nargs="+", default=list(PHASE_E_CANDIDATE_COUNTS)
    )
    parser.add_argument("--sensitivity-seeds", type=int, nargs="*", default=list(SENSITIVITY_SEEDS))
    parser.add_argument("--skip-scoring", action="store_true", help="generation and coverage only")
    parser.add_argument(
        "--sampler",
        choices=SAMPLER_CHOICES,
        default="foundation",
        help="the component sampler every draw uses; conditional is a development probe",
    )
    parser.add_argument(
        "--conditional-residual-fraction",
        type=float,
        default=None,
        help="candidate sampler: fraction of a source fold's rows a player may draw from",
    )
    parser.add_argument(
        "--conditional-residual-minimum-rows",
        type=int,
        default=None,
        help="candidate sampler: the smallest such window, whole fold when the fold is smaller",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="pools probed concurrently in separate processes; CP-SAT keeps one search worker",
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        default=None,
        help="directory for per-pool checkpoints bound to this run's identity",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="reuse complete checkpoints of the same run identity in --checkpoint-dir",
    )
    parser.add_argument("--json-output", type=Path, required=True)
    return parser.parse_args(argv)


def _validate(arguments: argparse.Namespace) -> None:
    if arguments.all_development_folds:
        if arguments.phase_c_contract != "development_v2":
            raise ProbeError("--all-development-folds needs --phase-c-contract development_v2.")
        if arguments.all_binding_folds:
            raise ProbeError("choose only one all-folds flag.")
    if arguments.phase_c_contract == "development_v2":
        if arguments.all_binding_folds:
            raise ProbeError(
                "development_v2 uses --all-development-folds, not --all-binding-folds."
            )
        if arguments.live_components or arguments.binding is not None:
            raise ProbeError("development_v2 cannot use binding evidence or live component draws.")
        if not (arguments.fold or arguments.all_development_folds):
            raise ProbeError("development_v2 needs --fold or --all-development-folds.")
        if arguments.sampler != "conditional":
            raise ProbeError(
                "development_v2 needs --sampler conditional and its explicit settings."
            )
    elif any(
        getattr(arguments, f"expected_{name}_sha256") is not None
        for name in ("table", "roster", "manifest")
    ):
        raise ProbeError("expected SHA-256 pins apply to --phase-c-contract development_v2 only.")
    unsupported = sorted(set(arguments.candidate_counts) - set(PHASE_E_CANDIDATE_COUNTS))
    if unsupported or not arguments.candidate_counts:
        raise ProbeError(
            f"candidate counts must be drawn from {list(PHASE_E_CANDIDATE_COUNTS)}, got "
            f"{arguments.candidate_counts!r}."
        )
    bad_seeds = sorted(set(arguments.sensitivity_seeds) - set(SENSITIVITY_SEEDS))
    if bad_seeds:
        raise ProbeError(f"sensitivity seeds must be drawn from {list(SENSITIVITY_SEEDS)}.")
    wants_folds = (
        bool(arguments.fold) or arguments.all_binding_folds or arguments.all_development_folds
    )
    handoff_given = all(
        value is not None for value in (arguments.table, arguments.roster, arguments.manifest)
    )
    if wants_folds and not handoff_given:
        raise ProbeError("fold probes need --table, --roster and --manifest.")
    if not (wants_folds or arguments.live_decision or arguments.live_pool):
        raise ProbeError(
            "nothing to probe: give --fold, --all-binding-folds, --live-decision or --live-pool."
        )
    if isinstance(arguments.workers, bool) or arguments.workers < 1:
        raise ProbeError("--workers must be a positive integer.")
    if (arguments.workers > 1 or arguments.resume) and arguments.checkpoint_dir is None:
        raise ProbeError("--workers above 1 and --resume need --checkpoint-dir.")
    if arguments.checkpoint_dir is not None and (
        arguments.live_decision or arguments.live_components
    ):
        raise ProbeError(
            "checkpointed runs take recorded --live-pool files; --live-decision is probed "
            "in-process without checkpoints."
        )
    if arguments.json_output.exists():
        raise ProbeError(
            f"{arguments.json_output} already exists; an E2 artifact is never replaced."
        )


def _summary_line(point: Record) -> str:
    parts = [f"{point['label']} ({point['kind']}, pool {point['pool_size']})"]
    for run in point["runs"]:
        scoring = run.get("scoring")
        scored = (
            "scoring n/a"
            if not isinstance(scoring, dict)
            else (
                f"scoring {float(scoring['scoring_seconds_total']):.1f}s, "
                f"production {scoring['selector_production']['status']}, "
                f"probe-pin {scoring['selector_probe_pin']['status']} "
                f"rank {scoring['selector_probe_pin']['selected_candidate_rank']}, "
                f"seed changes {scoring['seed_sensitivity']['selected_rank_changes']}"
            )
        )
        diversity = run.get("diversity") or {}
        parts.append(
            f"  K={run['candidate_count']}: {run['candidates_found']} found, "
            f"{run['termination_status']}, gen {float(run['generation_seconds']):.1f}s, "
            f"distinct {diversity.get('distinct_signatures')}, "
            f"bench-only {diversity.get('bench_only_candidates')}, {scored}"
        )
    return "\n".join(parts)


# --------------------------------------------------------------------------------------
# Pools probed one per process, each checkpointed under the run identity
# --------------------------------------------------------------------------------------

_WORKER: dict[str, Any] = {}


def _worker_initialize(state: Record) -> None:
    _WORKER.clear()
    _WORKER.update(state)


def _build_point(state: Record, label: str) -> DecisionPoint:
    live_specs: dict[str, str] = state["live_specs"]
    if label in live_specs:
        return live_point_from_csv(f"{label}={live_specs[label]}")
    return _fold_point(
        state["handoff"],
        label,
        state["fold_projections"][label],
        conditional_residuals=state["conditional_residuals"],
    )


def _probe_label(label: str) -> Record:
    """Probe one pool count by count, checkpointing after each count under the run identity.

    The pool is rebuilt here and digested before any checkpoint is read: a checkpoint is
    reused only for the very pool this run prepared for its label.
    """

    state = _WORKER
    store: CheckpointStore | None = state["store"]
    counts: list[int] = list(state["candidate_counts"])
    point = _build_point(state, label)
    digest = pool_digest(point.pool)
    expected_digest = state["pool_digests"].get(label)
    if expected_digest is not None and digest != expected_digest:
        raise CheckpointError(
            f"{label}: the pool built in the worker differs from the one the coordinator prepared."
        )
    existing = store.load(label, pool_sha256=digest) if store is not None else None
    completed: list[int] = list(existing["completed_counts"]) if existing else []
    runs: list[Record] = list(existing["record"]["runs"]) if existing else []
    warnings: list[str] = list(existing["record"]["warnings"]) if existing else []
    record: Record | None = existing["record"] if existing else None
    if record is not None and all(count in completed for count in counts):
        return record
    order = {count: index for index, count in enumerate(counts)}
    for count in counts:
        if count in completed:
            continue
        partial = probe_decision_point(
            point,
            candidate_counts=(count,),
            sensitivity_seeds=state["sensitivity_seeds"],
            scoring=state["scoring"],
        )
        runs.extend(partial["runs"])
        warnings.extend(partial["warnings"])
        completed.append(count)
        record = {
            **partial,
            "runs": sorted(runs, key=lambda run: order[int(run["candidate_count"])]),
            "warnings": warnings,
        }
        if store is not None:
            store.save(
                label,
                kind=point.kind,
                completed_counts=completed,
                record=record,
                pool_sha256=digest,
            )
    assert record is not None
    return record


def _dispatch(
    labels: Sequence[str],
    state: Record,
    *,
    workers: int,
    status_directory: Path | None,
    identity: Record,
) -> tuple[dict[str, Record], dict[str, str]]:
    """Run every label, keep every failure by name, and never let one pool hide another."""

    records: dict[str, Record] = {}
    failures: dict[str, str] = {}
    started = perf_counter()
    started_at = utc_now()

    def publish(status: str) -> None:
        if status_directory is not None:
            write_status(
                status_directory,
                status=status,
                identity=identity,
                workers=workers,
                expected_labels=len(labels),
                completed_labels=[label for label in labels if label in records],
                failed_labels=failures,
                started_at_utc=started_at,
                elapsed_seconds=perf_counter() - started,
            )

    def finish(label: str) -> None:
        if label in records:
            print(_summary_line(records[label]), flush=True)
        else:
            print(f"{label}: failed: {failures[label]}", flush=True)
        publish("running")

    publish("running")
    if workers == 1:
        _worker_initialize(state)
        for label in labels:
            try:
                records[label] = _probe_label(label)
            except Exception as error:  # a pool failure is recorded, never hidden
                failures[label] = f"{type(error).__name__}: {error}"
            finish(label)
    else:
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_worker_initialize,
            initargs=(state,),
        ) as executor:
            pending = {executor.submit(_probe_label, label): label for label in labels}
            while pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    label = pending.pop(future)
                    try:
                        records[label] = future.result()
                    except Exception as error:  # a worker failure is recorded, never hidden
                        failures[label] = f"{type(error).__name__}: {error}"
                    finish(label)
    publish("failed" if failures else "completed")
    return records, failures


def _run_identity(
    arguments: argparse.Namespace,
    conditional_residuals: ConditionalResidualConfig | None,
    source: Record | None,
    provenance: Mapping[str, object],
    *,
    population: Record | None = None,
    measured_fold_ids: Sequence[str] = (),
) -> Record:
    """Everything a checkpoint must share with the run that reuses it.

    The execution settings are part of it because the recorded timings, and therefore the
    budget rule, depend on how many pools ran at once and on how many threads each had.
    """

    return {
        "contract_version": probe_contract_version(
            conditional_residuals, phase_c_contract=arguments.phase_c_contract
        ),
        **(
            {
                "phase_c_contract": arguments.phase_c_contract,
                "population": population,
                "measured_fold_ids": list(measured_fold_ids),
            }
            if arguments.phase_c_contract == "development_v2"
            else {}
        ),
        "sampler": sampler_record(conditional_residuals),
        "candidate_counts": sorted(set(arguments.candidate_counts)),
        "sensitivity_seeds": list(arguments.sensitivity_seeds),
        "budget_seconds": BUDGET_SECONDS,
        "scoring_requested": not arguments.skip_scoring,
        "source": source,
        "archive": {
            "archive_commit": provenance.get("archive_commit"),
            "archive_manifest_sha256": provenance.get("archive_manifest_sha256"),
        },
        "repository_commit": provenance.get("repository_commit"),
        # What this probe solves under, not the dataclass default. The two were the same
        # before and are not any more, and a record that named the wrong one would be a
        # record about a run that did not happen.
        "optimization_config": jsonable(measurement_optimization_config()),
        "scenario_config": jsonable(ScenarioConfig()),
        "execution": {
            "workers": int(arguments.workers),
            "blas_threads": {name: os.environ.get(name) for name in BLAS_THREAD_VARIABLES},
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    try:
        _validate(arguments)
        conditional_residuals = conditional_from_arguments(
            arguments.sampler,
            arguments.conditional_residual_fraction,
            arguments.conditional_residual_minimum_rows,
        )
        development = (
            binding._development_from_arguments(arguments)
            if arguments.phase_c_contract == "development_v2"
            else None
        )
        points: list[DecisionPoint] = []
        panel_rows = 0
        expected_fold_ids: tuple[str, ...] | None = None
        live_handoff = None
        source: Record | None = None
        live_evidence = None
        fold_projections: dict[str, pd.DataFrame] = {}
        fold_ids: list[str] = []
        live_specs: dict[str, str] = {}
        population: Record | None = None
        history_seasons: tuple[str, ...] = HISTORY_SEASONS
        preparation_started = perf_counter()
        if arguments.live_components:
            if not arguments.live_decision or not all(
                (arguments.table, arguments.roster, arguments.manifest)
            ):
                raise ProbeError(
                    "--live-components requires --live-decision and --table/--roster/--manifest."
                )
            if arguments.binding is None:
                raise ProbeError("--live-components requires --binding.")
            live_evidence = load_phase_d_binding(arguments.binding)
            if live_evidence.status != "calibrated_internal":
                raise ProbeError(
                    "Live component draws require calibrated_internal Phase D evidence."
                )
            live_handoff = read_phase_c_component_handoff(
                arguments.table, arguments.roster, arguments.manifest
            )
            source = {
                "table_sha256": live_handoff.table_sha256,
                "roster_sha256": live_handoff.roster_sha256,
                "manifest_sha256": live_handoff.manifest_sha256,
            }
        for spec in arguments.live_pool:
            label, separator, path = spec.partition("=")
            if not separator or not label.strip() or not path.strip():
                raise ProbeError(f"--live-pool needs LABEL=PATH, got {spec!r}.")
            if label.strip() in live_specs:
                raise ProbeError(f"--live-pool label {label.strip()!r} is given twice.")
            live_specs[label.strip()] = path.strip()
        for spec in arguments.live_decision:
            points.append(
                live_point_from_capture(
                    arguments.snapshot_root,
                    spec,
                    component_handoff=live_handoff,
                    archive_root=arguments.archive_root,
                    binding_evidence=live_evidence,
                )
            )
        handoff = None
        if arguments.fold or arguments.all_binding_folds or arguments.all_development_folds:
            handoff = (
                binding._read_handoff(arguments, development)
                if development is not None
                else read_phase_c_component_handoff(
                    arguments.table, arguments.roster, arguments.manifest
                )
            )
            source = {
                "table_sha256": handoff.table_sha256,
                "roster_sha256": handoff.roster_sha256,
                "manifest_sha256": handoff.manifest_sha256,
            }
            if development is not None:
                source.update(
                    {
                        "development_contract": handoff.development_contract,
                        "model_version": handoff.model_version,
                        "feature_contract_version": handoff.feature_contract_version,
                        "target_contract_version": handoff.target_contract_version,
                        "dataset_contract_version": handoff.dataset_contract_version,
                        "weighting": handoff.weighting,
                    }
                )
                fold_projections, panel_rows, population = prepare_development_population(
                    handoff,
                    arguments.archive_root,
                    requested=None if arguments.all_development_folds else arguments.fold,
                )
                fold_ids = list(fold_projections)
                expected_fold_ids = (
                    tuple(population["eligible_fold_ids"])
                    if population["eligibility_complete"]
                    else None
                )
                history_seasons = fold_history_seasons(handoff)
            else:
                expected_fold_ids = binding_fold_ids(handoff)
                fold_ids = (
                    list(expected_fold_ids) if arguments.all_binding_folds else list(arguments.fold)
                )
                fold_projections, panel_rows = prepare_fold_projections(
                    handoff, fold_ids, arguments.archive_root
                )
        preparation_seconds = perf_counter() - preparation_started

        if arguments.workers > 1:
            # One BLAS thread per process: concurrency is the number of pools, not threads.
            for name in BLAS_THREAD_VARIABLES:
                os.environ.setdefault(name, "1")
        metadata = artifact_metadata(panel_rows=panel_rows, history_seasons=history_seasons)
        provenance = metadata["provenance"]
        assert isinstance(provenance, dict)
        identity = _run_identity(
            arguments,
            conditional_residuals,
            source,
            provenance,
            population=population,
            measured_fold_ids=fold_ids,
        )
        pool_digests: dict[str, str] = {
            label: pool_digest(live_point_from_csv(f"{label}={path}").pool)
            for label, path in live_specs.items()
        }
        pool_digests.update({label: pool_digest(fold_projections[label]) for label in fold_ids})
        store: CheckpointStore | None = None
        resumed_labels: list[str] = []
        labels = [*live_specs, *fold_ids]
        if arguments.checkpoint_dir is not None:
            store = CheckpointStore(arguments.checkpoint_dir, identity)
            store.refuse_foreign_work(pool_digests)
            present = [label for label in labels if store.path(label).exists()]
            if present and not arguments.resume:
                raise ProbeError(
                    f"{arguments.checkpoint_dir} already holds {len(present)} checkpoint(s) of "
                    "this run identity; give --resume to continue that run."
                )
            for label in present:
                checkpoint = store.load(label, pool_sha256=pool_digests[label])
                if checkpoint is not None and sorted(checkpoint["completed_counts"]) == sorted(
                    set(arguments.candidate_counts)
                ):
                    resumed_labels.append(label)
        state: Record = {
            "handoff": handoff,
            "fold_projections": fold_projections,
            "live_specs": live_specs,
            "pool_digests": pool_digests,
            "conditional_residuals": conditional_residuals,
            "candidate_counts": list(arguments.candidate_counts),
            "sensitivity_seeds": list(arguments.sensitivity_seeds),
            "scoring": not arguments.skip_scoring,
            "store": store,
        }

        # Capture-based live decisions carry snapshot objects; they are probed in-process.
        records: list[Record] = []
        for point in points:
            record = probe_decision_point(
                point,
                candidate_counts=arguments.candidate_counts,
                sensitivity_seeds=arguments.sensitivity_seeds,
                scoring=not arguments.skip_scoring,
            )
            print(_summary_line(record), flush=True)
            records.append(record)
        dispatched, failures = _dispatch(
            labels,
            state,
            workers=arguments.workers,
            status_directory=arguments.checkpoint_dir,
            identity=identity,
        )
        if failures:
            raise ProbeError(
                f"{len(failures)} pool(s) failed and no artifact was written: "
                + "; ".join(f"{label}: {reason}" for label, reason in failures.items())
            )
        records.extend(dispatched[label] for label in labels)
        rule = candidate_count_rule(
            records,
            arguments.candidate_counts,
            expected_fold_ids=expected_fold_ids,
            phase_c_contract=arguments.phase_c_contract,
        )
        document: Record = {
            "contract_version": probe_contract_version(
                conditional_residuals, phase_c_contract=arguments.phase_c_contract
            ),
            "preregistration": PREREGISTRATION,
            "preregistration_version": PREREGISTRATION_VERSION,
            "source": source,
            **(
                {
                    "phase_c_contract": arguments.phase_c_contract,
                    "binding": False,
                    "population": population,
                    "measured_fold_ids": fold_ids,
                }
                if development is not None
                else {}
            ),
            "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "diagnostic_only": True,
            "promotes_anything": False,
            "development_only": conditional_residuals is not None,
            "reads_realized_outcomes": False,
            "outcome_policy": OUTCOME_POLICY,
            "constants": {
                "candidate_counts": sorted(set(arguments.candidate_counts)),
                "sensitivity_seeds": list(arguments.sensitivity_seeds),
                "budget_seconds": BUDGET_SECONDS,
                "scenario_count": PHASE_E_SCENARIO_COUNT,
                "risk_weight": PHASE_E_RISK_WEIGHT / PHASE_E_WEIGHT_SCALE,
                "tail_fraction": PHASE_E_TAIL_COUNT / PHASE_E_SCENARIO_COUNT,
            },
            "sampler": sampler_record(conditional_residuals),
            "production_pin": [list(pair) for pair in PHASE_E_CALIBRATED_VERSIONS],
            "production_pin_empty": not PHASE_E_CALIBRATED_VERSIONS,
            "scoring_requested": not arguments.skip_scoring,
            "decision_points": records,
            "candidate_count_rule": rule,
            "frozen_k": rule["frozen_k"],
            "frozen_k_reason": rule["frozen_k_reason"],
            "warnings": [warning for record in records for warning in record["warnings"]],
            "execution": {
                "workers": arguments.workers,
                "solver_search_workers": 1,
                "solver_time_limit_seconds": (
                    measurement_optimization_config().solver_time_limit_seconds
                ),
                "solver_deterministic_time_limit": (
                    measurement_optimization_config().solver_deterministic_time_limit
                ),
                "blas_threads": {name: os.environ.get(name) for name in BLAS_THREAD_VARIABLES},
                "timing_context": (
                    "isolated_single_process"
                    if arguments.workers == 1
                    else "concurrent_local_execution"
                ),
                "checkpoint_dir": (
                    None if arguments.checkpoint_dir is None else str(arguments.checkpoint_dir)
                ),
                "resumed_labels": resumed_labels,
                "preparation_seconds": preparation_seconds,
            },
            **metadata,
        }
        write_json(arguments.json_output, document)
    except (
        CheckpointError,
        ProbeError,
        DataError,
        ScenarioValidationError,
        ValueError,
        OSError,
    ) as error:
        print(f"probe refused: {error}", file=sys.stderr)
        return 1
    print(f"frozen_k: {rule['frozen_k']} ({rule['frozen_k_reason']})")
    print(f"wrote {arguments.json_output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

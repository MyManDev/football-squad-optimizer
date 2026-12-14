"""Split the crowd's gap to two systems into eleven and captain, under two ownership timings.

    python -m scripts.measure_crowd_gap_two_by_two \
        --archive-root <archive> --handoff-dir <component handoff> --dry-run
    python -m scripts.measure_crowd_gap_two_by_two \
        --archive-root <archive> --handoff-dir <component handoff>

The protocol is `docs/research/crowd_gap_two_by_two_prereg.md` with its Amendment 1 and the
arithmetic is in `squadopt.experiments.crowd_gap_two_by_two`. This runner loads the
development folds as the `benchmark_v2` runner does and the component base's projections as
`evaluate_phase_c_components.py` does, builds the four cells of every fold for both system
arms under same-week and lagged ownership, checks the preconditions before any other number
is computed, and writes the record once.

`--handoff-dir` holds `phase_c_component_oof_v1.csv`, its `.roster.csv` and its
`.manifest.json`; their digests must be the ones `docs/phase_c_component_evaluation.json`
names. Folds are built in worker processes (`--workers`), because a component solve that is
not proved at once climbs a ladder of deterministic work limits; a proved decision does not
depend on how many workers ran.

`--dry-run` builds every cell and prints structural counts only: folds per season, cell
sizes, solver statuses by step and how many pool players have no lagged ownership value. It
never calls the scorer, so it cannot print a point, and it writes nothing.

    python -m scripts.measure_crowd_gap_two_by_two --slim-from <full record>
    python -m scripts.measure_crowd_gap_two_by_two --verify docs/research/crowd_gap_two_by_two.json

A run writes the full record, with its Markdown beside it, under
`artifacts/crowd_gap_two_by_two/` unless `--json-output` names another path. A full record
carries every fold's estimands, decision counts, cell diagnostics and solver steps, more than
a committed record should hold. `--slim-from` writes the committed record, by default
`docs/research/crowd_gap_two_by_two.json` and its Markdown: it keeps the summaries and a fold
table of the cell scores and selection optimism, from which every summary but the
descriptive counts is recomputed, and it refuses a full record whose own rows do not
reproduce every summary, the descriptive counts included. `--verify` recomputes a record's
summaries from its rows or its fold table and names each one that differs. Neither reads the
archive.

Measurement only. Nothing is promoted and the locked 2025-26 season is never read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from typing import Final

import pandas as pd
from ortools.sat.python import cp_model
from scripts._experiment_cli import (
    REPOSITORY_ROOT,
    _git_revision,
    artifact_metadata,
    write_json,
    write_text,
)

from squadopt.backtest import BacktestConfigurationError
from squadopt.data.errors import DataError
from squadopt.evaluation import EvaluationError
from squadopt.evaluation.promotion import ExperimentConfigurationError, ExperimentExecutionError
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS
from squadopt.experiments.crowd_gap_two_by_two import (
    ARMS,
    BOOTSTRAP_BLOCK_LENGTH,
    BOOTSTRAP_CANDIDATE_ID,
    BOOTSTRAP_CONFIDENCE,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEEDS,
    CAPTAIN,
    CELLS,
    COMPONENT,
    CONTRACT_VERSION,
    CROWD_CROWD,
    ELEVEN,
    ESTIMANDS,
    FIRST_SOLVER_STEP,
    FIRST_STEP_CONFIG,
    FORM_WINDOW_CONTROL,
    HISTORY_SEASON,
    INTERACTION,
    LADDER_WALL_CAP_SECONDS,
    PRIMARY_ARM,
    PRIMARY_ESTIMANDS,
    PRIMARY_TIMING,
    PROTOCOL,
    SOLVER_LADDER,
    SYSTEM_SYSTEM,
    TEMPLATE_CONFIG,
    TEMPLATE_SOLVER_STEP,
    TIMINGS,
    TOTAL,
    CellScores,
    ComponentInputs,
    CrowdGapError,
    DevelopmentInputs,
    FoldBuild,
    OwnershipTiming,
    build_fold_from_pools,
    cell_outcome_diagnostics,
    cell_scores,
    classify_readings,
    decision_time_folds,
    fold_decision_counts,
    fold_estimands,
    fold_pools,
    fold_realized_outcomes,
    fold_structure,
    handoff_identity,
    identity_precondition,
    iter_fold_blocks,
    load_component_inputs,
    load_development_inputs,
    outcomes_agree,
    reported_comparison,
    score_cell,
    score_fold_cells,
    selection_optimism,
    summarize_estimand,
)
from squadopt.optimization import OptimizationConfig
from squadopt.optimization.cpsat import configure_solver
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff

#: A run writes the full record, 1.33 MB on the development folds, under `artifacts/`; only
#: `--slim-from` writes into `docs/research/`, the committed record a full one reduces to.
DEFAULT_JSON_OUTPUT: Final = (
    REPOSITORY_ROOT / "artifacts" / "crowd_gap_two_by_two" / "crowd_gap_two_by_two.json"
)
COMMITTED_JSON_OUTPUT: Final = REPOSITORY_ROOT / "docs" / "research" / "crowd_gap_two_by_two.json"
DEFAULT_BENCHMARK_RECORD: Final = REPOSITORY_ROOT / "docs" / "benchmark_v2.json"
DEFAULT_COMPONENT_RECORD: Final = REPOSITORY_ROOT / "docs" / "phase_c_component_evaluation.json"
HANDOFF_TABLE: Final = "phase_c_component_oof_v1.csv"
HANDOFF_ROSTER: Final = "phase_c_component_oof_v1.roster.csv"
HANDOFF_MANIFEST: Final = "phase_c_component_oof_v1.manifest.json"
DEFAULT_WORKERS: Final = 12
TIMING_LOSS: Final = "timing_loss"
ARM_TITLES: Final = {
    COMPONENT: "Component system (primary)",
    FORM_WINDOW_CONTROL: "Form-window control system, the `benchmark_v2` system (descriptive)",
}
_REFUSALS: Final = (
    CrowdGapError,
    DataError,
    EvaluationError,
    BacktestConfigurationError,
    ExperimentConfigurationError,
    ExperimentExecutionError,
    OSError,
    ValueError,
)


@dataclass(frozen=True, slots=True)
class Prepared:
    """Everything loaded and built before an outcome is read."""

    inputs: DevelopmentInputs
    component: ComponentInputs
    handoff: Mapping[str, object]
    component_record_folds: Sequence[Mapping[str, object]]
    builds: Sequence[FoldBuild]
    seconds_loading: float
    seconds_building: float


def _parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, default=None)
    parser.add_argument("--handoff-dir", type=Path, default=None)
    parser.add_argument("--benchmark-record", type=Path, default=DEFAULT_BENCHMARK_RECORD)
    parser.add_argument("--component-record", type=Path, default=DEFAULT_COMPONENT_RECORD)
    parser.add_argument(
        "--json-output",
        type=Path,
        default=None,
        help=(
            "Where the record goes: by default "
            f"{DEFAULT_JSON_OUTPUT.relative_to(REPOSITORY_ROOT).as_posix()} for a run and "
            f"{COMMITTED_JSON_OUTPUT.relative_to(REPOSITORY_ROOT).as_posix()} for --slim-from."
        ),
    )
    parser.add_argument("--markdown-output", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build every cell, print structural counts only, score nothing, write nothing.",
    )
    parser.add_argument(
        "--slim-from",
        type=Path,
        default=None,
        help="Write the committed record from this full record; reads no archive.",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        default=None,
        help="Recompute this record's summaries from its rows and name each that differs.",
    )
    return parser.parse_args(argv)


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CrowdGapError("Expected a mapping in the record under construction.")
    return value


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CrowdGapError(f"Expected a number, got {value!r}.")
    return float(value)


def _integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CrowdGapError(f"Expected an integer count, got {value!r}.")
    return value


def _component_record(path: Path) -> tuple[Mapping[str, object], list[Mapping[str, object]]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    source = document.get("source") if isinstance(document, dict) else None
    comparison = document.get("decision_comparison") if isinstance(document, dict) else None
    folds = comparison.get("folds") if isinstance(comparison, dict) else None
    if not isinstance(source, dict) or not isinstance(folds, list) or not folds:
        raise CrowdGapError(f"{path} carries no handoff source or decision folds.")
    return source, folds


def _benchmark_rows(path: Path) -> tuple[list[Mapping[str, object]], str]:
    document = json.loads(path.read_text(encoding="utf-8"))
    historical = document.get("historical") if isinstance(document, dict) else None
    rows = historical.get("rows") if isinstance(historical, dict) else None
    if not isinstance(rows, list) or not rows:
        raise CrowdGapError(f"{path} carries no historical rows to compare against.")
    return rows, str(document.get("repository_commit", ""))


def build_all(
    inputs: DevelopmentInputs,
    component: ComponentInputs,
    folds: pd.DataFrame,
    *,
    workers: int,
) -> list[FoldBuild]:
    """Build every fold's cells, in fold order, in ``workers`` processes."""

    tasks = []
    for block in iter_fold_blocks(folds):
        fold_id, season, gameweek, pools = fold_pools(block, inputs.panel, inputs.ownership)
        tasks.append((fold_id, season, gameweek, pools, component.projections[fold_id]))
    if workers <= 1:
        return [build_fold_from_pools(*task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(build_fold_from_pools, *task) for task in tasks]
        return [future.result() for future in futures]


def prepare(arguments: argparse.Namespace) -> Prepared:
    """Load both arms' inputs, check the handoff and the fold ids, and build every cell.

    Nothing here scores a decision. The handoff digests and the fold ids are refusals: a
    handoff that is not the record's, or a fold set that is not the record's 147, stops the
    run before a single solve.
    """

    started = time.perf_counter()
    record_source, record_folds = _component_record(arguments.component_record)
    inputs = load_development_inputs(arguments.archive_root, seasons=DEVELOPMENT_SEASONS)
    component = load_component_inputs(
        arguments.handoff_dir / HANDOFF_TABLE,
        arguments.handoff_dir / HANDOFF_ROSTER,
        arguments.handoff_dir / HANDOFF_MANIFEST,
        inputs.panel,
        read_handoff=read_phase_c_component_handoff,
        seasons=DEVELOPMENT_SEASONS,
    )
    handoff = handoff_identity(component, record_source)
    if not bool(handoff["passed"]):
        raise CrowdGapError(
            "The component handoff is not the one docs/phase_c_component_evaluation.json "
            f"names: {handoff['matches_record']!r}. No other projection is substituted."
        )
    fold_ids = {str(value) for value in inputs.residuals["fold_id"].unique()}
    record_ids = {str(row["fold_id"]) for row in record_folds}
    if not fold_ids == set(component.projections) == record_ids:
        raise CrowdGapError(
            "The fold ids of the fold table, the component handoff and the component record "
            "are not the same set."
        )
    loaded = time.perf_counter()
    builds = build_all(
        inputs, component, decision_time_folds(inputs.residuals), workers=arguments.workers
    )
    built = time.perf_counter()
    return Prepared(
        inputs=inputs,
        component=component,
        handoff=handoff,
        component_record_folds=record_folds,
        builds=builds,
        seconds_loading=loaded - started,
        seconds_building=built - loaded,
    )


def _solver_report(structures: Sequence[Mapping[str, object]], arm: str) -> dict[str, object]:
    entries = [_mapping(_mapping(item["solver"])[arm]) for item in structures]
    first: Counter[str] = Counter()
    proved_at: Counter[str] = Counter()
    unproved: list[str] = []
    for item, entry in zip(structures, entries, strict=True):
        steps = entry["steps"]
        if not isinstance(steps, list) or not steps:
            raise CrowdGapError("A solved arm must list its solver steps.")
        first[str(steps[0][1])] += 1
        if bool(entry["proved"]):
            proved_at[str(steps[-1][0])] += 1
        else:
            unproved.append(str(item["fold_id"]))
    return {
        "first_step": FIRST_SOLVER_STEP,
        "first_step_status_counts": dict(sorted(first.items())),
        "final_status_counts": dict(
            sorted(Counter(str(entry["final_status"]) for entry in entries).items())
        ),
        "proved_at_step_counts": dict(sorted(proved_at.items())),
        "proved_folds": sum(proved_at.values()),
        "unproved_folds": unproved,
    }


def structural_report(builds: Sequence[FoldBuild]) -> dict[str, object]:
    """Counts of what was built, and nothing that an outcome could have produced."""

    structures = [fold_structure(build) for build in builds]
    seasons = Counter(str(item["season"]) for item in structures)
    sizes: set[tuple[int, ...]] = set()
    for item in structures:
        cell_sizes = item["cell_sizes"]
        if not isinstance(cell_sizes, list):
            raise CrowdGapError("A fold structure must list its cell sizes.")
        sizes.update(tuple(size) for size in cell_sizes)
    keys = (
        "pool_players",
        "lagged_ownership_missing",
        "lagged_ownership_older_than_one_round",
        "same_week_ownership_missing",
    )
    by_season: dict[str, dict[str, int]] = {}
    for item in structures:
        entry = by_season.setdefault(str(item["season"]), {"folds": 0, **dict.fromkeys(keys, 0)})
        entry["folds"] += 1
        for key in keys:
            entry[key] += _integer(item[key])
    totals = {key: sum(_integer(item[key]) for item in structures) for key in keys}
    return {
        "folds": len(structures),
        "folds_per_season": {season: seasons[season] for season in sorted(seasons)},
        "cells_per_fold": len(CELLS) * len(TIMINGS) * len(ARMS),
        "cell_sizes_squad_eleven_bench": [list(size) for size in sorted(sizes)],
        "solver": {arm: _solver_report(structures, arm) for arm in ARMS},
        "pool_players_total": totals["pool_players"],
        "lagged_ownership_missing_total": totals["lagged_ownership_missing"],
        "lagged_ownership_missing_max_in_a_fold": max(
            _integer(item["lagged_ownership_missing"]) for item in structures
        ),
        "lagged_ownership_older_than_one_round_total": totals[
            "lagged_ownership_older_than_one_round"
        ],
        "folds_with_every_lagged_value_older_than_one_round": [
            str(item["fold_id"])
            for item in structures
            if _integer(item["lagged_ownership_older_than_one_round"])
            + _integer(item["lagged_ownership_missing"])
            == _integer(item["pool_players"])
        ],
        "same_week_ownership_missing_total": totals["same_week_ownership_missing"],
        "per_season": {season: by_season[season] for season in sorted(by_season)},
    }


def dry_run(arguments: argparse.Namespace) -> int:
    """Build every cell and print structure. No score is computed anywhere on this path."""

    prepared = prepare(arguments)
    report = structural_report(prepared.builds)
    print("Dry run: structural counts only. No cell was scored and nothing was written.")
    print(json.dumps({"handoff": prepared.handoff, **report}, indent=2, sort_keys=True))
    print(f"seconds_loading_inputs {prepared.seconds_loading:.1f}")
    print(f"seconds_building_cells {prepared.seconds_building:.1f}")
    return 0


def _sha256_lf(path: Path) -> str:
    """Digest of a text file's bytes with line endings normalized to LF.

    A Windows checkout under `core.autocrlf` holds CRLF where the object database holds LF,
    so a digest of the raw bytes would name a file no other checkout has.
    """

    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _share(flags: Sequence[bool]) -> float:
    return sum(1 for flag in flags if flag) / len(flags)


def _descriptive(
    rows: Sequence[Mapping[str, object]],
    arm: str,
    timing: OwnershipTiming,
) -> dict[str, object]:
    def per_fold(field: str) -> list[Mapping[str, object]]:
        return [_mapping(_mapping(_mapping(row[field])[arm])[timing.value]) for row in rows]

    counts = per_fold("decision_counts")
    estimands = per_fold("estimands")
    diagnostics = per_fold("cell_diagnostics")
    differing = [
        _number(estimand[CAPTAIN])
        for count, estimand in zip(counts, estimands, strict=True)
        if not bool(count["same_captain"])
    ]
    per_cell: dict[str, dict[str, float]] = {}
    for cell in CELLS:
        entries = [_mapping(item[cell]) for item in diagnostics]
        per_cell[cell] = {
            "mean_zero_minute_starters": fmean(
                _number(entry["zero_minute_starters"]) for entry in entries
            ),
            "mean_autosub_points": fmean(_number(entry["autosub_points"]) for entry in entries),
            "vice_captain_recovery_folds": float(
                sum(1 for entry in entries if bool(entry["vice_captain_recovered"]))
            ),
        }
    return {
        "same_captain_share": _share([bool(count["same_captain"]) for count in counts]),
        "crowd_captain_in_system_eleven_share": _share(
            [bool(count["crowd_captain_in_system_eleven"]) for count in counts]
        ),
        "system_eleven_crowd_armband_is_system_captain_share": _share(
            [bool(count["system_eleven_crowd_armband_is_system_captain"]) for count in counts]
        ),
        "crowd_eleven_system_armband_is_crowd_captain_share": _share(
            [bool(count["crowd_eleven_system_armband_is_crowd_captain"]) for count in counts]
        ),
        "mean_shared_starters": fmean(_number(count["shared_starters"]) for count in counts),
        "mean_shared_squad_players": fmean(
            _number(count["shared_squad_players"]) for count in counts
        ),
        "folds_with_different_captains": len(differing),
        "mean_captain_effect_where_captains_differ": fmean(differing) if differing else None,
        "per_cell": per_cell,
    }


def _summaries(
    rows: Sequence[Mapping[str, object]], arm: str, timing: OwnershipTiming
) -> dict[str, object]:
    per_fold = [
        (str(row["season"]), _mapping(_mapping(_mapping(row["estimands"])[arm])[timing.value]))
        for row in rows
    ]
    return {
        name: summarize_estimand([(season, _number(values[name])) for season, values in per_fold])
        for name in ESTIMANDS
    }


def _selection_optimism(rows: Sequence[Mapping[str, object]], arm: str) -> dict[str, float]:
    entries = [_mapping(_mapping(row["selection_optimism"])[arm]) for row in rows]
    return {
        "mean_forecast_minus_realized_per_starter": fmean(
            _number(entry["mean_forecast_minus_realized_per_starter"]) for entry in entries
        ),
        "mean_captain_forecast_minus_realized": fmean(
            _number(entry["captain_forecast_minus_realized"]) for entry in entries
        ),
    }


#: The per-fold fields the committed record keeps, beside the scores and the selection
#: optimism; every summary it states that is not a descriptive count is recomputed from them.
SLIM_FOLD_FIELDS: Final = (
    "fold_id",
    "season",
    "gameweek",
    "pool_players",
    "same_week_ownership_missing",
    "lagged_ownership_missing",
    "lagged_ownership_older_than_one_round",
    TIMING_LOSS,
)
OPTIMISM_FIELDS: Final = (
    "mean_forecast_minus_realized_per_starter",
    "captain_forecast_minus_realized",
)


def slim_columns() -> list[str]:
    """The committed record's fold table columns, nested fields joined by dots."""

    return [
        *SLIM_FOLD_FIELDS,
        *(
            f"scores.{arm}.{timing.value}.{cell}"
            for arm in ARMS
            for timing in TIMINGS
            for cell in CELLS
        ),
        *(f"selection_optimism.{arm}.{name}" for arm in ARMS for name in OPTIMISM_FIELDS),
    ]


def _sequence(value: object) -> Sequence[object]:
    if not isinstance(value, list | tuple):
        raise CrowdGapError("Expected a list in the record.")
    return value


def _flatten(row: Mapping[str, object], columns: Sequence[str]) -> list[object]:
    values: list[object] = []
    for column in columns:
        value: object = row
        for part in column.split("."):
            value = _mapping(value)[part]
        values.append(value)
    return values


def _unflatten(columns: Sequence[str], values: Sequence[object]) -> dict[str, object]:
    if len(columns) != len(values):
        raise CrowdGapError("A fold table row does not match its columns.")
    row: dict[str, object] = {}
    for column, value in zip(columns, values, strict=True):
        *path, last = column.split(".")
        node = row
        for part in path:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                raise CrowdGapError(f"The column {column!r} nests under a value.")
            node = child
        node[last] = value
    return row


def record_rows(document: Mapping[str, object]) -> list[Mapping[str, object]]:
    """The per-fold rows of a full record, or the fold table of a committed one, as rows."""

    if "rows" in document:
        return [_mapping(row) for row in _sequence(document["rows"])]
    table = _mapping(document["fold_table"])
    columns = [str(column) for column in _sequence(table["columns"])]
    return [_unflatten(columns, _sequence(values)) for values in _sequence(table["rows"])]


def _cell(row: Mapping[str, object], arm: str, timing: str, cell: str) -> float:
    return _number(_mapping(_mapping(_mapping(row["scores"])[arm])[timing])[cell])


def _slim_summaries(
    rows: Sequence[Mapping[str, object]], arm: str, timing: OwnershipTiming
) -> dict[str, object]:
    per_fold = [
        (
            str(row["season"]),
            fold_estimands(CellScores(*(_cell(row, arm, timing.value, cell) for cell in CELLS))),
        )
        for row in rows
    ]
    return {
        name: summarize_estimand([(season, values[name]) for season, values in per_fold])
        for name in ESTIMANDS
    }


def recomputed_summaries(document: Mapping[str, object]) -> dict[str, object]:
    """Every summary the record states that its kept per-fold fields determine."""

    rows = record_rows(document)
    arms_in = _mapping(document["arms"])
    arms: dict[str, object] = {}
    for arm in ARMS:
        solver = _mapping(_mapping(arms_in[arm])["solver"])
        unproved = {str(fold_id) for fold_id in _sequence(solver["unproved_folds"])}
        block: dict[str, object] = {
            "cell_means": {
                timing.value: {
                    cell: fmean(_cell(row, arm, timing.value, cell) for row in rows)
                    for cell in CELLS
                }
                for timing in TIMINGS
            },
            "estimands": {timing.value: _slim_summaries(rows, arm, timing) for timing in TIMINGS},
            "selection_optimism": _selection_optimism(rows, arm),
        }
        if arm == COMPONENT and unproved:
            proved = [row for row in rows if str(row["fold_id"]) not in unproved]
            block["proved_folds_only"] = {
                "folds": len(proved),
                "estimands": {
                    PRIMARY_TIMING.value: _slim_summaries(proved, COMPONENT, PRIMARY_TIMING)
                },
            }
        arms[arm] = block
    primary = _mapping(_mapping(_mapping(arms[PRIMARY_ARM])["estimands"])[PRIMARY_TIMING.value])
    return {
        "arms": arms,
        TIMING_LOSS: summarize_estimand(
            [(str(row["season"]), _number(row[TIMING_LOSS])) for row in rows]
        ),
        "readings": classify_readings({name: _mapping(primary[name]) for name in ESTIMANDS}),
    }


def _walk(stated: object, computed: object, path: str, found: list[str]) -> None:
    if isinstance(computed, Mapping):
        if not isinstance(stated, Mapping):
            found.append(path)
            return
        for key, value in computed.items():
            _walk(stated.get(key), value, f"{path}.{key}", found)
    elif stated != computed:
        found.append(path)


def disagreements(document: Mapping[str, object]) -> list[str]:
    """Each stated summary its per-fold fields do not reproduce exactly, by path."""

    found: list[str] = []
    for key, value in recomputed_summaries(document).items():
        _walk(document.get(key), value, key, found)
    return found


def descriptive_disagreements(document: Mapping[str, object]) -> list[str]:
    """Each descriptive count the full record's decision and outcome fields do not reproduce.

    Run on the full record, before those fields are left out of the committed one.
    """

    rows = record_rows(document)
    found: list[str] = []
    arms = _mapping(document["arms"])
    for arm in ARMS:
        stated = _mapping(_mapping(arms[arm])["descriptive"])
        for timing in TIMINGS:
            _walk(
                stated.get(timing.value),
                _descriptive(rows, arm, timing),
                f"arms.{arm}.descriptive.{timing.value}",
                found,
            )
    between = [_mapping(_mapping(row["decision_counts"])["between_timings"]) for row in rows]
    _walk(
        document["between_timings"],
        {
            "mean_template_shared_starters": fmean(
                _number(item["template_shared_starters"]) for item in between
            ),
            "template_same_captain_share": _share(
                [bool(item["template_same_captain"]) for item in between]
            ),
        },
        "between_timings",
        found,
    )
    return found


def slim_record(document: Mapping[str, object], *, source_sha256: str) -> dict[str, object]:
    """The committed record: the full run's summaries and a fold table of only the fields
    that reproduce them.

    Refused unless the full record's own rows reproduce every summary, the descriptive
    counts included, and unless the fold table still reproduces every summary it can.
    """

    if "rows" not in document:
        raise CrowdGapError("Only a full record with per-fold rows can be slimmed.")
    missing = disagreements(document) + descriptive_disagreements(document)
    if missing:
        raise CrowdGapError(f"The full record does not reproduce {missing[:5]!r}.")
    columns = slim_columns()
    slim = {key: value for key, value in document.items() if key != "rows"}
    slim["fold_table"] = {
        "columns": columns,
        "rows": [_flatten(row, columns) for row in record_rows(document)],
    }
    slim["slimmed_from"] = {
        "sha256_lf": source_sha256,
        "left_out_per_fold": [
            "estimands",
            "decision_counts",
            "cell_diagnostics",
            "solver",
            "cell_sizes",
        ],
        "note": (
            "The per-fold estimands are recomputed from the kept scores. The decision counts, "
            "cell diagnostics and per-fold solver steps are left out; the descriptive and "
            "between-timings blocks that read them were reproduced from the full rows before "
            "they were left out, and each arm's solver block names its unproved folds."
        ),
    }
    if disagreements(slim):
        raise CrowdGapError("The committed record does not reproduce its own summaries.")
    return slim


def search_settings(config: OptimizationConfig) -> dict[str, int]:
    """The search workers and the seed of a solve under ``config``, read back from a solver
    that the decision core's one settings function configured rather than written beside it,
    as that function asks of a record. Every step of both arms and the template's step use
    the default seed, so the first step's settings stand for all of them."""

    solver = cp_model.CpSolver()
    configure_solver(
        solver, config, config.solver_time_limit_seconds, config.solver_deterministic_time_limit
    )
    return {
        "search_workers": int(solver.parameters.num_search_workers),
        "solver_seed": int(solver.parameters.random_seed),
    }


def measure(arguments: argparse.Namespace) -> dict[str, object] | None:
    """Run the protocol. Returns None when the identity precondition stops the run."""

    started = datetime.now(UTC)
    revision, dirty = _git_revision()
    record_rows, record_commit = _benchmark_rows(arguments.benchmark_record)
    prepared = prepare(arguments)
    inputs, builds = prepared.inputs, prepared.builds
    blocks = {str(block["fold_id"].iloc[0]): block for block in iter_fold_blocks(inputs.residuals)}
    realized = {
        build.fold_id: fold_realized_outcomes(blocks[build.fold_id], inputs.panel)
        for build in builds
    }
    disagreeing = [
        build.fold_id
        for build in builds
        if not outcomes_agree(realized[build.fold_id], prepared.component.realized[build.fold_id])
    ]
    if disagreeing:
        raise CrowdGapError(
            f"The two arms' realized outcomes differ in {len(disagreeing)} folds, first "
            f"{disagreeing[:5]!r}."
        )

    # The identity precondition comes before any other number: only the form-window arm's
    # uncrossed cell and the crowd's own cell are scored here, under same-week ownership,
    # and a mismatch ends the run with fold ids alone.
    same_week = OwnershipTiming.SAME_WEEK
    uncrossed: dict[str, tuple[float, float]] = {}
    for build in builds:
        outcomes = realized[build.fold_id]
        try:
            uncrossed[build.fold_id] = (
                score_cell(build.systems[FORM_WINDOW_CONTROL].decision, outcomes).total_points,
                score_cell(build.crowds[same_week], outcomes).total_points,
            )
        except EvaluationError as error:
            raise CrowdGapError(f"Fold {build.fold_id}: {error}") from error
    identity = identity_precondition(uncrossed, record_rows)
    if not bool(identity["passed"]):
        print("Identity precondition failed; nothing else was read and no record is written.")
        print(json.dumps(identity, indent=2, sort_keys=True))
        return None

    rows: list[dict[str, object]] = []
    for build in builds:
        outcomes = realized[build.fold_id]
        scores: dict[str, dict[str, dict[str, float]]] = {}
        estimands: dict[str, dict[str, dict[str, float]]] = {}
        diagnostics: dict[str, dict[str, dict[str, object]]] = {}
        for arm in ARMS:
            scores[arm], estimands[arm], diagnostics[arm] = {}, {}, {}
            for timing in TIMINGS:
                cells = build.cells[arm][timing]
                try:
                    scored = score_fold_cells(cells, outcomes)
                except EvaluationError as error:
                    raise CrowdGapError(f"Fold {build.fold_id}: {error}") from error
                scores[arm][timing.value] = {cell: scored[cell].total_points for cell in CELLS}
                estimands[arm][timing.value] = fold_estimands(cell_scores(scored))
                decisions = cells.by_name()
                diagnostics[arm][timing.value] = {
                    cell: cell_outcome_diagnostics(decisions[cell], scored[cell], outcomes)
                    for cell in CELLS
                }
        crowd_same = scores[PRIMARY_ARM][same_week.value][CROWD_CROWD]
        crowd_lagged = scores[PRIMARY_ARM][OwnershipTiming.LAGGED.value][CROWD_CROWD]
        rows.append(
            {
                **fold_structure(build),
                "scores": scores,
                "estimands": estimands,
                TIMING_LOSS: crowd_same - crowd_lagged,
                "decision_counts": fold_decision_counts(build),
                "cell_diagnostics": diagnostics,
                "selection_optimism": {
                    arm: selection_optimism(build.systems[arm], outcomes) for arm in ARMS
                },
            }
        )

    component_comparison = reported_comparison(
        {
            str(row["fold_id"]): _number(
                _mapping(_mapping(_mapping(row["scores"])[COMPONENT])[same_week.value])[
                    SYSTEM_SYSTEM
                ]
            )
            for row in rows
        },
        prepared.component_record_folds,
        score_field="component_realized_score",
    )
    structure = structural_report(builds)
    solver = _mapping(structure["solver"])
    arms: dict[str, dict[str, object]] = {}
    for arm in ARMS:
        arms[arm] = {
            "role": "primary" if arm == PRIMARY_ARM else "secondary_descriptive",
            "cell_means": {
                timing.value: {
                    cell: fmean(
                        _number(
                            _mapping(_mapping(_mapping(row["scores"])[arm])[timing.value])[cell]
                        )
                        for row in rows
                    )
                    for cell in CELLS
                }
                for timing in TIMINGS
            },
            "estimands": {timing.value: _summaries(rows, arm, timing) for timing in TIMINGS},
            "descriptive": {timing.value: _descriptive(rows, arm, timing) for timing in TIMINGS},
            "selection_optimism": _selection_optimism(rows, arm),
            "solver": solver[arm],
        }
    arms[COMPONENT]["comparison_with_phase_c_component_evaluation"] = component_comparison
    unproved_folds = _mapping(solver[COMPONENT])["unproved_folds"]
    if not isinstance(unproved_folds, list):
        raise CrowdGapError("The solver report must list its unproved folds.")
    unproved = {str(fold_id) for fold_id in unproved_folds}
    proved_rows = [row for row in rows if str(row["fold_id"]) not in unproved]
    arms[COMPONENT]["proved_folds_only"] = (
        {
            "folds": len(proved_rows),
            "note": "descriptive sensitivity; the readings read all folds",
            "estimands": {PRIMARY_TIMING.value: _summaries(proved_rows, COMPONENT, PRIMARY_TIMING)},
        }
        if unproved
        else None
    )
    timing_loss = summarize_estimand(
        [(str(row["season"]), _number(row[TIMING_LOSS])) for row in rows]
    )
    primary = _mapping(_mapping(arms[PRIMARY_ARM]["estimands"])[PRIMARY_TIMING.value])
    readings = classify_readings({name: _mapping(primary[name]) for name in ESTIMANDS})
    between = [_mapping(_mapping(row["decision_counts"])["between_timings"]) for row in rows]
    finished = datetime.now(UTC)
    stamp = finished.strftime("%Y-%m-%dT%H:%M:%SZ")
    metadata = artifact_metadata(
        panel_rows=len(inputs.panel),
        created_utc=stamp,
        history_seasons=[HISTORY_SEASON, *DEVELOPMENT_SEASONS],
    )
    default = FIRST_STEP_CONFIG
    return {
        "contract_version": CONTRACT_VERSION,
        "protocol": PROTOCOL,
        "measurement_only": True,
        "promotes_anything": False,
        "locked_holdout_accessed": False,
        "repository_commit": revision,
        "working_tree_dirty": dirty,
        "started_at_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_at_utc": stamp,
        "provenance": metadata["provenance"],
        "environment": metadata["environment"],
        "population": {
            "seasons": list(DEVELOPMENT_SEASONS),
            "structure": structure,
            "scorer": "official_autosub_captain_v2",
        },
        "solver": {
            "first_step": {
                "label": FIRST_SOLVER_STEP,
                "solver_time_limit_seconds": default.solver_time_limit_seconds,
                "solver_deterministic_time_limit": default.solver_deterministic_time_limit,
                "applies_to": "both arms",
            },
            "template_step": {
                "label": TEMPLATE_SOLVER_STEP,
                "solver_time_limit_seconds": TEMPLATE_CONFIG.solver_time_limit_seconds,
                "solver_deterministic_time_limit": TEMPLATE_CONFIG.solver_deterministic_time_limit,
                "applies_to": "the ownership template",
            },
            "component_ladder_deterministic_limits": list(SOLVER_LADDER),
            "ladder_wall_cap_seconds": LADDER_WALL_CAP_SECONDS,
            "process_workers": arguments.workers,
            **search_settings(default),
        },
        "preconditions": {
            "benchmark_v2_identity": {
                **identity,
                "benchmark_record": "docs/benchmark_v2.json",
                "benchmark_record_sha256_lf": _sha256_lf(arguments.benchmark_record),
                "benchmark_record_repository_commit": record_commit,
            },
            "component_handoff": {
                **prepared.handoff,
                "component_record": "docs/phase_c_component_evaluation.json",
                "component_record_sha256_lf": _sha256_lf(arguments.component_record),
            },
            "fold_ids_equal_both_records": True,
            "same_pool_in_every_fold": True,
            "same_outcomes_in_every_fold": True,
        },
        "bootstrap": {
            "method": "squadopt.evaluation.statistics.season_aware_moving_block_interval",
            "confidence_level": BOOTSTRAP_CONFIDENCE,
            "resamples": BOOTSTRAP_RESAMPLES,
            "moving_block_length": BOOTSTRAP_BLOCK_LENGTH,
            "base_seeds": list(BOOTSTRAP_SEEDS),
            "candidate_id": BOOTSTRAP_CANDIDATE_ID,
        },
        "primary_arm": PRIMARY_ARM,
        "primary_timing": PRIMARY_TIMING.value,
        "primary_estimands": list(PRIMARY_ESTIMANDS),
        "arms": arms,
        TIMING_LOSS: timing_loss,
        "between_timings": {
            "mean_template_shared_starters": fmean(
                _number(item["template_shared_starters"]) for item in between
            ),
            "template_same_captain_share": _share(
                [bool(item["template_same_captain"]) for item in between]
            ),
        },
        "readings": readings,
        "rows": rows,
    }


def _signed(value: object) -> str:
    return f"{_number(value):+.3f}"


def _interval(summary: Mapping[str, object], seed: int) -> str:
    intervals = _mapping(summary["interval_90_by_seed"])
    bounds = intervals[str(seed)]
    if not isinstance(bounds, list) or len(bounds) != 2:
        raise CrowdGapError("An interval must hold two ends.")
    return f"[{_signed(bounds[0])}, {_signed(bounds[1])}]"


def _estimand_line(label: str, summary: Mapping[str, object]) -> str:
    seasons = _mapping(summary["per_season"])
    season_cells = " | ".join(
        _signed(_mapping(seasons[season])["mean"]) for season in DEVELOPMENT_SEASONS
    )
    intervals = " | ".join(_interval(summary, seed) for seed in BOOTSTRAP_SEEDS)
    return (
        f"| {label} | {_signed(summary['mean'])} | {intervals} | {season_cells} "
        f"| {_number(summary['detectable_effect_at_own_spread']):.3f} |"
    )


_ESTIMAND_LABELS: Final = {
    TOTAL: "Total gap",
    CAPTAIN: "Captain effect",
    ELEVEN: "Eleven effect",
    INTERACTION: "Interaction",
}
_CELL_LABELS: Final = {
    "system_eleven_system_captain": "system eleven, system captain",
    "system_eleven_crowd_captain": "system eleven, crowd captain",
    "crowd_eleven_system_captain": "crowd eleven, system captain",
    "crowd_eleven_crowd_captain": "crowd eleven, crowd captain",
}


def _estimand_header() -> list[str]:
    season_header = " | ".join(DEVELOPMENT_SEASONS)
    interval_header = " | ".join(f"90% interval, seed {seed}" for seed in BOOTSTRAP_SEEDS)
    return [
        f"| Estimand | Mean | {interval_header} | {season_header} | Detectable at own spread |",
        "| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]


def _arm_section(arm: str, block: Mapping[str, object]) -> list[str]:
    means = _mapping(block["cell_means"])
    estimands = _mapping(block["estimands"])
    descriptive = _mapping(block["descriptive"])
    optimism = _mapping(block["selection_optimism"])
    solver = _mapping(block["solver"])
    lines = [
        f"## {ARM_TITLES[arm]}",
        "",
        "| Cell mean, points a gameweek | Lagged ownership | Same-week ownership |",
        "| --- | ---: | ---: |",
    ]
    lagged_means = _mapping(means[OwnershipTiming.LAGGED.value])
    same_means = _mapping(means[OwnershipTiming.SAME_WEEK.value])
    lines += [
        f"| {_CELL_LABELS[cell]} | {_number(lagged_means[cell]):.3f} "
        f"| {_number(same_means[cell]):.3f} |"
        for cell in CELLS
    ]
    lines.append("")
    for timing in (PRIMARY_TIMING, OwnershipTiming.SAME_WEEK):
        summaries = _mapping(estimands[timing.value])
        lines += [f"### {timing.value.replace('_', ' ').capitalize()} ownership", ""]
        lines += _estimand_header()
        lines += [
            _estimand_line(label, _mapping(summaries[name]))
            for name, label in _ESTIMAND_LABELS.items()
        ]
        lines += [
            _estimand_line(f"Single contrast `{name}`", _mapping(summaries[name]))
            for name in ESTIMANDS
            if name not in _ESTIMAND_LABELS
        ]
        counts = _mapping(descriptive[timing.value])
        lines += [
            "",
            f"- Same captain in {_number(counts['same_captain_share']):.1%} of folds; the "
            "crowd's captain is in the system's eleven in "
            f"{_number(counts['crowd_captain_in_system_eleven_share']):.1%}; shared starters "
            f"{_number(counts['mean_shared_starters']):.2f}, shared squad players "
            f"{_number(counts['mean_shared_squad_players']):.2f}.",
            "",
        ]
    lines += [
        "- Selection optimism, forecast minus realized: "
        f"{_signed(optimism['mean_forecast_minus_realized_per_starter'])} a starter, "
        f"{_signed(optimism['mean_captain_forecast_minus_realized'])} for the captain.",
        f"- Solver: first step {solver['first_step_status_counts']}; proved at "
        f"{solver['proved_at_step_counts']}; unproved folds {solver['unproved_folds']}.",
    ]
    comparison = block.get("comparison_with_phase_c_component_evaluation")
    if isinstance(comparison, Mapping):
        lines.append(
            "- Against `docs/phase_c_component_evaluation.json`, uncrossed cell: "
            f"{comparison['folds_that_differ']} of {comparison['folds_compared']} folds "
            f"differ, maximum absolute difference {comparison['max_absolute_difference']}, "
            f"mean run minus record {_signed(comparison['mean_difference_run_minus_record'])}."
        )
    lines.append("")
    return lines


def _step_budget(step: Mapping[str, object]) -> str:
    seconds = _number(step["solver_time_limit_seconds"])
    limit = step["solver_deterministic_time_limit"]
    if limit is None:
        return f"`{step['label']}`, {seconds:g} s of wall clock and no work limit"
    return (
        f"`{step['label']}`, {_number(limit):g} units of deterministic time under a "
        f"{seconds:g} s wall cap"
    )


def _solver_line(solver: Mapping[str, object]) -> str:
    """The record's solver settings in one line. A record from before 2026-12-08 has no
    template step, because its template was built under the first step, and names its
    process pool `workers`."""

    first = _mapping(solver["first_step"])
    ladder = ", ".join(
        f"{_number(limit):g}"
        for limit in _sequence(solver["component_ladder_deterministic_limits"])
    )
    line = (
        f"- Solver: the first step for {first['applies_to']} was {_step_budget(first)}; a "
        f"component solve not proved there climbed the deterministic limits {ladder} under a "
        f"{_number(solver['ladder_wall_cap_seconds']):g} s wall cap."
    )
    template = solver.get("template_step")
    if isinstance(template, Mapping):
        line += f" The step for {template['applies_to']} was {_step_budget(template)}."
    workers = _integer(
        solver["process_workers"] if "process_workers" in solver else solver["workers"]
    )
    # One worker or none builds every fold in the main process, as build_all does.
    built = "in the main process" if workers <= 1 else f"in {workers} worker processes"
    line += f" The folds were built {built}"
    if "search_workers" in solver:
        line += (
            f", every solve on {_integer(solver['search_workers'])} search worker at seed "
            f"{_integer(solver['solver_seed'])}"
        )
    return line + "."


def to_markdown(document: Mapping[str, object]) -> str:
    """Render the record from the in-memory document, in the protocol's own order."""

    readings = _mapping(document["readings"])
    names = readings["readings"]
    if not isinstance(names, list):
        raise CrowdGapError("The readings must be a list.")
    arms = _mapping(document["arms"])
    preconditions = _mapping(document["preconditions"])
    identity = _mapping(preconditions["benchmark_v2_identity"])
    handoff = _mapping(preconditions["component_handoff"])
    population = _mapping(document["population"])
    structure = _mapping(population["structure"])
    thresholds = _mapping(readings["thresholds"])
    lines = [
        "# Crowd gap two by two: eleven or captain, same-week or lagged ownership",
        "",
        "Reading on the component arm under lagged ownership: "
        f"**{', '.join(str(name) for name in names)}**. Measurement only; nothing is promoted "
        "and no default changes.",
        "",
        f"- Protocol: `{document['protocol']}` with its Amendment 1; contract "
        f"`{document['contract_version']}`.",
        f"- Population: {structure['folds']} folds, seasons "
        f"{', '.join(str(season) for season in DEVELOPMENT_SEASONS)}; scorer "
        f"`{population['scorer']}`. The locked 2025-26 season was not read.",
        f"- Identity precondition against `{identity['benchmark_record']}`: passed, maximum "
        "absolute difference 0 in the form-window arm's uncrossed cell and in the crowd's own "
        f"cell over {identity['measured_folds']} folds.",
        f"- Component handoff: table `{str(handoff['table_sha256'])[:12]}`, digests equal to "
        f"the component record's: {handoff['matches_record']}.",
        f"- Commit `{document['repository_commit']}`; working tree dirty: "
        f"{document['working_tree_dirty']}.",
        _solver_line(_mapping(document["solver"])),
        "- Differences are crowd minus system, points a gameweek. Intervals are the 90% "
        "season-aware moving-block bootstrap at base seeds "
        f"{', '.join(str(seed) for seed in BOOTSTRAP_SEEDS)}.",
        "",
    ]
    for arm in ARMS:
        lines += _arm_section(arm, _mapping(arms[arm]))
    lines += [
        "## Timing loss (same-week crowd cell minus lagged crowd cell, descriptive)",
        "",
        *_estimand_header(),
        _estimand_line("Timing loss", _mapping(document[TIMING_LOSS])),
        "",
        "## Readings (component arm, lagged ownership)",
        "",
        f"- Licence floor {thresholds['licence_floor_points']} points; index detectable effect "
        f"{thresholds['index_detectable_effect_points']} points.",
    ]
    clauses = _mapping(readings["clauses"])
    for reading, entries in clauses.items():
        rendered = "; ".join(f"{name}: {value}" for name, value in _mapping(entries).items())
        lines.append(f"- `{reading}`: {rendered}.")
    lines += [
        "- Below the index detectable effect, so ranks and does not certify: "
        f"{readings['ranks_and_does_not_certify']}.",
        f"- Seed-fragile intervals: {readings['seed_fragile_intervals']}.",
        "",
    ]
    slimmed = document.get("slimmed_from")
    if isinstance(slimmed, Mapping):
        lines += [
            "The JSON record keeps every fold's sixteen cell scores and its selection optimism, "
            "from which every summary above but the descriptive counts is recomputed "
            "(`--verify`). The full run's record, with each fold's decision counts and solver "
            f"steps, had SHA-256 `{slimmed['sha256_lf']}` with LF line endings; its rows "
            "reproduced every summary, the descriptive counts included, before they were left "
            "out.",
            "",
        ]
    else:
        lines += [
            "Every per-fold value, the solver steps of every fold and the remaining descriptive "
            "counts are in the JSON record.",
            "",
        ]
    return "\n".join(lines)


def verify(path: Path) -> int:
    """Recompute a record's summaries from its rows; 0 when every one agrees."""

    document = _mapping(json.loads(path.read_text(encoding="utf-8")))
    found = disagreements(document)
    if found:
        print(f"{path}: {len(found)} stated summaries differ from the rows: {found[:10]!r}")
        return 1
    print(f"{path}: every recomputed summary agrees with the record.")
    return 0


def slim(source: Path, json_output: Path, markdown_output: Path) -> int:
    """Write the committed record and its Markdown from a full record, once."""

    for path in (json_output, markdown_output):
        if path.exists():
            print(f"{path} already exists; a record is written once and never replaced.")
            return 1
    document = _mapping(json.loads(source.read_text(encoding="utf-8")))
    committed = slim_record(document, source_sha256=_sha256_lf(source))
    write_json(json_output, committed)
    write_text(markdown_output, to_markdown(committed))
    print(f"Wrote {json_output}")
    print(f"      {markdown_output}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    json_output: Path = (
        arguments.json_output
        if arguments.json_output is not None
        else COMMITTED_JSON_OUTPUT
        if arguments.slim_from is not None
        else DEFAULT_JSON_OUTPUT
    )
    markdown_output: Path = (
        arguments.markdown_output
        if arguments.markdown_output is not None
        else json_output.with_suffix(".md")
    )
    try:
        if arguments.verify is not None:
            return verify(arguments.verify)
        if arguments.slim_from is not None:
            return slim(arguments.slim_from, json_output, markdown_output)
    except (CrowdGapError, OSError, json.JSONDecodeError, KeyError) as error:
        print(f"Crowd gap record refused: {error}")
        return 1
    for path in (arguments.archive_root, arguments.handoff_dir):
        if path is None or not path.is_dir():
            print(f"Directory not found: {path}. --archive-root and --handoff-dir are required.")
            return 1
    if arguments.dry_run:
        try:
            return dry_run(arguments)
        except _REFUSALS as error:
            print(f"Crowd gap dry run refused: {error}")
            return 1
    _, dirty = _git_revision()
    if dirty:
        print(
            "The working tree has uncommitted changes, so the recorded commit would not "
            "reproduce this record. Commit or stash them first."
        )
        return 1
    for path in (json_output, markdown_output):
        if path.exists():
            print(f"{path} already exists; a record is written once and never replaced.")
            return 1
    try:
        document = measure(arguments)
    except _REFUSALS as error:
        print(f"Crowd gap measurement refused: {error}")
        return 1
    if document is None:
        return 1
    write_json(json_output, document)
    write_text(markdown_output, to_markdown(document))
    print(f"Wrote {json_output}")
    print(f"      {markdown_output}")
    print(f"  readings {_mapping(document['readings'])['readings']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Split the crowd's edge over the system into eleven and captain, under two ownership timings.

    python -m scripts.measure_crowd_gap_two_by_two --archive-root <archive> --dry-run
    python -m scripts.measure_crowd_gap_two_by_two --archive-root <archive>

The protocol is `docs/research/crowd_gap_two_by_two_prereg.md` and the arithmetic is in
`squadopt.experiments.crowd_gap_two_by_two`. This runner loads the development folds as the
`benchmark_v2` runner does, builds the four cells of every fold under same-week and lagged
ownership, checks the identity precondition against `docs/benchmark_v2.json` before any other
number is computed, and writes the record once.

`--dry-run` builds every cell and prints structural counts only: folds per season, cell
sizes, solver statuses and how many pool players have no lagged ownership value. It drops the
realized columns of the fold table before the loop and never calls the scorer, so it cannot
print a point, and it writes nothing.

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
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from typing import Final

import pandas as pd
from scripts._experiment_cli import (
    REPOSITORY_ROOT,
    _git_revision,
    artifact_metadata,
    write_json,
    write_text,
)

from squadopt.data.errors import DataError
from squadopt.evaluation import EvaluationValidationError
from squadopt.evaluation.promotion import ExperimentConfigurationError, ExperimentExecutionError
from squadopt.experiments.benchmark_v2 import DEVELOPMENT_SEASONS
from squadopt.experiments.crowd_gap_two_by_two import (
    BOOTSTRAP_BLOCK_LENGTH,
    BOOTSTRAP_CANDIDATE_ID,
    BOOTSTRAP_CONFIDENCE,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEEDS,
    CAPTAIN,
    CELLS,
    CONTRACT_VERSION,
    CROWD_CROWD,
    ELEVEN,
    ESTIMANDS,
    HISTORY_SEASON,
    INTERACTION,
    PRIMARY_ESTIMANDS,
    PRIMARY_TIMING,
    PROTOCOL,
    SYSTEM_SYSTEM,
    TIMINGS,
    TOTAL,
    CrowdGapError,
    DevelopmentInputs,
    FoldBuild,
    OwnershipTiming,
    build_fold,
    cell_outcome_diagnostics,
    cell_scores,
    classify_readings,
    decision_time_folds,
    fold_decision_counts,
    fold_estimands,
    fold_realized_outcomes,
    fold_structure,
    identity_precondition,
    iter_fold_blocks,
    load_development_inputs,
    score_cell,
    score_fold_cells,
    summarize_estimand,
)
from squadopt.optimization import OptimizationConfig

DEFAULT_JSON_OUTPUT: Final = REPOSITORY_ROOT / "docs" / "research" / "crowd_gap_two_by_two.json"
DEFAULT_BENCHMARK_RECORD: Final = REPOSITORY_ROOT / "docs" / "benchmark_v2.json"
TIMING_LOSS: Final = "timing_loss"
_REFUSALS: Final = (
    CrowdGapError,
    DataError,
    EvaluationValidationError,
    ExperimentConfigurationError,
    ExperimentExecutionError,
    OSError,
    ValueError,
)


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--benchmark-record", type=Path, default=DEFAULT_BENCHMARK_RECORD)
    parser.add_argument("--json-output", type=Path, default=DEFAULT_JSON_OUTPUT)
    parser.add_argument("--markdown-output", type=Path, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build every cell, print structural counts only, score nothing, write nothing.",
    )
    return parser.parse_args()


def _build_all(
    inputs: DevelopmentInputs,
    folds: pd.DataFrame,
    config: OptimizationConfig,
) -> list[FoldBuild]:
    return [
        build_fold(block, inputs.panel, inputs.ownership, config)
        for block in iter_fold_blocks(folds)
    ]


def structural_report(builds: Sequence[FoldBuild]) -> dict[str, object]:
    """Counts of what was built, and nothing that an outcome could have produced."""

    structures = [fold_structure(build) for build in builds]
    seasons = Counter(str(item["season"]) for item in structures)
    sizes = sorted({tuple(size) for item in structures for size in _sizes(item)})
    pool = [_integer(item["pool_players"]) for item in structures]
    missing = [_integer(item["lagged_ownership_missing"]) for item in structures]
    older = [_integer(item["lagged_ownership_older_than_one_round"]) for item in structures]
    same_week_missing = [_integer(item["same_week_ownership_missing"]) for item in structures]
    by_season: dict[str, dict[str, int]] = {}
    for item in structures:
        entry = by_season.setdefault(
            str(item["season"]),
            {
                "folds": 0,
                "pool_players": 0,
                "lagged_ownership_missing": 0,
                "lagged_ownership_older_than_one_round": 0,
                "same_week_ownership_missing": 0,
            },
        )
        entry["folds"] += 1
        for key in (
            "pool_players",
            "lagged_ownership_missing",
            "lagged_ownership_older_than_one_round",
            "same_week_ownership_missing",
        ):
            entry[key] += _integer(item[key])
    return {
        "folds": len(structures),
        "folds_per_season": {season: seasons[season] for season in sorted(seasons)},
        "cells_per_fold": len(CELLS) * len(TIMINGS),
        "cell_sizes_squad_eleven_bench": [list(size) for size in sizes],
        "system_solver_status_counts": dict(
            sorted(Counter(str(item["system_solver_status"]) for item in structures).items())
        ),
        "pool_players_total": sum(pool),
        "pool_players_min": min(pool),
        "pool_players_max": max(pool),
        "lagged_ownership_missing_total": sum(missing),
        "lagged_ownership_missing_max_in_a_fold": max(missing),
        "lagged_ownership_older_than_one_round_total": sum(older),
        "folds_with_every_lagged_value_older_than_one_round": [
            str(item["fold_id"])
            for item in structures
            if _integer(item["lagged_ownership_older_than_one_round"])
            + _integer(item["lagged_ownership_missing"])
            == _integer(item["pool_players"])
        ],
        "same_week_ownership_missing_total": sum(same_week_missing),
        "per_season": {season: by_season[season] for season in sorted(by_season)},
    }


def _integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CrowdGapError(f"Expected an integer count, got {value!r}.")
    return value


def _sizes(item: Mapping[str, object]) -> list[tuple[int, ...]]:
    sizes = item["cell_sizes"]
    if not isinstance(sizes, list):
        raise CrowdGapError("A fold structure must list its cell sizes.")
    return [tuple(size) for size in sizes]


def dry_run(arguments: argparse.Namespace) -> int:
    """Build every cell and print structure. No score is computed anywhere on this path."""

    started = time.perf_counter()
    inputs = load_development_inputs(arguments.archive_root, seasons=DEVELOPMENT_SEASONS)
    loaded = time.perf_counter()
    folds = decision_time_folds(inputs.residuals)
    builds = _build_all(inputs, folds, OptimizationConfig())
    built = time.perf_counter()
    report = structural_report(builds)
    print("Dry run: structural counts only. No cell was scored and nothing was written.")
    print(json.dumps(report, indent=2, sort_keys=True))
    print(f"seconds_loading_folds {loaded - started:.1f}")
    print(f"seconds_building_cells {built - loaded:.1f}")
    return 0


def _sha256_lf(path: Path) -> str:
    """Digest of a text file's bytes with line endings normalized to LF.

    A Windows checkout under `core.autocrlf` holds CRLF where the object database holds LF,
    so a digest of the raw bytes would name a file no other checkout has.
    """

    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _benchmark_rows(path: Path) -> tuple[list[Mapping[str, object]], str]:
    document = json.loads(path.read_text(encoding="utf-8"))
    historical = document.get("historical") if isinstance(document, dict) else None
    rows = historical.get("rows") if isinstance(historical, dict) else None
    if not isinstance(rows, list) or not rows:
        raise CrowdGapError(f"{path} carries no historical rows to compare against.")
    return rows, str(document.get("repository_commit", ""))


def _share(flags: Sequence[bool]) -> float:
    return sum(1 for flag in flags if flag) / len(flags)


def _descriptive(
    rows: Sequence[Mapping[str, object]],
    timing: OwnershipTiming,
) -> dict[str, object]:
    counts = [_mapping(_mapping(row["decision_counts"])[timing.value]) for row in rows]
    estimands = [_mapping(_mapping(row["estimands"])[timing.value]) for row in rows]
    differing = [
        _number(estimand[CAPTAIN])
        for count, estimand in zip(counts, estimands, strict=True)
        if not bool(count["same_captain"])
    ]
    diagnostics = [_mapping(_mapping(row["cell_diagnostics"])[timing.value]) for row in rows]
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


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CrowdGapError("Expected a mapping in the record under construction.")
    return value


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CrowdGapError(f"Expected a number, got {value!r}.")
    return float(value)


def measure(arguments: argparse.Namespace) -> dict[str, object] | None:
    """Run the protocol. Returns None when the identity precondition stops the run."""

    started = datetime.now(UTC)
    revision, dirty = _git_revision()
    record_rows, record_commit = _benchmark_rows(arguments.benchmark_record)
    config = OptimizationConfig()
    inputs = load_development_inputs(arguments.archive_root, seasons=DEVELOPMENT_SEASONS)
    builds = _build_all(inputs, decision_time_folds(inputs.residuals), config)
    blocks = {str(block["fold_id"].iloc[0]): block for block in iter_fold_blocks(inputs.residuals)}
    realized = {
        build.fold_id: fold_realized_outcomes(blocks[build.fold_id], inputs.panel)
        for build in builds
    }

    # The identity precondition comes before any other number: only the two uncrossed
    # same-week cells are scored here, and a mismatch ends the run with fold ids alone.
    uncrossed: dict[str, tuple[float, float]] = {}
    for build in builds:
        cells = build.cells[OwnershipTiming.SAME_WEEK]
        outcomes = realized[build.fold_id]
        try:
            uncrossed[build.fold_id] = (
                score_cell(cells.system_system, outcomes).total_points,
                score_cell(cells.crowd_crowd, outcomes).total_points,
            )
        except EvaluationValidationError as error:
            raise CrowdGapError(f"Fold {build.fold_id}: {error}") from error
    identity = identity_precondition(uncrossed, record_rows)
    if not bool(identity["passed"]):
        print("Identity precondition failed; nothing else was read and no record is written.")
        print(json.dumps(identity, indent=2, sort_keys=True))
        return None

    rows: list[dict[str, object]] = []
    for build in builds:
        outcomes = realized[build.fold_id]
        scores: dict[str, dict[str, float]] = {}
        estimands: dict[str, dict[str, float]] = {}
        diagnostics: dict[str, dict[str, object]] = {}
        for timing in TIMINGS:
            cells = build.cells[timing]
            try:
                scored = score_fold_cells(cells, outcomes)
            except EvaluationValidationError as error:
                raise CrowdGapError(f"Fold {build.fold_id}: {error}") from error
            scores[timing.value] = {cell: scored[cell].total_points for cell in CELLS}
            estimands[timing.value] = fold_estimands(cell_scores(scored))
            decisions = cells.by_name()
            diagnostics[timing.value] = {
                cell: cell_outcome_diagnostics(decisions[cell], scored[cell], outcomes)
                for cell in CELLS
            }
        same_week = OwnershipTiming.SAME_WEEK.value
        lagged = OwnershipTiming.LAGGED.value
        if scores[same_week][SYSTEM_SYSTEM] != scores[lagged][SYSTEM_SYSTEM]:
            raise CrowdGapError(f"Fold {build.fold_id}: the system cell differs between timings.")
        rows.append(
            {
                **fold_structure(build),
                "scores": scores,
                "estimands": estimands,
                TIMING_LOSS: scores[same_week][CROWD_CROWD] - scores[lagged][CROWD_CROWD],
                "decision_counts": fold_decision_counts(build),
                "cell_diagnostics": diagnostics,
            }
        )

    summaries: dict[str, dict[str, object]] = {}
    for timing in TIMINGS:
        per_fold = [
            (str(row["season"]), _mapping(_mapping(row["estimands"])[timing.value])) for row in rows
        ]
        summaries[timing.value] = {
            name: summarize_estimand(
                [(season, _number(values[name])) for season, values in per_fold]
            )
            for name in ESTIMANDS
        }
    timing_loss = summarize_estimand(
        [(str(row["season"]), _number(row[TIMING_LOSS])) for row in rows]
    )
    primary = {name: _mapping(summaries[PRIMARY_TIMING.value][name]) for name in ESTIMANDS}
    readings = classify_readings(
        primary, _mapping(summaries[OwnershipTiming.SAME_WEEK.value][TOTAL]), timing_loss
    )
    between = [_mapping(_mapping(row["decision_counts"])["between_timings"]) for row in rows]
    finished = datetime.now(UTC)
    stamp = finished.strftime("%Y-%m-%dT%H:%M:%SZ")
    metadata = artifact_metadata(
        panel_rows=len(inputs.panel),
        created_utc=stamp,
        history_seasons=[HISTORY_SEASON, *DEVELOPMENT_SEASONS],
    )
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
            "structure": structural_report(builds),
            "scorer": "official_autosub_captain_v2",
        },
        "solver": {
            "solver_time_limit_seconds": config.solver_time_limit_seconds,
            "solver_deterministic_time_limit": config.solver_deterministic_time_limit,
            "binding_limit": "wall_clock",
            "note": "the settings benchmark_v2 ran under, so the uncrossed cells reproduce it",
        },
        "identity_precondition": {
            **identity,
            "benchmark_record": "docs/benchmark_v2.json",
            "benchmark_record_sha256_lf": _sha256_lf(arguments.benchmark_record),
            "benchmark_record_repository_commit": record_commit,
        },
        "bootstrap": {
            "method": "squadopt.evaluation.statistics.season_aware_moving_block_interval",
            "confidence_level": BOOTSTRAP_CONFIDENCE,
            "resamples": BOOTSTRAP_RESAMPLES,
            "moving_block_length": BOOTSTRAP_BLOCK_LENGTH,
            "base_seeds": list(BOOTSTRAP_SEEDS),
            "candidate_id": BOOTSTRAP_CANDIDATE_ID,
        },
        "primary_timing": PRIMARY_TIMING.value,
        "primary_estimands": list(PRIMARY_ESTIMANDS),
        "cell_means": {
            timing.value: {
                cell: fmean(
                    _number(_mapping(_mapping(row["scores"])[timing.value])[cell]) for row in rows
                )
                for cell in CELLS
            }
            for timing in TIMINGS
        },
        "estimands": summaries,
        TIMING_LOSS: timing_loss,
        "descriptive": {
            **{timing.value: _descriptive(rows, timing) for timing in TIMINGS},
            "between_timings": {
                "mean_template_shared_starters": fmean(
                    _number(item["template_shared_starters"]) for item in between
                ),
                "template_same_captain_share": _share(
                    [bool(item["template_same_captain"]) for item in between]
                ),
            },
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


def to_markdown(document: Mapping[str, object]) -> str:
    """Render the record from the in-memory document, in the protocol's own order."""

    readings = _mapping(document["readings"])
    names = readings["readings"]
    if not isinstance(names, list):
        raise CrowdGapError("The readings must be a list.")
    estimands = _mapping(document["estimands"])
    identity = _mapping(document["identity_precondition"])
    population = _mapping(document["population"])
    structure = _mapping(population["structure"])
    thresholds = _mapping(readings["thresholds"])
    lines = [
        "# Crowd gap two by two: eleven or captain, same-week or lagged ownership",
        "",
        f"Reading on the lagged timing: **{', '.join(str(name) for name in names)}**. "
        "Measurement only; nothing is promoted and no default changes.",
        "",
        f"- Protocol: `{document['protocol']}`; contract `{document['contract_version']}`.",
        f"- Population: {structure['folds']} folds, seasons "
        f"{', '.join(str(season) for season in DEVELOPMENT_SEASONS)}; scorer "
        f"`{population['scorer']}`. The locked 2025-26 season was not read.",
        f"- Identity precondition against `{identity['benchmark_record']}`: passed, maximum "
        "absolute difference 0 in both uncrossed cells over "
        f"{identity['measured_folds']} folds.",
        f"- Commit `{document['repository_commit']}`; working tree dirty: "
        f"{document['working_tree_dirty']}.",
        "- Differences are crowd minus system, points a gameweek. Intervals are the 90% "
        "season-aware moving-block bootstrap at base seeds "
        f"{', '.join(str(seed) for seed in BOOTSTRAP_SEEDS)}.",
        "",
    ]
    labels = {
        TOTAL: "Total gap",
        CAPTAIN: "Captain effect",
        ELEVEN: "Eleven effect",
        INTERACTION: "Interaction",
    }
    season_header = " | ".join(DEVELOPMENT_SEASONS)
    interval_header = " | ".join(f"90% interval, seed {seed}" for seed in BOOTSTRAP_SEEDS)
    for timing in (PRIMARY_TIMING, OwnershipTiming.SAME_WEEK):
        role = "primary" if timing is PRIMARY_TIMING else "descriptive"
        block = _mapping(estimands[timing.value])
        lines += [
            f"## {timing.value.replace('_', ' ').capitalize()} ownership ({role})",
            "",
            f"| Estimand | Mean | {interval_header} | {season_header} | Detectable at own spread |",
            "| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        lines += [_estimand_line(labels[name], _mapping(block[name])) for name in labels]
        lines += [
            _estimand_line(f"Single contrast `{name}`", _mapping(block[name]))
            for name in ESTIMANDS
            if name not in labels
        ]
        lines.append("")
    lines += [
        "## Timing loss (same-week total minus lagged total)",
        "",
        f"| Estimand | Mean | {interval_header} | {season_header} | Detectable at own spread |",
        "| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
        _estimand_line("Timing loss", _mapping(document[TIMING_LOSS])),
        "",
        "## Readings",
        "",
        f"- Licence floor {thresholds['licence_floor_points']} points; index detectable effect "
        f"{thresholds['index_detectable_effect_points']} points; timing artefact bar "
        f"{_signed(thresholds['timing_artefact_bar_points'])}.",
    ]
    clauses = _mapping(readings["clauses"])
    for reading, entries in clauses.items():
        rendered = "; ".join(f"{name}: {value}" for name, value in _mapping(entries).items())
        lines.append(f"- `{reading}`: {rendered}.")
    ranks = readings["ranks_and_does_not_certify"]
    fragile = readings["seed_fragile_intervals"]
    lines += [
        f"- Below the index detectable effect, so ranks and does not certify: {ranks}.",
        f"- Seed-fragile intervals: {fragile}.",
        "",
        "The descriptive counts, the per-cell means and every per-fold value are in the JSON "
        "record.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    arguments = _parse_arguments()
    if not arguments.archive_root.is_dir():
        print(f"Archive not found at {arguments.archive_root}.")
        return 1
    if arguments.dry_run:
        try:
            return dry_run(arguments)
        except _REFUSALS as error:
            print(f"Crowd gap dry run refused: {error}")
            return 1
    json_output: Path = arguments.json_output
    markdown_output: Path = (
        arguments.markdown_output
        if arguments.markdown_output is not None
        else json_output.with_suffix(".md")
    )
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

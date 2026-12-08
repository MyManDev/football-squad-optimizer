"""Measure what the crowd's choices before a deadline add to an exact squad planner.

The protocol is ``docs/research/crowd_transfer_prereg.md``. Three modes:

``dry-run``
    Builds every decision of 2026-27 GW7 to GW14, and with ``--archive-root`` of the
    development folds, from decision-time inputs, and reports how often the forecast
    columns choose different players and the spread their points difference would have if
    the crowd added nothing. It never calls the scorer and never reads the outcome of a
    week it decides; earlier weeks' outcomes enter only as calibration rows.
``development``
    The exploratory reading on the 147 development folds, with the two reference planners.
``prospective``
    The registered reading, once, after GW38 is settled and checked in the public record.

A 2026-27 week is bound as the forecast-level study binds it: the decision capture the
public forecast record names, the handoff issued for that capture whose forecast reproduces
every published value, and, for a week served before the repair, the registered version
rebuilt from that handoff and that capture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Any

import pandas as pd
from scripts._forecast_level_forward_inputs import week_outcomes
from scripts._provenance import DEFAULT_ARCHIVE_ROOT, REPOSITORY_ROOT, _git_revision, write_json

from squadopt.application.defcon_component import served_handoff
from squadopt.application.forecast_record import FORECAST_POINTS_SCALE
from squadopt.data._long_paths import addressable
from squadopt.data.atomic import write_bytes_once, write_document_once
from squadopt.data.snapshots import CapturedSnapshot, read_snapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD
from squadopt.data.timestamps import as_instant
from squadopt.experiments.crowd_transfer import (
    BASE,
    CALIBRATED,
    CONTRACT_VERSION,
    CROWD_CALIBRATED,
    DELTA_POINTS,
    DEVELOPMENT_BURN_IN_FOLDS,
    FIRST_SCORED_GAMEWEEK,
    FIRST_TRAINING_GAMEWEEK,
    FORECAST_ARMS,
    LAST_SCORED_GAMEWEEK,
    MIN_SCORED_WEEKS,
    PRIMARY_CONTRAST,
    PROSPECTIVE_SEASON,
    PROTOCOL,
    REFERENCE_PLANNERS,
    SECONDARY_CONTRASTS,
    SOLVER_LADDER,
    TEMPLATE,
    CrowdTransferError,
    DecisionWeek,
    DevelopmentWeeks,
    WeekDecisions,
    decide_week,
    decision_change,
    load_development_weeks,
    null_difference_variance,
    player_variance,
    power_against_delta,
    registered_reading,
    score_week,
    selection_optimism,
    summarize_contrast,
    variance_table,
    walk_forward,
    weeks_for_power,
)
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import (
    InSeasonProjection,
    RecommendationInputs,
    project,
    read_inputs,
)
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS

REGISTERED_VERSION = DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
DRY_RUN_LAST_GAMEWEEK = 14
DEFAULT_DATA = REPOSITORY_ROOT / "data"
DEFAULT_HANDOFF_DIR = REPOSITORY_ROOT / ".codex-tmp" / "phase-e-frozen-inputs"
COMPONENT_FILES = (
    "phase_c_component_oof_v1.csv",
    "phase_c_component_oof_v1.roster.csv",
    "phase_c_component_oof_v1.manifest.json",
)


class VoidWeek(Exception):
    """A week whose issued model is neither the registered version nor its base."""


# --- binding a 2026-27 week -------------------------------------------------------------------


@dataclass(frozen=True)
class PublicRecord:
    weeks: Mapping[int, Mapping[str, Any]]
    players: Sequence[Mapping[str, Any]]
    sha256: str


def read_public_record(path: Path) -> PublicRecord:
    raw = path.read_bytes()
    document = json.loads(raw)
    payload = document["payload"]
    if payload["season"] != PROSPECTIVE_SEASON or payload["points_scale"] != FORECAST_POINTS_SCALE:
        raise SystemExit("Expected the 2026-27 public forecast record at its published scale.")
    weeks = {int(week["gameweek"]): week for week in payload["gameweeks"]}
    return PublicRecord(weeks, payload["players"], hashlib.sha256(raw).hexdigest())


def _published(record: PublicRecord, gameweek: int, field: str) -> dict[int, int]:
    values = record.weeks[gameweek][field]
    return {
        int(player["id"]): int(value)
        for player, value in zip(record.players, values, strict=True)
        if value is not None
    }


def _issued(
    handoff_root: Path, inputs: RecommendationInputs, published: Mapping[int, int]
) -> InSeasonProjection:
    """The one handoff issued for the capture whose forecast reproduces every published value."""

    gameweek = inputs.deadline.gameweek
    current = handoff_path_for(handoff_root, PROSPECTIVE_SEASON, gameweek)
    archive = handoff_root / "by-capture" / inputs.snapshot_id
    candidates = ([current] if current.exists() else []) + sorted(archive.glob("*.json"))
    matches: dict[str, InSeasonProjection] = {}
    for path in candidates:
        if path.parent == archive and hashlib.sha256(path.read_bytes()).hexdigest() != path.stem:
            raise SystemExit(f"GW{gameweek}: an archived handoff fails its content address.")
        handoff = read_projection_handoff(path)
        if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
            inputs.snapshot_id,
            PROSPECTIVE_SEASON,
            gameweek,
        ):
            continue
        table = project(inputs, in_season=handoff).table
        replayed = {
            int(code): scale_expected_points(points, FORECAST_POINTS_SCALE)
            for code, points in zip(table["player_id"], table["expected_points"], strict=True)
        }
        if replayed == published:
            matches[handoff.fingerprint] = handoff
    if len(matches) != 1:
        raise SystemExit(f"GW{gameweek}: expected one issued handoff matching every forecast.")
    return next(iter(matches.values()))


def _registered(snapshot: CapturedSnapshot, issued: InSeasonProjection) -> InSeasonProjection:
    """The registered version: the issued handoff itself, or the repair added to its base."""

    if issued.model_version == REGISTERED_VERSION:
        served = issued
    elif issued.model_version == COMPONENT_MODEL_VERSION:
        served = served_handoff(snapshot, issued)
    else:
        raise VoidWeek(f"issued {issued.model_version}")
    status = served.diagnostics.get("defcon_component_status")
    if served.model_version != REGISTERED_VERSION or status != "added":
        raise VoidWeek(f"registered term {status}")
    return served


def crowd_fields(snapshot: CapturedSnapshot) -> pd.DataFrame:
    """Holding share and net transfer share of every player in the capture, by player code."""

    bootstrap = json.loads(snapshot.payloads[BOOTSTRAP_PAYLOAD])
    managers = int(bootstrap["total_players"])
    if managers <= 0:
        raise SystemExit("The capture states no managers.")
    rows = [
        {
            "player_id": int(element["code"]),
            "ownership_share": float(element["selected_by_percent"]) / 100.0,
            "net_transfer_share": (
                int(element["transfers_in_event"]) - int(element["transfers_out_event"])
            )
            / managers,
        }
        for element in bootstrap["elements"]
    ]
    return pd.DataFrame(rows)


def bind_week(
    record: PublicRecord, gameweek: int, snapshot_root: Path, handoff_root: Path
) -> DecisionWeek:
    """One 2026-27 decision week from the capture and handoff the public record names."""

    week = record.weeks[gameweek]
    snapshot = read_snapshot(snapshot_root, week["forecast_snapshot_id"])
    inputs = read_inputs(snapshot, season=PROSPECTIVE_SEASON, gameweek=gameweek)
    deadline = as_instant(inputs.deadline.deadline_utc)
    captured = as_instant(snapshot.metadata.captured_at_utc)
    if deadline != as_instant(week["deadline_utc"]) or not (
        captured <= as_instant(week["forecast_generated_at_utc"]) < deadline
    ):
        raise SystemExit(
            f"GW{gameweek}: the capture and the publication are not before the deadline."
        )
    issued = _issued(handoff_root, inputs, _published(record, gameweek, "expected_scaled"))
    registered = _registered(snapshot, issued)
    table = project(inputs, in_season=registered).table
    pool = table.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].copy()
    pool["base_points"] = table["expected_points"].astype("float64").clip(lower=0.0)
    pool = pool.merge(crowd_fields(snapshot), on="player_id", how="left", validate="one_to_one")
    if bool(pool[["ownership_share", "net_transfer_share"]].isna().any().any()):
        raise SystemExit(f"GW{gameweek}: a projected player is missing from the capture.")
    return DecisionWeek(
        key=f"{PROSPECTIVE_SEASON}-gw{gameweek:02d}",
        season=PROSPECTIVE_SEASON,
        gameweek=gameweek,
        pool=pool,
        provenance={
            "decision_snapshot_id": snapshot.metadata.snapshot_id,
            "captured_at_utc": snapshot.metadata.captured_at_utc,
            "deadline_utc": week["deadline_utc"],
            "hours_before_deadline": round((deadline - captured).total_seconds() / 3600.0, 2),
            "issued_model_version": issued.model_version,
            "issued_fingerprint": issued.fingerprint,
            "registered_fingerprint": registered.fingerprint,
            "rebuilt_from_base": issued.model_version != REGISTERED_VERSION,
        },
    )


def week_realized(
    record: PublicRecord, gameweek: int, snapshot_root: Path, cache: dict[str, CapturedSnapshot]
) -> pd.DataFrame:
    """Checked official points and minutes of one settled week, by player code."""

    week = record.weeks[gameweek]
    if not week["actual_checked"]:
        raise SystemExit(f"GW{gameweek}: the public outcome is not checked.")
    capture = str(week["actual_snapshot_id"])
    if capture not in cache:
        cache[capture] = read_snapshot(snapshot_root, capture)
    outcomes = week_outcomes(cache[capture], gameweek)
    published = _published(record, gameweek, "actual")
    if any(outcomes.get(code, {}).get("points") != points for code, points in published.items()):
        raise SystemExit(f"GW{gameweek}: the captured points differ from the public record.")
    return pd.DataFrame(
        [
            {"player_id": code, "total_points": value["points"], "minutes": value["minutes"]}
            for code, value in sorted(outcomes.items())
        ]
    )


def bind_season(
    record: PublicRecord,
    gameweeks: Sequence[int],
    snapshot_root: Path,
    handoff_root: Path,
) -> tuple[list[DecisionWeek], list[dict[str, object]]]:
    weeks: list[DecisionWeek] = []
    void: list[dict[str, object]] = []
    for gameweek in gameweeks:
        if gameweek not in record.weeks:
            raise SystemExit(f"GW{gameweek} is not in the public forecast record.")
        try:
            weeks.append(bind_week(record, gameweek, snapshot_root, handoff_root))
        except VoidWeek as error:
            void.append({"gameweek": gameweek, "reason": str(error)})
    return weeks, void


# --- decisions in parallel ----------------------------------------------------------------------


def _decide(task: tuple[DecisionWeek, pd.DataFrame | None, tuple[str, ...]]) -> WeekDecisions:
    week, training, planners = task
    return decide_week(week, training, reference_planners=planners)


def _decide_all(
    tasks: Sequence[tuple[DecisionWeek, pd.DataFrame | None, tuple[str, ...]]], workers: int
) -> list[WeekDecisions]:
    if workers <= 1:
        return [_decide(task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_decide, tasks))


def _steps(decisions: WeekDecisions) -> dict[str, object]:
    return {
        name: {"steps": [list(step) for step in arm.solver_steps], "proved": arm.proved}
        for name, arm in decisions.arms.items()
    }


# --- dry run -----------------------------------------------------------------------------


def dry_run_rows(
    weeks: Sequence[DecisionWeek],
    outcomes: Mapping[str, pd.DataFrame],
    *,
    first_target: int,
    workers: int,
) -> list[dict[str, object]]:
    """Decisions and changes per target week, and the null variance of the primary contrast."""

    targets = list(walk_forward(weeks, outcomes, first_target=first_target))
    decided = _decide_all([(week, training, ()) for week, training in targets], workers)
    rows: list[dict[str, object]] = []
    for (week, training), decisions in zip(targets, decided, strict=True):
        arms = decisions.arms
        variances = player_variance(variance_table(training), week.pool)
        rows.append(
            {
                "week": week.key,
                "provenance": dict(week.provenance),
                "training_weeks": len(set(training["week"])),
                "calibrations": {
                    name: fit.as_record() for name, fit in decisions.calibrations.items()
                },
                "solver": _steps(decisions),
                "changes": {
                    "crowd_calibrated_vs_calibrated": decision_change(
                        arms[CROWD_CALIBRATED].decision, arms[CALIBRATED].decision
                    ),
                    "crowd_calibrated_vs_base": decision_change(
                        arms[CROWD_CALIBRATED].decision, arms[BASE].decision
                    ),
                    "calibrated_vs_base": decision_change(
                        arms[CALIBRATED].decision, arms[BASE].decision
                    ),
                    "template_vs_base": decision_change(decisions.template, arms[BASE].decision),
                },
                "null_variance_primary": null_difference_variance(
                    arms[CROWD_CALIBRATED].decision, arms[CALIBRATED].decision, variances
                ),
            }
        )
    return rows


def dry_run_summary(rows: Sequence[Mapping[str, Any]], scored_weeks: int) -> dict[str, object]:
    """How often the primary columns differ, the null spread and the power it implies."""

    primary = [row["changes"]["crowd_calibrated_vs_calibrated"] for row in rows]
    variances = [float(row["null_variance_primary"]) for row in rows]
    spread = math.sqrt(fmean(variances))
    summary: dict[str, object] = {
        "target_weeks": len(rows),
        "weeks_with_a_changed_starter": sum(1 for row in primary if row["starters_changed"] > 0),
        "weeks_with_a_changed_captain": sum(1 for row in primary if row["captain_changed"]),
        "mean_starters_changed": fmean(row["starters_changed"] for row in primary),
        "mean_squad_players_changed": fmean(row["squad_players_changed"] for row in primary),
        "null_spread_points": spread,
        "all_solves_proved": all(arm["proved"] for row in rows for arm in row["solver"].values()),
    }
    if spread > 0.0:
        summary.update(
            {
                "scored_weeks_planned": scored_weeks,
                "power_of_less_than_delta_if_no_gain": power_against_delta(spread, scored_weeks),
                "weeks_for_80_percent_power": weeks_for_power(spread),
            }
        )
    return summary


def run_dry(arguments: argparse.Namespace) -> dict[str, object]:
    record = read_public_record(arguments.forecast_record)
    gameweeks = range(FIRST_TRAINING_GAMEWEEK, DRY_RUN_LAST_GAMEWEEK + 1)
    snapshot_root = Path(addressable(arguments.data / "snapshots"))
    handoff_root = Path(addressable(arguments.data / "handoffs"))
    weeks, void = bind_season(record, gameweeks, snapshot_root, handoff_root)
    if void:
        raise SystemExit(f"A dry-run week is void: {void!r}.")
    cache: dict[str, CapturedSnapshot] = {}
    outcomes = {
        week.key: week_realized(record, week.gameweek, snapshot_root, cache) for week in weeks[:-1]
    }
    planned = LAST_SCORED_GAMEWEEK - FIRST_SCORED_GAMEWEEK + 1
    season_rows = dry_run_rows(weeks, outcomes, first_target=1, workers=arguments.workers)
    result: dict[str, object] = {
        "season": {
            "weeks": season_rows,
            "summary": dry_run_summary(season_rows, planned),
            "public_record_sha256": record.sha256,
        }
    }
    if arguments.archive_root is not None:
        development = _development(arguments)
        outcomes = {key: value for key, value in development.outcomes.items()}
        rows = dry_run_rows(
            development.weeks,
            outcomes,
            first_target=DEVELOPMENT_BURN_IN_FOLDS,
            workers=arguments.workers,
        )
        result["development"] = {
            "weeks": rows,
            "summary": dry_run_summary(rows, planned),
            "identity": dict(development.identity),
        }
    return result


# --- readings ------------------------------------------------------------------------------------


def _contrast_values(
    scored: Sequence[tuple[WeekDecisions, Mapping[str, float]]], first: str, second: str
) -> list[tuple[str, float]]:
    return [(decisions.season, points[first] - points[second]) for decisions, points in scored]


def scored_rows(
    weeks: Sequence[DecisionWeek],
    outcomes: Mapping[str, pd.DataFrame],
    *,
    first_target: int,
    workers: int,
    reference_planners: tuple[str, ...] = (),
) -> tuple[list[tuple[WeekDecisions, dict[str, float]]], list[dict[str, object]]]:
    """Decide every target week, then score it; the decisions never see the scorer."""

    targets = list(walk_forward(weeks, outcomes, first_target=first_target))
    tasks = [(week, training, reference_planners) for week, training in targets]
    decided = _decide_all(tasks, workers)
    scored: list[tuple[WeekDecisions, dict[str, float]]] = []
    rows: list[dict[str, object]] = []
    for (week, _), decisions in zip(targets, decided, strict=True):
        realized = outcomes[week.key]
        points = score_week(decisions, realized)
        scored.append((decisions, points))
        rows.append(
            {
                "week": week.key,
                "provenance": dict(week.provenance),
                "points": points,
                "solver": _steps(decisions),
                "calibrations": {
                    name: fit.as_record() for name, fit in decisions.calibrations.items()
                },
                "selection_optimism": {
                    name: selection_optimism(arm, realized) for name, arm in decisions.arms.items()
                },
                "changes": {
                    "crowd_calibrated_vs_calibrated": decision_change(
                        decisions.arms[CROWD_CALIBRATED].decision,
                        decisions.arms[CALIBRATED].decision,
                    )
                },
            }
        )
    return scored, rows


def reading(scored: Sequence[tuple[WeekDecisions, Mapping[str, float]]]) -> dict[str, object]:
    proved = [(decisions, points) for decisions, points in scored if decisions.proved]
    first, second = PRIMARY_CONTRAST
    every = _contrast_values(scored, first, second)
    return {
        "primary": {
            "contrast": [first, second],
            "summary": summarize_contrast(every),
            "summary_proved_weeks": (
                summarize_contrast(_contrast_values(proved, first, second))
                if len(proved) >= 2
                else None
            ),
            "registered_reading": registered_reading(
                every, _contrast_values(proved, first, second)
            ),
            "delta_points": DELTA_POINTS,
        },
        "secondary": {
            f"{left}_minus_{right}": summarize_contrast(_contrast_values(scored, left, right))
            for left, right in SECONDARY_CONTRASTS
        },
    }


def _development(arguments: argparse.Namespace) -> DevelopmentWeeks:
    handoff = arguments.handoff_dir
    return load_development_weeks(
        arguments.archive_root, *(handoff / name for name in COMPONENT_FILES)
    )


def run_development(arguments: argparse.Namespace) -> dict[str, object]:
    """The exploratory reading: the arms from fold nine on, the planners on every fold."""

    development = _development(arguments)
    burn_in = development.weeks[:DEVELOPMENT_BURN_IN_FOLDS]
    planners_only = _decide_all(
        [(week, None, REFERENCE_PLANNERS) for week in burn_in], arguments.workers
    )
    scored, rows = scored_rows(
        development.weeks,
        development.outcomes,
        first_target=DEVELOPMENT_BURN_IN_FOLDS,
        workers=arguments.workers,
        reference_planners=REFERENCE_PLANNERS,
    )
    every_fold = [
        (decisions, score_week(decisions, development.outcomes[decisions.key]))
        for decisions in planners_only
    ] + list(scored)
    planners = (BASE, *REFERENCE_PLANNERS)
    optimism = {
        planner: [
            selection_optimism(decisions.arms[planner], development.outcomes[decisions.key])
            for decisions, _ in every_fold
        ]
        for planner in planners
    }
    return {
        "identity": dict(development.identity),
        "burn_in_folds": DEVELOPMENT_BURN_IN_FOLDS,
        "reading": reading(scored),
        "planners": {
            planner: {
                "folds": len(every_fold),
                "crowd_gap": summarize_contrast(_contrast_values(every_fold, TEMPLATE, planner)),
                "selection_optimism_per_starter": fmean(row["per_starter"] for row in values),
                "selection_optimism_captain": fmean(row["captain"] for row in values),
                "solves_proved": sum(1 for d, _ in every_fold if d.arms[planner].proved),
            }
            for planner, values in optimism.items()
        },
        "weeks": rows,
        "planner_points_by_fold": [
            {"week": decisions.key, "points": points} for decisions, points in every_fold
        ],
    }


def run_prospective(arguments: argparse.Namespace) -> dict[str, object]:
    record = read_public_record(arguments.forecast_record)
    last = record.weeks.get(LAST_SCORED_GAMEWEEK)
    if last is None or not last["actual_checked"]:
        raise SystemExit("The registered reading waits for GW38 to be settled and checked.")
    snapshot_root = Path(addressable(arguments.data / "snapshots"))
    handoff_root = Path(addressable(arguments.data / "handoffs"))
    gameweeks = range(FIRST_TRAINING_GAMEWEEK, LAST_SCORED_GAMEWEEK + 1)
    weeks, void = bind_season(record, gameweeks, snapshot_root, handoff_root)
    cache: dict[str, CapturedSnapshot] = {}
    outcomes = {
        week.key: week_realized(record, week.gameweek, snapshot_root, cache) for week in weeks
    }
    first = next(
        (index for index, week in enumerate(weeks) if week.gameweek >= FIRST_SCORED_GAMEWEEK),
        None,
    )
    if first is None or first < 1:
        raise SystemExit("No scored week has an earlier settled week to calibrate on.")
    scored, rows = scored_rows(weeks, outcomes, first_target=first, workers=arguments.workers)
    result: dict[str, object] = {
        "void_weeks": void,
        "scored_weeks": len(scored),
        "minimum_scored_weeks": MIN_SCORED_WEEKS,
        "public_record_sha256": record.sha256,
        "weeks": rows,
    }
    if len(scored) >= 2:
        result["reading"] = reading(scored)
    else:
        result["reading"] = {"primary": {"registered_reading": registered_reading([], [])}}
    return result


# --- record --------------------------------------------------------------------------------------


def _markdown(mode: str, result: Mapping[str, Any]) -> str:
    lines = [f"# Crowd transfer, {mode}", "", f"Protocol: `{PROTOCOL}`.", ""]
    if mode == "dry-run":
        for population in ("season", "development"):
            if population not in result:
                continue
            summary = result[population]["summary"]
            lines += [
                f"## {population.title()} weeks",
                "",
                "| Quantity | Value |",
                "| --- | ---: |",
            ]
            lines += [f"| {key} | {_cell(value)} |" for key, value in sorted(summary.items())]
            lines.append("")
        return "\n".join(lines)
    primary = result["reading"]["primary"]
    lines += [
        f"Registered reading: **{primary['registered_reading']['reading']}**"
        f" ({primary['registered_reading']['reason']}).",
        "",
    ]
    summary = primary.get("summary")
    if summary is not None:
        lines += ["| Quantity | Value |", "| --- | ---: |"]
        for key in ("weeks", "mean", "median", "standard_deviation"):
            lines.append(f"| {key} | {_cell(summary[key])} |")
        for seed, interval in summary["interval_90_by_seed"].items():
            lines.append(
                f"| 90% interval, seed {seed} | {interval[0]:+.3f} to {interval[1]:+.3f} |"
            )
    return "\n".join(lines) + "\n"


def _cell(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("dry-run", "development", "prospective"))
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--forecast-record", type=Path)
    parser.add_argument("--archive-root", type=Path)
    parser.add_argument("--handoff-dir", type=Path, default=DEFAULT_HANDOFF_DIR)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    arguments = parser.parse_args(argv)
    if arguments.mode in ("dry-run", "prospective") and arguments.forecast_record is None:
        parser.error("this mode reads the public forecast record")
    if arguments.mode == "development" and arguments.archive_root is None:
        arguments.archive_root = DEFAULT_ARCHIVE_ROOT
    return arguments


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    commit, dirty = _git_revision()
    if dirty:
        raise SystemExit("Commit the runner first: a record names a clean commit.")
    runners = {"dry-run": run_dry, "development": run_development, "prospective": run_prospective}
    try:
        result = runners[arguments.mode](arguments)
    except CrowdTransferError as error:
        raise SystemExit(str(error)) from error
    record = {
        "contract_version": CONTRACT_VERSION,
        "protocol": PROTOCOL,
        "mode": arguments.mode,
        "repository_commit": commit,
        "solver_ladder": list(SOLVER_LADDER),
        "forecast_arms": list(FORECAST_ARMS),
        "result": result,
    }
    markdown = _markdown(arguments.mode, result).encode("utf-8")
    if arguments.mode == "prospective":
        if write_document_once(record, arguments.json_output) != "written":
            raise FileExistsError("The registered reading is already recorded.")
        if write_bytes_once(markdown, arguments.markdown_output) != "written":
            raise FileExistsError("The registered report is already recorded.")
    else:
        write_json(arguments.json_output, record)
        arguments.markdown_output.write_bytes(markdown)
    print(f"Wrote {arguments.json_output} and {arguments.markdown_output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

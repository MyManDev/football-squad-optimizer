"""Measure whether the opponent names better weeks for a squad's chips than the match count.

    python -m scripts.measure_chip_week_choice --prepare \\
        --archive-root <archive> --handoff-dir <component handoff>
    python -m scripts.measure_chip_week_choice --score --archive-root <archive>

The protocol is `docs/research/chip_week_choice_prereg.md` and the arithmetic is in
`squadopt.experiments.chip_week_choice`.

`--prepare` builds every decision-time input: the component base's forecast of each decision
gameweek, a rating fitted on the season's own earlier matches, each club's signals, eleven
squads and one free hit squad a week. It stores them under `artifacts/chip_week_choice/` and
prints counts and solver statuses. It stores and prints no outcome. `--handoff-dir` holds
`phase_c_component_oof_v1.csv`, its `.roster.csv` and its `.manifest.json`; their digests must
be the ones `docs/phase_c_component_evaluation.json` names.

`--score` reads that file and the realized points once and writes the record,
`docs/research/chip_week_choice.json` and its Markdown twin. It refuses a changed working
tree, inputs prepared by other code and an existing record.

Measurement only. No default moves, and the locked 2025-26 season is refused before a file is
opened.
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
from typing import Any, Final

import numpy as np
import pandas as pd
from scripts._experiment_cli import (
    DEFAULT_ARCHIVE_ROOT,
    REPOSITORY_ROOT,
    artifact_metadata,
    measurement_optimization_config,
    repository_provenance,
    write_json,
    write_text,
)

from squadopt.data.errors import DataError
from squadopt.data.sources.vaastav import build_fixture_panel, build_panel, load_team_codes
from squadopt.evaluation import EvaluationError
from squadopt.evaluation.promotion import ExperimentError
from squadopt.experiments.chip_week_choice import (
    BENCH_BOOST,
    CHIP_WEEK_CHOICE_CONTRACT_VERSION,
    CHIPS,
    DEVELOPMENT_SEASONS,
    FIRST_DECISION_GAMEWEEK,
    FREE_HIT,
    HISTORY_SEASON,
    LAST_DECISION_GAMEWEEK,
    LAST_GAMEWEEK,
    OPPONENT,
    PERTURBATION_SEEDS,
    PERTURBATION_SIGMA,
    POSITIONS,
    PRIMARY_WEEKS,
    PROTOCOL,
    REPORTED_WEEKS,
    SIGNAL_ARMS,
    TRIPLE_CAPTAIN,
    VENUE,
    FoldInputs,
    Match,
    Signal,
    chip_table,
    club_signals,
    compare_calendars,
    fold_from_record,
    fold_lineups,
    fold_record,
    left_out_slopes,
    level_rating,
    mean_reading,
    neutral_values,
    regression_sums,
    relative_values,
    require_development_seasons,
    served_values,
    slope_reading,
    slopes,
    verdict,
    within_player_sums,
)
from squadopt.experiments.component_chain import load_component_chain_inputs
from squadopt.experiments.team_rating import fit_dixon_coles, load_match_results
from squadopt.optimization import optimize_squad
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff

ARTIFACT_ROOT: Final = REPOSITORY_ROOT / "artifacts" / "chip_week_choice"
DEFAULT_INPUTS: Final = ARTIFACT_ROOT / "inputs.json"
RECORD_JSON: Final = REPOSITORY_ROOT / "docs" / "research" / "chip_week_choice.json"
COMPONENT_RECORD: Final = REPOSITORY_ROOT / "docs" / "phase_c_component_evaluation.json"
HANDOFF_FIELDS: Final = (
    "table_sha256",
    "roster_sha256",
    "manifest_sha256",
    "model_version",
    "producer_repository_commit",
)
INPUTS_CONTRACT: Final = "chip_week_choice_inputs_v1"
MAXIMUM_WORKERS: Final = 6
CHIP_LABELS: Final = {
    TRIPLE_CAPTAIN: "Triple Captain",
    BENCH_BOOST: "Bench Boost",
    FREE_HIT: "Free Hit",
}
_REFUSALS: Final = (ExperimentError, EvaluationError, DataError, OSError, KeyError, ValueError)


# --- preparing the decision-time inputs --------------------------------------------


@dataclass(frozen=True, slots=True)
class SolveTask:
    """One squad solve: the fold's player table under one column of points."""

    key: tuple[str, str]
    players: pd.DataFrame


def solve(task: SolveTask) -> tuple[tuple[str, str], tuple[int, ...], str]:
    """The fifteen `optimize_squad` chooses for a task, and the solver's status."""

    result = optimize_squad(task.players, measurement_optimization_config())
    if not result.has_solution:
        raise ValueError(f"{task.key}: no squad was found ({result.solver_status}).")
    squad = tuple(sorted(int(value) for value in result.selected_squad["player_id"]))
    return task.key, squad, str(getattr(result.solver_status, "value", result.solver_status))


def perturbed(forecast: np.ndarray, *, seed: int, season: str, gameweek: int) -> np.ndarray:
    """One log-normal perturbation of a fold's forecast, drawn in player order."""

    generator = np.random.default_rng([seed, int(season[:4]), gameweek])
    noise = generator.standard_normal(len(forecast))
    return np.asarray(forecast * np.exp(PERTURBATION_SIGMA * noise), dtype="float64")


def season_matches(fixtures: pd.DataFrame) -> dict[tuple[int, int], list[Match]]:
    """Each club's matches by (club, gameweek), in kickoff order."""

    ordered = fixtures.sort_values(["gameweek", "kickoff_time_utc", "fixture_id"], kind="stable")
    result: dict[tuple[int, int], list[Match]] = {}
    for record in ordered.to_dict("records"):
        key = (int(record["team_id"]), int(record["gameweek"]))
        result.setdefault(key, []).append(
            (int(record["opponent_team_id"]), bool(record["is_home"]))
        )
    return result


@dataclass(frozen=True, slots=True)
class FoldDraft:
    """A fold before its squads are solved."""

    season: str
    gameweek: int
    weeks: tuple[int, ...]
    players: pd.DataFrame
    clubs: tuple[int, ...]
    match_counts: Mapping[int, tuple[int, ...]]
    signals: Mapping[str, Mapping[int, tuple[tuple[Signal, ...], ...]]]

    def week_points(self, week: int) -> np.ndarray:
        """The served forecast of one week of the window, as `served_values` states it."""

        forecast = self.players["expected_points"].to_numpy(dtype="float64")
        ratio = np.asarray(
            [
                self.match_counts[club][week] / max(self.match_counts[club][0], 1)
                for club in self.clubs
            ],
            dtype="float64",
        )
        return np.asarray(forecast * ratio, dtype="float64")


def draft_season(
    archive_root: Path, season: str, tables: Mapping[int, pd.DataFrame]
) -> list[FoldDraft]:
    """Every decision of one season with its calendar, rating and signals."""

    codes = load_team_codes(archive_root, season)
    code_of = {
        str(name): int(code)
        for name, code in zip(codes["name"].tolist(), codes["code"].tolist(), strict=True)
    }
    calendar = season_matches(build_fixture_panel(archive_root, seasons=(season,)))
    clubs = sorted({club for club, _ in calendar})
    results = load_match_results(archive_root, (season,))
    drafts: list[FoldDraft] = []
    for gameweek in range(FIRST_DECISION_GAMEWEEK, LAST_DECISION_GAMEWEEK + 1):
        if gameweek not in tables:
            continue
        weeks = tuple(range(gameweek, min(gameweek + REPORTED_WEEKS, LAST_GAMEWEEK + 1)))
        players = tables[gameweek].sort_values("player_id", kind="stable").reset_index(drop=True)
        players = players.assign(
            player_id=players["player_id"].astype("int64"),
            expected_points=players["expected_points"].astype("float64").clip(lower=0.0),
        )
        as_of = pd.Timestamp(results.loc[results["gameweek"].eq(gameweek), "kickoff"].min())
        rating = fit_dixon_coles(results, as_of=as_of)
        by_arm = {
            OPPONENT: club_signals(rating, clubs),
            VENUE: club_signals(level_rating(rating, clubs), clubs),
        }
        drafts.append(
            FoldDraft(
                season=season,
                gameweek=gameweek,
                weeks=weeks,
                players=players,
                clubs=tuple(code_of[str(name)] for name in players["team_id"]),
                match_counts={
                    club: tuple(len(calendar.get((club, week), [])) for week in weeks)
                    for club in clubs
                },
                signals={
                    arm: {
                        club: tuple(
                            tuple(
                                signals[(club, opponent, is_home)]
                                for opponent, is_home in calendar.get((club, week), [])
                            )
                            for week in weeks
                        )
                        for club in clubs
                    }
                    for arm, signals in by_arm.items()
                },
            )
        )
    return drafts


def solve_tasks(draft: FoldDraft) -> tuple[list[SolveTask], list[str]]:
    """The fold's solves, and for each week the name of the solve that holds its free hit."""

    fold = f"{draft.season}-gw{draft.gameweek:02d}"
    forecast = draft.players["expected_points"].to_numpy(dtype="float64")
    names: dict[bytes, str] = {forecast.tobytes(): "base"}
    tasks = [SolveTask((fold, "base"), draft.players)]
    for seed in PERTURBATION_SEEDS:
        points = perturbed(forecast, seed=seed, season=draft.season, gameweek=draft.gameweek)
        tasks.append(SolveTask((fold, f"seed{seed}"), draft.players.assign(expected_points=points)))
    free_hits: list[str] = []
    for week, gameweek in enumerate(draft.weeks):
        points = draft.week_points(week)
        name = names.get(points.tobytes())
        if name is None:
            name = f"week{gameweek}"
            names[points.tobytes()] = name
            tasks.append(SolveTask((fold, name), draft.players.assign(expected_points=points)))
        free_hits.append(name)
    return tasks, free_hits


def handoff_matches_record(identity: Mapping[str, object]) -> bool:
    """Whether the handoff read is the one the component evaluation record names."""

    source = json.loads(COMPONENT_RECORD.read_text(encoding="utf-8"))["source"]
    return all(identity[name] == source[name] for name in HANDOFF_FIELDS)


def prepare(arguments: argparse.Namespace, seasons: tuple[str, ...]) -> int:
    started = time.perf_counter()
    panel = build_panel(arguments.archive_root, seasons=(HISTORY_SEASON, *seasons))
    component = load_component_chain_inputs(
        arguments.handoff_dir,
        panel,
        read_handoff=read_phase_c_component_handoff,
        seasons=seasons,
    )
    identity = component.identity()
    if not handoff_matches_record(identity):
        print("The component handoff is not the one the evaluation record names.")
        return 1
    print(f"Forecasts composed in {time.perf_counter() - started:.0f} s.", flush=True)
    drafts = [
        draft
        for season in seasons
        for draft in draft_season(
            arguments.archive_root, season, component.projections[season].tables
        )
    ]
    tasks: list[SolveTask] = []
    plans: dict[str, list[str]] = {}
    for draft in drafts:
        fold_tasks, free_hits = solve_tasks(draft)
        tasks.extend(fold_tasks)
        plans[f"{draft.season}-gw{draft.gameweek:02d}"] = free_hits
    print(f"{len(drafts)} folds, {len(tasks)} squad solves.", flush=True)
    squads: dict[tuple[str, str], tuple[int, ...]] = {}
    statuses: Counter[str] = Counter()
    with ProcessPoolExecutor(max_workers=arguments.workers) as pool:
        for done, (key, squad, status) in enumerate(pool.map(solve, tasks, chunksize=4), start=1):
            squads[key] = squad
            statuses[status] += 1
            if done % 200 == 0:
                print(f"  {done} solves, {time.perf_counter() - started:.0f} s", flush=True)
    folds: list[FoldInputs] = []
    for draft in drafts:
        fold = f"{draft.season}-gw{draft.gameweek:02d}"
        folds.append(
            FoldInputs(
                season=draft.season,
                gameweek=draft.gameweek,
                weeks=draft.weeks,
                player_ids=tuple(int(value) for value in draft.players["player_id"]),
                positions=tuple(str(value) for value in draft.players["position"]),
                clubs=draft.clubs,
                forecast=tuple(float(value) for value in draft.players["expected_points"]),
                match_counts=draft.match_counts,
                signals=draft.signals,
                squads=(
                    squads[(fold, "base")],
                    *(squads[(fold, f"seed{seed}")] for seed in PERTURBATION_SEEDS),
                ),
                free_hits=tuple(squads[(fold, name)] for name in plans[fold]),
            )
        )
    config = measurement_optimization_config()
    document = {
        "contract_version": INPUTS_CONTRACT,
        "prepared_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        **repository_provenance(),
        "component_handoff": {name: identity[name] for name in HANDOFF_FIELDS},
        "solver_limits": {
            "solver_time_limit_seconds": config.solver_time_limit_seconds,
            "solver_deterministic_time_limit": config.solver_deterministic_time_limit,
        },
        "solver_statuses": dict(sorted(statuses.items())),
        "squad_solves": len(tasks),
        "seconds": round(time.perf_counter() - started, 1),
        "folds": [fold_record(fold) for fold in folds],
    }
    write_json(arguments.inputs, document)
    counts = Counter(fold.season for fold in folds)
    print(f"Wrote {arguments.inputs} after {document['seconds']} s.")
    print(f"  folds {dict(sorted(counts.items()))}, solver statuses {dict(statuses)}")
    for length in (PRIMARY_WEEKS, REPORTED_WEEKS):
        held = [fold for fold in folds if fold.window(length) is not None]
        once = sum(1 for fold in held if fold.every_club_once(length))
        print(f"  {length} weeks: {len(held)} windows, {once} with one match for every club")
    return 0


# --- scoring -------------------------------------------------------------------------


def realized_table(fold: FoldInputs, points: Mapping[tuple[str, int], Mapping[int, float]]) -> Any:
    """Realized points of the fold's players in each week, zero for a player without a row."""

    table = np.zeros((len(fold.player_ids), len(fold.weeks)), dtype="float64")
    for column, week in enumerate(fold.weeks):
        scored = points.get((fold.season, week), {})
        for row, player in enumerate(fold.player_ids):
            table[row, column] = scored.get(player, 0.0)
    return table


def season_points(
    archive_root: Path, seasons: tuple[str, ...]
) -> dict[tuple[str, int], dict[int, float]]:
    """Every player's realized points by season and gameweek."""

    panel = build_panel(archive_root, seasons=seasons)
    result: dict[tuple[str, int], dict[int, float]] = {}
    for season, gameweek, player, points in zip(
        panel["season"].tolist(),
        panel["gameweek"].tolist(),
        panel["player_id"].tolist(),
        panel["total_points"].tolist(),
        strict=True,
    ):
        week = result.setdefault((str(season), int(gameweek)), {})
        if int(player) in week:
            raise ValueError(f"{season} gameweek {gameweek} lists player {player} twice.")
        week[int(player)] = float(points)
    return result


def _rounded(value: object) -> object:
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, Mapping):
        return {str(key): _rounded(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_rounded(item) for item in value]
    return value


def measure(folds: Sequence[FoldInputs], realized: Sequence[Any]) -> dict[str, object]:
    """Every reading of the protocol, from the prepared folds and their realized points."""

    seasons = [fold.season for fold in folds]
    coefficients: dict[str, dict[str, dict[str, float]]] = {}
    pooled: dict[str, dict[str, float]] = {}
    for arm in SIGNAL_ARMS:
        sums = [
            regression_sums(fold, table, arm) for fold, table in zip(folds, realized, strict=True)
        ]
        coefficients[arm] = left_out_slopes(seasons, sums)
        pooled[arm] = slopes(sums)
    rows: list[dict[str, Any]] = []
    for fold, outcome in zip(folds, realized, strict=True):
        lineups = fold_lineups(fold)
        served = chip_table(lineups, served_values(fold))
        points = chip_table(lineups, outcome)
        opponent = relative_values(fold, OPPONENT, coefficients[OPPONENT][fold.season])
        arms = {
            "opponent": opponent,
            "neutral": neutral_values(fold, OPPONENT, coefficients[OPPONENT][fold.season]),
            "venue": relative_values(fold, VENUE, coefficients[VENUE][fold.season]),
        }
        tables = {name: chip_table(lineups, values) for name, values in arms.items()}
        readings = {
            name: compare_calendars(served, table, points, length=PRIMARY_WEEKS)
            for name, table in tables.items()
        }
        longer = (
            None
            if fold.window(REPORTED_WEEKS) is None
            else compare_calendars(served, tables["opponent"], points, length=REPORTED_WEEKS)
        )
        cross, square, windows = within_player_sums(fold, opponent, outcome)
        venue_cross, venue_square, _ = within_player_sums(fold, arms["venue"], outcome)
        rows.append(
            {
                "season": fold.season,
                "gameweek": fold.gameweek,
                "every_club_once": fold.every_club_once(PRIMARY_WEEKS),
                "opponent": readings["opponent"].realized_gain,
                "promised": readings["opponent"].promised_gain,
                "changed_calendars": readings["opponent"].changed_calendars,
                "alone": dict(readings["opponent"].alone),
                "neutral": readings["neutral"].realized_gain,
                "venue": readings["venue"].realized_gain,
                "five_weeks": None if longer is None else longer.realized_gain,
                "signal_cross": cross,
                "signal_square": square,
                "signal_windows": windows,
                "venue_signal_cross": venue_cross,
                "venue_signal_square": venue_square,
            }
        )

    def reading(name: str, kept: Sequence[Mapping[str, Any]] = rows) -> dict[str, object]:
        return mean_reading([str(row["season"]) for row in kept], [row[name] for row in kept])

    signal = slope_reading(seasons, [(row["signal_cross"], row["signal_square"]) for row in rows])
    calendar = reading("opponent")
    single = [row for row in rows if row["every_club_once"]]
    windows_by_season: Counter[str] = Counter()
    for row in rows:
        windows_by_season[str(row["season"])] += int(row["signal_windows"])
    return {
        "population": {
            "folds_by_season": dict(sorted(Counter(seasons).items())),
            "folds_with_one_match_for_every_club": len(single),
            "signal_player_windows_by_season": dict(sorted(windows_by_season.items())),
        },
        "coefficients": {
            arm: {"left_out": coefficients[arm], "all_four_seasons": pooled[arm]}
            for arm in SIGNAL_ARMS
        },
        "g1_signal": signal,
        "g2_calendar": calendar,
        "verdict": verdict(signal, calendar),
        "reported": {
            "promised_gain": reading("promised"),
            "share_of_calendars_changed": fmean(row["changed_calendars"] for row in rows),
            "each_chip_alone": {
                chip: mean_reading(seasons, [float(row["alone"][chip]) for row in rows])
                for chip in CHIPS
            },
            "windows_with_one_match_for_every_club": reading("opponent", single),
            "neutral_arm": reading("neutral"),
            "venue_arm": reading("venue"),
            "venue_signal": slope_reading(
                seasons,
                [(row["venue_signal_cross"], row["venue_signal_square"]) for row in rows],
            ),
            "five_weeks": reading(
                "five_weeks", [row for row in rows if row["five_weeks"] is not None]
            ),
        },
        "folds": rows,
    }


def score(arguments: argparse.Namespace, seasons: tuple[str, ...]) -> int:
    raw = arguments.inputs.read_bytes()
    prepared = json.loads(raw)
    if prepared.get("contract_version") != INPUTS_CONTRACT:
        print(f"{arguments.inputs} holds no inputs of this measurement.")
        return 1
    provenance = repository_provenance()
    if provenance["working_tree_dirty"] or prepared["working_tree_dirty"]:
        print("The working tree had uncommitted changes, now or when the inputs were prepared.")
        return 1
    if prepared["repository_commit"] != provenance["repository_commit"]:
        print("The inputs were prepared by another commit. Prepare them again.")
        return 1
    folds = [fold_from_record(record) for record in prepared["folds"]]
    folds.sort(key=lambda fold: (fold.season, fold.gameweek))
    if {fold.season for fold in folds} != set(seasons):
        print("The inputs do not hold the four seasons of the protocol.")
        return 1
    started = time.perf_counter()
    points = season_points(arguments.archive_root, seasons)
    results = measure(folds, [realized_table(fold, points) for fold in folds])
    metadata = artifact_metadata(
        panel_rows=sum(len(week) for week in points.values()),
        history_seasons=(HISTORY_SEASON, *seasons),
    )
    document = {
        "contract_version": CHIP_WEEK_CHOICE_CONTRACT_VERSION,
        "protocol": PROTOCOL,
        "repository_commit": provenance["repository_commit"],
        "measurement_only": True,
        "locked_holdout_accessed": False,
        **metadata,
        "inputs": {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "prepared_at_utc": prepared["prepared_at_utc"],
            "component_handoff": prepared["component_handoff"],
            "solver_limits": prepared["solver_limits"],
            "solver_statuses": prepared["solver_statuses"],
            "squad_solves": prepared["squad_solves"],
            "squads_per_fold": 1 + len(PERTURBATION_SEEDS),
            "seconds": prepared["seconds"],
        },
        "scoring_seconds": round(time.perf_counter() - started, 1),
        **results,
    }
    rounded = _rounded(document)
    assert isinstance(rounded, dict)
    write_json(arguments.json_output, rounded)
    markdown = arguments.json_output.with_suffix(".md")
    write_text(markdown, to_markdown(rounded))
    print(f"Wrote {arguments.json_output}\n      {markdown}\n  {rounded['verdict']}")
    return 0


# --- the record in words ---------------------------------------------------------------


def _signed(value: object, digits: int = 2) -> str:
    assert isinstance(value, int | float)
    return f"{float(value):+.{digits}f}"


def _interval(reading: Mapping[str, Any], digits: int = 2) -> str:
    low, high = reading["interval"]
    return f"[{_signed(low, digits)}, {_signed(high, digits)}]"


def _season_cells(reading: Mapping[str, Any], digits: int = 2) -> str:
    return " | ".join(
        _signed(reading["by_season"][season], digits) for season in DEVELOPMENT_SEASONS
    )


def to_markdown(document: Mapping[str, Any]) -> str:
    """The record's Markdown twin, rendered from the JSON and nothing else."""

    signal = document["g1_signal"]
    calendar = document["g2_calendar"]
    reported = document["reported"]
    decision = document["verdict"]
    population = document["population"]
    inputs = document["inputs"]
    heading = " | ".join(DEVELOPMENT_SEASONS)
    rule = "may" if decision["calendar_may_use_the_opponent"] else "may not"
    lines = [
        "# Choosing a chip's week by opponent and venue",
        "",
        f"Protocol: [chip_week_choice_prereg](chip_week_choice_prereg.md). Contract "
        f"`{document['contract_version']}`, code `{str(document['repository_commit'])[:12]}`, "
        "[record](chip_week_choice.json).",
        "",
        f"**The site's chip calendar {rule} value weeks with the opponent arm.** "
        f"The signal gate {'passes' if decision['g1_signal_passes'] else 'fails'} and the "
        f"calendar gate {'passes' if decision['g2_calendar_passes'] else 'fails'}.",
        "",
        "## The two gates",
        "",
        f"| Reading | Pooled | 90% interval | {heading} | Passes |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |",
        f"| G1: slope of realized points on the opponent arm's value, within a player's four "
        f"weeks | {_signed(signal['slope'])} | {_interval(signal)} | {_season_cells(signal)} | "
        f"{'yes' if decision['g1_signal_passes'] else 'no'} |",
        f"| G2: realized points of the opponent calendar minus the served one, a window | "
        f"{_signed(calendar['mean'])} | {_interval(calendar)} | {_season_cells(calendar)} | "
        f"{'yes' if decision['g2_calendar_passes'] else 'no'} |",
        "",
        f"A slope of one means the arm's differences between weeks are the right size. G2's "
        f"smallest detectable difference, read at the interval's own standard error, is "
        f"{calendar['detectable_effect']:.2f} points a window, so its mean is a check of sign "
        "and certifies no size.",
        "",
        "## Reported beside the gates",
        "",
        f"| Reading, points a window | Mean | 90% interval | {heading} |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    named = [
        (f"{CHIP_LABELS[chip]} alone, in its arm's best week", reported["each_chip_alone"][chip])
        for chip in CHIPS
    ]
    named += [
        (
            "The calendar, windows with one match for every club in each week "
            f"({reported['windows_with_one_match_for_every_club']['folds']} of "
            f"{calendar['folds']})",
            reported["windows_with_one_match_for_every_club"],
        ),
        ("Neutral arm, the decision week valued by its opponent too", reported["neutral_arm"]),
        ("Venue arm, every club equal", reported["venue_arm"]),
        (
            f"Five-week windows ({reported['five_weeks']['folds']} folds)",
            reported["five_weeks"],
        ),
        ("What the opponent arm promised", reported["promised_gain"]),
    ]
    lines += [
        f"| {label} | {_signed(reading['mean'])} | {_interval(reading)} | "
        f"{_season_cells(reading)} |"
        for label, reading in named
    ]
    venue_signal = reported["venue_signal"]
    lines += [
        "",
        f"The opponent arm changed {100 * reported['share_of_calendars_changed']:.0f}% of the "
        "calendars. A served calendar that ties over several weeks counts as changed when the "
        "opponent arm names one of them. The slope of G1 read on the venue arm is "
        f"{_signed(venue_signal['slope'])} {_interval(venue_signal)}.",
        "",
        "## Coefficients",
        "",
        "The slope of a player's points on his match signal, by position. Attack is the club's "
        "expected goals over its own average, defence its clean sheet probability minus its own "
        "average.",
        "",
        "| Arm | Position | "
        + " | ".join(f"without {season}" for season in DEVELOPMENT_SEASONS)
        + " | all four |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in SIGNAL_ARMS:
        block = document["coefficients"][arm]
        for position in POSITIONS:
            cells = " | ".join(
                _signed(block["left_out"][season][position], 3) for season in DEVELOPMENT_SEASONS
            )
            lines.append(
                f"| {arm} | {position} | {cells} | "
                f"{_signed(block['all_four_seasons'][position], 3)} |"
            )
    folds = ", ".join(f"{count} in {s}" for s, count in population["folds_by_season"].items())
    windows = sum(population["signal_player_windows_by_season"].values())
    statuses = ", ".join(f"{count} {name}" for name, count in inputs["solver_statuses"].items())
    lines += [
        "",
        "## Population",
        "",
        f"{calendar['folds']} decisions ({folds}), {inputs['squads_per_fold']} squads each. "
        f"{population['folds_with_one_match_for_every_club']} windows give every club one match "
        f"in each of the four weeks. G1 reads {windows:,} player windows. "
        f"{inputs['squad_solves']:,} squad solves: {statuses}. The 2025-26 season was not read.",
        "",
        "## Limits",
        "",
        "The calendar is the one that was played. The plan is made once and held. A coefficient "
        "reads the other three seasons, later ones included. The squads are fresh optima and a "
        "free hit has their budget. The Wildcard is not measured. The reading orders weeks "
        "inside a window and does not say that a chip should be played there.",
        "",
    ]
    return "\n".join(lines)


# --- command line ------------------------------------------------------------------------


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    stage = parser.add_mutually_exclusive_group(required=True)
    stage.add_argument("--prepare", action="store_true")
    stage.add_argument("--score", action="store_true")
    parser.add_argument("--archive-root", type=Path, default=DEFAULT_ARCHIVE_ROOT)
    parser.add_argument("--handoff-dir", type=Path, default=None)
    parser.add_argument("--seasons", default=",".join(DEVELOPMENT_SEASONS))
    parser.add_argument("--inputs", type=Path, default=DEFAULT_INPUTS)
    parser.add_argument("--json-output", type=Path, default=RECORD_JSON)
    parser.add_argument("--workers", type=int, default=MAXIMUM_WORKERS)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    try:
        seasons = require_development_seasons(arguments.seasons.split(","))
    except ExperimentError as error:
        print(f"Refused: {error}")
        return 1
    if not 1 <= arguments.workers <= MAXIMUM_WORKERS:
        print(f"--workers is between 1 and {MAXIMUM_WORKERS}.")
        return 1
    if not arguments.archive_root.is_dir():
        print(f"Archive not found at {arguments.archive_root}.")
        return 1
    if arguments.prepare:
        if arguments.handoff_dir is None or not arguments.handoff_dir.is_dir():
            print("--prepare needs --handoff-dir, the directory of the frozen handoff.")
            return 1
        if arguments.inputs.exists():
            print(f"{arguments.inputs} already exists; remove it to prepare again.")
            return 1
        if repository_provenance()["working_tree_dirty"]:
            print("The working tree has uncommitted changes. Commit them before preparing.")
            return 1
    else:
        for path in (arguments.json_output, arguments.json_output.with_suffix(".md")):
            if path.exists():
                print(f"{path} already exists; a record is written once and never replaced.")
                return 1
        if not arguments.inputs.is_file():
            print(f"No prepared inputs at {arguments.inputs}. Run --prepare first.")
            return 1
    try:
        return prepare(arguments, seasons) if arguments.prepare else score(arguments, seasons)
    except _REFUSALS as error:
        print(f"Chip week choice refused: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

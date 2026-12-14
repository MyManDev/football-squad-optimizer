"""Tables, figure data and in-text numbers of the crowd manuscript, from its records.

The manuscript under ``docs/paper_crowd/`` prints no number by hand. This runner reads the
committed records, recomputes every summary it uses from the records' own per-fold values
and writes what the manuscript inputs:

``numbers.tex``
    One macro per number the text quotes.
``table1.tex`` to ``table3.tex``, ``tableS1.tex`` to ``tableS5.tex``
    The bodies of the tables, each numbered as the manuscript prints it: Table 1 the crowd's
    gap split into the eleven and the captain, Table 2 selection optimism, Table 3 the
    transfer test.
``figure1.csv``
    The data the figure plots.
``provenance.csv``
    Each output, the record it came from, that record's SHA-256 with line endings as LF and
    the place in the record.
``checks.txt``
    Every recomputation against the value the record states; the run fails if one differs.

The protocol's publication time and the checksum of the declaration as first published are
read from the declaration's own publication receipt, and the time of each amendment from
that amendment's receipt; a heading of an amendment it does not list is refused. The
checksum of the declaration in its final form is that of the protocol file read.

Standard library only. The interval is the repository's season-aware moving-block
bootstrap, which draws from ``random.Random``, so it is reproduced here draw for draw. A
circular-block version of the same bootstrap, which the supplement reports beside Tables 1
and 2 as a sensitivity check, is computed here and nowhere else.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import re
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import NormalDist, fmean, median, stdev
from typing import Any, Final

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
RESEARCH = REPOSITORY_ROOT / "docs" / "research"
DEFAULT_DEVELOPMENT = RESEARCH / "crowd_transfer_development.json"
DEFAULT_DRY_RUN = RESEARCH / "crowd_transfer_dry_run.json"
DEFAULT_TWO_BY_TWO = RESEARCH / "crowd_gap_two_by_two.json"
DEFAULT_PROTOCOL = RESEARCH / "crowd_transfer_prereg.md"
DEFAULT_COMPONENT_EVALUATION = REPOSITORY_ROOT / "docs" / "phase_c_component_evaluation.json"
DEFAULT_LEARNED_BENCHMARK = REPOSITORY_ROOT / "docs" / "learned_benchmark_development.json"
#: The deadline of the first gameweek the protocol scores.
FIRST_SCORED_DEADLINE = datetime(2026, 12, 12, 13, 30, tzinfo=UTC)
#: The protocol's receipts in the order they must stand: each one's macro stem, the section it
#: receipts, its own heading and the heading that ends it.
RECEIPTS = (
    ("pub", None, "## Publication receipt", "## Amendment 1"),
    ("amendOne", "## Amendment 1", "### Receipt of Amendment 1", "## Amendment 2"),
    ("amendTwo", "## Amendment 2", "### Receipt of Amendment 2", "## Amendment 3"),
    ("amendThree", "## Amendment 3", "### Receipt of Amendment 3", "## Amendment 4"),
    ("amendFour", "## Amendment 4", "### Receipt of Amendment 4", None),
)
#: Any heading of an amendment or of its receipt; one the list above does not name is refused,
#: so a later amendment cannot move the printed checksum without its own entry and prose.
AMENDMENT_HEADING = re.compile(r"^#{2,3} (?:Receipt of )?Amendment\b.*$", re.MULTILINE)
DEFAULT_OUTPUT = REPOSITORY_ROOT / "artifacts" / "paper_crowd"
#: The SHA-256, with LF line endings, of the declaration in its final form as registered with
#: the Open Science Framework on 10 December 2026; the build fails if the file read differs.
REGISTERED_PROTOCOL_SHA: Final = "247307cd2ce43f36104861ee4f912366b78004f7b20278eb33718cf93f776866"

SEEDS = ("0", "1", "2")
RESAMPLES = 2_000
BLOCK_LENGTH = 4
CONFIDENCE = 0.90
TRANSFER_CANDIDATE = "crowd_transfer_v1"
TWO_BY_TWO_CANDIDATE = "crowd_gap_two_by_two_v1"
#: The season test's margin, its planned scored gameweeks and the power its dry run reports.
DELTA_POINTS = 1.5
MIN_SCORED_WEEKS = 16
RULE_POWER = 0.80
SCORED_WEEKS_PLANNED = 24
#: Selection optimism is read on the scale of the gaps: eleven starters, the captain twice.
STARTERS = 11
#: How many player forecasts the squad's scale adds up: the eleven, and the captain again.
SQUAD_FORECASTS = STARTERS + 1
NUMBER_WORDS = {0: "none", 1: "one", 2: "two", 3: "three"}

PLANNERS = ("base", "ridge_control", "form_window_control")
PLANNER_LABELS = {
    "base": "Component",
    "ridge_control": "Ridge",
    "form_window_control": "Form window",
}
PLANNER_MACROS = {"base": "Comp", "ridge_control": "Ridge", "form_window_control": "Form"}
TIMINGS = ("lagged", "same_week")
TIMING_LABELS = {"lagged": "Previous", "same_week": "Same"}
TIMING_MACROS = {"lagged": "Lag", "same_week": "Same"}
TEMPLATES = {"lagged": "template", "same_week": "template_same_week"}
PARTS = ("total", "eleven", "captain")
PART_MACROS = {"total": "Total", "eleven": "Eleven", "captain": "Captain"}
CONTRASTS = (
    ("crowd_calibrated", "calibrated", "Crowd-calibrated $-$ calibrated", "Primary"),
    ("calibrated", "base", "Calibrated $-$ base", "CalBase"),
    ("crowd_calibrated", "base", "Crowd-calibrated $-$ base", "CrowdBase"),
    ("template", "base", "Crowd's squad $-$ base", "TemplateBase"),
)
COLUMNS = ("base", "calibrated", "crowd_calibrated", "ridge_control", "form_window_control")
#: The forecasts whose proofs decide whether a gameweek counts as proved for the reading.
FORECAST_ARMS = ("base", "calibrated", "crowd_calibrated")
COLUMN_LABELS = {
    "base": "Base (component)",
    "calibrated": "Calibrated",
    "crowd_calibrated": "Crowd-calibrated",
    "ridge_control": "Ridge planner",
    "form_window_control": "Form-window planner",
}
COLUMN_MACROS = {
    "base": "Base",
    "calibrated": "Cal",
    "crowd_calibrated": "CrowdCal",
    "ridge_control": "Ridge",
    "form_window_control": "Form",
}
READING_WORDS = {
    "crowd_adds_at_least_delta": "at least the margin",
    "crowd_adds_less_than_delta": "less than the margin",
    "undetermined": "undetermined",
}
SEASON_MACROS = {"2021-22": "A", "2022-23": "B", "2023-24": "C", "2024-25": "D"}
TWO_BY_TWO_CELLS = (
    "system_eleven_system_captain",
    "system_eleven_crowd_captain",
    "crowd_eleven_system_captain",
    "crowd_eleven_crowd_captain",
)


class PaperNumbersError(Exception):
    """A record does not say what the manuscript needs, or does not reproduce it."""


# --- the repository's interval, reproduced -------------------------------------------------


def _percentile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def _generator(seed: int, candidate: str) -> random.Random:
    """The resampling stream, keyed by the study's label as well as the seed."""

    digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
    return random.Random(seed + int(digest[:8], 16))


def _seasons(values: Sequence[tuple[str, float]]) -> dict[str, list[int]]:
    grouped: dict[str, list[int]] = defaultdict(list)
    for index, (season, _) in enumerate(values):
        grouped[season].append(index)
    return grouped


def block_means(values: Sequence[tuple[str, float]], *, seed: int, candidate: str) -> list[float]:
    """The resampled means of the season-aware moving-block bootstrap, draw for draw as the
    repository's: blocks of consecutive gameweeks that never cross a season's end."""

    grouped = _seasons(values)
    generator = _generator(seed, candidate)
    means: list[float] = []
    for _ in range(RESAMPLES):
        sample: list[int] = []
        for season in sorted(grouped):
            indices = grouped[season]
            length = min(BLOCK_LENGTH, len(indices))
            starts = len(indices) - length + 1
            drawn: list[int] = []
            while len(drawn) < len(indices):
                start = generator.randrange(starts)
                drawn.extend(indices[start : start + length])
            sample.extend(drawn[: len(indices)])
        means.append(fmean(values[index][1] for index in sample))
    return means


def _central(means: Sequence[float]) -> list[float]:
    alpha = (1.0 - CONFIDENCE) / 2.0
    return [_percentile(means, alpha), _percentile(means, 1.0 - alpha)]


def block_interval(
    values: Sequence[tuple[str, float]], *, seed: int, candidate: str
) -> list[float]:
    """The season-aware moving-block bootstrap interval, draw for draw as the repository's."""

    return _central(block_means(values, seed=seed, candidate=candidate))


def circular_block_interval(
    values: Sequence[tuple[str, float]], *, seed: int, candidate: str
) -> list[float]:
    """The same bootstrap with blocks that may wrap from a season's last gameweek to its
    first, so that every gameweek of a season enters a resample with the same expected
    weight. A sensitivity check beside the registered interval, which it does not replace."""

    grouped = _seasons(values)
    generator = _generator(seed, candidate)
    means: list[float] = []
    for _ in range(RESAMPLES):
        sample: list[int] = []
        for season in sorted(grouped):
            indices = grouped[season]
            count = len(indices)
            length = min(BLOCK_LENGTH, count)
            drawn: list[int] = []
            while len(drawn) < count:
                start = generator.randrange(count)
                drawn.extend(indices[(start + step) % count] for step in range(length))
            sample.extend(drawn[:count])
        means.append(fmean(values[index][1] for index in sample))
    return _central(means)


def moving_block_weights(weeks: int, length: int = BLOCK_LENGTH) -> list[float]:
    """How many times each gameweek of a season of ``weeks`` enters one moving-block
    resample, in expectation: the first and last gameweeks can start or end only one block."""

    length = min(length, weeks)
    starts = weeks - length + 1
    weights = [0.0] * weeks
    position = 0
    while position < weeks:
        for offset in range(min(length, weeks - position)):
            for start in range(starts):
                weights[start + offset] += 1.0 / starts
        position += length
    return weights


# --- reading records and keeping the ledger ---------------------------------------------------


def sha256_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _same(stated: object, computed: object) -> bool:
    if isinstance(stated, list | tuple) and isinstance(computed, list | tuple):
        return len(stated) == len(computed) and all(
            _same(left, right) for left, right in zip(stated, computed, strict=True)
        )
    if isinstance(stated, bool) or isinstance(computed, bool):
        return stated == computed
    if isinstance(stated, int | float) and isinstance(computed, int | float):
        return float(stated) == float(computed)
    return stated == computed


@dataclass
class Ledger:
    """What was written, from which record, and every check made on the way."""

    records: dict[str, tuple[Path, str]] = field(default_factory=dict)
    provenance: list[tuple[str, str, str, str]] = field(default_factory=list)
    checks: list[tuple[str, bool, str]] = field(default_factory=list)
    macros: dict[str, str] = field(default_factory=dict)

    def load(self, name: str, path: Path) -> Any:
        self.records[name] = (path, sha256_lf(path))
        return json.loads(path.read_text(encoding="utf-8"))

    def load_text(self, name: str, path: Path) -> str:
        self.records[name] = (path, sha256_lf(path))
        return path.read_text(encoding="utf-8")

    def note(self, output: str, record: str, pointer: str) -> None:
        path, digest = self.records[record]
        self.provenance.append((output, path.name, digest, pointer))

    def check(self, label: str, stated: object, computed: object) -> None:
        same = _same(stated, computed)
        self.checks.append((label, same, f"stated {stated!r}, recomputed {computed!r}"))

    def macro(self, name: str, text: str, *, record: str, pointer: str) -> None:
        if not name.isalpha():
            raise PaperNumbersError(f"A LaTeX macro name is letters only: {name!r}.")
        if name in self.macros:
            raise PaperNumbersError(f"The macro {name!r} is written twice.")
        self.macros[name] = text
        self.note(f"numbers.tex \\{name}", record, pointer)


# --- formatting --------------------------------------------------------------------------------


def signed(value: float, digits: int = 2) -> str:
    text = f"{value:+.{digits}f}"
    if float(text) == 0.0:
        text = f"{0.0:.{digits}f}"
    return text.replace("-", "$-$").replace("+", "$+$")


def plain(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace("-", "$-$")


def bracket(interval: Sequence[float], digits: int = 2) -> str:
    return f"[{signed(interval[0], digits)}, {signed(interval[1], digits)}]"


def summary_check(
    ledger: Ledger,
    label: str,
    summary: Mapping[str, Any],
    values: Sequence[tuple[str, float]],
    *,
    candidate: str,
    count_key: str,
) -> None:
    """Recompute one stated contrast summary from its per-fold values, at every seed."""

    numbers = [value for _, value in values]
    ledger.check(f"{label}: {count_key}", summary[count_key], len(numbers))
    ledger.check(f"{label}: mean", summary["mean"], fmean(numbers))
    ledger.check(f"{label}: median", summary["median"], median(numbers))
    ledger.check(f"{label}: standard deviation", summary["standard_deviation"], stdev(numbers))
    for seed in SEEDS:
        ledger.check(
            f"{label}: interval at seed {seed}",
            list(summary["interval_90_by_seed"][seed]),
            block_interval(values, seed=int(seed), candidate=candidate),
        )
    seasons: dict[str, list[float]] = defaultdict(list)
    for season, value in values:
        seasons[season].append(value)
    for season, items in seasons.items():
        ledger.check(f"{label}: {season} mean", summary["per_season"][season]["mean"], fmean(items))


# --- the development record --------------------------------------------------------------------


@dataclass(frozen=True)
class Fold:
    week: str
    season: str
    values: Mapping[str, Any]


def development_folds(document: Mapping[str, Any]) -> list[Fold]:
    table = document["result"]["folds"]
    columns = list(table["columns"])
    folds: list[Fold] = []
    for row in table["rows"]:
        values = dict(zip(columns, row, strict=True))
        week = str(values["week"])
        folds.append(Fold(week=week, season=week[:7], values=values))
    return folds


def _points(fold: Fold, name: str) -> float | None:
    value = fold.values[f"points.{name}"]
    return None if value is None else float(value)


def mean_points(folds: Sequence[Fold], name: str) -> float:
    """A squad's realized points a gameweek over every development gameweek."""

    points = [_points(fold, name) for fold in folds]
    values = [value for value in points if value is not None]
    if len(values) != len(points):
        raise PaperNumbersError(f"A development gameweek has no points for {name}.")
    return fmean(values)


def contrast_values(folds: Sequence[Fold], first: str, second: str) -> list[tuple[str, float]]:
    """A transfer-test contrast over the scored gameweeks, those after the burn-in, as the
    record's reading takes it; a burn-in gameweek has no refit and so no calibrated points."""

    values: list[tuple[str, float]] = []
    for fold in folds:
        if _points(fold, "calibrated") is None:
            continue
        left, right = _points(fold, first), _points(fold, second)
        if left is None or right is None:
            raise PaperNumbersError(f"{fold.week}: a scored gameweek lacks {first} or {second}.")
        values.append((fold.season, left - right))
    return values


def swap_values(
    folds: Sequence[Fold], planner: str, timing: str, part: str
) -> list[tuple[str, float]]:
    values: list[tuple[str, float]] = []
    for fold in folds:
        own = _points(fold, planner)
        crowd = _points(fold, TEMPLATES[timing])
        crossed_crowd_captain = float(
            fold.values[f"swap.{planner}.{timing}.planner_eleven_crowd_captain"]
        )
        crossed_planner_captain = float(
            fold.values[f"swap.{planner}.{timing}.crowd_eleven_planner_captain"]
        )
        if own is None or crowd is None:
            raise PaperNumbersError(f"{fold.week}: a swap squad has no points.")
        parts = {
            "total": crowd - own,
            "eleven": ((crossed_planner_captain - own) + (crowd - crossed_crowd_captain)) / 2.0,
            "captain": ((crossed_crowd_captain - own) + (crowd - crossed_planner_captain)) / 2.0,
        }
        values.append((fold.season, parts[part]))
    return values


def proved_folds(folds: Sequence[Fold]) -> list[Fold]:
    """The gameweeks whose three forecasts were all proved, as the reading's check takes them."""

    return [
        fold
        for fold in folds
        if all(fold.values[f"proved_at.{name}"] != "unproved" for name in FORECAST_ARMS)
    ]


def optimism_values(folds: Sequence[Fold], name: str, kind: str) -> list[float]:
    return [
        float(fold.values[f"optimism.{name}.{kind}"])
        for fold in folds
        if fold.values[f"optimism.{name}.{kind}"] is not None
    ]


def _optimism(fold: Fold, name: str, kind: str) -> float | None:
    """One gameweek's selection optimism of one forecast: per starter, for the captain, or on
    the squad scale of the gaps, the eleven starters with the captain counted twice."""

    starter = fold.values[f"optimism.{name}.per_starter"]
    captain = fold.values[f"optimism.{name}.captain"]
    if starter is None or captain is None:
        return None
    if kind == "per_starter":
        return float(starter)
    if kind == "captain":
        return float(captain)
    return STARTERS * float(starter) + float(captain)


def optimism_series(
    folds: Sequence[Fold], name: str, kind: str, minus: str | None = None
) -> list[tuple[str, float]]:
    """A forecast's selection optimism gameweek by gameweek, or its paired difference from
    another forecast's on the gameweeks both decided."""

    values: list[tuple[str, float]] = []
    for fold in folds:
        own = _optimism(fold, name, kind)
        other = 0.0 if minus is None else _optimism(fold, minus, kind)
        if own is None or other is None:
            continue
        values.append((fold.season, own - other))
    return values


def points_difference(folds: Sequence[Fold], first: str, second: str) -> list[tuple[str, float]]:
    """One squad's realized points minus another's, over every development gameweek."""

    values: list[tuple[str, float]] = []
    for fold in folds:
        left, right = _points(fold, first), _points(fold, second)
        if left is None or right is None:
            raise PaperNumbersError(f"{fold.week}: {first} or {second} has no points.")
        values.append((fold.season, left - right))
    return values


@dataclass(frozen=True)
class Estimate:
    """A mean the records do not state, with its intervals at the declared seeds."""

    weeks: int
    mean: float
    by_seed: Mapping[str, list[float]]

    @classmethod
    def of(cls, values: Sequence[tuple[str, float]]) -> Estimate:
        if len(values) < 2:
            raise PaperNumbersError("An estimate needs at least two gameweeks.")
        return cls(
            weeks=len(values),
            mean=fmean(value for _, value in values),
            by_seed={
                seed: block_interval(values, seed=int(seed), candidate=TRANSFER_CANDIDATE)
                for seed in SEEDS
            },
        )

    def above_zero(self) -> bool:
        return all(interval[0] > 0.0 for interval in self.by_seed.values())

    def seeds_covering_zero(self) -> int:
        return sum(1 for low, high in self.by_seed.values() if low <= 0.0 <= high)


@dataclass
class Development:
    document: Mapping[str, Any]
    folds: list[Fold]

    @property
    def result(self) -> Mapping[str, Any]:
        result = self.document["result"]
        if not isinstance(result, Mapping):
            raise PaperNumbersError("The development record has no result block.")
        return result


def check_development(ledger: Ledger, development: Development) -> None:
    """Recompute every development summary the manuscript uses from the fold table."""

    result = development.result
    folds = development.folds
    reading = result["reading"]
    for first, second, _, name in CONTRASTS:
        summary = (
            reading["primary"]["summary"]
            if name == "Primary"
            else reading["secondary"][f"{first}_minus_{second}"]
        )
        summary_check(
            ledger,
            f"development {first} minus {second}",
            summary,
            contrast_values(folds, first, second),
            candidate=TRANSFER_CANDIDATE,
            count_key="weeks",
        )
    proved = reading["primary"].get("summary_proved_weeks")
    if proved is None:
        raise PaperNumbersError("The development record has no proved-weeks summary.")
    summary_check(
        ledger,
        "development crowd_calibrated minus calibrated, proved gameweeks",
        proved,
        contrast_values(proved_folds(folds), "crowd_calibrated", "calibrated"),
        candidate=TRANSFER_CANDIDATE,
        count_key="weeks",
    )
    for planner in PLANNERS:
        for timing in TIMINGS:
            for part in PARTS:
                summary_check(
                    ledger,
                    f"development swap {planner} {timing} {part}",
                    result["swap"][planner][timing][part],
                    swap_values(folds, planner, timing, part),
                    candidate=TRANSFER_CANDIDATE,
                    count_key="weeks",
                )
    for name in COLUMNS:
        stated = result["selection_optimism"][name]
        for kind in ("per_starter", "captain"):
            values = optimism_values(folds, name, kind)
            ledger.check(f"development optimism {name} {kind}", stated[kind], fmean(values))
            ledger.check(f"development optimism {name} folds", stated["folds"], len(values))


# --- outputs -----------------------------------------------------------------------------------


def _interval_cell(summary: Mapping[str, Any], seed: str = "0") -> str:
    return f"{signed(summary['mean'])} {bracket(summary['interval_90_by_seed'][seed])}"


def table_one(ledger: Ledger, development: Development) -> str:
    """The swap: crowd minus planner and its parts, by planner and share timing."""

    result = development.result
    lines: list[str] = []
    for planner in PLANNERS:
        for timing in TIMINGS:
            block = result["swap"][planner][timing]
            first = timing == "lagged"
            lines.append(
                " & ".join(
                    [
                        PLANNER_LABELS[planner] if first else "",
                        TIMING_LABELS[timing],
                        *(_interval_cell(block[part]) for part in PARTS),
                    ]
                )
                + r" \\"
            )
            ledger.note("table1.tex", "development", f"/result/swap/{planner}/{timing}")
        if planner != PLANNERS[-1]:
            lines.append(r"\addlinespace")
    return "\n".join(lines) + "\n"


def table_transfer(ledger: Ledger, development: Development) -> str:
    """Table 3, the transfer test on the development folds, the season column left pending."""

    reading = development.result["reading"]
    lines: list[str] = []
    for first, second, label, name in CONTRASTS:
        summary = (
            reading["primary"]["summary"]
            if name == "Primary"
            else reading["secondary"][f"{first}_minus_{second}"]
        )
        pointer = (
            "/result/reading/primary/summary"
            if name == "Primary"
            else f"/result/reading/secondary/{first}_minus_{second}"
        )
        ledger.note("table3.tex", "development", pointer)
        lines.append(
            f"{label} & {summary['weeks']} & {_interval_cell(summary)} & "
            f"{summary['positive_weeks']}/{summary['negative_weeks']} & "
            r"\pending{GW15--38} \\"
        )
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Derived:
    """The development estimates the records do not state, computed once from the fold table:
    each planner's selection optimism per starter and on the squad scale, the paired
    ridge-minus-component optimism, the component-minus-ridge points and the timing gain."""

    starter: Mapping[str, Estimate]
    squad: Mapping[str, Estimate]
    ridge_minus_base_starter: Estimate
    ridge_minus_base_squad: Estimate
    component_over_ridge: Estimate
    timing_gain: Estimate


def derive(development: Development) -> Derived:
    folds = development.folds
    return Derived(
        starter={
            name: Estimate.of(optimism_series(folds, name, "per_starter")) for name in PLANNERS
        },
        squad={name: Estimate.of(optimism_series(folds, name, "squad")) for name in PLANNERS},
        ridge_minus_base_starter=Estimate.of(
            optimism_series(folds, "ridge_control", "per_starter", minus="base")
        ),
        ridge_minus_base_squad=Estimate.of(
            optimism_series(folds, "ridge_control", "squad", minus="base")
        ),
        component_over_ridge=Estimate.of(points_difference(folds, "base", "ridge_control")),
        timing_gain=Estimate.of(
            points_difference(folds, TEMPLATES["same_week"], TEMPLATES["lagged"])
        ),
    )


def _estimate_cell(estimate: Estimate, seed: str = "0") -> str:
    return f"{signed(estimate.mean)} {bracket(estimate.by_seed[seed])}"


def table_optimism(ledger: Ledger, development: Development, derived: Derived) -> str:
    """Table 2, each planner's selection optimism per starter, per captain and on the squad
    scale with its interval, and the ridge's paired difference from the component's."""

    result = development.result
    lines: list[str] = []
    for name in PLANNERS:
        stated = result["selection_optimism"][name]
        squad = derived.squad[name]
        ledger.check(f"table 2: {name} gameweeks", stated["folds"], squad.weeks)
        lines.append(
            f"{PLANNER_LABELS[name]} & {stated['folds']} & {signed(stated['per_starter'])} & "
            f"{signed(stated['captain'])} & {_estimate_cell(squad)} \\\\"
        )
        ledger.note("table2.tex", "development", f"/result/selection_optimism/{name}")
        ledger.note("table2.tex", "development", f"/result/folds optimism.{name}")
    difference = derived.ridge_minus_base_squad
    captain = fmean(
        value for _, value in optimism_series(development.folds, "ridge_control", "captain", "base")
    )
    lines.append(r"\addlinespace")
    lines.append(
        f"Ridge $-$ component & {difference.weeks} & "
        f"{signed(derived.ridge_minus_base_starter.mean)} & {signed(captain)} & "
        f"{_estimate_cell(difference)} \\\\"
    )
    ledger.note("table2.tex", "development", "/result/folds optimism.ridge_control and .base")
    return "\n".join(lines) + "\n"


def table_seasons(ledger: Ledger, development: Development) -> str:
    """Season means of the three gaps the argument rests on."""

    result = development.result
    reading = result["reading"]
    series = [
        result["swap"]["form_window_control"]["lagged"]["total"],
        result["swap"]["base"]["lagged"]["total"],
        reading["primary"]["summary"],
    ]
    ledger.note("tableS5.tex", "development", "/result/swap/form_window_control/lagged/total")
    ledger.note("tableS5.tex", "development", "/result/swap/base/lagged/total")
    ledger.note("tableS5.tex", "development", "/result/reading/primary/summary")
    lines: list[str] = []
    for season in SEASON_MACROS:
        cells = [season.replace("-", "--")]
        for summary in series:
            entry = summary["per_season"][season]
            cells.append(f"{signed(entry['mean'])} ({entry['weeks']})")
        lines.append(" & ".join(cells) + r" \\")
    lines.append(r"\midrule")
    lines.append(
        " & ".join(["All", *(f"{signed(item['mean'])} ({item['weeks']})" for item in series)])
        + r" \\"
    )
    return "\n".join(lines) + "\n"


def table_seeds(ledger: Ledger, development: Development, derived: Derived) -> str:
    """Every interval of Tables 1 to 3, and of the two derived gaps, at the three seeds."""

    result = development.result
    reading = result["reading"]
    lines: list[str] = []
    for planner in PLANNERS:
        for timing in TIMINGS:
            for part in PARTS:
                summary = result["swap"][planner][timing][part]
                lines.append(
                    f"Crowd $-$ {PLANNER_LABELS[planner].lower()}, "
                    f"{TIMING_LABELS[timing].lower()}, {part} & "
                    + " & ".join(bracket(summary["interval_90_by_seed"][seed]) for seed in SEEDS)
                    + r" \\"
                )
    lines.append(r"\addlinespace")
    estimates = [
        *(
            (f"Squad optimism, {PLANNER_LABELS[name].lower()}", derived.squad[name])
            for name in PLANNERS
        ),
        ("Squad optimism, ridge $-$ component", derived.ridge_minus_base_squad),
    ]
    for label, estimate in estimates:
        lines.append(
            f"{label} & " + " & ".join(bracket(estimate.by_seed[seed]) for seed in SEEDS) + r" \\"
        )
    lines.append(r"\addlinespace")
    for first, second, label, name in CONTRASTS:
        summary = (
            reading["primary"]["summary"]
            if name == "Primary"
            else reading["secondary"][f"{first}_minus_{second}"]
        )
        lines.append(
            f"{label} & "
            + " & ".join(bracket(summary["interval_90_by_seed"][seed]) for seed in SEEDS)
            + r" \\"
        )
    lines.append(r"\addlinespace")
    for label, estimate in (
        ("Component planner $-$ ridge planner", derived.component_over_ridge),
        ("Same round's crowd squad $-$ previous round's", derived.timing_gain),
    ):
        lines.append(
            f"{label} & " + " & ".join(bracket(estimate.by_seed[seed]) for seed in SEEDS) + r" \\"
        )
    ledger.note("tableS2.tex", "development", "/result/swap, /result/reading and /result/folds")
    return "\n".join(lines) + "\n"


def _side(interval: Sequence[float]) -> str:
    low, high = float(interval[0]), float(interval[1])
    return "above" if low > 0.0 else "below" if high < 0.0 else "across"


PART_WORDS = {"total": "total", "eleven": "eleven part", "captain": "captain part"}
TIMING_WORDS = {"lagged": "previous round's", "same_week": "same round's"}


def _circular_by_seed(values: Sequence[tuple[str, float]]) -> dict[str, list[float]]:
    return {
        seed: circular_block_interval(values, seed=int(seed), candidate=TRANSFER_CANDIDATE)
        for seed in SEEDS
    }


def _moved(label: str, registered: Sequence[float], circular: Sequence[float]) -> list[str]:
    """The words for one interval that circular blocks put on another side of zero."""

    if _side(circular) == _side(registered):
        return []
    return [
        f"{label}, {bracket(registered)} with moving blocks and {bracket(circular)} with "
        "circular ones"
    ]


def table_circular(ledger: Ledger, development: Development, derived: Derived) -> tuple[str, str]:
    """Tables 1 and 2 again, each interval drawn with blocks that wrap around a season's end:
    Table 1's at seed 0 and Table 2's squad-scale optimism at every seed, and which of their
    intervals, if any, then fall at seed 0 on another side of zero than in the main text."""

    result = development.result
    lines: list[str] = []
    moved: list[str] = []
    for planner in PLANNERS:
        for timing in TIMINGS:
            cells = [PLANNER_LABELS[planner] if timing == "lagged" else "", TIMING_LABELS[timing]]
            for part in PARTS:
                values = swap_values(development.folds, planner, timing, part)
                interval = circular_block_interval(values, seed=0, candidate=TRANSFER_CANDIDATE)
                summary = result["swap"][planner][timing][part]
                cells.append(f"{signed(float(summary['mean']))} {bracket(interval)}")
                moved += _moved(
                    f"the {PART_WORDS[part]} against the {PLANNER_LABELS[planner].lower()} "
                    f"planner with the {TIMING_WORDS[timing]} holdings",
                    summary["interval_90_by_seed"]["0"],
                    interval,
                )
            lines.append(" & ".join(cells) + r" \\")
            ledger.note("tableS3.tex", "development", f"/result/folds swap.{planner}.{timing}")
        if planner != PLANNERS[-1]:
            lines.append(r"\addlinespace")
    optimism: list[str] = []
    estimates = [
        (
            PLANNER_LABELS[name],
            f"the {PLANNER_LABELS[name].lower()} forecast's squad-scale optimism",
            optimism_series(development.folds, name, "squad"),
            derived.squad[name],
        )
        for name in PLANNERS
    ]
    estimates.append(
        (
            "Ridge $-$ component",
            "the ridge forecast's squad-scale optimism minus the component forecast's",
            optimism_series(development.folds, "ridge_control", "squad", minus="base"),
            derived.ridge_minus_base_squad,
        )
    )
    circular_ridge: Mapping[str, list[float]] = {}
    for label, words, values, estimate in estimates:
        by_seed = _circular_by_seed(values)
        if label == "Ridge $-$ component":
            optimism.append(r"\addlinespace")
        if label == PLANNER_LABELS["ridge_control"]:
            circular_ridge = by_seed
        optimism.append(
            f"{label} & {signed(estimate.mean)} & "
            + " & ".join(bracket(by_seed[seed]) for seed in SEEDS)
            + r" \\"
        )
        moved += _moved(words, estimate.by_seed["0"], by_seed["0"])
    ledger.note("tableS4.tex", "development", "/result/folds optimism.*")
    ledger.macro(
        "optRidgeSquadCircularSeedsCoverZero",
        NUMBER_WORDS[sum(1 for low, high in circular_ridge.values() if low <= 0.0 <= high)],
        record="development",
        pointer="/result/folds optimism.ridge_control, circular blocks",
    )
    every = len(PLANNERS) * len(TIMINGS) * len(PARTS) + len(estimates)
    if not moved:
        sentence = (
            f"At seed 0, with circular blocks every one of the {every} intervals keeps its "
            "side of zero."
        )
    elif len(moved) == 1:
        sentence = (
            f"At seed 0, with circular blocks one of the {every} intervals changes its side of "
            f"zero: {moved[0]}."
        )
    else:
        sentence = (
            f"At seed 0, with circular blocks {NUMBER_WORDS.get(len(moved), str(len(moved)))} "
            "of the "
            f"{every} intervals change their side of zero: {'; '.join(moved)}."
        )
    ledger.macro(
        "circularSentence",
        sentence,
        record="development",
        pointer="/result/folds swap and optimism, /result/swap/*/*/*/interval_90_by_seed/0",
    )
    return "\n".join(lines) + "\n", "\n".join(optimism) + "\n"


#: How each planner's label sits against its point in the figure.
FIGURE_ANCHORS = {
    "base": "north west",
    "ridge_control": "south west",
    "form_window_control": "south east",
}


def _axis_limits(low: float, high: float, step: float) -> tuple[int, int]:
    """An axis range on multiples of ``step`` that holds every point and bar with room."""

    return (
        int(math.floor((low - step / 2.0) / step) * step),
        int(math.ceil((high + step / 2.0) / step) * step),
    )


def figure_one(ledger: Ledger, development: Development, derived: Derived) -> str:
    """Crowd minus planner against the planner's selection optimism on the squad scale, one
    panel per share timing, with both quantities' 90% intervals at seed 0."""

    result = development.result
    rows = ["planner,label,anchor,timing,optimism,optimism_minus,optimism_plus,mean,minus,plus"]
    xs: list[float] = []
    ys: list[float] = []
    for planner in PLANNERS:
        optimism = derived.squad[planner]
        x_low, x_high = optimism.by_seed["0"]
        for timing in TIMINGS:
            total = result["swap"][planner][timing]["total"]
            lower, upper = total["interval_90_by_seed"]["0"]
            mean = float(total["mean"])
            rows.append(
                f"{planner},{PLANNER_LABELS[planner]},{FIGURE_ANCHORS[planner]},{timing},"
                f"{optimism.mean:.4f},{optimism.mean - x_low:.4f},{x_high - optimism.mean:.4f},"
                f"{mean:.4f},{mean - lower:.4f},{upper - mean:.4f}"
            )
            xs.extend((x_low, x_high))
            ys.extend((lower, upper))
    ledger.note("figure1.csv", "development", "/result/swap/*/*/total and /result/folds optimism")
    x_min, x_max = _axis_limits(min(xs), max(xs), 5.0)
    y_min, y_max = _axis_limits(min(ys), max(ys), 2.0)
    for name, value in (
        ("figOneXmin", x_min),
        ("figOneXmax", x_max),
        ("figOneYmin", y_min),
        ("figOneYmax", y_max),
    ):
        ledger.macro(name, str(value), record="development", pointer="figure1.csv")
    return "\n".join(rows) + "\n"


def development_macros(ledger: Ledger, development: Development, derived: Derived) -> None:
    result = development.result
    reading = result["reading"]
    for first, second, _, name in CONTRASTS:
        pointer = (
            "/result/reading/primary/summary"
            if name == "Primary"
            else f"/result/reading/secondary/{first}_minus_{second}"
        )
        summary = (
            reading["primary"]["summary"]
            if name == "Primary"
            else reading["secondary"][f"{first}_minus_{second}"]
        )
        low, high = summary["interval_90_by_seed"]["0"]
        ledger.macro(
            f"dev{name}Mean", signed(summary["mean"]), record="development", pointer=pointer
        )
        ledger.macro(f"dev{name}Low", signed(low), record="development", pointer=pointer)
        ledger.macro(f"dev{name}High", signed(high), record="development", pointer=pointer)
        ledger.macro(
            f"dev{name}Weeks", str(summary["weeks"]), record="development", pointer=pointer
        )
        ledger.macro(
            f"dev{name}Mde",
            plain(summary["detectable_effect_at_rule_level"]),
            record="development",
            pointer=pointer,
        )
    proved = reading["primary"]["summary_proved_weeks"]
    pointer = "/result/reading/primary/summary_proved_weeks"
    low, high = proved["interval_90_by_seed"]["0"]
    ledger.macro("devProvedWeeks", str(proved["weeks"]), record="development", pointer=pointer)
    ledger.macro("devProvedMean", signed(proved["mean"]), record="development", pointer=pointer)
    ledger.macro("devProvedLow", signed(low), record="development", pointer=pointer)
    ledger.macro("devProvedHigh", signed(high), record="development", pointer=pointer)
    seasons = reading["primary"]["summary"]["per_season"]
    pointer = "/result/reading/primary/summary/per_season"
    means = [float(item["mean"]) for item in seasons.values()]
    ledger.macro("devSeasons", str(len(means)), record="development", pointer=pointer)
    ledger.macro("devPrimarySeasonMin", signed(min(means)), record="development", pointer=pointer)
    ledger.macro("devPrimarySeasonMax", signed(max(means)), record="development", pointer=pointer)
    for planner, timing, stem, sign in (
        ("base", "lagged", "devCompLagBehindSeasons", -1.0),
        ("form_window_control", "lagged", "devFormLagAheadSeasons", 1.0),
    ):
        per_season = result["swap"][planner][timing]["total"]["per_season"]
        ledger.macro(
            stem,
            str(sum(1 for item in per_season.values() if sign * float(item["mean"]) > 0.0)),
            record="development",
            pointer=f"/result/swap/{planner}/{timing}/total/per_season",
        )
    summaries = [
        reading["primary"]["summary"]
        if name == "Primary"
        else reading["secondary"][f"{a}_minus_{b}"]
        for a, b, _, name in CONTRASTS
    ] + [
        result["swap"][planner][timing][part]
        for planner in PLANNERS
        for timing in TIMINGS
        for part in PARTS
    ]
    shift = max(
        abs(
            float(summary["interval_90_by_seed"][seed][end])
            - float(summary["interval_90_by_seed"]["0"][end])
        )
        for summary in summaries
        for seed in SEEDS[1:]
        for end in (0, 1)
    )
    for summary in summaries:
        sides = {
            (
                float(summary["interval_90_by_seed"][seed][0]) > 0.0,
                float(summary["interval_90_by_seed"][seed][1]) < 0.0,
            )
            for seed in SEEDS
        }
        ledger.check("an interval sits on the same side of zero at every seed", 1, len(sides))
    ledger.macro(
        "devSeedShift",
        plain(shift),
        record="development",
        pointer="/result/reading and /result/swap interval_90_by_seed",
    )
    stated_reading = str(reading["primary"]["registered_reading"]["reading"])
    ledger.check(
        "the registered reading follows from the stated summaries by the protocol's rule",
        stated_reading,
        registered_reading(reading["primary"]["summary"], proved),
    )
    ledger.check(
        "the gameweeks whose solves all proved read as every gameweek reads",
        stated_reading,
        classify(proved),
    )
    ledger.macro(
        "devPrimaryReading",
        READING_WORDS[stated_reading],
        record="development",
        pointer="/result/reading/primary/registered_reading",
    )
    for planner in PLANNERS:
        for timing in TIMINGS:
            for part in PARTS:
                summary = result["swap"][planner][timing][part]
                pointer = f"/result/swap/{planner}/{timing}/{part}"
                stem = f"dev{PLANNER_MACROS[planner]}{TIMING_MACROS[timing]}{PART_MACROS[part]}"
                low, high = summary["interval_90_by_seed"]["0"]
                ledger.macro(stem, signed(summary["mean"]), record="development", pointer=pointer)
                ledger.macro(f"{stem}Low", signed(low), record="development", pointer=pointer)
                ledger.macro(f"{stem}High", signed(high), record="development", pointer=pointer)
                ledger.macro(
                    f"{stem}Abs", plain(abs(summary["mean"])), record="development", pointer=pointer
                )
    derived_macros(ledger, development, derived)
    for name in PLANNERS:
        values = result["selection_optimism"][name]
        pointer = f"/result/selection_optimism/{name}"
        ledger.macro(
            f"opt{COLUMN_MACROS[name]}Starter",
            signed(values["per_starter"]),
            record="development",
            pointer=pointer,
        )
        ledger.macro(
            f"opt{COLUMN_MACROS[name]}Captain",
            signed(values["captain"]),
            record="development",
            pointer=pointer,
        )
        for kind, label in (("per_starter", "Starter"), ("captain", "Captain")):
            ledger.macro(
                f"opt{COLUMN_MACROS[name]}{label}Abs",
                plain(abs(values[kind])),
                record="development",
                pointer=pointer,
            )
    for name in PLANNERS:
        ledger.macro(
            f"devMeanPoints{COLUMN_MACROS[name]}",
            plain(mean_points(development.folds, name)),
            record="development",
            pointer=f"/result/folds points.{name}",
        )
    for timing in TIMINGS:
        name = TEMPLATES[timing]
        ledger.macro(
            f"devMeanPointsTemplate{TIMING_MACROS[timing]}",
            plain(mean_points(development.folds, name)),
            record="development",
            pointer=f"/result/folds points.{name}",
        )
    correlation = result["identity"]["holding_change_correlation"]
    ledger.macro(
        "corrMin",
        f"{min(correlation.values()):.2f}",
        record="development",
        pointer="/result/identity/holding_change_correlation",
    )
    ledger.macro(
        "corrMax",
        f"{max(correlation.values()):.2f}",
        record="development",
        pointer="/result/identity/holding_change_correlation",
    )
    solver = result["solver"]
    ledger.macro(
        "devSolves", f"{solver['solves']:,}", record="development", pointer="/result/solver"
    )
    ledger.macro(
        "devSolvesProved", f"{solver['proved']:,}", record="development", pointer="/result/solver"
    )
    ledger.macro(
        "devLongestSolve",
        f"{solver['longest_solve_seconds']:.0f}",
        record="development",
        pointer="/result/solver/longest_solve_seconds",
    )
    folds = development.folds
    changed = [fold for fold in folds if fold.values["crowd_terms_changed.starters"] is not None]
    starters = fmean(float(fold.values["crowd_terms_changed.starters"]) for fold in changed)
    captains = sum(1 for fold in changed if fold.values["crowd_terms_changed.captain"])
    ledger.macro(
        "devStartersChanged", plain(starters), record="development", pointer="/result/folds"
    )
    ledger.macro("devCaptainsChanged", str(captains), record="development", pointer="/result/folds")
    ledger.macro("devFolds", str(len(folds)), record="development", pointer="/result/folds")
    # The refits are cumulative: each adds one gameweek to the rows of the one before, so the
    # text reports the last refit's coefficients and how far the first one lay from them.
    refits = sorted(
        (fold for fold in folds if fold.values["refit.crowd_calibrated.slope"] is not None),
        key=lambda fold: fold.week,
    )
    if len(refits) < 2:
        raise PaperNumbersError("The development record has fewer than two refits.")
    ledger.macro("devRefits", str(len(refits)), record="development", pointer="/result/folds")
    for term, stem in (("ownership_logit", "Own"), ("transfer_flow", "Flow")):
        values = [float(fold.values[f"refit.crowd_calibrated.{term}"]) for fold in refits]
        pointer = f"/result/folds refit.crowd_calibrated.{term}"
        ledger.macro(
            f"gamma{stem}First", signed(values[0], 3), record="development", pointer=pointer
        )
        ledger.macro(
            f"gamma{stem}Last", signed(values[-1], 3), record="development", pointer=pointer
        )
        ledger.macro(
            f"gamma{stem}Positive",
            str(sum(1 for value in values if value > 0.0)),
            record="development",
            pointer=pointer,
        )
    ledger.macro(
        "devFirstRefitWeek",
        _week_words(refits[0].week),
        record="development",
        pointer="/result/folds",
    )
    ledger.check(
        "the holding term is positive in every refit",
        len(refits),
        sum(
            1
            for fold in refits
            if float(fold.values["refit.crowd_calibrated.ownership_logit"]) > 0.0
        ),
    )
    for arm, stem in (("calibrated", "Cal"), ("crowd_calibrated", "CrowdCal")):
        values = [float(fold.values[f"refit.{arm}.slope"]) for fold in refits]
        pointer = f"/result/folds refit.{arm}.slope"
        ledger.macro(
            f"slope{stem}First", plain(values[0], 3), record="development", pointer=pointer
        )
        ledger.macro(
            f"slope{stem}Last", plain(values[-1], 3), record="development", pointer=pointer
        )
    ledger.check(
        "every refit's slope on the forecast is lower with the crowd's terms than without",
        len(refits),
        sum(
            1
            for fold in refits
            if float(fold.values["refit.crowd_calibrated.slope"])
            < float(fold.values["refit.calibrated.slope"])
        ),
    )
    inference_macros(ledger, development)


def _week_words(week: str) -> str:
    """A fold id as the prose names it: ``2021-22-gw10`` is gameweek 10 of 2021--22."""

    season, _, gameweek = week.rpartition("-gw")
    return f"gameweek {int(gameweek)} of {season.replace('-', '--')}"


def inference_macros(ledger: Ledger, development: Development) -> None:
    """What the primary contrast's detectable effect assumes and what the reading needs: the
    record's effect treats gameweeks as independent and tests against zero; the bootstrap's
    own spread of the mean gives a second figure; the rule's first reading needs a true gain
    above the margin by the power quantile; and the dry run's null spread stands beside the
    spread the contrast showed. Also how unevenly a moving block weighs a season's gameweeks."""

    summary = development.result["reading"]["primary"]["summary"]
    pointer = "/result/reading/primary/summary"
    values = contrast_values(development.folds, "crowd_calibrated", "calibrated")
    normal = NormalDist()
    critical = normal.inv_cdf(1.0 - (1.0 - CONFIDENCE) / 2.0)
    power = normal.inv_cdf(RULE_POWER)
    deviation = float(summary["standard_deviation"])
    error = deviation / math.sqrt(len(values))
    ledger.check(
        "the detectable effect is the independent-gameweek one, against zero",
        summary["detectable_effect_at_rule_level"],
        (critical + power) * (deviation / math.sqrt(len(values))),
    )
    spread = stdev(block_means(values, seed=0, candidate=TRANSFER_CANDIDATE))
    for name, value in (
        ("devPrimarySd", deviation),
        ("devPrimaryBlockSe", spread),
        ("devPrimaryMdeBlock", (critical + power) * spread),
        ("devPrimaryAtLeastNeeds", DELTA_POINTS + power * error),
        ("devPrimaryAtLeastNeedsBlock", DELTA_POINTS + power * spread),
    ):
        ledger.macro(name, plain(value), record="development", pointer=pointer)
    # The first reading also needs the lower end above zero; at these spreads a mean at the
    # margin already clears it, so the power to reach the margin is the power of the reading.
    ledger.check(
        "a mean at the margin has its lower end above zero under either standard error",
        True,
        critical * max(error, spread) < DELTA_POINTS,
    )
    weights = moving_block_weights(SCORED_WEEKS_PLANNED)
    ledger.check(
        "a season's moving-block weights add up to its gameweeks",
        float(SCORED_WEEKS_PLANNED),
        round(sum(weights), 9),
    )
    for name, value in (
        ("blockEdgeWeight", weights[0]),
        ("blockMiddleWeight", weights[SCORED_WEEKS_PLANNED // 2]),
    ):
        ledger.macro(name, plain(value), record="development", pointer="the bootstrap's design")
    ledger.check(
        "the first and last gameweeks weigh the same, and less than a middle one",
        True,
        weights[0] == weights[-1] < weights[SCORED_WEEKS_PLANNED // 2],
    )
    lagged = swap_values(development.folds, "ridge_control", "lagged", "total")
    ledger.macro(
        "devRidgeLagTotalResampleMean",
        signed(fmean(block_means(lagged, seed=0, candidate=TRANSFER_CANDIDATE))),
        record="development",
        pointer="/result/folds swap.ridge_control.lagged",
    )
    # The ridge forecast's squad-scale optimism, whose interval the season-bounded blocks move
    # the most: its resampled means, and its mean in a season's first and last gameweeks,
    # which those blocks draw least often, against its mean in the others.
    optimism = optimism_series(development.folds, "ridge_control", "squad")
    edges: list[float] = []
    middles: list[float] = []
    for indices in _seasons(optimism).values():
        for place, index in enumerate(indices):
            (edges if place in (0, len(indices) - 1) else middles).append(optimism[index][1])
    pointer = "/result/folds optimism.ridge_control"
    for name, value in (
        (
            "optRidgeSquadResampleMean",
            fmean(block_means(optimism, seed=0, candidate=TRANSFER_CANDIDATE)),
        ),
        ("optRidgeSquadEdgeMean", fmean(edges)),
        ("optRidgeSquadMiddleMean", fmean(middles)),
    ):
        ledger.macro(name, signed(value), record="development", pointer=pointer)


def classify(summary: Mapping[str, Any]) -> str:
    """The protocol's three readings of a contrast's summary against the margin: at least the
    margin when the mean is at least it and the lower end is above zero at every seed, less
    than the margin when the upper end is below it at every seed, and otherwise undetermined."""

    lowers = [float(summary["interval_90_by_seed"][seed][0]) for seed in SEEDS]
    uppers = [float(summary["interval_90_by_seed"][seed][1]) for seed in SEEDS]
    at_least = float(summary["mean"]) >= DELTA_POINTS and all(value > 0.0 for value in lowers)
    less_than = all(value < DELTA_POINTS for value in uppers)
    if at_least and not less_than:
        return "crowd_adds_at_least_delta"
    if less_than and not at_least:
        return "crowd_adds_less_than_delta"
    return "undetermined"


def registered_reading(summary: Mapping[str, Any], proved: Mapping[str, Any]) -> str:
    """The registered reading: undetermined below the minimum of scored gameweeks or when the
    gameweeks whose solves all proved read otherwise than every gameweek."""

    if int(summary["weeks"]) < MIN_SCORED_WEEKS:
        return "undetermined"
    reading = classify(summary)
    if int(proved["weeks"]) != int(summary["weeks"]) and classify(proved) != reading:
        return "undetermined"
    return reading


def _ceiling(value: float, digits: int = 2) -> float:
    """The smallest number with ``digits`` decimals above ``value``, for bounds the prose states
    as "did not reach": rounding to nearest could state a bound the value exceeds."""

    scale = 10.0**digits
    bound = math.ceil(value * scale) / scale
    return bound if bound > value else bound + 1.0 / scale


def _estimate_macros(
    ledger: Ledger, stem: str, estimate: Estimate, *, pointer: str, digits: int = 2
) -> None:
    low, high = estimate.by_seed["0"]
    ledger.macro(stem, signed(estimate.mean, digits), record="development", pointer=pointer)
    ledger.macro(f"{stem}Low", signed(low, digits), record="development", pointer=pointer)
    ledger.macro(f"{stem}High", signed(high, digits), record="development", pointer=pointer)
    ledger.macro(
        f"{stem}Abs", plain(abs(estimate.mean), digits), record="development", pointer=pointer
    )


def derived_macros(ledger: Ledger, development: Development, derived: Derived) -> None:
    """Numbers the prose quotes that no single summary states, each checked against the
    summaries it can be read from, with the directions the prose gives them."""

    result = development.result
    captains = [
        result["swap"][planner][timing]["captain"] for planner in PLANNERS for timing in TIMINGS
    ]
    largest = max(abs(float(item["mean"])) for item in captains)
    ledger.macro(
        "devCaptainMaxAbs",
        plain(_ceiling(largest)),
        record="development",
        pointer="/result/swap/*/*/captain/mean",
    )
    reach = max(abs(float(end)) for item in captains for end in item["interval_90_by_seed"]["0"])
    ledger.macro(
        "devCaptainBound",
        plain(_ceiling(reach)),
        record="development",
        pointer="/result/swap/*/*/captain/interval_90_by_seed/0",
    )
    lead = derived.component_over_ridge
    for timing in TIMINGS:
        totals = result["swap"]
        ledger.check(
            f"component minus ridge, from the {timing} swap totals",
            round(
                float(totals["ridge_control"][timing]["total"]["mean"])
                - float(totals["base"][timing]["total"]["mean"]),
                9,
            ),
            round(lead.mean, 9),
        )
    ledger.check(
        "the component planner's squads outscore the ridge planner's at every seed",
        True,
        lead.above_zero(),
    )
    _estimate_macros(ledger, "devCompOverRidge", lead, pointer="/result/folds points")
    gain = derived.timing_gain
    for planner in PLANNERS:
        totals = result["swap"][planner]
        ledger.check(
            f"same round's holdings minus previous round's, from the {planner} swap totals",
            round(
                float(totals["same_week"]["total"]["mean"])
                - float(totals["lagged"]["total"]["mean"]),
                9,
            ),
            round(gain.mean, 9),
        )
    ledger.check(
        "the same round's holdings raise the crowd's squad at every seed", True, gain.above_zero()
    )
    _estimate_macros(ledger, "devTimingGain", gain, pointer="/result/folds points.template*")
    for name in PLANNERS:
        stated = result["selection_optimism"][name]
        pointer = f"/result/folds optimism.{name}"
        ledger.check(
            f"{name} per-starter optimism, from its gameweeks",
            round(float(stated["per_starter"]), 9),
            round(derived.starter[name].mean, 9),
        )
        ledger.check(
            f"{name} squad optimism, from the stated means",
            round(STARTERS * float(stated["per_starter"]) + float(stated["captain"]), 9),
            round(derived.squad[name].mean, 9),
        )
        _estimate_macros(
            ledger, f"opt{COLUMN_MACROS[name]}Squad", derived.squad[name], pointer=pointer
        )
        _estimate_macros(
            ledger, f"opt{COLUMN_MACROS[name]}StarterCi", derived.starter[name], pointer=pointer
        )
    _estimate_macros(
        ledger,
        "optRidgeOverBaseSquad",
        derived.ridge_minus_base_squad,
        pointer="/result/folds optimism.ridge_control minus optimism.base",
    )
    _estimate_macros(
        ledger,
        "optRidgeOverBaseStarter",
        derived.ridge_minus_base_starter,
        pointer="/result/folds optimism.ridge_control minus optimism.base",
    )
    ledger.macro(
        "optRidgeSquadSeedsCoverZero",
        NUMBER_WORDS[derived.squad["ridge_control"].seeds_covering_zero()],
        record="development",
        pointer="/result/folds optimism.ridge_control",
    )
    by_optimism = sorted(PLANNERS, key=lambda name: derived.squad[name].mean)
    checks = [
        (
            "the form window's squad optimism is above zero at every seed",
            derived.squad["form_window_control"].above_zero(),
        ),
        (
            "the ridge's per-starter optimism is above zero at every seed",
            derived.starter["ridge_control"].above_zero(),
        ),
        (
            "the ridge's squad optimism exceeds the component's at every seed",
            derived.ridge_minus_base_squad.above_zero(),
        ),
        (
            "the component's squad optimism interval covers zero at every seed",
            derived.squad["base"].seeds_covering_zero() == len(SEEDS),
        ),
    ]
    by_points = sorted(PLANNERS, key=lambda name: -mean_points(development.folds, name))
    for timing in TIMINGS:
        by_gap = sorted(
            PLANNERS, key=lambda name: float(result["swap"][name][timing]["total"]["mean"])
        )
        checks.append(
            (
                f"the planners ordered by optimism are ordered by the {timing} gap",
                by_gap == by_optimism,
            )
        )
        checks.append(
            (
                f"the {timing} gaps are ordered as the planners' own points, in reverse",
                by_gap == by_points,
            )
        )
    # The prose's words for each gap: ahead when its interval is above zero, behind when it is
    # below, level when it covers zero. The sides hold at every seed by the seed check above.
    sides = {
        (planner, timing): _side(
            result["swap"][planner][timing]["total"]["interval_90_by_seed"]["0"]
        )
        for planner in PLANNERS
        for timing in TIMINGS
    }
    checks.extend(
        [
            (
                "with the previous round's holdings the crowd's squad is level with the "
                "form-window and ridge planners and behind the component planner",
                (
                    sides[("form_window_control", "lagged")],
                    sides[("ridge_control", "lagged")],
                    sides[("base", "lagged")],
                )
                == ("across", "across", "below"),
            ),
            (
                "with the same round's holdings the crowd's squad leads the form-window planner, "
                "is level with the ridge planner and is behind the component planner",
                (
                    sides[("form_window_control", "same_week")],
                    sides[("ridge_control", "same_week")],
                    sides[("base", "same_week")],
                )
                == ("above", "across", "below"),
            ),
            (
                "the form window's squad optimism exceeds the crowd's lead over it at both timings",
                derived.squad["form_window_control"].mean
                > max(
                    float(result["swap"]["form_window_control"][timing]["total"]["mean"])
                    for timing in TIMINGS
                ),
            ),
            (
                "the component planner's lead over the ridge planner exceeds the ridge's extra "
                "squad optimism",
                derived.component_over_ridge.mean > derived.ridge_minus_base_squad.mean,
            ),
        ]
    )
    for label, holds in checks:
        ledger.check(label, True, holds)


def check_dry_run(ledger: Ledger, dry: Mapping[str, Any]) -> None:
    """Recompute each population's dry-run summary from its week rows: the counts, the null
    spread, and the power and gameweeks the normal approximation gives at that spread."""

    normal = NormalDist()
    critical = normal.inv_cdf(1.0 - (1.0 - CONFIDENCE) / 2.0)
    for population in ("season", "development"):
        summary = dry["result"][population]["summary"]
        rows = dry["result"][population]["weeks"]
        changes = [row["changes"]["crowd_calibrated_vs_calibrated"] for row in rows]
        label = f"dry run {population}"
        ledger.check(f"{label}: weeks", summary["target_weeks"], len(rows))
        ledger.check(
            f"{label}: weeks with a changed starter",
            summary["weeks_with_a_changed_starter"],
            sum(1 for change in changes if change["starters_changed"] > 0),
        )
        ledger.check(
            f"{label}: weeks with a changed captain",
            summary["weeks_with_a_changed_captain"],
            sum(1 for change in changes if change["captain_changed"]),
        )
        ledger.check(
            f"{label}: starters changed",
            summary["mean_starters_changed"],
            fmean(change["starters_changed"] for change in changes),
        )
        spread = math.sqrt(fmean(float(row["null_variance_primary"]) for row in rows))
        ledger.check(f"{label}: null spread", summary["null_spread_points"], spread)
        weeks = int(summary["scored_weeks_planned"])
        error = spread / math.sqrt(weeks)
        ledger.check(
            f"{label}: power over {weeks} weeks",
            summary["power_of_less_than_delta_if_no_gain"],
            normal.cdf(DELTA_POINTS / error - critical),
        )
        ledger.check(
            f"{label}: weeks for power {RULE_POWER}",
            summary["weeks_for_80_percent_power"],
            math.ceil(((critical + normal.inv_cdf(RULE_POWER)) * spread / DELTA_POINTS) ** 2),
        )


def count_word(count: int) -> str:
    """A count as the prose quotes it: "none" for zero."""

    return "none" if int(count) == 0 else str(int(count))


def dry_run_macros(ledger: Ledger, dry: Mapping[str, Any]) -> str:
    """The power statement's numbers, and the body of its supplementary table."""

    critical = NormalDist().inv_cdf(1.0 - (1.0 - CONFIDENCE) / 2.0)
    lines: list[str] = []
    for population, label, stem in (
        ("season", "2026--27, GW7--14", "dryS"),
        ("development", "Development gameweeks", "dryD"),
    ):
        summary = dry["result"][population]["summary"]
        pointer = f"/result/{population}/summary"
        half_width = (
            critical
            * float(summary["null_spread_points"])
            / math.sqrt(int(summary["scored_weeks_planned"]))
        )
        ledger.macro(
            f"{stem}LessBelow",
            signed(DELTA_POINTS - half_width, 1),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(f"{stem}AtLeastAbove", plain(half_width, 1), record="dry_run", pointer=pointer)
        ledger.macro(
            f"{stem}Weeks", str(summary["target_weeks"]), record="dry_run", pointer=pointer
        )
        ledger.macro(
            f"{stem}StarterWeeks",
            count_word(summary["weeks_with_a_changed_starter"]),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(
            f"{stem}CaptainWeeks",
            count_word(summary["weeks_with_a_changed_captain"]),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(
            f"{stem}Starters",
            plain(summary["mean_starters_changed"]),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(
            f"{stem}Spread", plain(summary["null_spread_points"]), record="dry_run", pointer=pointer
        )
        ledger.macro(
            f"{stem}Power",
            plain(summary["power_of_less_than_delta_if_no_gain"]),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(
            f"{stem}WeeksForPower",
            str(summary["weeks_for_80_percent_power"]),
            record="dry_run",
            pointer=pointer,
        )
        ledger.macro(
            f"{stem}SeasonsForPower",
            str(round(int(summary["weeks_for_80_percent_power"]) / SCORED_WEEKS_PLANNED)),
            record="dry_run",
            pointer=f"{pointer}/weeks_for_80_percent_power over {SCORED_WEEKS_PLANNED} a season",
        )
        lines.append(
            f"{label} & {summary['target_weeks']} & {summary['weeks_with_a_changed_starter']} & "
            f"{summary['weeks_with_a_changed_captain']} & "
            f"{plain(summary['mean_starters_changed'])} & "
            f"{plain(summary['null_spread_points'])} & "
            f"{plain(summary['power_of_less_than_delta_if_no_gain'])} & "
            f"{summary['weeks_for_80_percent_power']} \\\\"
        )
    hours = [
        float(row["provenance"]["hours_before_deadline"])
        for row in dry["result"]["season"]["weeks"]
    ]
    ledger.macro(
        "seasonHoursMin", f"{min(hours):.0f}", record="dry_run", pointer="/result/season/weeks"
    )
    ledger.macro(
        "seasonHoursMax", f"{max(hours):.0f}", record="dry_run", pointer="/result/season/weeks"
    )
    return "\n".join(lines) + "\n"


def earlier_run_macros(ledger: Ledger, two_by_two: Mapping[str, Any]) -> None:
    """What the one sentence on the earlier run says of its solves: every first solve, of both
    planners and of the crowd's squads, had the same wall clock, and only the component
    planner's unproved solves climbed the deterministic ladder."""

    solver = two_by_two["solver"]
    first = solver["first_step"]
    pointer = "/solver/first_step"
    ledger.check(
        "earlier run: the first step bounds both planners and the crowd's squads",
        "both arms and the ownership template",
        first["applies_to"],
    )
    ledger.check(
        "earlier run: the first step has no work limit",
        None,
        first["solver_deterministic_time_limit"],
    )
    for arm in ("component", "form_window_control"):
        ledger.check(
            f"earlier run: the {arm} arm's first step is the clock",
            first["label"],
            two_by_two["arms"][arm]["solver"]["first_step"],
        )
    ladder = [
        step
        for step in two_by_two["arms"]["form_window_control"]["solver"]["proved_at_step_counts"]
        if step != first["label"]
    ]
    ledger.check("earlier run: the form-window planner never climbed the ladder", [], ladder)
    ledger.macro(
        "tbtClockSeconds",
        f"{float(first['solver_time_limit_seconds']):.0f}",
        record="two_by_two",
        pointer=pointer,
    )


def component_macros(
    ledger: Ledger, development: Development, evaluation: Mapping[str, Any]
) -> None:
    """What the manuscript says of the component forecast from its own evaluation record: that
    record read the same frozen table, roster and manifest as the development record, and it
    counts the player-gameweeks the component model covers and those left to the ridge."""

    identity = development.result["identity"]
    source = evaluation["source"]
    for key, stated in (
        ("table_sha256", "component_table_sha256"),
        ("roster_sha256", "component_roster_sha256"),
        ("manifest_sha256", "component_manifest_sha256"),
        ("model_version", "component_model_version"),
    ):
        ledger.check(
            f"the component evaluation read the development record's {key}",
            identity[stated],
            source[key],
        )
    overall = evaluation["player_metrics"]["overall"]
    rows = int(overall["population_rows"])
    fallback = int(overall["missing_points_prediction_rows"])
    covered = int(overall["points"]["observations"])
    ledger.check("component rows: covered plus fallback", rows, covered + fallback)
    for kind in ("appearance", "minutes"):
        ledger.check(
            f"a row without a component points forecast also lacks its {kind} forecast",
            fallback,
            overall[f"missing_{kind}_prediction_rows"],
        )
    pointer = "/player_metrics/overall"
    ledger.macro("compRows", f"{rows:,}", record="component_evaluation", pointer=pointer)
    ledger.macro(
        "compFallbackRows", f"{fallback:,}", record="component_evaluation", pointer=pointer
    )
    ledger.macro(
        "compFallbackPercent",
        f"{100.0 * fallback / rows:.1f}",
        record="component_evaluation",
        pointer=pointer,
    )
    evaluated = datetime.fromisoformat(str(evaluation["generated_at_utc"]))
    ledger.macro(
        "compEvaluatedOn",
        f"{evaluated.day} {evaluated:%B %Y}",
        record="component_evaluation",
        pointer="/generated_at_utc",
    )


def bias_macros(
    ledger: Ledger,
    development: Development,
    benchmark: Mapping[str, Any],
    evaluation: Mapping[str, Any],
) -> None:
    """Each forecast's mean error over every player, forecast minus realized points, as the
    evaluations made when the forecasts were built state it: the form-window and ridge
    forecasts' from the benchmark that first compared them, on the development record's own
    gameweeks, and the component forecast's from its evaluation, over the player-gameweeks
    it covers. On the squad's scale a bias counts once for each of the eleven starters and
    once more for the captain."""

    ledger.check(
        "the benchmark of the form-window and ridge forecasts decided the development gameweeks",
        sorted(fold.week for fold in development.folds),
        sorted(str(fold["fold_id"]) for fold in benchmark["folds"]),
    )
    overall = evaluation["player_metrics"]["overall"]
    rows = int(overall["population_rows"])
    biases: dict[str, float] = {}
    for stem, key in (("biasForm", "baseline"), ("biasRidge", "learned")):
        stated = benchmark["prediction_metrics"][key]
        positions = stated["by_position"]
        counted = sum(int(item["observations"]) for item in positions)
        ledger.check(
            f"the benchmark's {key} forecast counts the component evaluation's player-gameweeks",
            rows,
            int(stated["observations"]),
        )
        ledger.check(f"the benchmark's {key} positions add up to its rows", counted, rows)
        ledger.check(
            f"the benchmark's {key} mean error is its positions' weighted mean",
            round(float(stated["mean_error"]), 12),
            round(
                sum(float(item["mean_error"]) * int(item["observations"]) for item in positions)
                / counted,
                12,
            ),
        )
        biases[stem] = float(stated["mean_error"])
        ledger.macro(
            stem,
            signed(biases[stem], 4),
            record="learned_benchmark",
            pointer=f"/prediction_metrics/{key}/mean_error",
        )
    points = overall["points"]
    biases["biasComp"] = float(points["mean_error"])
    pointer = "/player_metrics/overall/points"
    ledger.macro(
        "biasComp", signed(biases["biasComp"], 4), record="component_evaluation", pointer=pointer
    )
    ledger.macro(
        "compCoveredRows",
        f"{int(points['observations']):,}",
        record="component_evaluation",
        pointer=pointer,
    )
    largest = max(abs(value) for value in biases.values())
    for stem, bound in (
        ("biasBound", _ceiling(largest)),
        ("biasSquadBound", _ceiling(SQUAD_FORECASTS * largest)),
    ):
        ledger.macro(
            stem,
            plain(bound),
            record="learned_benchmark",
            pointer="/prediction_metrics/*/mean_error and the component evaluation's",
        )


#: A development column and the earlier run's fold-table column that score the same squad:
#: (development column, earlier arm, share timing, earlier cell, macro stem).
CROSS_RUN = (
    ("base", "component", "lagged", "system_eleven_system_captain", "Base"),
    (
        "form_window_control",
        "form_window_control",
        "lagged",
        "system_eleven_system_captain",
        "Form",
    ),
    ("template", "component", "lagged", "crowd_eleven_crowd_captain", "LagTemplate"),
    ("template_same_week", "component", "same_week", "crowd_eleven_crowd_captain", "SameTemplate"),
)


def cross_run_macros(
    ledger: Ledger, development: Development, two_by_two: Mapping[str, Any]
) -> None:
    """In how many gameweeks the deterministic run's squads scored what the earlier,
    clock-bounded run's scored, and how many of the component planner's differences fall on
    gameweeks that both runs proved."""

    table = two_by_two["fold_table"]
    columns = list(table["columns"])
    earlier = {str(row[0]): dict(zip(columns, row, strict=True)) for row in table["rows"]}
    folds = {fold.week: fold for fold in development.folds}
    if set(earlier) != set(folds):
        raise PaperNumbersError("The two runs do not cover the same development gameweeks.")
    weeks = sorted(folds)
    ledger.macro("crossFolds", str(len(weeks)), record="two_by_two", pointer="/fold_table")
    unproved_earlier = set(two_by_two["arms"]["component"]["solver"]["unproved_folds"])
    agreeing: list[int] = []
    for name, arm, timing, cell, stem in CROSS_RUN:
        column = f"scores.{arm}.{timing}.{cell}"
        differ = [
            week for week in weeks if _points(folds[week], name) != float(earlier[week][column])
        ]
        ledger.macro(
            f"cross{stem}Agree",
            str(len(weeks) - len(differ)),
            record="development",
            pointer=f"/result/folds points.{name} against the earlier /fold_table {column}",
        )
        agreeing.append(len(weeks) - len(differ))
        for week in differ:
            ledger.note(f"cross-run difference {name}", "development", f"/result/folds {week}")
        if name == "base":
            proved_in_both = [
                week
                for week in differ
                if folds[week].values["proved_at.base"] != "unproved"
                and week not in unproved_earlier
            ]
            ledger.macro(
                "crossBaseDifferProved",
                str(len(proved_in_both)),
                record="development",
                pointer="/result/folds proved_at.base and the earlier unproved_folds",
            )
    fewest = min(agreeing)
    ledger.macro(
        "crossAgreeText",
        f"all {len(weeks)}" if fewest == len(weeks) else f"{fewest} or more of the {len(weeks)}",
        record="development",
        pointer="/result/folds against the earlier /fold_table",
    )


def _receipt(protocol: str, heading: str, following: str | None) -> tuple[datetime, str]:
    """The push time and the declaration's checksum from one receipt section: the first bold
    UTC time and the first 64-digit checksum after ``heading`` and before ``following``."""

    _, found, receipt = protocol.partition(heading)
    if not found:
        raise PaperNumbersError(f"The protocol has no section {heading!r} yet.")
    if following is not None:
        receipt = receipt.partition(following)[0]
    stamp = re.search(r"\*\*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) UTC\*\*", receipt)
    digest = re.search(r"`([0-9a-f]{64})`", receipt)
    if stamp is None or digest is None:
        raise PaperNumbersError(f"The section {heading!r} states no push time or checksum.")
    published = datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    if published >= FIRST_SCORED_DEADLINE:
        raise PaperNumbersError(f"The section {heading!r} is not before the first scored deadline.")
    return published, digest.group(1)


def receipt_macros(ledger: Ledger, protocol: str) -> None:
    """When the protocol and each of its amendments were made public and how long before the
    first scored deadline, from the receipts; the checksum of the declaration as first made
    public, from its receipt; and that of the declaration in its final form, the file read."""

    known = {item for _, section, heading, _ in RECEIPTS for item in (section, heading) if item}
    unknown = [
        line
        for line in AMENDMENT_HEADING.findall(protocol)
        if not any(line == item or line.startswith(f"{item},") for item in known)
    ]
    if unknown:
        raise PaperNumbersError(
            f"The protocol has amendment headings the paper does not know: {unknown}."
        )
    headings: list[str] = []
    times: list[datetime] = []
    for stem, section, heading, following in RECEIPTS:
        published, digest = _receipt(protocol, heading, following)
        hours = (FIRST_SCORED_DEADLINE - published).total_seconds() / 3600.0
        pointer = heading.lstrip("# ")
        ledger.macro(
            f"{stem}Time",
            f"{published.day} {published:%B %Y} at {published:%H:%M} UTC",
            record="protocol",
            pointer=pointer,
        )
        ledger.macro(f"{stem}LeadHours", f"{hours:.0f}", record="protocol", pointer=pointer)
        if section is None:
            ledger.macro(f"{stem}Sha", digest, record="protocol", pointer=pointer)
        headings += [item for item in (section, heading) if item is not None]
        times.append(published)
    places = [protocol.find(heading) for heading in headings]
    ledger.check(
        "each amendment follows the receipt before it, and its own receipt follows it",
        True,
        -1 not in places and places == sorted(set(places)),
    )
    ledger.check("the receipts' push times follow one another", True, times == sorted(set(times)))
    path, digest = ledger.records["protocol"]
    ledger.check("the declaration read is the one registered", REGISTERED_PROTOCOL_SHA, digest)
    ledger.macro("protocolSha", digest, record="protocol", pointer=f"{path.name}, LF line endings")


def write_outputs(ledger: Ledger, output: Path, files: Mapping[str, str]) -> None:
    """Write the check report, and the manuscript's inputs only when every check holds."""
    output.mkdir(parents=True, exist_ok=True)
    failed = [label for label, same, _ in ledger.checks if not same]
    report = [f"{len(ledger.checks) - len(failed)} of {len(ledger.checks)} checks pass"]
    report += [
        f"{'pass' if same else 'FAIL'}  {label}  ({detail})"
        for label, same, detail in ledger.checks
    ]
    (output / "checks.txt").write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
    if failed:
        raise PaperNumbersError(f"{len(failed)} recomputations differ, first: {failed[0]}.")
    for name, text in files.items():
        (output / name).write_text(text, encoding="utf-8", newline="\n")
    macros = "".join(
        f"\\newcommand{{\\{name}}}{{{text}}}\n" for name, text in sorted(ledger.macros.items())
    )
    (output / "numbers.tex").write_text(macros, encoding="utf-8", newline="\n")
    with (output / "provenance.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["output", "record", "record_sha256_lf", "pointer"])
        writer.writerows(ledger.provenance)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--development", type=Path, default=DEFAULT_DEVELOPMENT)
    parser.add_argument("--dry-run", type=Path, default=DEFAULT_DRY_RUN)
    parser.add_argument("--two-by-two", type=Path, default=DEFAULT_TWO_BY_TWO)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--component-evaluation", type=Path, default=DEFAULT_COMPONENT_EVALUATION)
    parser.add_argument("--learned-benchmark", type=Path, default=DEFAULT_LEARNED_BENCHMARK)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args(argv)
    try:
        passed, total = build(arguments)
    except PaperNumbersError as error:
        print(f"paper_crowd_tables: {error}", file=sys.stderr)
        return 1
    print(f"{passed} of {total} checks pass; wrote {arguments.output_dir}.")
    return 0


def build(arguments: argparse.Namespace) -> tuple[int, int]:
    """Read the five records and the protocol, check them and write the outputs; return the
    check counts."""
    ledger = Ledger()
    document = ledger.load("development", arguments.development)
    development = Development(document=document, folds=development_folds(document))
    dry = ledger.load("dry_run", arguments.dry_run)
    two_by_two = ledger.load("two_by_two", arguments.two_by_two)
    evaluation = ledger.load("component_evaluation", arguments.component_evaluation)
    benchmark = ledger.load("learned_benchmark", arguments.learned_benchmark)
    receipt_macros(ledger, ledger.load_text("protocol", arguments.protocol))
    check_development(ledger, development)
    check_dry_run(ledger, dry)
    derived = derive(development)
    development_macros(ledger, development, derived)
    cross_run_macros(ledger, development, two_by_two)
    earlier_run_macros(ledger, two_by_two)
    component_macros(ledger, development, evaluation)
    bias_macros(ledger, development, benchmark, evaluation)
    circular_gaps, circular_optimism = table_circular(ledger, development, derived)
    files = {
        "table1.tex": table_one(ledger, development),
        "table2.tex": table_optimism(ledger, development, derived),
        "table3.tex": table_transfer(ledger, development),
        "tableS1.tex": dry_run_macros(ledger, dry),
        "tableS2.tex": table_seeds(ledger, development, derived),
        "tableS3.tex": circular_gaps,
        "tableS4.tex": circular_optimism,
        "tableS5.tex": table_seasons(ledger, development),
        "figure1.csv": figure_one(ledger, development, derived),
    }
    write_outputs(ledger, arguments.output_dir, files)
    return len(ledger.checks), len(ledger.checks)


if __name__ == "__main__":
    sys.exit(main())

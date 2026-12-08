"""Tables, figure data and in-text numbers of the crowd manuscript, from its records.

The manuscript under ``docs/paper_crowd/`` prints no number by hand. This runner reads the
committed records, recomputes every summary it uses from the records' own per-fold values
and writes what the manuscript inputs:

``numbers.tex``
    One macro per number the text quotes.
``table1.tex`` to ``table3.tex``, ``tableS1.tex`` to ``tableS4.tex``
    The bodies of the tables.
``figure1.csv``, ``figure2.csv``
    The data the two figures plot.
``provenance.csv``
    Each output, the record it came from, that record's SHA-256 with line endings as LF and
    the place in the record.
``checks.txt``
    Every recomputation against the value the record states; the run fails if one differs.

The protocol's publication time and the checksum of its declaration are read from the
declaration's own publication receipt.

Standard library only. The interval is the repository's season-aware moving-block
bootstrap, which draws from ``random.Random``, so it is reproduced here draw for draw.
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
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
RESEARCH = REPOSITORY_ROOT / "docs" / "research"
DEFAULT_DEVELOPMENT = RESEARCH / "crowd_transfer_development.json"
DEFAULT_DRY_RUN = RESEARCH / "crowd_transfer_dry_run.json"
DEFAULT_TWO_BY_TWO = RESEARCH / "crowd_gap_two_by_two.json"
DEFAULT_PROTOCOL = RESEARCH / "crowd_transfer_prereg.md"
#: The deadline of the first gameweek the protocol scores.
FIRST_SCORED_DEADLINE = datetime(2026, 12, 12, 13, 30, tzinfo=UTC)
RECEIPT_HEADING = "## Publication receipt"
DEFAULT_OUTPUT = REPOSITORY_ROOT / "artifacts" / "paper_crowd"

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


def block_interval(
    values: Sequence[tuple[str, float]], *, seed: int, candidate: str
) -> list[float]:
    """The season-aware moving-block bootstrap interval, draw for draw as the repository's."""

    grouped: dict[str, list[int]] = defaultdict(list)
    for index, (season, _) in enumerate(values):
        grouped[season].append(index)
    digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
    generator = random.Random(seed + int(digest[:8], 16))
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
    alpha = (1.0 - CONFIDENCE) / 2.0
    return [_percentile(means, alpha), _percentile(means, 1.0 - alpha)]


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


def table_two(ledger: Ledger, development: Development) -> str:
    """The transfer test on the development folds, the season column left pending."""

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
        ledger.note("table2.tex", "development", pointer)
        lines.append(
            f"{label} & {summary['weeks']} & {_interval_cell(summary)} & "
            f"{summary['positive_weeks']}/{summary['negative_weeks']} & "
            r"\pending{GW15--38} \\"
        )
    return "\n".join(lines) + "\n"


def table_optimism(ledger: Ledger, development: Development) -> str:
    """Each forecast's selection optimism, over its starters and over its captains."""

    result = development.result
    lines: list[str] = []
    for name in COLUMNS:
        values = result["selection_optimism"][name]
        lines.append(
            f"{COLUMN_LABELS[name]} & {values['folds']} & {signed(values['per_starter'])} & "
            f"{signed(values['captain'])} \\\\"
        )
        ledger.note("table3.tex", "development", f"/result/selection_optimism/{name}")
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
    ledger.note("tableS4.tex", "development", "/result/swap/form_window_control/lagged/total")
    ledger.note("tableS4.tex", "development", "/result/swap/base/lagged/total")
    ledger.note("tableS4.tex", "development", "/result/reading/primary/summary")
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


def table_seeds(ledger: Ledger, development: Development) -> str:
    """Every interval of Tables 1 and 2 at the three seeds."""

    result = development.result
    reading = result["reading"]
    lines: list[str] = []
    for planner in PLANNERS:
        for timing in TIMINGS:
            for part in PARTS:
                summary = result["swap"][planner][timing][part]
                lines.append(
                    f"Swap, {PLANNER_LABELS[planner].lower()}, {TIMING_LABELS[timing].lower()}, "
                    f"{part} & "
                    + " & ".join(bracket(summary["interval_90_by_seed"][seed]) for seed in SEEDS)
                    + r" \\"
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
    ledger.note("tableS2.tex", "development", "/result/swap and /result/reading")
    return "\n".join(lines) + "\n"


def figure_one(ledger: Ledger, development: Development) -> str:
    """Crowd minus planner against the planner's selection optimism per starter."""

    result = development.result
    rows = ["planner,label,optimism_per_starter,optimism_captain,timing,mean,lower,upper"]
    for planner in PLANNERS:
        optimism = result["selection_optimism"][planner]
        for timing in TIMINGS:
            total = result["swap"][planner][timing]["total"]
            lower, upper = total["interval_90_by_seed"]["0"]
            rows.append(
                f"{planner},{PLANNER_LABELS[planner]},{optimism['per_starter']:.4f},"
                f"{optimism['captain']:.4f},{timing},{total['mean']:.4f},{lower:.4f},{upper:.4f}"
            )
    ledger.note("figure1.csv", "development", "/result/swap/*/*/total and selection_optimism")
    return "\n".join(rows) + "\n"


def figure_two(ledger: Ledger, development: Development) -> str:
    """The primary contrast fold by fold, in decision order."""

    rows = ["index,week,season,difference"]
    values = contrast_values(development.folds, "crowd_calibrated", "calibrated")
    weeks = [
        fold.week for fold in development.folds if _points(fold, "crowd_calibrated") is not None
    ]
    for index, ((season, value), week) in enumerate(zip(values, weeks, strict=True), start=1):
        rows.append(f"{index},{week},{season},{value:.1f}")
    ledger.note("figure2.csv", "development", "/result/folds")
    return "\n".join(rows) + "\n"


def development_macros(ledger: Ledger, development: Development) -> None:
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
    derived_macros(ledger, development)
    for name in COLUMNS:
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
    refits = [fold for fold in folds if fold.values["refit.crowd_calibrated.slope"] is not None]
    ledger.macro("devRefits", str(len(refits)), record="development", pointer="/result/folds")
    for term, stem in (("ownership_logit", "Own"), ("transfer_flow", "Flow")):
        values = [float(fold.values[f"refit.crowd_calibrated.{term}"]) for fold in refits]
        pointer = f"/result/folds refit.crowd_calibrated.{term}"
        ledger.macro(
            f"gamma{stem}Mean", signed(fmean(values), 3), record="development", pointer=pointer
        )
        ledger.macro(
            f"gamma{stem}Positive",
            str(sum(1 for value in values if value > 0.0)),
            record="development",
            pointer=pointer,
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
        ledger.macro(
            f"slope{stem}Mean",
            plain(fmean(values), 3),
            record="development",
            pointer=f"/result/folds refit.{arm}.slope",
        )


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


def _paired_mean(folds: Sequence[Fold], first: str, second: str) -> float:
    """The mean over every development gameweek of one squad's points minus another's."""

    values = []
    for fold in folds:
        left, right = _points(fold, first), _points(fold, second)
        if left is None or right is None:
            raise PaperNumbersError(f"{fold.week}: {first} or {second} has no points.")
        values.append(left - right)
    return fmean(values)


def derived_macros(ledger: Ledger, development: Development) -> None:
    """Numbers the prose quotes that no single summary states, each checked against the
    summaries it can be read from."""

    result = development.result
    folds = development.folds
    captains = [
        result["swap"][planner][timing]["captain"] for planner in PLANNERS for timing in TIMINGS
    ]
    ledger.macro(
        "devCaptainMaxAbs",
        plain(max(abs(float(item["mean"])) for item in captains)),
        record="development",
        pointer="/result/swap/*/*/captain/mean",
    )
    ledger.macro(
        "devCaptainBound",
        plain(
            max(abs(float(end)) for item in captains for end in item["interval_90_by_seed"]["0"])
        ),
        record="development",
        pointer="/result/swap/*/*/captain/interval_90_by_seed/0",
    )
    lead = _paired_mean(folds, "base", "ridge_control")
    for timing in TIMINGS:
        totals = result["swap"]
        ledger.check(
            f"component minus ridge, from the {timing} swap totals",
            round(
                float(totals["ridge_control"][timing]["total"]["mean"])
                - float(totals["base"][timing]["total"]["mean"]),
                9,
            ),
            round(lead, 9),
        )
    ledger.check("the component planner's squads outscore the ridge planner's", True, lead > 0.0)
    ledger.macro("devCompOverRidge", plain(lead), record="development", pointer="/result/folds")
    gain = _paired_mean(folds, TEMPLATES["same_week"], TEMPLATES["lagged"])
    for planner in PLANNERS:
        totals = result["swap"][planner]
        ledger.check(
            f"same round's holdings minus previous round's, from the {planner} swap totals",
            round(
                float(totals["same_week"]["total"]["mean"])
                - float(totals["lagged"]["total"]["mean"]),
                9,
            ),
            round(gain, 9),
        )
    ledger.check("the same round's holdings raise the crowd's squad", True, gain > 0.0)
    ledger.macro("devTimingGain", plain(gain), record="development", pointer="/result/folds")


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
        ("development", "Development folds", "dryD"),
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


def two_by_two_table(ledger: Ledger, two_by_two: Mapping[str, Any]) -> str:
    """The earlier, clock-bounded run of the swap for the two planners it measured."""

    lines: list[str] = []
    for arm, label in (("component", "Component"), ("form_window_control", "Form window")):
        for timing in TIMINGS:
            cells = [label if timing == "lagged" else "", TIMING_LABELS[timing]]
            for part in PARTS:
                summary = two_by_two["arms"][arm]["estimands"][timing][part]
                cells.append(_interval_cell(summary))
            lines.append(" & ".join(cells) + r" \\")
            ledger.note("tableS3.tex", "two_by_two", f"/arms/{arm}/estimands/{timing}")
    solver = two_by_two["arms"]["component"]["solver"]
    pointer = "/arms/component/solver"
    steps = solver["proved_at_step_counts"]
    first = int(steps.get(solver["first_step"], 0))
    ladder = sum(int(count) for step, count in steps.items() if step != solver["first_step"])
    unproved = len(solver["unproved_folds"])
    folds = int(solver["proved_folds"]) + unproved
    ledger.check(
        "earlier run: proved folds are the sum of the steps", solver["proved_folds"], first + ladder
    )
    ledger.check(
        "earlier run: first-step proofs",
        solver["first_step_status_counts"].get("OPTIMAL", 0),
        first,
    )
    ledger.check("earlier run: folds", sum(solver["final_status_counts"].values()), folds)
    for name, value in (
        ("tbtFolds", folds),
        ("tbtFirstProved", first),
        ("tbtLadderProved", ladder),
        ("tbtUnproved", unproved),
    ):
        ledger.macro(name, str(value), record="two_by_two", pointer=pointer)
    return "\n".join(lines) + "\n"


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


def receipt_macros(ledger: Ledger, protocol: str) -> None:
    """When the protocol was made public, how long before the first scored deadline, and the
    checksum of its declaration, from the declaration's publication receipt."""

    _, _, receipt = protocol.partition(RECEIPT_HEADING)
    stamp = re.search(r"\*\*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) UTC\*\*", receipt)
    digest = re.search(r"`([0-9a-f]{64})`", receipt)
    if stamp is None or digest is None:
        raise PaperNumbersError("The protocol has no publication receipt yet.")
    published = datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    if published >= FIRST_SCORED_DEADLINE:
        raise PaperNumbersError("The receipt is not before the first scored deadline.")
    hours = (FIRST_SCORED_DEADLINE - published).total_seconds() / 3600.0
    pointer = RECEIPT_HEADING.lstrip("# ")
    ledger.macro(
        "pubTime",
        f"{published.day} {published:%B %Y} at {published:%H:%M} UTC",
        record="protocol",
        pointer=pointer,
    )
    ledger.macro("pubLeadHours", f"{hours:.0f}", record="protocol", pointer=pointer)
    ledger.macro("pubSha", digest.group(1), record="protocol", pointer=pointer)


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
    """Read the three records, check them and write the outputs; return the check counts."""
    ledger = Ledger()
    document = ledger.load("development", arguments.development)
    development = Development(document=document, folds=development_folds(document))
    dry = ledger.load("dry_run", arguments.dry_run)
    two_by_two = ledger.load("two_by_two", arguments.two_by_two)
    receipt_macros(ledger, ledger.load_text("protocol", arguments.protocol))
    check_development(ledger, development)
    check_dry_run(ledger, dry)
    development_macros(ledger, development)
    cross_run_macros(ledger, development, two_by_two)
    files = {
        "table1.tex": table_one(ledger, development),
        "table2.tex": table_two(ledger, development),
        "table3.tex": table_optimism(ledger, development),
        "tableS1.tex": dry_run_macros(ledger, dry),
        "tableS2.tex": table_seeds(ledger, development),
        "tableS3.tex": two_by_two_table(ledger, two_by_two),
        "tableS4.tex": table_seasons(ledger, development),
        "figure1.csv": figure_one(ledger, development),
        "figure2.csv": figure_two(ledger, development),
    }
    write_outputs(ledger, arguments.output_dir, files)
    return len(ledger.checks), len(ledger.checks)


if __name__ == "__main__":
    sys.exit(main())

"""The crowd manuscript's numbers are recomputed from its records before any is written.

The tables runner is standard library only, so its bootstrap must reproduce the repository's
interval draw for draw. These tests state a small development record's summaries with the
repository's own interval and require every recomputation to agree, and an edited record to
be refused.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Sequence
from pathlib import Path
from statistics import NormalDist, fmean, median, stdev
from typing import Any

from scripts import paper_crowd_tables as tables

from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval

SEASONS = ("2021-22", "2022-23", "2023-24", "2024-25")
BURN_IN = 2
REFIT_ARMS = ("calibrated", "crowd_calibrated")
#: The development record's per-fold columns the manuscript reads, as the runner writes them.
COLUMNS = [
    "week",
    *(f"points.{name}" for name in (*tables.COLUMNS, "template", "template_same_week")),
    *(
        f"swap.{planner}.{timing}.{cell}"
        for planner in tables.PLANNERS
        for timing in tables.TIMINGS
        for cell in ("planner_eleven_crowd_captain", "crowd_eleven_planner_captain")
    ),
    *(f"optimism.{name}.{kind}" for name in tables.COLUMNS for kind in ("per_starter", "captain")),
    "crowd_terms_changed.starters",
    "crowd_terms_changed.captain",
    "refit.calibrated.slope",
    *(f"refit.crowd_calibrated.{term}" for term in ("slope", "ownership_logit", "transfer_flow")),
    *(f"proved_at.{name}" for name in tables.FORECAST_ARMS),
]


def _interval(values: Sequence[tuple[str, float]], seed: int, candidate: str) -> list[float]:
    policy = PromotionPolicy(
        confidence_level=tables.CONFIDENCE,
        bootstrap_resamples=tables.RESAMPLES,
        moving_block_length=tables.BLOCK_LENGTH,
        deterministic_seed=seed,
    )
    lower, upper = season_aware_moving_block_interval(
        list(values), policy=policy, candidate_id=candidate
    )
    return [lower, upper]


def _summary(values: Sequence[tuple[str, float]]) -> dict[str, Any]:
    numbers = [value for _, value in values]
    seasons: dict[str, list[float]] = {}
    for season, value in values:
        seasons.setdefault(season, []).append(value)
    return {
        "weeks": len(numbers),
        "mean": fmean(numbers),
        "median": median(numbers),
        "standard_deviation": stdev(numbers),
        "positive_weeks": sum(1 for value in numbers if value > 0.0),
        "negative_weeks": sum(1 for value in numbers if value < 0.0),
        "per_season": {
            season: {"weeks": len(items), "mean": fmean(items)}
            for season, items in sorted(seasons.items())
        },
        "interval_90_by_seed": {
            seed: _interval(values, int(seed), tables.TRANSFER_CANDIDATE) for seed in tables.SEEDS
        },
        "detectable_effect_at_rule_level": 2.5,
    }


#: Each squad's points sit at a fixed offset from the base planner's, a point of noise apart,
#: so every interval of the tables lies clearly on one side of zero at every seed and the
#: derived gains are positive, as the manuscript's directional sentences require of a record.
OFFSETS = {
    "base": 0.0,
    "calibrated": 2.0,
    "crowd_calibrated": 5.0,
    "ridge_control": -9.0,
    "form_window_control": -16.0,
    "template": -5.0,
    "template_same_week": -2.0,
}


def _value(column: str, generator: random.Random) -> object:
    if column == "refit.crowd_calibrated.ownership_logit":
        return round(generator.uniform(0.1, 4.0), 6)
    if column.startswith(("optimism.", "refit.")):
        return round(generator.uniform(-2.0, 4.0), 6)
    if column == "crowd_terms_changed.captain":
        return generator.random() < 0.3
    if column.startswith("proved_at."):
        return "deterministic_5"
    return generator.randint(0, 3)


def _rows(generator: random.Random) -> list[list[object]]:
    rows: list[list[object]] = []
    for season in SEASONS:
        for gameweek in range(1, 7):
            burn_in = len(rows) < BURN_IN
            base = float(generator.randint(40, 60))
            points = {
                name: None
                if name in REFIT_ARMS and burn_in
                else base + offset + generator.randint(-1, 1)
                for name, offset in OFFSETS.items()
            }
            values: dict[str, object] = {"week": f"{season}-gw{gameweek:02d}"}
            values.update({f"points.{name}": value for name, value in points.items()})
            for planner in tables.PLANNERS:
                for timing in tables.TIMINGS:
                    own, crowd = points[planner], points[tables.TEMPLATES[timing]]
                    assert own is not None and crowd is not None
                    stem = f"swap.{planner}.{timing}"
                    values[f"{stem}.planner_eleven_crowd_captain"] = (
                        own + 1 + generator.randint(-1, 1)
                    )
                    values[f"{stem}.crowd_eleven_planner_captain"] = (
                        crowd - 1 + generator.randint(-1, 1)
                    )
            for column in COLUMNS[1:]:
                if column not in values:
                    refit = column.split(".")[1] in REFIT_ARMS or column.startswith("crowd_terms")
                    values[column] = None if refit and burn_in else _value(column, generator)
            rows.append([values[column] for column in COLUMNS])
    rows[-1][COLUMNS.index("proved_at.crowd_calibrated")] = "unproved"
    return rows


def _development(rows: list[list[object]]) -> dict[str, Any]:
    folds = [
        tables.Fold(
            week=str(row[0]), season=str(row[0])[:7], values=dict(zip(COLUMNS, row, strict=True))
        )
        for row in rows
    ]
    summaries = {
        (first, second): _summary(tables.contrast_values(folds, first, second))
        for first, second, _, _ in tables.CONTRASTS
    }
    primary = ("crowd_calibrated", "calibrated")
    return {
        "result": {
            "identity": {
                "holding_change_correlation": dict(
                    zip(SEASONS, (0.91, 0.95, 0.93, 0.94), strict=True)
                )
            },
            "solver": {"solves": 120, "proved": 119, "longest_solve_seconds": 12.25},
            "reading": {
                "primary": {
                    "summary": summaries[primary],
                    "summary_proved_weeks": _summary(
                        tables.contrast_values(tables.proved_folds(folds), *primary)
                    ),
                    "registered_reading": {"reading": "crowd_adds_at_least_delta", "reason": None},
                },
                "secondary": {
                    f"{first}_minus_{second}": summary
                    for (first, second), summary in summaries.items()
                    if (first, second) != primary
                },
            },
            "selection_optimism": {
                name: {
                    "folds": len(tables.optimism_values(folds, name, "per_starter")),
                    "per_starter": fmean(tables.optimism_values(folds, name, "per_starter")),
                    "captain": fmean(tables.optimism_values(folds, name, "captain")),
                }
                for name in tables.COLUMNS
            },
            "swap": {
                planner: {
                    timing: {
                        part: _summary(tables.swap_values(folds, planner, timing, part))
                        for part in tables.PARTS
                    }
                    for timing in tables.TIMINGS
                }
                for planner in tables.PLANNERS
            },
            "folds": {"columns": COLUMNS, "rows": rows},
        }
    }


def _dry_weeks(count: int) -> list[dict[str, Any]]:
    return [
        {
            "provenance": {"hours_before_deadline": 6.4 + 21.5 * (index % 2)},
            "changes": {
                "crowd_calibrated_vs_calibrated": {
                    "starters_changed": index % 3,
                    "captain_changed": index % 4 == 0,
                }
            },
            "null_variance_primary": 60.0 + 10.0 * (index % 5),
        }
        for index in range(count)
    ]


def _dry_summary(weeks: list[dict[str, Any]]) -> dict[str, Any]:
    changes = [week["changes"]["crowd_calibrated_vs_calibrated"] for week in weeks]
    spread = math.sqrt(fmean(week["null_variance_primary"] for week in weeks))
    normal = NormalDist()
    critical = normal.inv_cdf(0.95)
    return {
        "target_weeks": len(weeks),
        "weeks_with_a_changed_starter": sum(1 for c in changes if c["starters_changed"] > 0),
        "weeks_with_a_changed_captain": sum(1 for c in changes if c["captain_changed"]),
        "mean_starters_changed": fmean(c["starters_changed"] for c in changes),
        "null_spread_points": spread,
        "scored_weeks_planned": 24,
        "power_of_less_than_delta_if_no_gain": normal.cdf(
            1.5 / (spread / math.sqrt(24)) - critical
        ),
        "weeks_for_80_percent_power": math.ceil(
            ((critical + normal.inv_cdf(0.8)) * spread / 1.5) ** 2
        ),
    }


def _dry_run() -> dict[str, Any]:
    season, development = _dry_weeks(8), _dry_weeks(22)
    return {
        "result": {
            "season": {"summary": _dry_summary(season), "weeks": season},
            "development": {"summary": _dry_summary(development), "weeks": development},
        }
    }


def _two_by_two(development: dict[str, Any]) -> dict[str, Any]:
    """The earlier run's summaries, and a fold table whose squads score what the development
    record's do in every gameweek but the first, where the component planner's differs."""

    estimand = {"mean": -1.0, "interval_90_by_seed": {"0": [-2.0, 0.5]}}
    table = development["result"]["folds"]
    columns = [
        "fold_id",
        *(f"scores.{arm}.{timing}.{cell}" for _, arm, timing, cell, _ in tables.CROSS_RUN),
    ]
    rows = []
    for row in table["rows"]:
        values = dict(zip(table["columns"], row, strict=True))
        rows.append([values["week"], *(values[f"points.{name}"] for name, *_ in tables.CROSS_RUN)])
    rows[0][1] += 2.0
    return {
        "arms": {
            arm: {
                "estimands": {
                    timing: dict.fromkeys(tables.PARTS, estimand) for timing in tables.TIMINGS
                },
                "solver": {
                    "first_step": "default_wall_clock",
                    "first_step_status_counts": {"OPTIMAL": 20, "FEASIBLE": 4},
                    "proved_at_step_counts": {"default_wall_clock": 20, "deterministic_5": 4},
                    "proved_folds": 24,
                    "final_status_counts": {"OPTIMAL": 24},
                    "unproved_folds": [],
                },
            }
            for arm in ("component", "form_window_control")
        },
        "fold_table": {"columns": columns, "rows": rows},
    }


def _write(path: Path, document: object) -> str:
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)


PROTOCOL = (
    "# A protocol\n\n## Publication receipt\n\nFirst push at **2026-12-08 12:30:00 UTC**; the "
    "declaration's SHA-256 is\n`" + "ab" * 32 + "`.\n"
)


def _write_text(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


def _arguments(tmp_path: Path, development: dict[str, Any]) -> list[str]:
    return [
        "--development",
        _write(tmp_path / "development.json", development),
        "--dry-run",
        _write(tmp_path / "dry.json", _dry_run()),
        "--two-by-two",
        _write(tmp_path / "two_by_two.json", _two_by_two(development)),
        "--protocol",
        _write_text(tmp_path / "protocol.md", PROTOCOL),
        "--output-dir",
        str(tmp_path / "out"),
    ]


def test_the_standard_library_interval_is_the_repository_interval() -> None:
    generator = random.Random(11)
    values = [(season, generator.uniform(-6.0, 6.0)) for season in SEASONS for _ in range(9)]
    for seed in (0, 1, 2):
        for candidate in (tables.TRANSFER_CANDIDATE, tables.TWO_BY_TWO_CANDIDATE):
            assert tables.block_interval(values, seed=seed, candidate=candidate) == _interval(
                values, seed, candidate
            )


def test_every_number_is_recomputed_and_traced(tmp_path: Path) -> None:
    assert tables.main(_arguments(tmp_path, _development(_rows(random.Random(5))))) == 0

    output = tmp_path / "out"
    checks = (output / "checks.txt").read_text(encoding="utf-8").splitlines()
    count = len(checks) - 1
    assert checks[0] == f"{count} of {count} checks pass"
    macros = (output / "numbers.tex").read_text(encoding="utf-8")
    assert "\\newcommand{\\devPrimaryMean}" in macros
    assert "\\newcommand{\\corrMin}{0.91}" in macros
    assert "\\newcommand{\\seasonHoursMax}{28}" in macros
    folds = len(SEASONS) * 6
    assert f"\\newcommand{{\\crossFolds}}{{{folds}}}" in macros
    assert f"\\newcommand{{\\crossBaseAgree}}{{{folds - 1}}}" in macros
    assert f"\\newcommand{{\\crossFormAgree}}{{{folds}}}" in macros
    assert "\\newcommand{\\crossBaseDifferProved}{1}" in macros
    scored = folds - BURN_IN
    assert f"\\newcommand{{\\devProvedWeeks}}{{{scored - 1}}}" in macros
    assert "\\newcommand{\\devSeasons}{4}" in macros
    assert "\\newcommand{\\devSeedShift}" in macros
    assert "\\newcommand{\\pubTime}{8 December 2026 at 12:30 UTC}" in macros
    assert "\\newcommand{\\pubLeadHours}{97}" in macros
    assert "\\newcommand{\\drySAtLeastAbove}" in macros
    assert "\\newcommand{\\tbtLadderProved}{4}" in macros
    assert "\\newcommand{\\devPrimaryReading}{" in macros
    for name in ("devCaptainMaxAbs", "devCaptainBound", "devCompOverRidge", "devTimingGain"):
        assert f"\\newcommand{{\\{name}}}{{" in macros
    assert "crowd\\_adds" not in macros
    assert "\\newcommand{\\devPrimaryReading}{at least the margin}" in macros
    assert f"\\newcommand{{\\crossAgreeText}}{{{folds - 1} or more of the {folds}}}" in macros
    provenance = (output / "provenance.csv").read_text(encoding="utf-8").splitlines()
    assert provenance[0] == "output,record,record_sha256_lf,pointer"
    assert all(len(line.split(",")[2]) == 64 for line in provenance[1:])
    for name in ("table1.tex", "table2.tex", "table3.tex", "figure1.csv", "figure2.csv"):
        assert (output / name).stat().st_size > 0


def test_a_record_that_does_not_reproduce_its_summary_is_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    development["result"]["swap"]["base"]["lagged"]["total"]["mean"] += 0.25

    assert tables.main(_arguments(tmp_path, development)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  development swap base lagged total: mean" in checks
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["checks.txt"]

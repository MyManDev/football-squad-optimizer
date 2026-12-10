"""The crowd manuscript's numbers are recomputed from its records before any is written.

The tables runner is standard library only, so its bootstrap must reproduce the repository's
interval draw for draw. These tests build a small development record the way the study's own
code would, with the repository's swap split and contrast summary, require every
recomputation of the runner to agree with it, and require an edited record to be refused.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import NormalDist, fmean
from typing import Any

import pytest
from scripts import paper_crowd_tables as tables

from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.experiments import crowd_transfer

#: The deposited checksum, read before any test patches it.
DEPOSITED_PROTOCOL_SHA = tables.REGISTERED_PROTOCOL_SHA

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
#: Each planner's selection optimism per starter and for the captain, drawn uniformly from
#: these ranges: the component's centred on zero, the ridge's a little above it and the form
#: window's far above it, as the manuscript's directional sentences require of a record.
OPTIMISM_RANGES = {
    "base": ((-0.3, 0.3), (-1.0, 1.0)),
    "ridge_control": ((0.2, 0.4), (-1.0, 1.0)),
    "form_window_control": ((3.0, 3.5), (4.0, 5.0)),
    "calibrated": ((-2.0, 4.0), (-2.0, 4.0)),
    "crowd_calibrated": ((-2.0, 4.0), (-2.0, 4.0)),
}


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


#: Each squad's points sit at a fixed offset from the base planner's, a point of noise apart,
#: so every contrast between two planners or two forecasts lies clearly on one side of zero at
#: every seed and the derived gains are positive, as the manuscript's directional sentences
#: require of a record.
OFFSETS = {
    "base": 0.0,
    "calibrated": 2.0,
    "crowd_calibrated": 5.0,
    "ridge_control": -7.5,
    "form_window_control": -11.5,
    "template": -9.0,
    "template_same_week": -5.0,
}
#: A swing the two crowd squads share in each season's six gameweeks. It adds up to zero over
#: a season, and also under the moving-block bootstrap's weights on a season's gameweeks, so it
#: moves no mean and cancels from the timing gain, but it widens each interval of the crowd's
#: squad minus a planner's evenly on both sides: the gaps the manuscript calls level then cover
#: zero at every seed, while the crowd's squad stays clearly behind the component planner and,
#: with the same round's holdings, clearly ahead of the form-window planner.
TEMPLATE_SWING = tuple(25.0 * step for step in (1, 0, -1, 1, 0, -1))


def _value(column: str, generator: random.Random) -> object:
    if column.startswith("optimism."):
        _, name, kind = column.split(".")
        low, high = OPTIMISM_RANGES[name][0 if kind == "per_starter" else 1]
        return round(generator.uniform(low, high), 6)
    if column == "refit.crowd_calibrated.ownership_logit":
        return round(generator.uniform(0.1, 4.0), 6)
    if column == "refit.calibrated.slope":
        return round(generator.uniform(0.9, 1.1), 6)
    if column == "refit.crowd_calibrated.slope":
        return round(generator.uniform(0.7, 0.85), 6)
    if column.startswith("refit."):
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
            swing = TEMPLATE_SWING[gameweek - 1]
            points = {
                name: None
                if name in REFIT_ARMS and burn_in
                else base
                + offset
                + generator.randint(-1, 1)
                + (swing if name in tables.TEMPLATES.values() else 0.0)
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


def _row_values(rows: Sequence[Sequence[object]]) -> list[dict[str, Any]]:
    return [dict(zip(COLUMNS, row, strict=True)) for row in rows]


def _difference(
    rows: Sequence[Mapping[str, Any]], first: str, second: str
) -> list[tuple[str, float]]:
    """A transfer-test contrast by hand: the gameweeks after the burn-in, first minus second."""

    return [
        (str(row["week"])[:7], float(row[f"points.{first}"]) - float(row[f"points.{second}"]))
        for row in rows
        if row["points.calibrated"] is not None
    ]


def _swap(
    rows: Sequence[Mapping[str, Any]], planner: str, timing: str
) -> dict[str, list[tuple[str, float]]]:
    """The swap's parts gameweek by gameweek, split by the study's own function."""

    parts: dict[str, list[tuple[str, float]]] = {part: [] for part in tables.PARTS}
    stem = f"swap.{planner}.{timing}"
    for row in rows:
        split = crowd_transfer.swap_parts(
            [
                row[f"points.{planner}"],
                row[f"{stem}.planner_eleven_crowd_captain"],
                row[f"{stem}.crowd_eleven_planner_captain"],
                row[f"points.{tables.TEMPLATES[timing]}"],
            ]
        )
        for part in tables.PARTS:
            parts[part].append((str(row["week"])[:7], split[part]))
    return parts


def _optimism(rows: Sequence[Mapping[str, Any]], name: str) -> dict[str, Any]:
    starters = [
        float(row[f"optimism.{name}.per_starter"])
        for row in rows
        if row[f"optimism.{name}.per_starter"] is not None
    ]
    captains = [
        float(row[f"optimism.{name}.captain"])
        for row in rows
        if row[f"optimism.{name}.captain"] is not None
    ]
    return {"folds": len(starters), "per_starter": fmean(starters), "captain": fmean(captains)}


def _development(rows: list[list[object]]) -> dict[str, Any]:
    values = _row_values(rows)
    summaries = {
        (first, second): crowd_transfer.summarize_contrast(_difference(values, first, second))
        for first, second, _, _ in tables.CONTRASTS
    }
    proved = [
        row
        for row in values
        if all(row[f"proved_at.{name}"] != "unproved" for name in tables.FORECAST_ARMS)
    ]
    primary = ("crowd_calibrated", "calibrated")
    return {
        "result": {
            "identity": {
                "holding_change_correlation": dict(
                    zip(SEASONS, (0.91, 0.95, 0.93, 0.94), strict=True)
                ),
                **COMPONENT_IDENTITY,
            },
            "solver": {"solves": 120, "proved": 119, "longest_solve_seconds": 12.25},
            "reading": {
                "primary": {
                    "summary": summaries[primary],
                    "summary_proved_weeks": crowd_transfer.summarize_contrast(
                        _difference(proved, *primary)
                    ),
                    "registered_reading": {"reading": "crowd_adds_at_least_delta", "reason": None},
                },
                "secondary": {
                    f"{first}_minus_{second}": summary
                    for (first, second), summary in summaries.items()
                    if (first, second) != primary
                },
            },
            "selection_optimism": {name: _optimism(values, name) for name in tables.COLUMNS},
            "swap": {
                planner: {
                    timing: {
                        part: crowd_transfer.summarize_contrast(series)
                        for part, series in _swap(values, planner, timing).items()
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
    """The earlier run's solver facts, and a fold table whose squads score what the development
    record's do in every gameweek but the first, where the component planner's differs."""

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
    clock = "default_wall_clock"
    return {
        "solver": {
            "first_step": {
                "applies_to": "both arms and the ownership template",
                "label": clock,
                "solver_deterministic_time_limit": None,
                "solver_time_limit_seconds": 10.0,
            }
        },
        "arms": {
            "component": {
                "solver": {
                    "first_step": clock,
                    "proved_at_step_counts": {clock: 20, "deterministic_5": 4},
                    "unproved_folds": [],
                }
            },
            "form_window_control": {
                "solver": {
                    "first_step": clock,
                    "proved_at_step_counts": {clock: 24},
                    "unproved_folds": [],
                }
            },
        },
        "fold_table": {"columns": columns, "rows": rows},
    }


def _write(path: Path, document: object) -> str:
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)


PROTOCOL = (
    "# A protocol\n\n## Publication receipt\n\nFirst push at **2026-12-08 12:30:00 UTC**; the "
    "declaration's SHA-256 is\n`" + "ab" * 32 + "`.\n\n## Amendment 1, 8 December 2026\n\n"
    "A table of void weeks, with `" + "cd" * 32 + "` for the runner.\n\n"
    "### Receipt of Amendment 1\n\nPushed at **2026-12-08 15:30:00 UTC**; the amended "
    "declaration's SHA-256 is\n`" + "ef" * 32 + "`.\n\n## Amendment 2, 8 December 2026\n\n"
    "Two stops restored, with `" + "12" * 32 + "` for the runner.\n\n"
    "### Receipt of Amendment 2\n\nPushed at **2026-12-08 18:30:00 UTC**; the declaration's "
    "SHA-256 is\n`" + "34" * 32 + "`.\n\n## Amendment 3, 10 December 2026\n\n"
    "Stops on missing files, with `" + "56" * 32 + "` for the runner.\n\n"
    "### Receipt of Amendment 3\n\nPushed at **2026-12-10 08:30:00 UTC**; the declaration's "
    "SHA-256 is\n`" + "78" * 32 + "`.\n\n## Amendment 4, 10 December 2026\n\n"
    "A lost file stops the run; no code changes.\n\n"
    "### Receipt of Amendment 4\n\nPushed at **2026-12-10 09:40:00 UTC**; the declaration's "
    "SHA-256 is\n`" + "9a" * 32 + "`.\n"
)


@pytest.fixture(autouse=True)
def _registered_protocol(monkeypatch: pytest.MonkeyPatch) -> None:
    """The test protocol stands in for the registered declaration."""
    registered = hashlib.sha256(PROTOCOL.encode("utf-8")).hexdigest()
    monkeypatch.setattr(tables, "REGISTERED_PROTOCOL_SHA", registered)


#: The frozen component forecast's identity, as the development record and its own evaluation
#: record both state it.
COMPONENT_IDENTITY = {
    "component_table_sha256": "1" * 64,
    "component_roster_sha256": "2" * 64,
    "component_manifest_sha256": "3" * 64,
    "component_model_version": "a_component_model_v1",
}
COMPONENT_EVALUATION = {
    "generated_at_utc": "2026-09-04T05:36:44+00:00",
    "source": {
        "table_sha256": "1" * 64,
        "roster_sha256": "2" * 64,
        "manifest_sha256": "3" * 64,
        "model_version": "a_component_model_v1",
    },
    "player_metrics": {
        "overall": {
            "population_rows": 1000,
            "missing_appearance_prediction_rows": 13,
            "missing_minutes_prediction_rows": 13,
            "missing_points_prediction_rows": 13,
            "points": {"observations": 987, "mean_error": -0.003},
        }
    },
}
#: Rows by position of the benchmark of the form-window and ridge forecasts, which add up to
#: the component evaluation's player-gameweeks, and each forecast's mean error by position.
BENCHMARK_POSITIONS = (("GK", 100), ("DEF", 300), ("MID", 450), ("FWD", 150))
BENCHMARK_ERRORS = {
    "baseline": (0.01, 0.008, -0.002, 0.012),
    "learned": (0.04, 0.03, -0.01, -0.01),
}


def _learned_benchmark(development: Mapping[str, Any]) -> dict[str, Any]:
    """The benchmark that first compared the form-window and ridge forecasts, on the
    development record's gameweeks, with each forecast's mean error by position."""

    rows = sum(count for _, count in BENCHMARK_POSITIONS)
    metrics: dict[str, Any] = {}
    for key, errors in BENCHMARK_ERRORS.items():
        by_position = [
            {"position": position, "observations": count, "mean_error": error}
            for (position, count), error in zip(BENCHMARK_POSITIONS, errors, strict=True)
        ]
        metrics[key] = {
            "observations": rows,
            "mean_error": sum(item["mean_error"] * item["observations"] for item in by_position)
            / rows,
            "by_position": by_position,
        }
    return {
        "folds": [{"fold_id": row[0]} for row in development["result"]["folds"]["rows"]],
        "prediction_metrics": metrics,
    }


def _write_text(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


def _arguments(
    tmp_path: Path,
    development: dict[str, Any],
    evaluation: Mapping[str, Any] = COMPONENT_EVALUATION,
    *,
    benchmark: Mapping[str, Any] | None = None,
    protocol: str = PROTOCOL,
) -> list[str]:
    return [
        "--development",
        _write(tmp_path / "development.json", development),
        "--dry-run",
        _write(tmp_path / "dry.json", _dry_run()),
        "--two-by-two",
        _write(tmp_path / "two_by_two.json", _two_by_two(development)),
        "--protocol",
        _write_text(tmp_path / "protocol.md", protocol),
        "--component-evaluation",
        _write(tmp_path / "component_evaluation.json", evaluation),
        "--learned-benchmark",
        _write(
            tmp_path / "learned_benchmark.json",
            _learned_benchmark(development) if benchmark is None else benchmark,
        ),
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


def test_circular_blocks_weigh_every_gameweek_alike() -> None:
    weights = tables.moving_block_weights(24)
    assert weights[0] == weights[-1] == pytest.approx(6 / 21)
    assert weights[12] == pytest.approx(24 / 21)
    assert sum(weights) == pytest.approx(24.0)
    # All of a season's points in its first gameweek: a mean of one a gameweek. Moving blocks
    # rarely draw that gameweek twice, circular blocks often do.
    values = [("2026-27", 24.0 if week == 0 else 0.0) for week in range(24)]
    candidate = tables.TRANSFER_CANDIDATE
    moving = tables.block_interval(values, seed=0, candidate=candidate)
    circular = tables.circular_block_interval(values, seed=0, candidate=candidate)
    assert moving[1] <= 1.0 < circular[1]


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
    assert "\\newcommand{\\pubSha}{" + "ab" * 32 + "}" in macros
    assert "\\newcommand{\\amendOneTime}{8 December 2026 at 15:30 UTC}" in macros
    assert "\\newcommand{\\amendOneLeadHours}{94}" in macros
    assert "\\newcommand{\\amendTwoTime}{8 December 2026 at 18:30 UTC}" in macros
    assert "\\newcommand{\\amendTwoLeadHours}{91}" in macros
    assert "\\newcommand{\\amendThreeTime}{10 December 2026 at 08:30 UTC}" in macros
    assert "\\newcommand{\\amendThreeLeadHours}{53}" in macros
    assert "\\newcommand{\\amendFourTime}{10 December 2026 at 09:40 UTC}" in macros
    assert "\\newcommand{\\amendFourLeadHours}{52}" in macros
    # Only the first publication's checksum is quoted from a receipt; the registered one is
    # the checksum of the declaration file itself, with LF line endings.
    registered = hashlib.sha256(PROTOCOL.encode("utf-8")).hexdigest()
    assert "\\newcommand{\\protocolSha}{" + registered + "}" in macros
    assert "ef" * 32 not in macros and "34" * 32 not in macros
    assert "\\newcommand{\\biasForm}{$+$0.0043}" in macros
    assert "\\newcommand{\\biasRidge}{$+$0.0070}" in macros
    assert "\\newcommand{\\biasComp}{$-$0.0030}" in macros
    assert "\\newcommand{\\compCoveredRows}{987}" in macros
    assert "\\newcommand{\\biasBound}{0.01}" in macros
    assert "\\newcommand{\\biasSquadBound}{0.09}" in macros
    assert "\\newcommand{\\drySAtLeastAbove}" in macros
    assert "\\newcommand{\\tbtClockSeconds}{10}" in macros
    assert "\\newcommand{\\devPrimaryReading}{" in macros
    for name in (
        "devCaptainMaxAbs",
        "devCaptainBound",
        "devCompOverRidge",
        "devCompOverRidgeLow",
        "devTimingGain",
        "devTimingGainHigh",
        "optBaseSquad",
        "optRidgeOverBaseSquadLow",
        "devPrimaryBlockSe",
        "devPrimaryAtLeastNeeds",
        "devPrimaryAtLeastNeedsBlock",
        "gammaOwnLast",
        "slopeCrowdCalLast",
        "circularSentence",
        "optRidgeSquadCircularSeedsCoverZero",
        "optRidgeSquadResampleMean",
        "optRidgeSquadEdgeMean",
        "optRidgeSquadMiddleMean",
        "figOneXmax",
        "drySSeasonsForPower",
    ):
        assert f"\\newcommand{{\\{name}}}{{" in macros
    assert "\\newcommand{\\compRows}{1,000}" in macros
    assert "\\newcommand{\\compFallbackRows}{13}" in macros
    assert "\\newcommand{\\compFallbackPercent}{1.3}" in macros
    assert "\\newcommand{\\compEvaluatedOn}{4 September 2026}" in macros
    assert "\\newcommand{\\blockEdgeWeight}{0.29}" in macros
    assert "\\newcommand{\\blockMiddleWeight}{1.14}" in macros
    assert "crowd\\_adds" not in macros
    assert "\\newcommand{\\devPrimaryReading}{at least the margin}" in macros
    assert f"\\newcommand{{\\crossAgreeText}}{{{folds - 1} or more of the {folds}}}" in macros
    provenance = (output / "provenance.csv").read_text(encoding="utf-8").splitlines()
    assert provenance[0] == "output,record,record_sha256_lf,pointer"
    assert all(len(line.split(",")[2]) == 64 for line in provenance[1:])
    written = sorted(path.name for path in output.iterdir())
    assert written == sorted(
        [
            "checks.txt",
            "figure1.csv",
            "numbers.tex",
            "provenance.csv",
            *(f"table{index}.tex" for index in ("1", "2", "3", "S1", "S2", "S3", "S4", "S5")),
        ]
    )
    for name in written:
        assert (output / name).stat().st_size > 0
    labels = ["Component", "Ridge", "Form window", r"\addlinespace", "Ridge $-$ component"]
    for table in ("table2.tex", "tableS4.tex"):
        lines = (output / table).read_text(encoding="utf-8").splitlines()
        assert [line.split(" & ")[0] for line in lines] == labels
    seeds = (output / "tableS2.tex").read_text(encoding="utf-8").splitlines()
    assert seeds[0].startswith("Crowd $-$ component, previous, total & ")


def test_the_squad_scale_counts_the_captain_twice(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    assert tables.main(_arguments(tmp_path, development)) == 0
    values = _row_values(development["result"]["folds"]["rows"])
    squad = fmean(
        11 * float(row["optimism.form_window_control.per_starter"])
        + float(row["optimism.form_window_control.captain"])
        for row in values
    )
    macros = (tmp_path / "out" / "numbers.tex").read_text(encoding="utf-8")
    assert f"\\newcommand{{\\optFormSquad}}{{{tables.signed(squad)}}}" in macros


def test_an_evaluation_of_another_component_table_is_refused(tmp_path: Path) -> None:
    other = json.loads(json.dumps(COMPONENT_EVALUATION))
    other["source"]["table_sha256"] = "9" * 64

    development = _development(_rows(random.Random(5)))
    assert tables.main(_arguments(tmp_path, development, other)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  the component evaluation read the development record's table_sha256" in checks


def test_a_benchmark_of_other_gameweeks_is_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    benchmark = _learned_benchmark(development)
    benchmark["folds"][0]["fold_id"] = "2020-21-gw02"

    assert tables.main(_arguments(tmp_path, development, benchmark=benchmark)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  the benchmark of the form-window and ridge forecasts decided" in checks


def test_a_protocol_without_the_second_amendment_receipt_is_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    protocol = PROTOCOL.partition("### Receipt of Amendment 2")[0]

    assert tables.main(_arguments(tmp_path, development, protocol=protocol)) == 1
    assert not (tmp_path / "out" / "numbers.tex").exists()


def test_receipts_out_of_order_are_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    protocol = PROTOCOL.replace("2026-12-08 18:30:00 UTC", "2026-12-08 14:30:00 UTC")

    assert tables.main(_arguments(tmp_path, development, protocol=protocol)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  the receipts' push times follow one another" in checks


def test_a_gap_on_another_side_than_the_text_states_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The form-window planner five points lower: the crowd's squad then leads it with the
    # previous round's holdings too, where the manuscript calls the two level.
    monkeypatch.setitem(OFFSETS, "form_window_control", OFFSETS["form_window_control"] - 5.0)
    development = _development(_rows(random.Random(5)))

    assert tables.main(_arguments(tmp_path, development)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  with the previous round's holdings the crowd's squad is level" in checks


def test_a_record_that_does_not_reproduce_its_summary_is_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    development["result"]["swap"]["base"]["lagged"]["total"]["mean"] += 0.25

    assert tables.main(_arguments(tmp_path, development)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  development swap base lagged total: mean" in checks
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["checks.txt"]


@pytest.mark.parametrize(
    "heading",
    ["## Amendment 5, 1 January 2027", "### Receipt of Amendment 5", "## Amendment 4a"],
)
def test_an_amendment_heading_the_paper_does_not_know_is_refused(
    tmp_path: Path, heading: str
) -> None:
    development = _development(_rows(random.Random(5)))
    protocol = PROTOCOL + f"\n{heading}\n\nA later change.\n"

    assert tables.main(_arguments(tmp_path, development, protocol=protocol)) == 1
    assert not (tmp_path / "out" / "numbers.tex").exists()


def test_a_declaration_other_than_the_registered_one_is_refused(tmp_path: Path) -> None:
    development = _development(_rows(random.Random(5)))
    protocol = PROTOCOL + "\nA sentence added after the registration.\n"

    assert tables.main(_arguments(tmp_path, development, protocol=protocol)) == 1
    checks = (tmp_path / "out" / "checks.txt").read_text(encoding="utf-8")
    assert "FAIL  the declaration read is the one registered" in checks
    assert not (tmp_path / "out" / "numbers.tex").exists()


def test_the_registered_checksum_is_the_deposited_one() -> None:
    assert DEPOSITED_PROTOCOL_SHA == (
        "247307cd2ce43f36104861ee4f912366b78004f7b20278eb33718cf93f776866"
    )

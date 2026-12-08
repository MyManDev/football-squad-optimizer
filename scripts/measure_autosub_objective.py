"""Measure picking the squad by its expected official score against the surrogate (#1393).

    python -I -B scripts/measure_autosub_objective.py --bundle <dir> --driver <dir> --out <dir>
        [--stage all|1|2] [--pilot-from <dir> | --scenarios S --formulation A|B]
        [--admission-csv <file>] [--note-commit <sha>]
    python -I -B scripts/measure_autosub_objective.py --pilot --bundle <dir> --driver <dir>
        --out <dir> [--note-commit <sha>]

The protocol is `docs/research/autosub_objective_prereg.md`; the issue's text is the spec. This
runner implements its stages in order, so that no stage can read what a later one produces:

- **Stage 1** reads the instance files, the two forecast tables (through
  `read_phase_c_component_handoff`), the surrogate's proven decisions and the bundle's driver.
  It never opens `tables/outcomes.csv.gz`. Before anything reads a target week's rows it sets
  the four target columns of that week and of every later week to missing, so the only realized
  values it ever reads are those of earlier weeks, through the residual history. Per arm and
  week it draws the optimization and evaluation scenarios, runs formulation B from the
  surrogate's squad, then formulation A hinted with the better of the two, takes the week's
  decision by the protocol's rule, solves `scenario_mean` through the driver and
  `surrogate_relineup` by B's inner step, and evaluates every decision on the evaluation draw.
  It writes `stage1_decisions_autosub.csv`, `stage1_validation_autosub.csv` and
  `stage1_manifest_autosub.json`, and never changes them afterwards.
- **Stage 2** checks those files against their digests, reads the realized outcomes, first
  reproduces the surrogate's stored realized points on every week, then scores every decision
  under the official rule and the card rule, and writes the paired series, the intervals and
  the remaining files of the protocol's output list.
- **The pilot** (`--pilot`) applies the protocol's rule for S and reads no outcome.

The driver modules (`drv_model.py`, `drv_ladder.py`, `drv_scorer.py`) come with the bundle and
are imported from `--driver` at run time only; nothing under `src/` or `tests/` imports them.
Their exact signatures are not known before the bundle arrives, so every call goes through
`Driver`, whose docstrings name each assumption and each `TODO(#1393 bundle)` to check.

Every output keeps full precision (floats as `repr`, integers exact), and the manifest holds no
time and no absolute path, so two runs into two folders give byte-identical files apart from
`timings_autosub.csv`.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib
import io
import json
import math
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, Final

import numpy as np
import pandas as pd

from squadopt.evaluation.component_handoff import (
    DEVELOPMENT_OOF_CONTRACT_VERSION,
    PhaseCComponentHandoff,
)
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.evaluation.statistics import season_aware_moving_block_interval
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff
from squadopt.prediction.integration import PredictionProvenance, prepare_optimizer_projection
from squadopt.scenarios.components import (
    ComponentScenarioInputs,
    ComponentScenarioProvenance,
    PairedResidualPool,
    paired_conditional_residuals,
    sample_component_scenarios,
)
from squadopt.scenarios.models import ScenarioConfig, ScenarioTarget, ScenarioValidationError
from squadopt.scenarios.official_score import (
    LineupDecision,
    ScenarioPool,
    expected_official_score,
    milli_points,
    official_score_total_milli,
    official_scores,
    to_frozen_decision,
)
from squadopt.scenarios.official_score_optimization import (
    DETERMINISTIC_LIMIT_TOLERANCE,
    STATUS_OPTIMAL,
    OfficialScoreDecision,
    OfficialScoreProblem,
    PoolPlayer,
    build_official_score_model,
    canonical_lineup,
    model_sha256,
    objective_int,
    relaxation_bound,
    solve_official_score,
    validate_decision,
)
from squadopt.scenarios.official_score_search import (
    CANDIDATES_PER_POSITION,
    MAX_EVALUATIONS,
    SEARCH_VERSION,
    STOP_MAX_EVALUATIONS,
    neighbourhood_search,
    surrogate_relineup,
)

# ---------------------------------------------------------------------------------------------
# The protocol's fixed values
# ---------------------------------------------------------------------------------------------

ARMS: Final = ("linear", "boosted")
OBJECTIVES: Final = ("surrogate", "autosub", "scenario_mean", "surrogate_relineup")
DECISION_SEASONS: Final = ("2021-22", "2022-23", "2023-24", "2024-25")
INSTANCE_FILES: Final = {
    "linear": "forecasts/instances/linear.csv.gz",
    "boosted": "forecasts/instances/boosted.csv.gz",
}
#: Each arm's forecast table, without its extension; the roster and manifest share the stem.
TABLE_STEMS: Final = {
    "linear": "forecasts/original/d8827053/phase_c_component_oof_development_v2_equal",
    "boosted": (
        "forecasts/original/96ac5576/phase_c_component_oof_development_v2_equal_gradient_boosting"
    ),
}
DECISIONS_FILE: Final = "tables/decisions_proven.csv"
OUTCOMES_FILE: Final = "tables/outcomes.csv.gz"
DRIVER_FILES: Final = ("drv_model.py", "drv_ladder.py", "drv_scorer.py")

TARGET_COLUMNS: Final = ("appearance_target", "start_target", "minutes_target", "points_target")
INSTANCE_COLUMNS: Final = (
    "season",
    "gameweek",
    "player_code",
    "club_code",
    "position",
    "price_budget",
    "yhat_milli",
    "bench_coef",
    "stable_rank",
    "solver_order",
    "is_fallback",
    "element_id",
    "club_name",
    "expected_points",
    "row_in_frame",
)
DIRECT_CONTROL: Final = "direct_control"
MIN_HISTORY_FOLDS: Final = 8
#: A copy of `HISTORY_BURN_IN_FOLDS` in `scripts/run_component_squad_calibration.py`. The
#: runner must start under `python -I`, where the `scripts` package is not importable, so the
#: value is restated and `tests/unit/test_measure_autosub_objective.py` holds the two equal.
HISTORY_BURN_IN_FOLDS: Final = tuple(f"2021-22-gw{gameweek:02d}" for gameweek in range(2, 11))

EVAL_SCENARIOS: Final = 10_000
EVAL_CHECK_SCENARIOS: Final = 1_000
MAX_DETERMINISTIC_TIME: Final = 300.0
MAX_TIME_IN_SECONDS: Final = 3_600.0
LINEARIZATION_LEVEL: Final = 2
PILOT_SCENARIOS: Final = (100, 250, 500, 1000)
PILOT_REPS: Final = 3
PILOT_WEEKS_PER_SEASON: Final = 3
PILOT_TOLERANCE: Final = -0.02
PILOT_PROVEN_MIN: Final = 10
POLICY: Final = PromotionPolicy(
    confidence_level=0.90, bootstrap_resamples=5000, moving_block_length=4, deterministic_seed=0
)
BLOCK_TAG: Final = "b4"

STATUS_SEARCH: Final = "SEARCH"
STATUS_NOT_RUN: Final = "NOT_RUN"
WEEK_SOLVED: Final = "solved"
WEEK_BURN_IN: Final = "burn_in"

# ---------------------------------------------------------------------------------------------
# Output files and their columns (section 5 of the issue)
# ---------------------------------------------------------------------------------------------

DECISIONS_NAME: Final = "decisions_autosub.csv"
STAGE1_DECISIONS_NAME: Final = "stage1_decisions_autosub.csv"
STAGE1_VALIDATION_NAME: Final = "stage1_validation_autosub.csv"
STAGE1_MANIFEST_NAME: Final = "stage1_manifest_autosub.json"
TIMINGS_NAME: Final = "timings_autosub.csv"
PAIRED_NAME: Final = "paired_autosub.csv"
INTERVALS_NAME: Final = "intervals_autosub.csv"
CONVERGENCE_NAME: Final = "convergence_S.csv"
VALIDATION_NAME: Final = "validation_autosub.csv"
MANIFEST_NAME: Final = "manifest_autosub.json"
PILOT_NAME: Final = "pilot_autosub.json"

DECISION_COLUMNS: Final = (
    "arm",
    "objective",
    "season",
    "gameweek",
    "week_class",
    "formulation",
    "S",
    "seed_label",
    "squad_ids",
    "starter_ids",
    "captain_id",
    "vice_id",
    "bench_gk_id",
    "bench_outfield_ids",
    "solver",
    "solver_version",
    "limit",
    "status",
    "objective_int",
    "objective_points",
    "bound_int",
    "bound_points",
    "gap_points",
    "deterministic_work",
    "cap_reached",
    "constraint_check",
    "insample_points",
    "insample_points_surrogate",
    "eval_points",
    "eval_points_surrogate",
    "eval_S",
    "realized_points",
    "realized_points_card",
    "captain_counted",
    "autosub_out_ids",
    "autosub_in_ids",
    "n_fallback_starters",
    "n_fallback_bench",
    "fallback_captain",
    "fallback_vice",
    "differs_from_surrogate",
    "flags",
)
#: The fields stage 2 fills; stage 1 leaves them empty.
REALIZED_COLUMNS: Final = (
    "realized_points",
    "realized_points_card",
    "captain_counted",
    "autosub_out_ids",
    "autosub_in_ids",
)
#: The solver fields a surrogate row copies from `decisions_proven.csv` when it has them.
#: TODO(#1393 bundle): the issue names only `status` and `objective_int` among these; check
#: which others the file carries under these names (a field it lacks stays empty, as the issue
#: says), and that its `objective_int` is the surrogate's objective, not the official score.
SURROGATE_SOLVER_FIELDS: Final = (
    "solver",
    "solver_version",
    "limit",
    "status",
    "objective_int",
    "bound_int",
    "deterministic_work",
    "cap_reached",
    "constraint_check",
)
TIMING_COLUMNS: Final = ("arm", "objective", "season", "gameweek", "step", "seconds")
PAIRED_COLUMNS: Final = (
    "identifier",
    "comparison",
    "series",
    "rule",
    "population",
    "season",
    "gameweek",
    "value_a",
    "value_b",
    "difference",
)
INTERVAL_COLUMNS: Final = (
    "identifier",
    "comparison",
    "series",
    "rule",
    "population",
    "primary",
    "n_weeks",
    "mean",
    "lower",
    "upper",
    "level",
    "resamples",
    "block",
    "reading",
)
CONVERGENCE_COLUMNS: Final = (
    "arm",
    "season",
    "gameweek",
    "formulation",
    "S",
    "rep",
    "status",
    "objective_points",
    "insample_points",
    "eval_points",
    "eval_minus_ref",
    "deterministic_work",
)
VALIDATION_COLUMNS: Final = ("check", "cases", "passed", "failed", "detail")

RULES: Final = ("official", "card")
POPULATION_ALL: Final = "all147"
POPULATION_ELIGIBLE: Final = "eligible"


@dataclass(frozen=True)
class Series:
    """One paired series: ``a`` minus ``b`` per week, or the difference of two series."""

    name: str
    a: tuple[str, str] | None = None
    b: tuple[str, str] | None = None
    of: tuple[str, str] | None = None


@dataclass(frozen=True)
class Comparison:
    name: str
    series: tuple[Series, ...]


COMPARISONS: Final = (
    *(
        Comparison(
            f"{arm}_autosub_vs_surrogate",
            (Series("autosub_minus_surrogate", (arm, "autosub"), (arm, "surrogate")),),
        )
        for arm in ("linear", "boosted")
    ),
    Comparison(
        "boosted_vs_linear",
        (
            Series("boosted_minus_linear_autosub", ("boosted", "autosub"), ("linear", "autosub")),
            Series(
                "boosted_minus_linear_surrogate", ("boosted", "surrogate"), ("linear", "surrogate")
            ),
            Series(
                "autosub_minus_surrogate",
                of=("boosted_minus_linear_autosub", "boosted_minus_linear_surrogate"),
            ),
        ),
    ),
    *(
        Comparison(
            f"{arm}_autosub_vs_scenario_mean",
            (Series("autosub_minus_scenario_mean", (arm, "autosub"), (arm, "scenario_mean")),),
        )
        for arm in ("linear", "boosted")
    ),
    *(
        Comparison(
            f"{arm}_scenario_mean_vs_surrogate",
            (Series("scenario_mean_minus_surrogate", (arm, "scenario_mean"), (arm, "surrogate")),),
        )
        for arm in ("linear", "boosted")
    ),
    *(
        Comparison(
            f"{arm}_autosub_vs_relineup",
            (Series("autosub_minus_relineup", (arm, "autosub"), (arm, "surrogate_relineup")),),
        )
        for arm in ("linear", "boosted")
    ),
)
#: The two primary readings fixed by the design note: (identifier, series, rule, population).
PRIMARY: Final = (
    (
        "autosub|boosted_autosub_vs_surrogate_eligible|b4",
        "autosub_minus_surrogate",
        "official",
        POPULATION_ELIGIBLE,
    ),
    ("autosub|boosted_vs_linear|b4", "autosub_minus_surrogate", "official", POPULATION_ALL),
)


class AutosubRefusal(RuntimeError):
    """A condition the issue says to stop at and ask the owner about."""


# ---------------------------------------------------------------------------------------------
# Settings, labels and seeds
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """Every value that shapes a run. The command line uses the protocol's values.

    Tests build smaller settings (few scenarios, short limits) to run the stages end to end on
    a tiny bundle; the manifest records whatever was used, so a run cannot pass for another.
    """

    scenarios: int
    formulation: str
    eval_scenarios: int = EVAL_SCENARIOS
    eval_check_scenarios: int = EVAL_CHECK_SCENARIOS
    max_deterministic_time: float = MAX_DETERMINISTIC_TIME
    max_time_in_seconds: float = MAX_TIME_IN_SECONDS
    relaxation_deterministic_time: float = MAX_DETERMINISTIC_TIME
    linearization_level: int = LINEARIZATION_LEVEL
    max_evaluations: int = MAX_EVALUATIONS
    candidates_per_position: int = CANDIDATES_PER_POSITION
    min_history_folds: int = MIN_HISTORY_FOLDS
    expected_burn_in: tuple[str, ...] = HISTORY_BURN_IN_FOLDS
    pilot_scenarios: tuple[int, ...] = PILOT_SCENARIOS
    pilot_reps: int = PILOT_REPS
    pilot_weeks_per_season: int = PILOT_WEEKS_PER_SEASON
    pilot_proven_min: int = PILOT_PROVEN_MIN
    policy: PromotionPolicy = POLICY
    note_commit: str = "unmerged"

    def __post_init__(self) -> None:
        if self.formulation not in ("A", "B"):
            raise ValueError("formulation must be A or B.")
        if self.scenarios < 1 or self.eval_scenarios < 1:
            raise ValueError("Scenario counts must be positive.")

    def record(self) -> dict[str, object]:
        """The settings as JSON values, for the manifest."""

        return {
            "S": self.scenarios,
            "formulation": self.formulation,
            "eval_S": self.eval_scenarios,
            "eval_check_scenarios": self.eval_check_scenarios,
            "max_deterministic_time": self.max_deterministic_time,
            "max_time_in_seconds": self.max_time_in_seconds,
            "relaxation_deterministic_time": self.relaxation_deterministic_time,
            "linearization_level": self.linearization_level,
            "num_search_workers": 1,
            "random_seed": 0,
            "max_evaluations": self.max_evaluations,
            "candidates_per_position": self.candidates_per_position,
            "min_history_folds": self.min_history_folds,
            "expected_burn_in": list(self.expected_burn_in),
            "pilot_scenarios": list(self.pilot_scenarios),
            "pilot_reps": self.pilot_reps,
            "pilot_weeks_per_season": self.pilot_weeks_per_season,
            "pilot_proven_min": self.pilot_proven_min,
            "pilot_tolerance": PILOT_TOLERANCE,
            "policy": {
                "confidence_level": self.policy.confidence_level,
                "bootstrap_resamples": self.policy.bootstrap_resamples,
                "moving_block_length": self.policy.moving_block_length,
                "deterministic_seed": self.policy.deterministic_seed,
            },
        }


def label_seed(label: str) -> int:
    """The seed of a label, as the issue fixes it."""

    return int(hashlib.sha256(label.encode("utf-8")).hexdigest()[:16], 16)


def saa_label(arm: str) -> str:
    return f"autosub|saa|{arm}"


def eval_label(arm: str) -> str:
    return f"autosub|eval|{arm}"


def pilot_label(arm: str, scenarios: int, rep: int) -> str:
    return f"autosub|pilot|{arm}|S{scenarios}|rep{rep}"


PILOT_WEEKS_LABEL: Final = "autosub|pilot_weeks"


def eval_check_label(arm: str, fold_id: str) -> str:
    """The sample of evaluation scenarios the repository scorer checks, one label per week.

    The issue asks for a fixed random sample per week and names no label; this one follows
    the pattern of the others and is recorded in the manifest.
    """

    return f"autosub|eval_check|{arm}|{fold_id}"


def fold_of(season: str, gameweek: int) -> str:
    return f"{season}-gw{gameweek:02d}"


# ---------------------------------------------------------------------------------------------
# Small file helpers
# ---------------------------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".gz":
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", newline="")
    return io.TextIOWrapper(path.open("rb"), encoding="utf-8", newline="")


def read_text_rows(path: Path, required: Sequence[str]) -> list[dict[str, str]]:
    """Every row of a CSV (gzipped or not) as text, refusing a file without a required column.

    Read with `csv`, never with a float parser: the default float parser of `pandas.read_csv`
    is not exact and can move a value across a rounding boundary.
    """

    if not path.is_file():
        raise AutosubRefusal(f"The bundle file {path.name} is missing; ask the owner.")
    with _open_text(path) as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in required if name not in (reader.fieldnames or [])]
        if missing:
            raise AutosubRefusal(f"{path.name} lacks the columns {missing!r}; ask the owner.")
        return [dict(row) for row in reader]


def _ids(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(";") if part != "")


def _join(values: Iterable[int]) -> str:
    return ";".join(str(value) for value in values)


def _float(value: float | None) -> str:
    return "" if value is None else repr(float(value))


def _int(value: int | None) -> str:
    return "" if value is None else str(int(value))


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, object]]) -> None:
    """Write rows with LF line ends and every value as text; missing fields are empty."""

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow(
                ["" if row.get(name) is None else str(row.get(name)) for name in columns]
            )


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


# ---------------------------------------------------------------------------------------------
# Validation rows
# ---------------------------------------------------------------------------------------------


@dataclass
class Check:
    cases: int = 0
    passed: int = 0
    failed: int = 0
    details: list[str] = field(default_factory=list)


class Checks:
    """The rows of `validation_autosub.csv`, in the order the checks were first made."""

    #: Examples of failures kept per check, so a detail stays readable.
    EXAMPLES: Final = 20

    def __init__(self) -> None:
        self._checks: dict[str, Check] = {}
        self._notes: dict[str, str] = {}

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        check = self._checks.setdefault(name, Check())
        check.cases += 1
        if ok:
            check.passed += 1
        else:
            check.failed += 1
            if detail and len(check.details) < self.EXAMPLES:
                check.details.append(detail)

    def note(self, name: str, text: str) -> None:
        """A fixed description of what the check covers, written when it has no failure."""

        self._checks.setdefault(name, Check())
        self._notes[name] = text

    def failed(self, names: Iterable[str] | None = None) -> list[str]:
        wanted = set(names) if names is not None else None
        return [
            name
            for name, check in self._checks.items()
            if check.failed and (wanted is None or name in wanted)
        ]

    def rows(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for name, check in self._checks.items():
            detail = "; ".join(check.details) if check.details else self._notes.get(name, "")
            rows.append(
                {
                    "check": name,
                    "cases": check.cases,
                    "passed": check.passed,
                    "failed": check.failed,
                    "detail": detail,
                }
            )
        return rows


# ---------------------------------------------------------------------------------------------
# The bundle's driver
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DriverSolve:
    """What the driver's solve ladder returns, in the runner's terms."""

    squad: tuple[int, ...]
    starters: tuple[int, ...]
    captain: int
    status: str
    objective_int: int | None
    limit: str
    deterministic_work: float | None
    solver: str
    solver_version: str


class Driver:
    """The bundle's `drv_model`, `drv_ladder` and `drv_scorer`, loaded from `--driver`.

    The modules are imported here and nowhere else, at run time, from the given folder. Their
    interface is the one the issue describes in words; the exact names of the attributes and
    keyword arguments below are assumptions written before the bundle arrived. Each method
    says what it assumes, under `TODO(#1393 bundle)`, and is the one place to change when the
    real modules differ. The unit tests use stand-ins written to this interface.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.model = self._load("drv_model")
        self.ladder = self._load("drv_ladder")
        self.scorer = self._load("drv_scorer") if (folder / "drv_scorer.py").is_file() else None

    def _load(self, name: str) -> ModuleType:
        path = self.folder / f"{name}.py"
        if not path.is_file():
            raise AutosubRefusal(f"The driver module {name}.py is missing from --driver.")
        # The driver modules import each other by plain name, so the folder goes on the path
        # and any module of the same name loaded before (another folder) is dropped first.
        folder = str(self.folder.resolve())
        if folder not in sys.path:
            sys.path.insert(0, folder)
        importlib.invalidate_caches()
        for module in ("drv_model", "drv_ladder", "drv_scorer"):
            loaded = sys.modules.get(module)
            if loaded is not None and Path(str(getattr(loaded, "__file__", ""))).parent != Path(
                folder
            ):
                del sys.modules[module]
        return importlib.import_module(name)

    def instance(self, frame: pd.DataFrame, season: str, gameweek: int) -> Any:
        """`drv_model.instance_from_frame(frame, season, gameweek)`, as the issue names it."""

        return self.model.instance_from_frame(frame, season, gameweek)

    def instance_table(self, instance: Any) -> list[tuple[int, int, str]]:
        """The instance's players in solver order, with points in milli-points and bench coef.

        TODO(#1393 bundle): the issue says to check "the instance's points", "its bench
        coefficient" and "its player order". This assumes the instance exposes the sequences
        `player_ids` (solver order), `points` (integer milli-points) and `bench_coef`, all of
        the same length. Check the attribute names in `drv_model.py`.
        """

        ids = [int(value) for value in instance.player_ids]
        points = [int(value) for value in instance.points]
        bench = [str(value) for value in instance.bench_coef]
        return list(zip(ids, points, bench, strict=True))

    def solve(self, instance: Any) -> DriverSolve:
        """`drv_ladder.solve_week(instance)` at its defaults, the paper's limits and tie-break.

        TODO(#1393 bundle): assumes the result exposes `squad_ids`, `starter_ids`,
        `captain_id`, `status`, `objective_int`, `limit`, `deterministic_work`, `solver` and
        `solver_version`. Check the result type in `drv_ladder.py`.
        """

        result = self.ladder.solve_week(instance)
        work = getattr(result, "deterministic_work", None)
        objective = getattr(result, "objective_int", None)
        return DriverSolve(
            squad=tuple(sorted(int(value) for value in result.squad_ids)),
            starters=tuple(sorted(int(value) for value in result.starter_ids)),
            captain=int(result.captain_id),
            status=str(result.status),
            objective_int=None if objective is None else int(objective),
            limit=str(getattr(result, "limit", "")),
            deterministic_work=None if work is None else float(work),
            solver=str(getattr(result, "solver", "driver")),
            solver_version=str(getattr(result, "solver_version", "")),
        )

    def bench_and_vice(
        self,
        instance: Any,
        squad: Sequence[int],
        starters: Sequence[int],
        captain: int,
        *,
        yhat: Mapping[int, float],
        appearance_probability: Mapping[int, float] | None,
    ) -> tuple[int, tuple[int, ...], int]:
        """`drv_model.bench_and_vice`: the surrogate's bench order and vice-captain rule.

        Returns (bench goalkeeper, outfield bench in order, vice-captain).

        TODO(#1393 bundle): the issue says `scenario_mean` calls it "with `yhat` set to these
        same means and no `appearance_probability`". This assumes the keyword call
        `bench_and_vice(instance, squad_ids=..., starter_ids=..., captain_id=..., yhat=...,
        appearance_probability=...)` returning `(bench_gk_id, bench_outfield_ids, vice_id)`.
        Check the signature, and what the surrogate's own call passed as `yhat` and
        `appearance_probability` (validation item 6 reproduces the stored bench and vice).
        """

        bench_gk, bench_outfield, vice = self.model.bench_and_vice(
            instance,
            squad_ids=list(squad),
            starter_ids=list(starters),
            captain_id=captain,
            yhat=dict(yhat),
            appearance_probability=None
            if appearance_probability is None
            else dict(appearance_probability),
        )
        return int(bench_gk), tuple(int(value) for value in bench_outfield), int(vice)

    def check(self, instance: Any, decision: OfficialScoreDecision) -> bool:
        """The driver's independent constraint check of a squad, eleven and captain.

        TODO(#1393 bundle): the issue lists an "independent constraint check" in
        `drv_model.py` without its name. This assumes `check_decision(instance, squad_ids,
        starter_ids, captain_id)` returning a truthy value when every constraint holds (or
        raising when one does not). Check the name and the contract.
        """

        try:
            return bool(
                self.model.check_decision(
                    instance, list(decision.squad), list(decision.starters), decision.captain
                )
            )
        except (ValueError, AssertionError):
            return False

    def score(
        self,
        decision: OfficialScoreDecision,
        positions: Mapping[int, str],
        outcomes: pd.DataFrame,
        *,
        card: bool,
    ) -> float:
        """`drv_scorer`'s realized score of a decision, for validation item 6.

        TODO(#1393 bundle): assumes `drv_scorer.score_decision(squad_ids, starter_ids,
        bench_ids, captain_id, vice_id, positions, outcomes, card_rule)` with `bench_ids` the
        goalkeeper then the outfield bench in order, `positions` a mapping from player code to
        GK, DEF, MID or FWD, and `outcomes` a frame of `player_id`, `total_points`, `minutes`
        and `card` (0 or 1). Check the name and signature.
        """

        if self.scorer is None:
            raise AutosubRefusal("drv_scorer.py is missing from --driver.")
        return float(
            self.scorer.score_decision(
                list(decision.squad),
                list(decision.starters),
                [decision.bench_gk, *decision.bench_outfield],
                decision.captain,
                decision.vice,
                dict(positions),
                outcomes,
                card,
            )
        )


# ---------------------------------------------------------------------------------------------
# Instance files, decisions and forecast tables
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class InstanceRow:
    """One pool row of an instance file, parsed from its text without a float parser."""

    season: str
    gameweek: int
    player_code: int
    club_code: str
    position: str
    price_budget: int
    yhat_milli: int
    bench_coef: str
    stable_rank: int
    solver_order: int
    is_fallback: bool
    club_name: str
    expected_points: str
    text: Mapping[str, str]


Week = tuple[str, int]


def read_instance(path: Path) -> dict[Week, list[InstanceRow]]:
    """An instance file grouped by week, rows in ascending `player_code`.

    Refuses any row outside the decision seasons 2021-22 to 2024-25: the study never reads
    2025-26 or 2026-27.

    TODO(#1393 bundle): assumes `position` is spelt GK, DEF, MID or FWD (the repository's
    codes) and `bench_coef` is a number the driver's bench coefficient equals numerically.
    Check both on the real files; a different spelling needs a mapping here.
    """

    weeks: dict[Week, list[InstanceRow]] = {}
    for text in read_text_rows(path, INSTANCE_COLUMNS):
        season = text["season"].strip()
        if season not in DECISION_SEASONS:
            raise AutosubRefusal(
                f"{path.name} holds a row of season {season!r}; only 2021-22 to 2024-25 are "
                "read, and never 2025-26 or 2026-27."
            )
        fallback = text["is_fallback"].strip()
        if fallback not in ("0", "1"):
            raise AutosubRefusal(f"{path.name}: is_fallback must be 0 or 1, got {fallback!r}.")
        row = InstanceRow(
            season=season,
            gameweek=int(text["gameweek"]),
            player_code=int(text["player_code"]),
            club_code=text["club_code"],
            position=text["position"],
            price_budget=int(text["price_budget"]),
            yhat_milli=int(text["yhat_milli"]),
            bench_coef=text["bench_coef"],
            stable_rank=int(text["stable_rank"]),
            solver_order=int(text["solver_order"]),
            is_fallback=fallback == "1",
            club_name=text["club_name"],
            expected_points=text["expected_points"],
            text=text,
        )
        weeks.setdefault((row.season, row.gameweek), []).append(row)
    for week, rows in weeks.items():
        rows.sort(key=lambda row: row.player_code)
        codes = [row.player_code for row in rows]
        if len(set(codes)) != len(codes):
            raise AutosubRefusal(f"{path.name} lists a player twice in {fold_of(*week)}.")
    return dict(sorted(weeks.items()))


def driver_frame(
    rows: Sequence[InstanceRow], expected_points: Sequence[str] | None = None
) -> pd.DataFrame:
    """The frame `drv_model.instance_from_frame` reads, built as the issue prescribes.

    Every column stays text, as read; `player_code` becomes `player_id` (integer), `club_name`
    becomes `team_id`, `price_budget` becomes `price_tenths` (integer), and `expected_points`
    keeps the text in the file unless replacement texts are given (`scenario_mean`).
    """

    columns = list(rows[0].text.keys())
    frame = pd.DataFrame([[row.text[name] for name in columns] for row in rows], columns=columns)
    frame = frame.astype(str).rename(
        columns={"player_code": "player_id", "club_name": "team_id", "price_budget": "price_tenths"}
    )
    frame["player_id"] = frame["player_id"].astype("int64")
    frame["price_tenths"] = frame["price_tenths"].astype("int64")
    if expected_points is not None:
        frame["expected_points"] = list(expected_points)
    return frame


@dataclass(frozen=True)
class Surrogate:
    """One row of `decisions_proven.csv`, taken as it is."""

    decision: OfficialScoreDecision
    text: Mapping[str, str]


def read_decisions(
    path: Path, weeks: Mapping[str, Iterable[Week]]
) -> dict[tuple[str, Week], Surrogate]:
    """The proven surrogate decisions of both arms, one per arm and instance week.

    TODO(#1393 bundle): the issue lists the decision columns but not the key columns. This
    assumes `analysis`, `model`, `season` and `gameweek`. Check them, and check that the real
    file has 147 proven rows per arm.
    """

    required = (
        "analysis",
        "model",
        "season",
        "gameweek",
        "squad_ids",
        "starter_ids",
        "captain_id",
        "vice_id",
        "bench_gk_id",
        "bench_outfield_ids",
        "status",
        "objective_int",
        "realized_points",
        "realized_points_card",
    )
    decisions: dict[tuple[str, Week], Surrogate] = {}
    for text in read_text_rows(path, required):
        if text["analysis"] != "proven" or text["model"] not in ARMS:
            continue
        key = (text["model"], (text["season"], int(text["gameweek"])))
        if key in decisions:
            raise AutosubRefusal(f"decisions_proven.csv repeats {key!r}; ask the owner.")
        decision = OfficialScoreDecision(
            squad=tuple(sorted(_ids(text["squad_ids"]))),
            starters=tuple(sorted(_ids(text["starter_ids"]))),
            captain=int(text["captain_id"]),
            vice=int(text["vice_id"]),
            bench_gk=int(text["bench_gk_id"]),
            bench_outfield=_ids(text["bench_outfield_ids"]),
        )
        decisions[key] = Surrogate(decision=decision, text=text)
    for arm, arm_weeks in weeks.items():
        wanted = {(arm, week) for week in arm_weeks}
        have = {key for key in decisions if key[0] == arm}
        if wanted != have:
            missing = sorted(wanted - have)[:5]
            extra = sorted(have - wanted)[:5]
            raise AutosubRefusal(
                f"decisions_proven.csv does not hold one proven {arm} row per instance week "
                f"(missing {missing!r}, extra {extra!r}); ask the owner."
            )
    return decisions


@dataclass
class Arm:
    """One arm's inputs: instance weeks, verified forecast table and the driver's instances."""

    name: str
    weeks: dict[Week, list[InstanceRow]]
    handoff: PhaseCComponentHandoff
    instances: dict[Week, Any] = field(default_factory=dict)


def table_paths(bundle: Path, arm: str) -> tuple[Path, Path, Path]:
    stem = bundle / TABLE_STEMS[arm]
    return (
        stem.with_name(stem.name + ".csv"),
        stem.with_name(stem.name + ".roster.csv"),
        stem.with_name(stem.name + ".manifest.json"),
    )


def read_handoff(bundle: Path, arm: str) -> PhaseCComponentHandoff:
    """The arm's decision-season forecast table, verified by the repository's reader."""

    table, roster, manifest = table_paths(bundle, arm)
    try:
        return read_phase_c_component_handoff(
            table, roster, manifest, development_contract=DEVELOPMENT_OOF_CONTRACT_VERSION
        )
    except Exception as error:
        raise AutosubRefusal(
            f"read_phase_c_component_handoff refused the {arm} table: {error}; ask the owner."
        ) from error


def input_files(bundle: Path) -> list[str]:
    """Every bundle file stage 1 reads, relative to the bundle, in a fixed order."""

    files: list[str] = []
    for arm in ARMS:
        files.append(INSTANCE_FILES[arm])
        files.extend(path.relative_to(bundle).as_posix() for path in table_paths(bundle, arm))
    files.append(DECISIONS_FILE)
    return files


def _same_number(value: object, text: str) -> bool:
    try:
        return Decimal(str(value)) == Decimal(text)
    except ArithmeticError:
        return str(value) == text


def check_inputs(
    arms: Sequence[Arm],
    decisions: Mapping[tuple[str, Week], Surrogate],
    driver: Driver,
    checks: Checks,
) -> None:
    """Validation item 7, the fallback rule's precondition, the driver instance check, and the
    second half of item 6: the driver's bench and vice rule reproduces the stored decisions."""

    for arm in arms:
        rows = arm.handoff.rows
        roster = arm.handoff.roster
        folds = rows["fold_id"].astype(str)
        roster_folds = roster["fold_id"].astype(str)
        for week, pool in arm.weeks.items():
            fold_id = fold_of(*week)
            table = rows.loc[folds == fold_id]
            by_player = {
                int(player): index
                for index, player in zip(table.index, table["player_id"], strict=True)
            }
            codes = {row.player_code for row in pool}
            extra = sorted(set(by_player) - codes)
            checks.add(
                f"inputs_join|{arm.name}",
                not extra,
                f"{fold_id}: table rows outside the instance {extra[:5]!r}",
            )
            week_roster = roster.loc[roster_folds == fold_id].set_index("player_id")
            for row in pool:
                index = by_player.get(row.player_code)
                joined = index is not None and row.player_code in week_roster.index
                detail = f"{fold_id} player {row.player_code}: no table or roster row"
                if joined:
                    team = str(week_roster.loc[row.player_code, "team_id"])
                    position = str(week_roster.loc[row.player_code, "position"])
                    joined = team == row.club_name and position == row.position
                    detail = (
                        f"{fold_id} player {row.player_code}: roster {team}/{position}, "
                        f"instance {row.club_name}/{row.position}"
                    )
                checks.add(f"inputs_join|{arm.name}", joined, detail)
                if index is None:
                    continue
                route = str(rows.at[index, "composition_route"])
                checks.add(
                    f"fallback_route|{arm.name}",
                    row.is_fallback == (route == DIRECT_CONTROL),
                    f"{fold_id} player {row.player_code}: is_fallback {int(row.is_fallback)}, "
                    f"route {route}",
                )
                if row.is_fallback:
                    continue
                control = rows.at[index, "control_expected_points"]
                expected = None if pd.isna(control) else scale_expected_points(control, 1000)
                checks.add(
                    f"inputs_yhat|{arm.name}",
                    expected == row.yhat_milli,
                    f"{fold_id} player {row.player_code}: yhat_milli {row.text['yhat_milli']}, "
                    f"control_expected_points {control!r}",
                )
            instance = driver.instance(driver_frame(pool), week[0], week[1])
            arm.instances[week] = instance
            table_rows = driver.instance_table(instance)
            by_code = {row.player_code: row for row in pool}
            ordered = sorted(pool, key=lambda row: row.solver_order)
            same_order = [code for code, _, _ in table_rows] == [row.player_code for row in ordered]
            checks.add(
                f"driver_instance|{arm.name}",
                same_order,
                f"{fold_id}: instance player order differs from solver_order",
            )
            for code, points, bench in table_rows:
                found = by_code.get(code)
                ok = (
                    found is not None
                    and points == found.yhat_milli
                    and _same_number(bench, found.bench_coef)
                )
                checks.add(
                    f"driver_instance|{arm.name}",
                    ok,
                    f"{fold_id} player {code}: instance {points}/{bench}, file "
                    f"{found.yhat_milli if found else None}/{found.bench_coef if found else None}",
                )
            stored = decisions[(arm.name, week)].decision
            # TODO(#1393 bundle): the surrogate's own call is assumed to rank by the instance's
            # points (yhat_milli / 1000) with the forecast's appearance probability beside them
            # (the issue says only that scenario_mean passes none). Check what it passed.
            probability = {
                int(player): float(value)
                for player, value in zip(
                    table["player_id"], table["appearance_probability"], strict=True
                )
                if not pd.isna(value)
            }
            bench_gk, bench_outfield, vice = driver.bench_and_vice(
                instance,
                stored.squad,
                stored.starters,
                stored.captain,
                yhat={row.player_code: row.yhat_milli / 1000 for row in pool},
                appearance_probability=probability,
            )
            checks.add(
                f"surrogate_bench_and_vice|{arm.name}",
                (bench_gk, bench_outfield, vice)
                == (stored.bench_gk, stored.bench_outfield, stored.vice),
                f"{fold_id}: driver {bench_gk}/{list(bench_outfield)}/{vice}, stored "
                f"{stored.bench_gk}/{list(stored.bench_outfield)}/{stored.vice}",
            )


# ---------------------------------------------------------------------------------------------
# Stage 1: target columns, burn-in and the scenario draws
# ---------------------------------------------------------------------------------------------


def visible_rows(rows: pd.DataFrame, fold_id: str) -> pd.DataFrame:
    """The table as stage 1 may read it for one target week.

    The four target columns of the target week and of every later week are set to missing
    before anything else reads the rows, so nothing about the week's realized outcome, or a
    later one, can reach the week's decision. Earlier weeks keep theirs: the residual history
    is built from them.
    """

    visible = rows.copy(deep=True)
    later = visible["fold_id"].astype(str) >= fold_id
    for column in TARGET_COLUMNS:
        visible.loc[later, column] = pd.NA
    return visible


_TOO_LITTLE_HISTORY: Final = ("history fold(s) precede", "No appearance-observed component row")


def residual_history(
    visible: pd.DataFrame, week: Week, min_history_folds: int
) -> PairedResidualPool | None:
    """The week's residual pool, or ``None`` on a burn-in week (too little history).

    Any other refusal of `paired_conditional_residuals` is not a burn-in and stops the run.
    """

    fold_id = fold_of(*week)
    before = visible.loc[visible["fold_id"].astype(str) < fold_id]
    try:
        return paired_conditional_residuals(
            before,
            target=ScenarioTarget(season=week[0], gameweek=week[1]),
            min_history_folds=min_history_folds,
        )
    except ScenarioValidationError as error:
        if any(marker in str(error) for marker in _TOO_LITTLE_HISTORY):
            return None
        raise


@dataclass(frozen=True)
class WeekInputs:
    """The sampler's inputs of one arm and week, built once and drawn from twice."""

    inputs: ComponentScenarioInputs
    snapshot: Any
    target: ScenarioTarget
    residuals: PairedResidualPool
    pool: tuple[InstanceRow, ...]
    sampled: tuple[int, ...]


def week_inputs(
    arm: Arm, week: Week, visible: pd.DataFrame, residuals: PairedResidualPool
) -> WeekInputs:
    """Sampler inputs as `_selected_component_inputs` builds them, on the whole pool.

    The rows are the week's pool minus the fallback rows, in ascending `player_id`; `team_id`
    comes from the roster; the projection carries the instance's `expected_points` and serves
    only for identities, clubs and positions.
    """

    handoff = arm.handoff
    fold_id = fold_of(*week)
    pool = tuple(arm.weeks[week])
    sampled = tuple(row.player_code for row in pool if not row.is_fallback)
    table = visible.loc[visible["fold_id"].astype(str) == fold_id]
    table = table.loc[table["player_id"].isin(sampled)].sort_values("player_id", kind="stable")
    roster = handoff.roster.loc[handoff.roster["fold_id"].astype(str) == fold_id]
    roster = roster.loc[roster["player_id"].isin(sampled)].sort_values("player_id", kind="stable")
    rows = table.merge(
        roster.loc[:, ["player_id", "team_id"]], on="player_id", how="left", validate="one_to_one"
    ).reset_index(drop=True)
    by_code = {row.player_code: row for row in pool}
    points = pd.DataFrame(
        {
            "player_id": list(roster["player_id"]),
            "expected_points": [
                Decimal(by_code[int(code)].expected_points) for code in roster["player_id"]
            ],
        }
    )
    try:
        snapshot = prepare_optimizer_projection(
            roster.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].reset_index(
                drop=True
            ),
            points,
            PredictionProvenance(
                model_name=handoff.model_version,
                model_version=handoff.model_version,
                feature_contract_version=handoff.feature_contract_version,
                training_cutoff=fold_id,
                training_data_fingerprint=handoff.table_sha256,
            ),
        )
    except Exception as error:
        raise AutosubRefusal(
            f"prepare_optimizer_projection refused a pool row of {arm.name} {fold_id}: {error}; "
            "ask the owner before changing anything."
        ) from error
    target = ScenarioTarget(season=week[0], gameweek=week[1])
    inputs = ComponentScenarioInputs(
        table=rows.loc[
            :,
            [
                "player_id",
                "team_id",
                "position",
                "fixture_count",
                "appearance_probability",
                "expected_minutes_if_appearance",
                "raw_expected_points_if_appearance",
                "composition_route",
                "evidence_status",
            ],
        ],
        provenance=ComponentScenarioProvenance(
            phase_c_table_sha=handoff.table_sha256,
            roster_sha=handoff.roster_sha256,
            model_version=handoff.model_version,
            feature_contract_version=handoff.feature_contract_version,
            target_contract_version=handoff.target_contract_version,
            dataset_contract_version=handoff.dataset_contract_version,
            season=target.season,
            target_gameweek=target.gameweek,
            deterministic_seed=0,
            development_contract=handoff.development_contract,
        ),
    )
    return WeekInputs(
        inputs=inputs,
        snapshot=snapshot,
        target=target,
        residuals=residuals,
        pool=pool,
        sampled=sampled,
    )


@dataclass(frozen=True)
class Draw:
    """One scenario draw over the whole pool, fallback rows added by the fallback rule."""

    label: str
    pool: ScenarioPool
    fingerprint: str


def draw(week: WeekInputs, label: str, count: int, fixture_count: Mapping[int, int]) -> Draw:
    """Draw ``count`` scenarios under ``label`` and add the fallback rows after the draw.

    A fallback player with `fixture_count` 0 never appears; any other appears in every
    scenario and scores his instance `yhat_milli`, which as `yhat_milli / 1000` rounds back
    to exactly `yhat_milli` milli-points.
    """

    result = sample_component_scenarios(
        week.inputs,
        week.snapshot,
        week.residuals,
        week.target,
        ScenarioConfig(scenario_count=count, deterministic_seed=label_seed(label)),
    )
    sampled_points = result.scenarios.scenario_points.to_numpy(dtype=np.float64).T
    sampled_appear = result.sampled_appearances.to_numpy(dtype=np.bool_).T
    columns = [int(value) for value in result.scenarios.scenario_points.columns]
    if tuple(columns) != week.sampled:
        raise AutosubRefusal("The sampler returned players in another order than its inputs.")
    row_of = {code: index for index, code in enumerate(week.sampled)}
    players = len(week.pool)
    appear = np.zeros((players, count), dtype=np.bool_)
    points = np.zeros((players, count), dtype=np.float64)
    for index, row in enumerate(week.pool):
        if row.is_fallback:
            if fixture_count[row.player_code] > 0:
                appear[index] = True
                points[index] = row.yhat_milli / 1000.0
            continue
        appear[index] = sampled_appear[row_of[row.player_code]]
        points[index] = sampled_points[row_of[row.player_code]]
    pool = ScenarioPool(
        player_ids=tuple(row.player_code for row in week.pool),
        positions=tuple(row.position for row in week.pool),
        appear=appear,
        points=points,
    )
    return Draw(label=label, pool=pool, fingerprint=result.component_fingerprint)


def problem_of(pool_rows: Sequence[InstanceRow], pool: ScenarioPool) -> OfficialScoreProblem:
    players = tuple(
        PoolPlayer(
            player_id=row.player_code,
            position=row.position,
            club=row.club_name,
            price_tenths=row.price_budget,
            expected_points=Decimal(row.expected_points),
        )
        for row in pool_rows
    )
    return OfficialScoreProblem(players, pool.appear.astype(np.int8), milli_points(pool))


def lineup(pool: ScenarioPool, decision: OfficialScoreDecision) -> LineupDecision:
    return LineupDecision.from_pool(
        pool,
        squad=decision.squad,
        starters=decision.starters,
        captain=decision.captain,
        vice=decision.vice,
        bench_outfield=decision.bench_outfield,
    )


# ---------------------------------------------------------------------------------------------
# Stage 1: one arm and week
# ---------------------------------------------------------------------------------------------


@dataclass
class Timings:
    rows: list[dict[str, object]] = field(default_factory=list)

    def run(
        self, step: str, arm: str, week: Week | None, objective: str, call: Callable[[], Any]
    ) -> Any:
        started = time.perf_counter()
        value = call()
        self.rows.append(
            {
                "arm": arm,
                "objective": objective,
                "season": week[0] if week else "",
                "gameweek": week[1] if week else "",
                "step": step,
                "seconds": repr(time.perf_counter() - started),
            }
        )
        return value


def _differs(decision: OfficialScoreDecision, surrogate: OfficialScoreDecision) -> str:
    if decision.squad != surrogate.squad:
        return "squad"
    if decision.starters != surrogate.starters:
        return "starters"
    if decision.captain != surrogate.captain:
        return "captain"
    if decision.vice != surrogate.vice:
        return "vice"
    if decision.bench_outfield != surrogate.bench_outfield:
        return "bench_order"
    return "none"


def _decision_fields(decision: OfficialScoreDecision) -> dict[str, object]:
    return {
        "squad_ids": _join(decision.squad),
        "starter_ids": _join(decision.starters),
        "captain_id": decision.captain,
        "vice_id": decision.vice,
        "bench_gk_id": decision.bench_gk,
        "bench_outfield_ids": _join(decision.bench_outfield),
    }


def _fallback_fields(decision: OfficialScoreDecision, fallback: set[int]) -> dict[str, object]:
    return {
        "n_fallback_starters": sum(player in fallback for player in decision.starters),
        "n_fallback_bench": sum(
            player in fallback for player in (decision.bench_gk, *decision.bench_outfield)
        ),
        "fallback_captain": int(decision.captain in fallback),
        "fallback_vice": int(decision.vice in fallback),
    }


def _points(value: int | None, scenarios: int) -> float | None:
    return None if value is None else value / (1000 * scenarios)


@dataclass
class WeekResult:
    rows: list[dict[str, object]]
    record: dict[str, object]


def burn_in_week(arm: Arm, week: Week, surrogate: Surrogate, fallback: set[int]) -> WeekResult:
    """Every objective takes the surrogate's decision; no scenario value is reported."""

    rows: list[dict[str, object]] = []
    for objective in OBJECTIVES:
        row: dict[str, object] = {
            "arm": arm.name,
            "objective": objective,
            "season": week[0],
            "gameweek": week[1],
            "week_class": WEEK_BURN_IN,
            **_decision_fields(surrogate.decision),
            **_fallback_fields(surrogate.decision, fallback),
            "differs_from_surrogate": "none",
        }
        if objective == "surrogate":
            row.update(_surrogate_solver_fields(surrogate))
        else:
            row["status"] = STATUS_NOT_RUN
        rows.append(row)
    return WeekResult(rows=rows, record={"week_class": WEEK_BURN_IN})


def _surrogate_solver_fields(surrogate: Surrogate) -> dict[str, object]:
    return {
        name: surrogate.text[name] for name in SURROGATE_SOLVER_FIELDS if name in surrogate.text
    }


@dataclass(frozen=True)
class Solved:
    """One objective's decision on a solved week, with its solver fields."""

    objective: str
    decision: OfficialScoreDecision
    fields: dict[str, object]


@dataclass(frozen=True)
class WeekSolve:
    """Every objective solved on one week, and formulation B's own result for the pilot.

    ``search`` is the canonical lineup of the better of B's incumbent and the surrogate's
    decision: the decision a run that uses formulation B would take.
    """

    solved: list[Solved]
    record: dict[str, object]
    search: OfficialScoreDecision
    search_evaluations: int


def solve_week(
    arm: Arm,
    week: Week,
    surrogate: Surrogate,
    problem: OfficialScoreProblem,
    saa: Draw,
    settings: Settings,
    driver: Driver,
    timings: Timings,
    checks: Checks,
    *,
    autosub_only: bool = False,
) -> WeekSolve:
    """Formulation B, then A hinted, the week's rule, `scenario_mean` and the relineup.

    ``autosub_only`` skips `scenario_mean` and the relineup, which the pilot does not need.
    """

    scenarios = problem.scenario_count
    pool_rows = arm.weeks[week]
    stable_rank = {row.player_code: row.stable_rank for row in pool_rows}
    record: dict[str, object] = {"week_class": WEEK_SOLVED, "saa_fingerprint": saa.fingerprint}
    try:
        validate_decision(problem, surrogate.decision)
    except ScenarioValidationError as error:
        raise AutosubRefusal(
            f"The stored {arm.name} surrogate decision of {fold_of(*week)} is illegal on the "
            f"pool: {error}; ask the owner."
        ) from error
    surrogate_value = objective_int(problem, surrogate.decision)

    search = timings.run(
        "search_b",
        arm.name,
        week,
        "autosub",
        lambda: neighbourhood_search(
            problem,
            surrogate.decision.squad,
            stable_rank,
            candidates_per_position=settings.candidates_per_position,
            max_evaluations=settings.max_evaluations,
        ),
    )
    record["search"] = {
        "evaluations": search.evaluations,
        "improvements": search.improvements,
        "stop_reason": search.stop_reason,
        "objective_int": search.objective_int,
        "start_objective_int": search.start_objective_int,
    }
    if search.objective_int > surrogate_value:
        hint, hint_source = search.decision, "search"
    else:
        hint, hint_source = surrogate.decision, "surrogate"

    relaxed = timings.run(
        "relaxation",
        arm.name,
        week,
        "autosub",
        lambda: relaxation_bound(
            problem,
            max_deterministic_time=settings.relaxation_deterministic_time,
            max_time_in_seconds=settings.max_time_in_seconds,
            linearization_level=settings.linearization_level,
            vice_pairs=False,
        ),
    )
    record["relaxation"] = {
        "status": relaxed.status_name,
        "bound_int": relaxed.bound_int,
        "deterministic_work": relaxed.deterministic_work,
    }
    flags: list[str] = []
    if search.stop_reason == STOP_MAX_EVALUATIONS:
        flags.append("search_cap")
    bounds = [value for value in (relaxed.bound_int,) if value is not None]

    if settings.formulation == "A":
        import ortools

        built = build_official_score_model(problem)
        record["model_sha256"] = model_sha256(built)
        result = timings.run(
            "solve_a",
            arm.name,
            week,
            "autosub",
            lambda: solve_official_score(
                built,
                max_deterministic_time=settings.max_deterministic_time,
                max_time_in_seconds=settings.max_time_in_seconds,
                hint=hint,
                linearization_level=settings.linearization_level,
            ),
        )
        if result.decision is None:  # pragma: no cover - the hint is always a decision
            raise AutosubRefusal("Formulation A returned no decision despite a hint.")
        flags.extend(result.flags)
        if result.bound_int is not None:
            bounds.append(result.bound_int)
        chosen = result.decision
        source = hint_source if result.decision_source == "hint" else "solver"
        status = result.status
        used = result.deterministic_work
        work: float | None = used
        cap = int(
            result.status != STATUS_OPTIMAL
            and used + DETERMINISTIC_LIMIT_TOLERANCE >= settings.max_deterministic_time
        )
        solver, version = "cp-sat", str(getattr(ortools, "__version__", "unknown"))
        limit = f"max_deterministic_time={settings.max_deterministic_time!r}"
        record["solve"] = {
            "status": result.solver_status_name,
            "solver_objective_int": result.solver_objective_int,
            "hint_objective_int": result.hint_objective_int,
            "bound_int": result.bound_int,
            "decision_source": source,
        }
    else:
        chosen, source, status = hint, hint_source, STATUS_SEARCH
        work = float(search.evaluations)
        cap = int(search.stop_reason == STOP_MAX_EVALUATIONS)
        solver, version = "search", SEARCH_VERSION
        limit = f"max_evaluations={settings.max_evaluations}"
    autosub = canonical_lineup(problem, chosen)
    autosub_value = objective_int(problem, autosub)
    record["decision_source"] = source
    checks.add(
        "never_below_surrogate",
        autosub_value >= surrogate_value,
        f"{arm.name} {fold_of(*week)}: autosub {autosub_value} < surrogate {surrogate_value}",
    )
    bound = min(bounds) if bounds else None
    solved = [
        Solved(
            "autosub",
            autosub,
            {
                "formulation": settings.formulation,
                "solver": solver,
                "solver_version": version,
                "limit": limit,
                "status": status,
                "objective_int": autosub_value,
                "objective_points": _points(autosub_value, scenarios),
                "bound_int": bound,
                "bound_points": _points(bound, scenarios),
                "gap_points": None if bound is None else _points(bound - autosub_value, scenarios),
                "deterministic_work": work,
                "cap_reached": cap,
                "flags": ";".join(flags),
            },
        )
    ]

    search_decision = canonical_lineup(problem, hint)
    if autosub_only:
        return WeekSolve(solved, record, search_decision, search.evaluations)

    # scenario_mean: the surrogate program on each player's mean over the optimization draw.
    means = [float(value) for value in saa.pool.points.mean(axis=1).tolist()]
    instance = driver.instance(
        driver_frame(pool_rows, [repr(float(value)) for value in means]), week[0], week[1]
    )
    mean_solve = timings.run(
        "solve", arm.name, week, "scenario_mean", lambda: driver.solve(instance)
    )
    yhat = {row.player_code: value for row, value in zip(pool_rows, means, strict=True)}
    bench_gk, bench_outfield, vice = driver.bench_and_vice(
        instance,
        mean_solve.squad,
        mean_solve.starters,
        mean_solve.captain,
        yhat=yhat,
        appearance_probability=None,
    )
    mean_decision = OfficialScoreDecision(
        squad=mean_solve.squad,
        starters=mean_solve.starters,
        captain=mean_solve.captain,
        vice=vice,
        bench_gk=bench_gk,
        bench_outfield=bench_outfield,
    )
    validate_decision(problem, mean_decision)
    mean_value = objective_int(problem, mean_decision)
    solved.append(
        Solved(
            "scenario_mean",
            mean_decision,
            {
                "formulation": "driver",
                "solver": mean_solve.solver,
                "solver_version": mean_solve.solver_version,
                "limit": mean_solve.limit,
                "status": mean_solve.status,
                "objective_int": mean_value,
                "objective_points": _points(mean_value, scenarios),
                "deterministic_work": mean_solve.deterministic_work,
            },
        )
    )

    relined = timings.run(
        "relineup",
        arm.name,
        week,
        "surrogate_relineup",
        lambda: surrogate_relineup(problem, surrogate.decision.squad),
    )
    relineup = canonical_lineup(problem, relined.decision)
    relineup_value = objective_int(problem, relineup)
    solved.append(
        Solved(
            "surrogate_relineup",
            relineup,
            {
                "formulation": "B_inner",
                "solver": "enumeration",
                "solver_version": SEARCH_VERSION,
                "status": STATUS_OPTIMAL,
                "objective_int": relineup_value,
                "objective_points": _points(relineup_value, scenarios),
                "bound_int": relineup_value,
                "bound_points": _points(relineup_value, scenarios),
                "gap_points": 0.0,
                "cap_reached": 0,
            },
        )
    )
    for item in solved:
        ok = driver.check(arm.instances[week], item.decision)
        try:
            validate_decision(problem, item.decision)
        except ScenarioValidationError:
            ok = False
        item.fields["constraint_check"] = "pass" if ok else "fail"
        checks.add(
            "decision_constraint_check",
            ok,
            f"{arm.name} {fold_of(*week)} {item.objective}",
        )
    return WeekSolve(solved, record, search_decision, search.evaluations)


def eval_check(
    arm: str,
    week: Week,
    decisions: Sequence[tuple[str, OfficialScoreDecision]],
    pool: ScenarioPool,
    sample: int,
    checks: Checks,
) -> None:
    """The repository scorer on a fixed random sample of evaluation scenarios, per decision."""

    count = min(sample, pool.scenario_count)
    if count <= 0:
        return
    label = eval_check_label(arm, fold_of(*week))
    generator = np.random.Generator(np.random.PCG64(label_seed(label)))
    columns = np.sort(generator.choice(pool.scenario_count, size=count, replace=False))
    for objective, decision in decisions:
        fixed = lineup(pool, decision)
        frozen = to_frozen_decision(fixed)
        ours = official_scores(fixed, pool, milli=False)
        rows = [pool.index_of(player) for player in decision.squad]
        for column in columns.tolist():
            outcomes = pd.DataFrame(
                {
                    "player_id": list(decision.squad),
                    "total_points": [float(pool.points[row, column]) for row in rows],
                    "minutes": [int(pool.appear[row, column]) for row in rows],
                }
            )
            theirs = score_frozen_squad_decision(frozen, outcomes).total_points
            checks.add(
                "eval_scorer_sample",
                abs(theirs - float(ours[column])) <= 1e-9 * max(1.0, abs(theirs)),
                f"{arm} {fold_of(*week)} {objective} scenario {column}: scorer {theirs!r}, "
                f"evaluator {float(ours[column])!r}",
            )


def decide_week(
    arm: Arm,
    week: Week,
    surrogate: Surrogate,
    burn_in: bool,
    visible: pd.DataFrame,
    residuals: PairedResidualPool | None,
    settings: Settings,
    driver: Driver,
    timings: Timings,
    checks: Checks,
) -> WeekResult:
    """Every objective's decision of one arm and week, with in-sample and evaluation values."""

    pool_rows = arm.weeks[week]
    fallback = {row.player_code for row in pool_rows if row.is_fallback}
    if burn_in:
        return burn_in_week(arm, week, surrogate, fallback)
    if residuals is None:  # pragma: no cover - a week burn-in for neither arm has history
        raise AutosubRefusal(f"{arm.name} {fold_of(*week)} has no residual history.")
    fold_id = fold_of(*week)
    table = visible.loc[visible["fold_id"].astype(str) == fold_id]
    fixture_count = {
        int(p): int(f) for p, f in zip(table["player_id"], table["fixture_count"], strict=True)
    }
    inputs = week_inputs(arm, week, visible, residuals)
    saa = timings.run(
        "draw_saa",
        arm.name,
        week,
        "",
        lambda: draw(inputs, saa_label(arm.name), settings.scenarios, fixture_count),
    )
    evaluation = timings.run(
        "draw_eval",
        arm.name,
        week,
        "",
        lambda: draw(inputs, eval_label(arm.name), settings.eval_scenarios, fixture_count),
    )
    problem = problem_of(pool_rows, saa.pool)
    week_solve = solve_week(arm, week, surrogate, problem, saa, settings, driver, timings, checks)
    solved, record = week_solve.solved, week_solve.record
    record["eval_fingerprint"] = evaluation.fingerprint
    surrogate_value = objective_int(problem, surrogate.decision)
    everything = [
        Solved(
            "surrogate",
            surrogate.decision,
            {**_surrogate_solver_fields(surrogate)},
        ),
        *solved,
    ]
    scenarios = problem.scenario_count
    values: dict[str, tuple[int, float]] = {}

    def evaluate() -> None:
        for item in everything:
            fixed = lineup(saa.pool, item.decision)
            walked = objective_int(problem, item.decision)
            checks.add(
                "walk_equals_evaluator",
                walked == official_score_total_milli(fixed, saa.pool),
                f"{arm.name} {fold_id} {item.objective}",
            )
            values[item.objective] = (
                walked,
                expected_official_score(
                    lineup(evaluation.pool, item.decision), evaluation.pool, milli=False
                ),
            )

    timings.run("evaluate", arm.name, week, "", evaluate)
    timings.run(
        "eval_check",
        arm.name,
        week,
        "",
        lambda: eval_check(
            arm.name,
            week,
            [(item.objective, item.decision) for item in everything],
            evaluation.pool,
            settings.eval_check_scenarios,
            checks,
        ),
    )
    surrogate_eval = values["surrogate"][1]
    order = {objective: index for index, objective in enumerate(OBJECTIVES)}
    rows: list[dict[str, object]] = []
    for item in sorted(everything, key=lambda item: order[item.objective]):
        walked, evaluated = values[item.objective]
        row: dict[str, object] = {
            "arm": arm.name,
            "objective": item.objective,
            "season": week[0],
            "gameweek": week[1],
            "week_class": WEEK_SOLVED,
            "S": scenarios,
            "seed_label": saa.label,
            **_decision_fields(item.decision),
            **{key: _format(value) for key, value in item.fields.items()},
            "insample_points": _float(walked / (1000 * scenarios)),
            "insample_points_surrogate": _float(surrogate_value / (1000 * scenarios)),
            "eval_points": _float(evaluated),
            "eval_points_surrogate": _float(surrogate_eval),
            "eval_S": settings.eval_scenarios,
            **_fallback_fields(item.decision, fallback),
            "differs_from_surrogate": _differs(item.decision, surrogate.decision),
        }
        rows.append(row)
    return WeekResult(rows=rows, record=record)


def _format(value: object) -> object:
    if isinstance(value, float):
        return repr(value)
    return value


# ---------------------------------------------------------------------------------------------
# Stage 1 driver
# ---------------------------------------------------------------------------------------------


@dataclass
class Loaded:
    arms: list[Arm]
    decisions: dict[tuple[str, Week], Surrogate]
    weeks: list[Week]


def load_stage1(bundle: Path, driver: Driver, checks: Checks) -> Loaded:
    """Read every stage 1 input and run the input checks; refuse when one fails."""

    arms = [
        Arm(
            name=arm,
            weeks=read_instance(bundle / INSTANCE_FILES[arm]),
            handoff=read_handoff(bundle, arm),
        )
        for arm in ARMS
    ]
    weeks = sorted(set(arms[0].weeks))
    if any(sorted(set(arm.weeks)) != weeks for arm in arms):
        raise AutosubRefusal("The two instance files cover different weeks; ask the owner.")
    decisions = read_decisions(bundle / DECISIONS_FILE, {arm.name: weeks for arm in arms})
    check_inputs(arms, decisions, driver, checks)
    failed = checks.failed()
    if failed:
        raise AutosubRefusal(f"Input checks failed: {failed!r}; ask the owner.")
    return Loaded(arms=arms, decisions=decisions, weeks=weeks)


def burn_in_weeks(loaded: Loaded, settings: Settings, checks: Checks) -> dict[Week, bool]:
    """A week is burn-in for both arms when either arm's history is too short."""

    burn: dict[Week, bool] = {}
    for week in loaded.weeks:
        flags = []
        for arm in loaded.arms:
            visible = visible_rows(arm.handoff.rows, fold_of(*week))
            flags.append(residual_history(visible, week, settings.min_history_folds) is None)
        burn[week] = any(flags)
    found = tuple(fold_of(*week) for week in loaded.weeks if burn[week])
    expected = tuple(
        fold for fold in settings.expected_burn_in if fold in {fold_of(*w) for w in loaded.weeks}
    )
    checks.add(
        "burn_in_list",
        found == expected,
        f"found {list(found)!r}, HISTORY_BURN_IN_FOLDS gives {list(expected)!r}",
    )
    checks.note("burn_in_list", "burn-in weeks: " + ", ".join(found) if found else "none")
    if found != expected:
        raise AutosubRefusal(
            f"The burn-in weeks {list(found)!r} differ from HISTORY_BURN_IN_FOLDS "
            f"{list(expected)!r}; ask the owner."
        )
    return burn


def admission_row(path: Path | None, checks: Checks) -> None:
    """Copy the `count_only_admission` row written by `validate_autosub_admission.py`."""

    if path is None:
        checks.note(
            "count_only_admission", "not supplied: run scripts/validate_autosub_admission.py"
        )
        return
    rows = read_csv_rows(path)
    if len(rows) != 1 or rows[0].get("check") != "count_only_admission":
        raise AutosubRefusal("--admission-csv must hold the single count_only_admission row.")
    check = checks._checks.setdefault("count_only_admission", Check())
    check.cases = int(rows[0]["cases"])
    check.passed = int(rows[0]["passed"])
    check.failed = int(rows[0]["failed"])
    checks.note("count_only_admission", rows[0]["detail"])


def repository_state() -> dict[str, object]:
    """The repository commit the code ran from, and whether its tree was clean."""

    root = Path(__file__).resolve().parents[1]
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
    except (OSError, subprocess.CalledProcessError):
        return {"repository_commit": "unknown", "working_tree_dirty": None}
    return {"repository_commit": commit, "working_tree_dirty": dirty}


def environment() -> dict[str, object]:
    import ortools

    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "ortools": str(getattr(ortools, "__version__", "unknown")),
    }


def driver_digests(driver_folder: Path) -> dict[str, str]:
    return {
        name: sha256_file(driver_folder / name)
        for name in DRIVER_FILES
        if (driver_folder / name).is_file()
    }


def labels_record(arms: Iterable[str], pilot: bool, settings: Settings) -> dict[str, int]:
    labels = [PILOT_WEEKS_LABEL] if pilot else []
    for arm in arms:
        labels.extend([saa_label(arm), eval_label(arm)])
        if pilot:
            labels.extend(
                pilot_label(arm, count, rep)
                for count in settings.pilot_scenarios
                for rep in range(settings.pilot_reps)
            )
    return {label: label_seed(label) for label in labels}


def run_stage1(
    bundle: Path,
    driver_folder: Path,
    out: Path,
    settings: Settings,
    command: Sequence[str],
    *,
    admission: Path | None = None,
) -> None:
    """Stage 1: every decision and its in-sample and evaluation values, no outcome read."""

    out.mkdir(parents=True, exist_ok=True)
    checks = Checks()
    timings = Timings()
    driver = Driver(driver_folder)
    admission_row(admission, checks)
    try:
        loaded = load_stage1(bundle, driver, checks)
        burn = burn_in_weeks(loaded, settings, checks)
    except AutosubRefusal:
        write_csv(out / STAGE1_VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
        raise
    rows: list[dict[str, object]] = []
    weeks_record: dict[str, dict[str, object]] = {}
    dropped = 0
    for week in loaded.weeks:
        for arm in loaded.arms:
            fold_id = fold_of(*week)
            visible = visible_rows(arm.handoff.rows, fold_id)
            dropped += 1
            residuals = (
                None if burn[week] else residual_history(visible, week, settings.min_history_folds)
            )
            result = decide_week(
                arm,
                week,
                loaded.decisions[(arm.name, week)],
                burn[week],
                visible,
                residuals,
                settings,
                driver,
                timings,
                checks,
            )
            rows.extend(result.rows)
            weeks_record[f"{arm.name}|{fold_id}"] = result.record
    checks.note(
        "targets_dropped",
        "appearance_target, start_target, minutes_target and points_target of each target week "
        "and every later week were set to missing before stage 1 read the week",
    )
    check = checks._checks["targets_dropped"]
    check.cases = check.passed = dropped
    for name in (
        "never_below_surrogate",
        "walk_equals_evaluator",
        "eval_scorer_sample",
        "decision_constraint_check",
    ):
        checks.note(name, "")
    write_csv(out / STAGE1_DECISIONS_NAME, DECISION_COLUMNS, rows)
    write_csv(out / STAGE1_VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
    write_csv(out / TIMINGS_NAME, TIMING_COLUMNS, timings.rows)
    manifest = {
        "issue": 1393,
        "stage": 1,
        **repository_state(),
        "design_note_merge_commit": settings.note_commit,
        "environment": environment(),
        "inputs": {name: sha256_file(bundle / name) for name in input_files(bundle)},
        "driver": driver_digests(driver_folder),
        "admission_csv": None if admission is None else sha256_file(admission),
        "labels": labels_record(ARMS, False, settings),
        "eval_check_label_pattern": "autosub|eval_check|<arm>|<fold_id>",
        "settings": settings.record(),
        "command": list(command),
        "burn_in_weeks": [fold_of(*week) for week in loaded.weeks if burn[week]],
        "targets_dropped": {
            "columns": list(TARGET_COLUMNS),
            "rule": "the target week and every later week, before the week is read",
            "arm_weeks": dropped,
        },
        "weeks": weeks_record,
        "outputs": {
            name: sha256_file(out / name)
            for name in (STAGE1_DECISIONS_NAME, STAGE1_VALIDATION_NAME)
        },
    }
    write_json(out / STAGE1_MANIFEST_NAME, manifest)


# ---------------------------------------------------------------------------------------------
# Stage 2: realized outcomes, paired series and intervals
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    total_points: int
    minutes: int
    card: bool


def read_outcomes(path: Path) -> dict[tuple[str, int, int], Outcome]:
    """`tables/outcomes.csv.gz`, read only by stage 2."""

    outcomes: dict[tuple[str, int, int], Outcome] = {}
    for text in read_text_rows(
        path, ("season", "gameweek", "player_code", "total_points", "minutes", "card")
    ):
        if text["season"] not in DECISION_SEASONS:
            raise AutosubRefusal(f"outcomes.csv.gz holds season {text['season']!r}.")
        card = text["card"].strip()
        if card not in ("0", "1"):
            raise AutosubRefusal(f"outcomes.csv.gz: card must be 0 or 1, got {card!r}.")
        key = (text["season"], int(text["gameweek"]), int(text["player_code"]))
        if key in outcomes:
            raise AutosubRefusal(f"outcomes.csv.gz repeats {key!r}; ask the owner.")
        outcomes[key] = Outcome(int(text["total_points"]), int(text["minutes"]), card == "1")
    return outcomes


def _realized_frame(
    squad: Sequence[int], week: Week, outcomes: Mapping[tuple[str, int, int], Outcome], card: bool
) -> pd.DataFrame:
    rows = [outcomes[(week[0], week[1], player)] for player in squad]
    frame = pd.DataFrame(
        {
            "player_id": list(squad),
            "total_points": [row.total_points for row in rows],
            "minutes": [row.minutes for row in rows],
        }
    )
    if card:
        frame["card_participation"] = pd.Series([bool(row.card) for row in rows], dtype=object)
    return frame


def _frozen(decision: OfficialScoreDecision, positions: Mapping[int, str]) -> Any:
    return to_frozen_decision(
        LineupDecision(
            squad=decision.squad,
            starters=decision.starters,
            captain=decision.captain,
            vice=decision.vice,
            bench_gk=decision.bench_gk,
            bench_outfield=decision.bench_outfield,
            positions=tuple(positions[player] for player in decision.squad),
        )
    )


def _row_decision(row: Mapping[str, str]) -> OfficialScoreDecision:
    return OfficialScoreDecision(
        squad=_ids(row["squad_ids"]),
        starters=_ids(row["starter_ids"]),
        captain=int(row["captain_id"]),
        vice=int(row["vice_id"]),
        bench_gk=int(row["bench_gk_id"]),
        bench_outfield=_ids(row["bench_outfield_ids"]),
    )


def _intervals(
    identifier: str,
    comparison: str,
    series: str,
    rule: str,
    population: str,
    values: Sequence[tuple[str, float]],
    policy: PromotionPolicy,
) -> dict[str, object]:
    primary = int((identifier, series, rule, population) in PRIMARY)
    row: dict[str, object] = {
        "identifier": identifier,
        "comparison": comparison,
        "series": series,
        "rule": rule,
        "population": population,
        "primary": primary,
        "n_weeks": len(values),
        "level": repr(policy.confidence_level),
        "resamples": policy.bootstrap_resamples,
        "block": policy.moving_block_length,
    }
    if not values:
        row["reading"] = "neither"
        return row
    lower, upper = season_aware_moving_block_interval(
        list(values), policy=policy, candidate_id=identifier
    )
    row["mean"] = repr(statistics.fmean(value for _, value in values))
    row["lower"] = repr(lower)
    row["upper"] = repr(upper)
    row["reading"] = "above_0" if lower > 0 else "below_0" if upper < 0 else "neither"
    return row


def paired_and_intervals(
    rows: Sequence[Mapping[str, str]], policy: PromotionPolicy
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Every paired series of the protocol and its interval, in a fixed order."""

    realized: dict[tuple[str, str, str, str], dict[Week, float]] = {}
    classes: dict[Week, str] = {}
    for row in rows:
        week = (row["season"], int(row["gameweek"]))
        classes[week] = row["week_class"]
        for rule, column in (("official", "realized_points"), ("card", "realized_points_card")):
            realized.setdefault((row["arm"], row["objective"], rule, ""), {})[week] = float(
                row[column]
            )
    weeks = sorted(classes)
    paired: list[dict[str, object]] = []
    intervals: list[dict[str, object]] = []
    for comparison in COMPARISONS:
        for population in (POPULATION_ALL, POPULATION_ELIGIBLE):
            suffix = "_eligible" if population == POPULATION_ELIGIBLE else ""
            identifier = f"autosub|{comparison.name}{suffix}|{BLOCK_TAG}"
            chosen = [
                week
                for week in weeks
                if population == POPULATION_ALL or classes[week] == WEEK_SOLVED
            ]
            for rule in RULES:
                differences: dict[str, dict[Week, tuple[float, float, float]]] = {}
                for series in comparison.series:
                    by_week: dict[Week, tuple[float, float, float]] = {}
                    for week in chosen:
                        if series.of is not None:
                            a = differences[series.of[0]][week][2]
                            b = differences[series.of[1]][week][2]
                        else:
                            assert series.a is not None and series.b is not None
                            a = realized[(*series.a, rule, "")][week]
                            b = realized[(*series.b, rule, "")][week]
                        by_week[week] = (a, b, a - b)
                        paired.append(
                            {
                                "identifier": identifier,
                                "comparison": comparison.name,
                                "series": series.name,
                                "rule": rule,
                                "population": population,
                                "season": week[0],
                                "gameweek": week[1],
                                "value_a": repr(a),
                                "value_b": repr(b),
                                "difference": repr(a - b),
                            }
                        )
                    differences[series.name] = by_week
                    intervals.append(
                        _intervals(
                            identifier,
                            comparison.name,
                            series.name,
                            rule,
                            population,
                            [(week[0], by_week[week][2]) for week in chosen],
                            policy,
                        )
                    )
    return paired, intervals


def run_stage2(
    bundle: Path,
    driver_folder: Path,
    out: Path,
    settings: Settings,
    command: Sequence[str],
) -> None:
    """Stage 2: score every stage 1 decision on the realized outcomes; write the readings."""

    stage1 = json.loads((out / STAGE1_MANIFEST_NAME).read_text(encoding="utf-8"))
    for name, digest in stage1["outputs"].items():
        if sha256_file(out / name) != digest:
            raise AutosubRefusal(f"{name} changed after stage 1 wrote it.")
    checks = Checks()
    for row in read_csv_rows(out / STAGE1_VALIDATION_NAME):
        check = checks._checks.setdefault(row["check"], Check())
        check.cases, check.passed, check.failed = (
            int(row["cases"]),
            int(row["passed"]),
            int(row["failed"]),
        )
        checks.note(row["check"], row["detail"])
    timings = Timings(
        rows=[dict(row) for row in read_csv_rows(out / TIMINGS_NAME)]
        if (out / TIMINGS_NAME).is_file()
        else []
    )
    driver = Driver(driver_folder)
    instances = {arm: read_instance(bundle / INSTANCE_FILES[arm]) for arm in ARMS}
    outcomes = timings.run(
        "read_outcomes", "", None, "", lambda: read_outcomes(bundle / OUTCOMES_FILE)
    )
    missing = [
        (arm, row.season, row.gameweek, row.player_code)
        for arm in ARMS
        for rows in instances[arm].values()
        for row in rows
        if (row.season, row.gameweek, row.player_code) not in outcomes
    ]
    checks._checks["outcomes_coverage"] = Check(
        cases=sum(len(rows) for arm in ARMS for rows in instances[arm].values()),
        passed=0,
        failed=len(missing),
        details=[repr(item) for item in missing[: Checks.EXAMPLES]],
    )
    checks._checks["outcomes_coverage"].passed = checks._checks["outcomes_coverage"].cases - len(
        missing
    )
    if missing:
        write_csv(out / VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
        raise AutosubRefusal("outcomes.csv.gz does not cover every pool row; ask the owner.")
    proven = read_decisions(bundle / DECISIONS_FILE, {arm: list(instances[arm]) for arm in ARMS})
    positions = {
        (arm, week): {row.player_code: row.position for row in rows}
        for arm in ARMS
        for week, rows in instances[arm].items()
    }

    # Validation item 6: the stored surrogate decisions reproduce their realized points.
    for (arm, week), surrogate in sorted(proven.items()):
        frozen = _frozen(surrogate.decision, positions[(arm, week)])
        for card, column in ((False, "realized_points"), (True, "realized_points_card")):
            frame = _realized_frame(surrogate.decision.squad, week, outcomes, card)
            ours = score_frozen_squad_decision(frozen, frame).total_points
            stored = Decimal(surrogate.text[column])
            checks.add(
                f"surrogate_realized|{arm}|{'card' if card else 'official'}",
                Decimal(repr(ours)) == stored,
                f"{fold_of(*week)}: scorer {ours!r}, stored {surrogate.text[column]}",
            )
            if driver.scorer is not None:
                theirs = driver.score(
                    surrogate.decision,
                    positions[(arm, week)],
                    _driver_outcomes(frame, week, outcomes),
                    card=card,
                )
                checks.add(
                    "drv_scorer_agreement",
                    theirs == ours,
                    f"{arm} {fold_of(*week)} surrogate card={card}: drv_scorer {theirs!r}, "
                    f"scorer {ours!r}",
                )
    failed = checks.failed(name for name in checks._checks if name.startswith("surrogate_realized"))
    if failed:
        write_csv(out / VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
        raise AutosubRefusal(f"The surrogate's realized points do not reproduce ({failed!r}).")

    rows = read_csv_rows(out / STAGE1_DECISIONS_NAME)
    for row in rows:
        week = (row["season"], int(row["gameweek"]))
        decision = _row_decision(row)

        def score(
            decision: OfficialScoreDecision = decision, week: Week = week, row: dict[str, str] = row
        ) -> None:
            frozen = _frozen(decision, positions[(row["arm"], week)])
            official = score_frozen_squad_decision(
                frozen, _realized_frame(decision.squad, week, outcomes, False)
            )
            card = score_frozen_squad_decision(
                frozen, _realized_frame(decision.squad, week, outcomes, True)
            )
            row["realized_points"] = repr(official.total_points)
            row["realized_points_card"] = repr(card.total_points)
            row["captain_counted"] = (
                "captain"
                if official.captain_bonus_player_id == decision.captain
                else "vice"
                if official.captain_bonus_player_id == decision.vice
                else "none"
            )
            row["autosub_out_ids"] = _join(int(str(pair[0])) for pair in official.autosubs)
            row["autosub_in_ids"] = _join(int(str(pair[1])) for pair in official.autosubs)
            if driver.scorer is not None and row["objective"] != "surrogate":
                for flag, value in ((False, official.total_points), (True, card.total_points)):
                    frame = _realized_frame(decision.squad, week, outcomes, flag)
                    theirs = driver.score(
                        decision,
                        positions[(row["arm"], week)],
                        _driver_outcomes(frame, week, outcomes),
                        card=flag,
                    )
                    checks.add(
                        "drv_scorer_agreement",
                        theirs == value,
                        f"{row['arm']} {fold_of(*week)} {row['objective']} card={flag}",
                    )

        timings.run("score", row["arm"], week, row["objective"], score)
    write_csv(out / DECISIONS_NAME, DECISION_COLUMNS, rows)
    paired, intervals = paired_and_intervals(rows, settings.policy)
    write_csv(out / PAIRED_NAME, PAIRED_COLUMNS, paired)
    write_csv(out / INTERVALS_NAME, INTERVAL_COLUMNS, intervals)
    write_csv(out / VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
    if not (out / CONVERGENCE_NAME).is_file():
        write_csv(out / CONVERGENCE_NAME, CONVERGENCE_COLUMNS, [])
    write_csv(out / TIMINGS_NAME, TIMING_COLUMNS, timings.rows)
    outputs = (
        STAGE1_DECISIONS_NAME,
        STAGE1_VALIDATION_NAME,
        STAGE1_MANIFEST_NAME,
        DECISIONS_NAME,
        PAIRED_NAME,
        INTERVALS_NAME,
        CONVERGENCE_NAME,
        VALIDATION_NAME,
    )
    extra = (PILOT_NAME,) if (out / PILOT_NAME).is_file() else ()
    manifest = {
        **{key: value for key, value in stage1.items() if key not in ("outputs", "stage")},
        "stage": 2,
        "stage2_command": list(command),
        "inputs": {**stage1["inputs"], OUTCOMES_FILE: sha256_file(bundle / OUTCOMES_FILE)},
        "outputs": {name: sha256_file(out / name) for name in (*outputs, *extra)},
    }
    write_json(out / MANIFEST_NAME, manifest)


def _driver_outcomes(
    frame: pd.DataFrame, week: Week, outcomes: Mapping[tuple[str, int, int], Outcome]
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "player_id": frame["player_id"],
            "total_points": frame["total_points"],
            "minutes": frame["minutes"],
            "card": [int(outcomes[(week[0], week[1], int(p))].card) for p in frame["player_id"]],
        }
    )


# ---------------------------------------------------------------------------------------------
# The pilot
# ---------------------------------------------------------------------------------------------


def pilot_weeks(weeks: Sequence[Week], burn: Mapping[Week, bool], per_season: int) -> list[Week]:
    """Three non-burn-in weeks per season, by the generator of `autosub|pilot_weeks`."""

    generator = np.random.Generator(np.random.PCG64(label_seed(PILOT_WEEKS_LABEL)))
    chosen: list[Week] = []
    for season in sorted({week[0] for week in weeks}):
        gameweeks = sorted(week[1] for week in weeks if week[0] == season and not burn[week])
        if len(gameweeks) < per_season:
            raise AutosubRefusal(f"{season} has fewer than {per_season} non-burn-in weeks.")
        picked = generator.choice(gameweeks, size=per_season, replace=False)
        chosen.extend((season, int(value)) for value in picked.tolist())
    return chosen


def fixed_decision_check(
    problem: OfficialScoreProblem,
    pool: ScenarioPool,
    decision: OfficialScoreDecision,
    label: str,
    checks: Checks,
) -> None:
    """Validation item 3 on a stored surrogate decision of a pilot week.

    Per scenario, the repository scorer on the rounded points (minutes as the appearance
    indicator) must equal the walk's milli-points exactly, and on the unrounded draw must lie
    within 0.0005 per counted term (at most 12) of it.
    """

    walked = official_scores(lineup(pool, decision), pool, milli=True)
    frozen = to_frozen_decision(lineup(pool, decision))
    milli = problem.points_milli
    rows = [pool.index_of(player) for player in decision.squad]
    total = 0
    for column in range(pool.scenario_count):
        appear = [int(pool.appear[row, column]) for row in rows]
        rounded = pd.DataFrame(
            {
                "player_id": list(decision.squad),
                "total_points": [int(milli[row, column]) / 1000 for row in rows],
                "minutes": appear,
            }
        )
        score = score_frozen_squad_decision(frozen, rounded).total_points
        exact = round(Decimal(repr(score)) * 1000)
        total += exact
        checks.add(
            "fixed_decision_rounded",
            exact == int(walked[column]),
            f"{label} scenario {column}: scorer {exact}, walk {int(walked[column])}",
        )
        raw = pd.DataFrame(
            {
                "player_id": list(decision.squad),
                "total_points": [float(pool.points[row, column]) for row in rows],
                "minutes": appear,
            }
        )
        unrounded = score_frozen_squad_decision(frozen, raw).total_points
        checks.add(
            "fixed_decision_unrounded",
            abs(unrounded - int(walked[column]) / 1000) <= 0.0005 * 12,
            f"{label} scenario {column}: scorer {unrounded!r}, walk {int(walked[column])}",
        )
    checks.add(
        "fixed_decision_objective",
        total == objective_int(problem, decision),
        f"{label}: scorer total {total}, objective {objective_int(problem, decision)}",
    )


def choose_scenarios(rows: Sequence[Mapping[str, object]], settings: Settings) -> dict[str, object]:
    """The protocol's rule for S, applied to the pilot's rows."""

    reference = max(settings.pilot_scenarios)
    summary: dict[str, object] = {"reference_S": reference, "by_S": {}}
    by_s: dict[str, dict[str, object]] = {}
    for formulation in ("A", "B"):
        for count in settings.pilot_scenarios:
            chosen = [
                row for row in rows if row["formulation"] == formulation and row["S"] == count
            ]
            differences = [float(str(row["eval_minus_ref"])) for row in chosen]
            mean = statistics.fmean(differences) if differences else math.nan
            error = (
                statistics.stdev(differences) / math.sqrt(len(differences))
                if len(differences) > 1
                else math.nan
            )
            optimism = [
                float(str(row["insample_points"])) - float(str(row["eval_points"]))
                for row in chosen
            ]
            proven: dict[str, int] = {}
            for row in chosen:
                key = f"{row['arm']}|rep{row['rep']}"
                proven[key] = proven.get(key, 0) + int(row["status"] == STATUS_OPTIMAL)
            entry = {
                "mean_eval_minus_ref": mean,
                "standard_error": error,
                "rule_i": bool(differences) and mean >= PILOT_TOLERANCE,
                "proven_weeks": proven,
                "rule_ii": formulation == "A"
                and bool(proven)
                and all(value >= settings.pilot_proven_min for value in proven.values()),
                "optimism_points": statistics.fmean(optimism) if optimism else math.nan,
            }
            by_s[f"{formulation}|S{count}"] = entry
    summary["by_S"] = by_s
    fits_a = [
        count
        for count in settings.pilot_scenarios
        if by_s[f"A|S{count}"]["rule_i"] and by_s[f"A|S{count}"]["rule_ii"]
    ]
    if fits_a:
        summary["chosen"] = {"formulation": "A", "S": min(fits_a)}
    else:
        fits_b = [count for count in settings.pilot_scenarios if by_s[f"B|S{count}"]["rule_i"]]
        summary["chosen"] = {"formulation": "B", "S": min(fits_b) if fits_b else reference}
    return summary


def run_pilot(
    bundle: Path,
    driver_folder: Path,
    out: Path,
    settings: Settings,
    command: Sequence[str],
) -> None:
    """The pilot: choose S by the protocol's rule. It reads no realized outcome."""

    out.mkdir(parents=True, exist_ok=True)
    checks = Checks()
    timings = Timings()
    driver = Driver(driver_folder)
    try:
        loaded = load_stage1(bundle, driver, checks)
        burn = burn_in_weeks(loaded, settings, checks)
    except AutosubRefusal:
        write_csv(out / VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
        raise
    weeks = pilot_weeks(loaded.weeks, burn, settings.pilot_weeks_per_season)
    rows: list[dict[str, object]] = []
    records: dict[str, object] = {}
    for week in weeks:
        fold_id = fold_of(*week)
        for arm in loaded.arms:
            visible = visible_rows(arm.handoff.rows, fold_id)
            residuals = residual_history(visible, week, settings.min_history_folds)
            assert residuals is not None
            table = visible.loc[visible["fold_id"].astype(str) == fold_id]
            fixture_count = {
                int(p): int(f)
                for p, f in zip(table["player_id"], table["fixture_count"], strict=True)
            }
            inputs = week_inputs(arm, week, visible, residuals)
            evaluation = draw(inputs, eval_label(arm.name), settings.eval_scenarios, fixture_count)
            surrogate = loaded.decisions[(arm.name, week)]
            for count in settings.pilot_scenarios:
                for rep in range(settings.pilot_reps):
                    label = pilot_label(arm.name, count, rep)
                    sample = draw(inputs, label, count, fixture_count)
                    problem = problem_of(arm.weeks[week], sample.pool)
                    if count == settings.pilot_scenarios[0] and rep == 0:
                        fixed_decision_check(
                            problem,
                            sample.pool,
                            surrogate.decision,
                            f"{arm.name} {fold_id}",
                            checks,
                        )
                    local = replace(settings, formulation="A", scenarios=count)
                    week_solve = timings.run(
                        f"pilot_S{count}_rep{rep}",
                        arm.name,
                        week,
                        "autosub",
                        partial(
                            solve_week,
                            arm,
                            week,
                            surrogate,
                            problem,
                            sample,
                            local,
                            driver,
                            Timings(),
                            Checks(),
                            autosub_only=True,
                        ),
                    )
                    records[f"{arm.name}|{fold_id}|S{count}|rep{rep}"] = week_solve.record
                    autosub = week_solve.solved[0]
                    for formulation, decision, status, work in (
                        ("B", week_solve.search, STATUS_SEARCH, week_solve.search_evaluations),
                        (
                            "A",
                            autosub.decision,
                            autosub.fields["status"],
                            autosub.fields["deterministic_work"],
                        ),
                    ):
                        value = objective_int(problem, decision)
                        rows.append(
                            {
                                "arm": arm.name,
                                "season": week[0],
                                "gameweek": week[1],
                                "formulation": formulation,
                                "S": count,
                                "rep": rep,
                                "status": status,
                                "objective_points": repr(value / (1000 * count)),
                                "insample_points": repr(value / (1000 * count)),
                                "eval_points": repr(
                                    expected_official_score(
                                        lineup(evaluation.pool, decision),
                                        evaluation.pool,
                                        milli=False,
                                    )
                                ),
                                "deterministic_work": _format(work),
                            }
                        )
    reference = max(settings.pilot_scenarios)
    by_key = {
        (row["arm"], row["season"], row["gameweek"], row["formulation"], row["rep"], row["S"]): row
        for row in rows
    }
    for row in rows:
        ref = by_key[
            (row["arm"], row["season"], row["gameweek"], row["formulation"], row["rep"], reference)
        ]
        row["eval_minus_ref"] = repr(
            float(str(row["eval_points"])) - float(str(ref["eval_points"]))
        )
    write_csv(out / CONVERGENCE_NAME, CONVERGENCE_COLUMNS, rows)
    summary = choose_scenarios(rows, settings)
    summary["pilot_weeks"] = [fold_of(*week) for week in weeks]
    write_json(out / PILOT_NAME, summary)
    chosen = summary["chosen"]
    assert isinstance(chosen, dict)
    spent = [
        float(str(row["seconds"]))
        for row in timings.rows
        if str(row["step"]).startswith(f"pilot_S{chosen['S']}_")
    ]
    if spent:
        # Machine time, so it goes to the terminal and never into a compared file. A full run
        # solves every non-burn-in week of both arms once, plus scenario_mean and the relineup.
        solved = sum(not flag for flag in burn.values()) * len(loaded.arms)
        hours = statistics.fmean(spent) * solved / 3600
        print(
            f"pilot: S={chosen['S']}, formulation {chosen['formulation']}; about {hours:.1f} h "
            "of solving for a full run (post it on #1393 and wait if above 48 h)",
            file=sys.stderr,
        )
    write_csv(out / VALIDATION_NAME, VALIDATION_COLUMNS, checks.rows())
    write_csv(out / TIMINGS_NAME, TIMING_COLUMNS, timings.rows)
    manifest = {
        "issue": 1393,
        "stage": "pilot",
        **repository_state(),
        "design_note_merge_commit": settings.note_commit,
        "environment": environment(),
        "inputs": {name: sha256_file(bundle / name) for name in input_files(bundle)},
        "driver": driver_digests(driver_folder),
        "labels": labels_record(ARMS, True, settings),
        "settings": settings.record(),
        "command": list(command),
        "burn_in_weeks": [fold_of(*week) for week in loaded.weeks if burn[week]],
        "weeks": records,
        "outputs": {
            name: sha256_file(out / name)
            for name in (CONVERGENCE_NAME, PILOT_NAME, VALIDATION_NAME)
        },
    }
    write_json(out / MANIFEST_NAME, manifest)


# ---------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stage", choices=("all", "1", "2"), default="all")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--pilot-from", type=Path)
    parser.add_argument("--scenarios", type=int)
    parser.add_argument("--formulation", choices=("A", "B"))
    parser.add_argument("--admission-csv", type=Path)
    parser.add_argument("--note-commit", default="unmerged")
    return parser.parse_args(argv)


#: The options whose values are folders or files, recorded by role instead of by path.
FOLDER_ROLES: Final = {
    "--bundle": "<bundle>",
    "--driver": "<driver>",
    "--out": "<out>",
    "--pilot-from": "<pilot>",
    "--admission-csv": "<admission>",
}


def recorded_command(argv: Sequence[str]) -> list[str]:
    """The command with every folder written by its role (`<bundle>`, `<driver>`, `<out>`).

    The manifest holds no absolute path, so two runs into two folders record the same command.
    """

    command = ["scripts/measure_autosub_objective.py"]
    replace_next: str | None = None
    for part in argv:
        if replace_next is not None:
            command.append(replace_next)
            replace_next = None
            continue
        key, separator, _ = part.partition("=")
        if key in FOLDER_ROLES and separator:
            command.append(f"{key}={FOLDER_ROLES[key]}")
            continue
        if part in FOLDER_ROLES:
            replace_next = FOLDER_ROLES[part]
        command.append(part)
    return command


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse(argv)
    raw = list(sys.argv[1:] if argv is None else argv)
    command = recorded_command(raw)
    try:
        if arguments.pilot:
            settings = Settings(
                scenarios=max(PILOT_SCENARIOS), formulation="A", note_commit=arguments.note_commit
            )
            run_pilot(arguments.bundle, arguments.driver, arguments.out, settings, command)
            return 0
        scenarios, formulation = arguments.scenarios, arguments.formulation
        if arguments.pilot_from is not None:
            chosen = json.loads((arguments.pilot_from / PILOT_NAME).read_text(encoding="utf-8"))[
                "chosen"
            ]
            if scenarios not in (None, chosen["S"]) or formulation not in (
                None,
                chosen["formulation"],
            ):
                raise AutosubRefusal("--scenarios/--formulation differ from the pilot's choice.")
            scenarios, formulation = int(chosen["S"]), str(chosen["formulation"])
            arguments.out.mkdir(parents=True, exist_ok=True)
            (arguments.out / CONVERGENCE_NAME).write_bytes(
                (arguments.pilot_from / CONVERGENCE_NAME).read_bytes()
            )
            (arguments.out / PILOT_NAME).write_bytes(
                (arguments.pilot_from / PILOT_NAME).read_bytes()
            )
        if scenarios is None or formulation is None:
            raise AutosubRefusal("Give --pilot-from, or both --scenarios and --formulation.")
        settings = Settings(
            scenarios=scenarios, formulation=formulation, note_commit=arguments.note_commit
        )
        if arguments.stage in ("all", "1"):
            run_stage1(
                arguments.bundle,
                arguments.driver,
                arguments.out,
                settings,
                command,
                admission=arguments.admission_csv,
            )
        if arguments.stage in ("all", "2"):
            run_stage2(arguments.bundle, arguments.driver, arguments.out, settings, command)
    except AutosubRefusal as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

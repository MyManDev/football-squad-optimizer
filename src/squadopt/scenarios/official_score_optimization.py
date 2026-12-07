"""Pick a squad by its expected official score on sampled scenarios (issue #1393, formulation A).

The weekly program the paper uses maximizes a surrogate (starters, the captain once more and
the bench at a weight of 0.1). This module states the expected official score itself as one
CP-SAT model over S scenarios: automatic substitutions, bench order and the vice-captain are
decided by the model and scored by the rules, not by a weight.

Every "if" of the rules is stated as an equivalence (enforcement literals, a maximum equality,
reified Booleans). Scenario points can be negative, so a model that could choose whether a
substitute comes on would keep a negative substitute off the field and report an upper bound
instead of the score. Outfield admission uses the count-only test of
``expected_lineup._autosub_multipliers``; the study validates it against the repository's
scorer before relying on it (validation item 2 of the issue).

Everything here is integer milli-points. Variables are created in ascending player id and
scenarios in index order, with no set or dict iteration in the build, so the same inputs give
a byte-identical model (validation item 8).
"""

from __future__ import annotations

import hashlib
import itertools
import math
from dataclasses import dataclass, field
from decimal import Decimal
from numbers import Integral
from typing import TYPE_CHECKING, Final

import numpy as np
import numpy.typing as npt
import pandas as pd
from ortools.sat.python import cp_model

from squadopt.contracts import identifier_sort_key
from squadopt.evaluation.models import FrozenSquadDecision
from squadopt.optimization.config import OptimizationConfig
from squadopt.optimization.cpsat import CP_SAT_SAFE_INTEGER_MAX, configure_solver
from squadopt.optimization.cpsat import deterministic_time_used as _deterministic_time_used
from squadopt.optimization.cpsat import raw_status_name as _raw_status_name
from squadopt.optimization.cpsat import solve as _solve
from squadopt.optimization.decisions import (
    add_decision_constraints as _add_decision_constraints,
)
from squadopt.optimization.models import SolverExecutionError
from squadopt.scenarios.models import ScenarioValidationError

if TYPE_CHECKING:
    from squadopt.scenarios.official_score import LineupDecision, ScenarioPool

OFFICIAL_SCORE_MODEL_VERSION: Final = "autosub_official_score_formulation_a_v1"
COMPLETION_POLICY: Final = "autosub_official_score_v1"

STATUS_OPTIMAL: Final = "OPTIMAL"
STATUS_FEASIBLE: Final = "FEASIBLE"
STATUS_NO_INCUMBENT: Final = "NO_INCUMBENT"

FLAG_WALL_CLOCK_STOP: Final = "wall_clock_stop"
FLAG_HINT_BETTER: Final = "hint_better"

#: The repository's tolerance for "the deterministic budget ran out" (`scenarios.optimization`).
DETERMINISTIC_LIMIT_TOLERANCE: Final = 1e-9

GOALKEEPER: Final = "GK"
OUTFIELD: Final = ("DEF", "MID", "FWD")
#: Formation minimum of each outfield position, in the order of OUTFIELD.
OUTFIELD_MINIMUM: Final = (3, 2, 1)
#: Squad quota of each outfield position, which also bounds how many can be on the field.
OUTFIELD_QUOTA: Final = (5, 5, 3)
SQUAD_QUOTA: Final = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
STARTING_MIN: Final = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
STARTING_MAX: Final = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}
SQUAD_SIZE: Final = 15
STARTING_SIZE: Final = 11
OUTFIELD_STARTERS: Final = 10
BENCH_SLOTS: Final = 3
MAX_PER_CLUB: Final = 3
BUDGET_TENTHS: Final = 1000

IntMatrix = npt.NDArray[np.int64]
IntVector = npt.NDArray[np.int64]


# ---------------------------------------------------------------------------------------------
# Inputs and decisions
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PoolPlayer:
    """One pool row as the model reads it.

    ``expected_points`` is used only to break ties in the canonical lineup, by the surrogate's
    own rule (descending expected points, then the lower player id).
    """

    player_id: int
    position: str
    club: str
    price_tenths: int
    expected_points: Decimal


@dataclass(frozen=True, eq=False)
class OfficialScoreProblem:
    """A week's pool and scenario matrices in integer form.

    ``appear[i, w]`` is 1 when player i appears in scenario w. ``points_milli[i, w]`` is his
    scenario points in milli-points (``scale_expected_points(points, 1000)``), and must be 0
    when he does not appear: the model relies on it, because a starter's points then enter the
    objective without any scenario variable.
    """

    players: tuple[PoolPlayer, ...]
    appear: npt.NDArray[np.int8]
    points_milli: IntMatrix
    budget_tenths: int = BUDGET_TENTHS
    _rows: dict[int, int] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        players = tuple(self.players)
        if not players:
            raise ScenarioValidationError("The pool must hold at least one player.")
        previous: int | None = None
        for player in players:
            if not isinstance(player, PoolPlayer):
                raise ScenarioValidationError("Every pool row must be a PoolPlayer.")
            if isinstance(player.player_id, bool) or not isinstance(player.player_id, Integral):
                raise ScenarioValidationError("player_id must be an integer.")
            # Ascending ids are the variable order the determinism check relies on.
            if previous is not None and player.player_id <= previous:
                raise ScenarioValidationError("Pool rows must be in strictly ascending player_id.")
            previous = int(player.player_id)
            if player.position not in SQUAD_QUOTA:
                raise ScenarioValidationError(f"Unknown position {player.position!r}.")
            if (
                isinstance(player.price_tenths, bool)
                or not isinstance(player.price_tenths, Integral)
                or player.price_tenths < 0
            ):
                raise ScenarioValidationError("price_tenths must be a non-negative integer.")
            if not isinstance(player.expected_points, Decimal) or not (
                player.expected_points.is_finite()
            ):
                raise ScenarioValidationError("expected_points must be a finite Decimal.")
        appear = np.asarray(self.appear)
        points = np.asarray(self.points_milli)
        if appear.ndim != 2 or appear.shape[0] != len(players) or appear.shape[1] < 1:
            raise ScenarioValidationError("appear must be an n x S matrix with S >= 1.")
        if points.shape != appear.shape:
            raise ScenarioValidationError("points_milli must have the shape of appear.")
        if not np.isin(appear, (0, 1)).all():
            raise ScenarioValidationError("appear must hold only 0 and 1.")
        if not np.issubdtype(points.dtype, np.integer):
            raise ScenarioValidationError("points_milli must be an integer matrix.")
        if bool((points[appear == 0] != 0).any()):
            raise ScenarioValidationError("points_milli must be 0 where a player does not appear.")
        frozen_appear = appear.astype(np.int8, copy=True)
        frozen_points = points.astype(np.int64, copy=True)
        frozen_appear.setflags(write=False)
        frozen_points.setflags(write=False)
        object.__setattr__(self, "players", players)
        object.__setattr__(self, "appear", frozen_appear)
        object.__setattr__(self, "points_milli", frozen_points)
        # A lookup table only; nothing iterates it, so its order cannot reach the model.
        object.__setattr__(
            self, "_rows", {int(player.player_id): row for row, player in enumerate(players)}
        )

    @property
    def scenario_count(self) -> int:
        return int(self.appear.shape[1])

    @property
    def player_ids(self) -> tuple[int, ...]:
        return tuple(int(player.player_id) for player in self.players)

    def index_of(self, player_id: int) -> int:
        """Row index of a player id."""

        try:
            return self._rows[player_id]
        except KeyError:
            raise ScenarioValidationError(f"Player {player_id!r} is not in the pool.") from None


@dataclass(frozen=True, slots=True)
class OfficialScoreDecision:
    """A complete decision as plain ids.

    ``squad`` and ``starters`` are in ascending id, the scorer's ``starting_xi`` order. The
    bench is the goalkeeper first, then the three outfield players in bench order.
    """

    squad: tuple[int, ...]
    starters: tuple[int, ...]
    captain: int
    vice: int
    bench_gk: int
    bench_outfield: tuple[int, ...]


@dataclass(frozen=True, eq=False)
class ScenarioWalk:
    """The value of every per-scenario quantity of formulation A for one fixed decision.

    Arrays have the scenario on the last axis. Slot arrays have the bench slot first; the
    position arrays have the outfield position (DEF, MID, FWD) first. These are the values
    the hint gives and the values the model must reach when the decision is fixed.
    """

    gk_start_appears: IntVector
    g: IntVector
    captain_appears: IntVector
    r: IntVector
    slot_appears: IntMatrix
    on_field: npt.NDArray[np.int64]
    empty: IntMatrix
    shortfall: npt.NDArray[np.int64]
    needed: IntMatrix
    admissible: IntMatrix
    z: IntMatrix
    u: IntMatrix
    m: npt.NDArray[np.int64]
    scores: IntVector

    @property
    def objective_int(self) -> int:
        return int(self.scores.sum())


# ---------------------------------------------------------------------------------------------
# Decision checks and the integer walk
# ---------------------------------------------------------------------------------------------


def validate_decision(problem: OfficialScoreProblem, decision: OfficialScoreDecision) -> None:
    """Refuse a decision the program could not have produced.

    The repository's scorer accepts a bench vice-captain; the model does not, so this check is
    the one that enforces the armband rule for decisions from outside the model (a hint).
    """

    failures: list[str] = []
    squad = tuple(decision.squad)
    starters = tuple(decision.starters)
    if len(squad) != SQUAD_SIZE or len(set(squad)) != SQUAD_SIZE:
        failures.append("squad size")
    if list(squad) != sorted(squad):
        failures.append("squad order")
    if len(starters) != STARTING_SIZE or len(set(starters)) != STARTING_SIZE:
        failures.append("starting size")
    if list(starters) != sorted(starters):
        failures.append("starter order")
    if failures:
        raise ScenarioValidationError("Illegal decision: " + ", ".join(failures) + ".")
    rows = [problem.players[problem.index_of(player_id)] for player_id in squad]
    position = {row.player_id: row.position for row in rows}
    if not set(starters) <= set(squad):
        raise ScenarioValidationError("Illegal decision: starters outside the squad.")
    for name in SQUAD_QUOTA:
        if sum(row.position == name for row in rows) != SQUAD_QUOTA[name]:
            failures.append(f"{name} quota")
        count = sum(position[player_id] == name for player_id in starters)
        if not STARTING_MIN[name] <= count <= STARTING_MAX[name]:
            failures.append(f"{name} formation")
    clubs = sorted(row.club for row in rows)
    if any(len(list(group)) > MAX_PER_CLUB for _, group in itertools.groupby(clubs)):
        failures.append("club cap")
    if sum(row.price_tenths for row in rows) > problem.budget_tenths:
        failures.append("budget")
    if decision.captain not in starters:
        failures.append("captain not a starter")
    if decision.vice not in starters or decision.vice == decision.captain:
        failures.append("vice-captain not another starter")
    bench = [player_id for player_id in squad if player_id not in starters]
    bench_gk = [player_id for player_id in bench if position[player_id] == GOALKEEPER]
    bench_outfield = [player_id for player_id in bench if position[player_id] != GOALKEEPER]
    if bench_gk != [decision.bench_gk]:
        failures.append("bench goalkeeper")
    if len(decision.bench_outfield) != BENCH_SLOTS or sorted(decision.bench_outfield) != sorted(
        bench_outfield
    ):
        failures.append("outfield bench")
    if failures:
        raise ScenarioValidationError("Illegal decision: " + ", ".join(failures) + ".")


def walk_scenarios(problem: OfficialScoreProblem, decision: OfficialScoreDecision) -> ScenarioWalk:
    """Score a fixed decision on every scenario by formulation A's own rules, vectorized.

    This is the walk the hint is built from and the check every solver incumbent is held to:
    a model whose objective disagrees with it for the incumbent's decision is refused.
    """

    validate_decision(problem, decision)
    appear = problem.appear.astype(np.int64)
    points = problem.points_milli
    scenarios = problem.scenario_count
    position = {player.player_id: player.position for player in problem.players}
    starter_rows = [problem.index_of(player_id) for player_id in decision.starters]
    keeper = next(
        problem.index_of(player_id)
        for player_id in decision.starters
        if position[player_id] == GOALKEEPER
    )
    backup = problem.index_of(decision.bench_gk)
    gk_start_appears = appear[keeper].copy()
    g = np.where(gk_start_appears == 0, points[backup], 0).astype(np.int64)

    counts = np.zeros((len(OUTFIELD), scenarios), dtype=np.int64)
    for player_id, row in zip(decision.starters, starter_rows, strict=True):
        if position[player_id] != GOALKEEPER:
            counts[OUTFIELD.index(position[player_id])] += appear[row]
    empty_now = OUTFIELD_STARTERS - counts.sum(axis=0)

    slot_appears = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    on_field = np.zeros((len(OUTFIELD), BENCH_SLOTS, scenarios), dtype=np.int64)
    empty = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    shortfall = np.zeros((len(OUTFIELD), BENCH_SLOTS, scenarios), dtype=np.int64)
    needed = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    admissible = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    z = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    u = np.zeros((BENCH_SLOTS, scenarios), dtype=np.int64)
    m = np.zeros((len(OUTFIELD), BENCH_SLOTS - 1, scenarios), dtype=np.int64)
    for slot, player_id in enumerate(decision.bench_outfield):
        row = problem.index_of(player_id)
        slot_position = OUTFIELD.index(position[player_id])
        on_field[:, slot] = counts
        empty[slot] = empty_now
        for index, minimum in enumerate(OUTFIELD_MINIMUM):
            shortfall[index, slot] = np.maximum(
                0, minimum - counts[index] - int(index == slot_position)
            )
        needed[slot] = shortfall[:, slot].sum(axis=0)
        admissible[slot] = (empty_now - 1 >= needed[slot]).astype(np.int64)
        slot_appears[slot] = appear[row]
        z[slot] = slot_appears[slot] * admissible[slot]
        u[slot] = np.where(z[slot] == 1, points[row], 0)
        if slot < BENCH_SLOTS - 1:
            m[slot_position, slot] = z[slot]
        counts = counts.copy()
        counts[slot_position] += z[slot]
        empty_now = empty_now - z[slot]

    captain = problem.index_of(decision.captain)
    vice = problem.index_of(decision.vice)
    captain_appears = appear[captain].copy()
    r = np.where(captain_appears == 0, points[vice], 0).astype(np.int64)
    scores = points[starter_rows].sum(axis=0) + points[captain] + g + u.sum(axis=0) + r
    return ScenarioWalk(
        gk_start_appears=gk_start_appears,
        g=g,
        captain_appears=captain_appears,
        r=r,
        slot_appears=slot_appears,
        on_field=on_field,
        empty=empty,
        shortfall=shortfall,
        needed=needed,
        admissible=admissible,
        z=z,
        u=u,
        m=m,
        scores=scores.astype(np.int64),
    )


def objective_int(problem: OfficialScoreProblem, decision: OfficialScoreDecision) -> int:
    """The in-sample objective of a decision: summed scenario scores in milli-points."""

    return walk_scenarios(problem, decision).objective_int


# ---------------------------------------------------------------------------------------------
# Formulation A
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class ScenarioVariables:
    """The variables of one scenario, named as in the issue."""

    gk_start_appears: cp_model.IntVar
    g: cp_model.IntVar
    captain_appears: cp_model.IntVar
    r: cp_model.IntVar
    slot_appears: tuple[cp_model.IntVar, ...]
    on_field: tuple[tuple[cp_model.IntVar, ...], ...]
    empty: tuple[cp_model.IntVar, ...]
    shortfall: tuple[tuple[cp_model.IntVar, ...], ...]
    needed: tuple[cp_model.IntVar, ...]
    admissible: tuple[cp_model.IntVar, ...]
    z: tuple[cp_model.IntVar, ...]
    u: tuple[cp_model.IntVar, ...]
    m: tuple[tuple[cp_model.IntVar, ...], ...]


@dataclass(frozen=True, eq=False)
class OfficialScoreModel:
    """A built formulation A model and the handles needed to hint, fix and read it.

    ``y[k][j]`` is outfield player ``outfield_rows[j]`` in bench slot k; goalkeepers carry no
    bench-order variable, which is the issue's ``y[i,k] = 0`` stated by omission.
    ``slot_position[p][k]`` is ``pos[p,k]``. ``on_field[p][0]`` is ``N1[p,w]``.
    """

    problem: OfficialScoreProblem
    model: cp_model.CpModel
    squad: tuple[cp_model.IntVar, ...]
    starters: tuple[cp_model.IntVar, ...]
    captain: tuple[cp_model.IntVar, ...]
    vice: tuple[cp_model.IntVar, ...]
    outfield_rows: tuple[int, ...]
    y: tuple[tuple[cp_model.IntVar, ...], ...]
    slot_position: tuple[tuple[cp_model.IntVar, ...], ...]
    scenarios: tuple[ScenarioVariables, ...]
    objective: cp_model.LinearExpr


def _check_integer_range(problem: OfficialScoreProblem) -> None:
    """Refuse a model whose sums could leave the range CP-SAT handles exactly.

    The objective is at most twice every player's summed |P| (starters and captain) plus, per
    scenario, five terms (g, three u, r) each bounded by that scenario's summed |P|. Every
    linear constraint's coefficient sum is bounded by one scenario's summed |P|.
    """

    absolute = np.abs(problem.points_milli)
    conservative = 7 * int(absolute.sum()) + 16 * problem.scenario_count
    if conservative > CP_SAT_SAFE_INTEGER_MAX:
        raise SolverExecutionError(
            "The official-score objective exceeds the safe CP-SAT integer range."
        )


def _optimization_config(problem: OfficialScoreProblem) -> OptimizationConfig:
    return OptimizationConfig(budget_tenths=problem.budget_tenths, deterministic_seed=0)


def _configured_solver(
    problem: OfficialScoreProblem,
    *,
    max_deterministic_time: float,
    max_time_in_seconds: float,
    linearization_level: int | None,
) -> cp_model.CpSolver:
    """A solver with the issue's fixed settings, and the linearization level if one is given.

    ``configure_solver`` sets one worker and seed 0. The issue fixes nothing about the
    linearization level, so ``None`` leaves CP-SAT's default (1). Level 2 puts the reified
    constraints into the linear relaxation; on small pools it proves the optimum about ten
    times sooner. Which level the run uses is for the design note to fix.
    """

    if not math.isfinite(max_deterministic_time) or max_deterministic_time <= 0:
        raise ScenarioValidationError("max_deterministic_time must be positive and finite.")
    if not math.isfinite(max_time_in_seconds) or max_time_in_seconds <= 0:
        raise ScenarioValidationError("max_time_in_seconds must be positive and finite.")
    if linearization_level is not None and linearization_level not in (0, 1, 2):
        raise ScenarioValidationError("linearization_level must be 0, 1 or 2.")
    solver = cp_model.CpSolver()
    configure_solver(
        solver, _optimization_config(problem), max_time_in_seconds, max_deterministic_time
    )
    if linearization_level is not None:
        solver.parameters.linearization_level = linearization_level
    return solver


def _players_frame(problem: OfficialScoreProblem) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "player_id": [player.player_id for player in problem.players],
            "position": [player.position for player in problem.players],
            "team_id": [player.club for player in problem.players],
            "price_tenths": [player.price_tenths for player in problem.players],
        }
    )


def _decision_variables(
    model: cp_model.CpModel, problem: OfficialScoreProblem
) -> tuple[
    list[cp_model.IntVar],
    list[cp_model.IntVar],
    list[cp_model.IntVar],
    list[cp_model.IntVar],
]:
    ids = problem.player_ids
    squad = [model.new_bool_var(f"x_{player_id}") for player_id in ids]
    starters = [model.new_bool_var(f"s_{player_id}") for player_id in ids]
    captain = [model.new_bool_var(f"c_{player_id}") for player_id in ids]
    vice = [model.new_bool_var(f"v_{player_id}") for player_id in ids]
    # The surrogate's constraints, unchanged: quotas, formation, club cap, budget.
    _add_decision_constraints(
        model, _players_frame(problem), _optimization_config(problem), squad, starters, captain
    )
    model.add(cp_model.LinearExpr.sum(vice) == 1)
    for index in range(len(ids)):
        model.add(vice[index] <= starters[index])
        model.add(vice[index] + captain[index] <= 1)
    return squad, starters, captain, vice


def _weighted(variables: list[cp_model.IntVar], weights: list[int]) -> cp_model.LinearExpr:
    return cp_model.LinearExpr.weighted_sum(variables, weights)


def _value_domain(values: list[int]) -> tuple[int, int]:
    """The smallest interval holding 0 and every value, the exact range of a 'Q or 0' term."""

    return min([0, *values]), max([0, *values])


def build_official_score_model(
    problem: OfficialScoreProblem, *, valid_cuts: bool = True
) -> OfficialScoreModel:
    """Build formulation A of issue #1393 for one week, arm and scenario draw.

    The objective, maximized in integer milli-points, is
    ``sum_i (s_i + c_i) sum_w P[i,w] + sum_w (g_w + sum_k u[k,w] + r_w)``; divided by
    ``1000 S`` it is the expected official score on the draw.

    ``valid_cuts`` adds inequalities every integer solution already satisfies, so the set of
    decisions and the value of each are unchanged; they only tighten the linear relaxation
    CP-SAT bounds the search with. Per scenario: ``g``, ``r`` and each ``u`` are at most their
    term's positive part (``sum max(0, P) * variable``) and at most 0 when their condition
    is off; a slot comes on only while an outfield place is empty (``z[k] <= E[k]``). On
    small pools they cut the time to a proof by about three times.
    """

    _check_integer_range(problem)
    model = cp_model.CpModel()
    ids = problem.player_ids
    positions = [player.position for player in problem.players]
    squad, starters, captain, vice = _decision_variables(model, problem)

    outfield_rows = [index for index, name in enumerate(positions) if name != GOALKEEPER]
    y = [
        [model.new_bool_var(f"y_{ids[row]}_{slot + 1}") for row in outfield_rows]
        for slot in range(BENCH_SLOTS)
    ]
    for slot in range(BENCH_SLOTS):
        model.add(cp_model.LinearExpr.sum(y[slot]) == 1)
    for column, row in enumerate(outfield_rows):
        model.add(
            cp_model.LinearExpr.sum([y[slot][column] for slot in range(BENCH_SLOTS)])
            == squad[row] - starters[row]
        )
    slot_position: list[list[cp_model.IntVar]] = []
    for name in OUTFIELD:
        per_slot: list[cp_model.IntVar] = []
        for slot in range(BENCH_SLOTS):
            variable = model.new_bool_var(f"pos_{name}_{slot + 1}")
            model.add(
                variable
                == cp_model.LinearExpr.sum(
                    [
                        y[slot][column]
                        for column, row in enumerate(outfield_rows)
                        if positions[row] == name
                    ]
                )
            )
            per_slot.append(variable)
        slot_position.append(per_slot)

    column_of = {row: column for column, row in enumerate(outfield_rows)}
    # 0 for a goalkeeper, 1 + the OUTFIELD index otherwise.
    position_code = [OUTFIELD.index(name) + 1 if name in OUTFIELD else 0 for name in positions]
    appear = problem.appear
    points = problem.points_milli
    scenario_variables: list[ScenarioVariables] = []
    scenario_terms: list[cp_model.IntVar] = []
    for scenario in range(problem.scenario_count):
        present = np.flatnonzero(appear[:, scenario]).tolist()
        present_points = [int(points[row, scenario]) for row in present]
        tag = f"_{scenario}"

        # Goalkeeper: g = GKb if the starting goalkeeper is absent, else 0.
        keepers = [row for row in present if position_code[row] == 0]
        keeper_points = [int(points[row, scenario]) for row in keepers]
        gk_start = model.new_bool_var("gks" + tag)
        model.add(gk_start == cp_model.LinearExpr.sum([starters[row] for row in keepers]))
        gk_bench_points = cp_model.LinearExpr.sum(
            [
                value * (squad[row] - starters[row])
                for row, value in zip(keepers, keeper_points, strict=True)
                if value != 0
            ]
        )
        low, high = _value_domain(keeper_points)
        g = model.new_int_var(low, high, "g" + tag)
        model.add(g == gk_bench_points).only_enforce_if(~gk_start)
        model.add(g == 0).only_enforce_if(gk_start)
        if valid_cuts:
            model.add(g <= high * (1 - gk_start))
            model.add(
                g
                <= cp_model.LinearExpr.sum(
                    [
                        value * (squad[row] - starters[row])
                        for row, value in zip(keepers, keeper_points, strict=True)
                        if value > 0
                    ]
                )
            )

        # Captain: r = V if the captain is absent, else 0.
        captain_appears = model.new_bool_var("cap" + tag)
        model.add(captain_appears == cp_model.LinearExpr.sum([captain[row] for row in present]))
        scoring = [
            (row, value) for row, value in zip(present, present_points, strict=True) if value != 0
        ]
        vice_points = _weighted([vice[row] for row, _ in scoring], [value for _, value in scoring])
        low, high = _value_domain(present_points)
        r = model.new_int_var(low, high, "r" + tag)
        model.add(r == vice_points).only_enforce_if(~captain_appears)
        model.add(r == 0).only_enforce_if(captain_appears)
        if valid_cuts:
            gains = [(row, value) for row, value in scoring if value > 0]
            model.add(r <= high * (1 - captain_appears))
            model.add(r <= _weighted([vice[row] for row, _ in gains], [v for _, v in gains]))

        # Appearing starters per outfield position, and the empty outfield places.
        on_field: list[list[cp_model.IntVar]] = []
        for index, name in enumerate(OUTFIELD):
            first = model.new_int_var(0, OUTFIELD_QUOTA[index], f"N_{name}_1" + tag)
            model.add(
                first
                == cp_model.LinearExpr.sum(
                    [starters[row] for row in present if position_code[row] == index + 1]
                )
            )
            on_field.append([first])
        empty = [model.new_int_var(0, OUTFIELD_STARTERS, "E_1" + tag)]
        model.add(
            empty[0]
            == OUTFIELD_STARTERS - cp_model.LinearExpr.sum([column[0] for column in on_field])
        )

        outfield_present = [row for row in present if position_code[row] != 0]
        outfield_points = [int(points[row, scenario]) for row in outfield_present]
        low, high = _value_domain(outfield_points)
        slot_appears: list[cp_model.IntVar] = []
        shortfall: list[list[cp_model.IntVar]] = [[] for _ in OUTFIELD]
        needed: list[cp_model.IntVar] = []
        admissible: list[cp_model.IntVar] = []
        z: list[cp_model.IntVar] = []
        u: list[cp_model.IntVar] = []
        m: list[list[cp_model.IntVar]] = [[] for _ in OUTFIELD]
        for slot in range(BENCH_SLOTS):
            label = f"_{slot + 1}" + tag
            columns = [column_of[row] for row in outfield_present]
            appears = model.new_bool_var("b" + label)
            model.add(appears == cp_model.LinearExpr.sum([y[slot][column] for column in columns]))
            slot_points = _weighted(
                [
                    y[slot][column]
                    for column, value in zip(columns, outfield_points, strict=True)
                    if value != 0
                ],
                [value for value in outfield_points if value != 0],
            )
            # D = sum_p max(0, min_p - N[p,k] - pos[p,k]): places the formation still needs.
            for index, minimum in enumerate(OUTFIELD_MINIMUM):
                short = model.new_int_var(0, minimum, f"d_{OUTFIELD[index]}" + label)
                model.add_max_equality(
                    short, [0, minimum - on_field[index][slot] - slot_position[index][slot]]
                )
                shortfall[index].append(short)
            need = model.new_int_var(0, sum(OUTFIELD_MINIMUM), "D" + label)
            model.add(need == cp_model.LinearExpr.sum([row[slot] for row in shortfall]))
            # Admission, as an equivalence: ok <=> E - 1 >= D.
            ok = model.new_bool_var("ok" + label)
            model.add(empty[slot] - need >= 1).only_enforce_if(ok)
            model.add(empty[slot] - need <= 0).only_enforce_if(~ok)
            # z = b AND ok, exact for Booleans.
            comes_on = model.new_bool_var("z" + label)
            model.add(comes_on <= appears)
            model.add(comes_on <= ok)
            model.add(comes_on >= appears + ok - 1)
            gained = model.new_int_var(low, high, "u" + label)
            model.add(gained == slot_points).only_enforce_if(comes_on)
            model.add(gained == 0).only_enforce_if(~comes_on)
            if valid_cuts:
                model.add(comes_on <= empty[slot])
                model.add(gained <= high * comes_on)
                model.add(
                    gained
                    <= _weighted(
                        [
                            y[slot][column]
                            for column, value in zip(columns, outfield_points, strict=True)
                            if value > 0
                        ],
                        [value for value in outfield_points if value > 0],
                    )
                )
            slot_appears.append(appears)
            needed.append(need)
            admissible.append(ok)
            z.append(comes_on)
            u.append(gained)
            if slot == BENCH_SLOTS - 1:
                continue
            # m = z AND pos, then N and E move to the next slot.
            following = f"_{slot + 2}" + tag
            for index, name in enumerate(OUTFIELD):
                moved = model.new_bool_var(f"m_{name}" + label)
                model.add(moved <= comes_on)
                model.add(moved <= slot_position[index][slot])
                model.add(moved >= comes_on + slot_position[index][slot] - 1)
                m[index].append(moved)
                count = model.new_int_var(0, OUTFIELD_QUOTA[index], f"N_{name}" + following)
                model.add(count == on_field[index][slot] + moved)
                on_field[index].append(count)
            remaining = model.new_int_var(0, OUTFIELD_STARTERS, "E" + following)
            model.add(remaining == empty[slot] - comes_on)
            empty.append(remaining)

        scenario_variables.append(
            ScenarioVariables(
                gk_start_appears=gk_start,
                g=g,
                captain_appears=captain_appears,
                r=r,
                slot_appears=tuple(slot_appears),
                on_field=tuple(tuple(row) for row in on_field),
                empty=tuple(empty),
                shortfall=tuple(tuple(row) for row in shortfall),
                needed=tuple(needed),
                admissible=tuple(admissible),
                z=tuple(z),
                u=tuple(u),
                m=tuple(tuple(row) for row in m),
            )
        )
        scenario_terms.extend((g, *u, r))

    totals = [int(value) for value in points.sum(axis=1).tolist()]
    objective = cp_model.LinearExpr.sum(
        [
            _weighted(starters, totals),
            _weighted(captain, totals),
            cp_model.LinearExpr.sum(scenario_terms),
        ]
    )
    model.maximize(objective)
    return OfficialScoreModel(
        problem=problem,
        model=model,
        squad=tuple(squad),
        starters=tuple(starters),
        captain=tuple(captain),
        vice=tuple(vice),
        outfield_rows=tuple(outfield_rows),
        y=tuple(tuple(row) for row in y),
        slot_position=tuple(tuple(row) for row in slot_position),
        scenarios=tuple(scenario_variables),
        objective=objective,
    )


def serialized_model(built: OfficialScoreModel) -> bytes:
    """The model in protobuf text format, the bytes its SHA-256 is taken of (item 8).

    The OR-Tools proto wrapper offers no binary serialization, and the protobuf runtime sits
    under ``google``, which the decision core may not import. The text format holds every
    field of the proto, so two models with equal text are the same model.
    """

    return str(built.model.Proto()).encode("utf-8")


def model_sha256(built: OfficialScoreModel) -> str:
    """SHA-256 of ``serialized_model``; the same inputs give the same digest.

    A hint is part of the proto, so take the digest before ``add_complete_hint`` (or record
    the hinted decision beside it).
    """

    return hashlib.sha256(serialized_model(built)).hexdigest()


def decision_values(
    built: OfficialScoreModel, decision: OfficialScoreDecision
) -> list[tuple[cp_model.IntVar, int]]:
    """Every model variable paired with its value under a fixed decision.

    The decision variables come from the decision, the scenario variables from the walk. The
    list covers every variable of the model, so a hint built from it is complete.
    """

    problem = built.problem
    walk = walk_scenarios(problem, decision)
    ids = problem.player_ids
    squad = set(decision.squad)
    starters = set(decision.starters)
    pairs: list[tuple[cp_model.IntVar, int]] = []
    for row, player_id in enumerate(ids):
        pairs.append((built.squad[row], int(player_id in squad)))
    for row, player_id in enumerate(ids):
        pairs.append((built.starters[row], int(player_id in starters)))
    for row, player_id in enumerate(ids):
        pairs.append((built.captain[row], int(player_id == decision.captain)))
    for row, player_id in enumerate(ids):
        pairs.append((built.vice[row], int(player_id == decision.vice)))
    slot_ids = list(decision.bench_outfield)
    for slot in range(BENCH_SLOTS):
        for column, row in enumerate(built.outfield_rows):
            pairs.append((built.y[slot][column], int(ids[row] == slot_ids[slot])))
    position = {player.player_id: player.position for player in problem.players}
    for index, name in enumerate(OUTFIELD):
        for slot in range(BENCH_SLOTS):
            pairs.append((built.slot_position[index][slot], int(position[slot_ids[slot]] == name)))
    for scenario, variables in enumerate(built.scenarios):
        pairs.extend(
            (
                (variables.gk_start_appears, int(walk.gk_start_appears[scenario])),
                (variables.g, int(walk.g[scenario])),
                (variables.captain_appears, int(walk.captain_appears[scenario])),
                (variables.r, int(walk.r[scenario])),
            )
        )
        for index in range(len(OUTFIELD)):
            for slot, variable in enumerate(variables.on_field[index]):
                pairs.append((variable, int(walk.on_field[index, slot, scenario])))
            for slot, variable in enumerate(variables.shortfall[index]):
                pairs.append((variable, int(walk.shortfall[index, slot, scenario])))
            for slot, variable in enumerate(variables.m[index]):
                pairs.append((variable, int(walk.m[index, slot, scenario])))
        for slot in range(BENCH_SLOTS):
            pairs.extend(
                (
                    (variables.empty[slot], int(walk.empty[slot, scenario])),
                    (variables.slot_appears[slot], int(walk.slot_appears[slot, scenario])),
                    (variables.needed[slot], int(walk.needed[slot, scenario])),
                    (variables.admissible[slot], int(walk.admissible[slot, scenario])),
                    (variables.z[slot], int(walk.z[slot, scenario])),
                    (variables.u[slot], int(walk.u[slot, scenario])),
                )
            )
    return pairs


def add_complete_hint(built: OfficialScoreModel, decision: OfficialScoreDecision) -> int:
    """Replace the model's hint by a complete one for this decision; return its objective."""

    # OR-Tools ships this method without annotations.
    built.model.clear_hints()  # type: ignore[no-untyped-call]
    for variable, value in decision_values(built, decision):
        built.model.add_hint(variable, value)
    return objective_int(built.problem, decision)


def fix_decision(built: OfficialScoreModel, decision: OfficialScoreDecision) -> None:
    """Fix x, s, c, v and the bench order, leaving every scenario variable to the model.

    Used to check that the model, with the decision fixed, scores it as the rules do
    (validation items 1 and 3). The scenario variables are left free on purpose: the check
    is that the constraints force them, which an equivalence must.
    """

    validate_decision(built.problem, decision)
    ids = built.problem.player_ids
    squad = set(decision.squad)
    starters = set(decision.starters)
    model = built.model
    for row, player_id in enumerate(ids):
        model.add(built.squad[row] == int(player_id in squad))
        model.add(built.starters[row] == int(player_id in starters))
        model.add(built.captain[row] == int(player_id == decision.captain))
        model.add(built.vice[row] == int(player_id == decision.vice))
    for slot in range(BENCH_SLOTS):
        for column, row in enumerate(built.outfield_rows):
            model.add(built.y[slot][column] == int(ids[row] == decision.bench_outfield[slot]))


# ---------------------------------------------------------------------------------------------
# Solving
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OfficialScoreResult:
    """The outcome of one solve.

    ``decision`` is the better, by in-sample objective, of the solver's incumbent (unless the
    wall clock stopped the search) and the hint; ``decision_source`` says which. ``bound_int``
    is CP-SAT's own bound, floored to an integer; the study's reported bound is the smaller of
    it and ``relaxation_bound``.
    """

    status: str
    solver_status_name: str
    decision: OfficialScoreDecision | None
    decision_source: str | None
    objective_int: int | None
    solver_objective_int: int | None
    hint_objective_int: int | None
    bound_int: int | None
    deterministic_work: float
    max_deterministic_time: float
    flags: tuple[str, ...]


def _proven_bound(solver: cp_model.CpSolver, raw_status: int) -> int | None:
    """CP-SAT's bound on a maximization, floored, when the status says one was proven.

    The objective is an integer, so the floor of a valid bound is still valid. After
    ``UNKNOWN`` the field may hold a default (0 was seen on a relaxation whose presolve never
    finished), which is not a bound, so nothing is returned.
    """

    if raw_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    bound = solver.best_objective_bound
    return math.floor(bound) if math.isfinite(bound) else None


def _read_decision(built: OfficialScoreModel, solver: cp_model.CpSolver) -> OfficialScoreDecision:
    ids = built.problem.player_ids
    position = [player.position for player in built.problem.players]

    def chosen(variables: tuple[cp_model.IntVar, ...]) -> list[int]:
        return [ids[row] for row, variable in enumerate(variables) if solver.value(variable) == 1]

    squad = chosen(built.squad)
    starters = chosen(built.starters)
    captains = chosen(built.captain)
    vices = chosen(built.vice)
    starter_set = set(starters)
    keepers = [
        player_id
        for player_id in squad
        if player_id not in starter_set and position[built.problem.index_of(player_id)] == "GK"
    ]
    bench_outfield: list[int] = []
    for slot in range(BENCH_SLOTS):
        occupants = [
            ids[built.outfield_rows[column]]
            for column, variable in enumerate(built.y[slot])
            if solver.value(variable) == 1
        ]
        if len(occupants) != 1:
            raise SolverExecutionError("CP-SAT returned a bench slot without one player.")
        bench_outfield.append(occupants[0])
    if len(captains) != 1 or len(vices) != 1 or len(keepers) != 1:
        raise SolverExecutionError("CP-SAT returned an incomplete decision.")
    decision = OfficialScoreDecision(
        squad=tuple(squad),
        starters=tuple(starters),
        captain=captains[0],
        vice=vices[0],
        bench_gk=keepers[0],
        bench_outfield=tuple(bench_outfield),
    )
    try:
        validate_decision(built.problem, decision)
    except ScenarioValidationError as error:
        raise SolverExecutionError(f"CP-SAT returned an illegal decision: {error}") from error
    return decision


def solve_official_score(
    built: OfficialScoreModel,
    *,
    max_deterministic_time: float,
    max_time_in_seconds: float,
    hint: OfficialScoreDecision | None = None,
    linearization_level: int | None = None,
) -> OfficialScoreResult:
    """Solve formulation A with the issue's fixed settings.

    One search worker and seed 0 (``configure_solver``), the deterministic limit as the
    binding limit, and the wall clock only as a safety stop. A ``FEASIBLE`` or ``UNKNOWN``
    end with deterministic work below the limit means the clock stopped the search: its
    incumbent depends on the machine, so it is not taken and the result is flagged.

    Every incumbent taken is re-scored by ``walk_scenarios``; a model objective that differs
    from the walk's is a modelling error and raises.
    """

    solver = _configured_solver(
        built.problem,
        max_deterministic_time=max_deterministic_time,
        max_time_in_seconds=max_time_in_seconds,
        linearization_level=linearization_level,
    )
    hint_objective: int | None = None
    if hint is not None:
        hint_objective = add_complete_hint(built, hint)
    raw_status = _solve(built.model, solver)
    status_name = _raw_status_name(raw_status)
    work = _deterministic_time_used(solver, raw_status)
    if raw_status == cp_model.OPTIMAL:
        status = STATUS_OPTIMAL
    elif raw_status == cp_model.FEASIBLE:
        status = STATUS_FEASIBLE
    elif raw_status == cp_model.UNKNOWN:
        status = STATUS_NO_INCUMBENT
    else:
        raise SolverExecutionError(f"CP-SAT ended {status_name} on the official-score model.")

    flags: list[str] = []
    stopped_by_clock = raw_status in (cp_model.FEASIBLE, cp_model.UNKNOWN) and work < (
        max_deterministic_time - DETERMINISTIC_LIMIT_TOLERANCE
    )
    if stopped_by_clock:
        flags.append(FLAG_WALL_CLOCK_STOP)

    solver_decision: OfficialScoreDecision | None = None
    solver_objective: int | None = None
    if raw_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        solver_decision = _read_decision(built, solver)
        solver_objective = int(solver.value(built.objective))
        walked = objective_int(built.problem, solver_decision)
        if walked != solver_objective:
            raise SolverExecutionError(
                "The official-score model disagrees with the walk on its own incumbent: "
                f"model {solver_objective}, walk {walked}."
            )
    bound_int = _proven_bound(solver, raw_status)

    decision: OfficialScoreDecision | None = None
    source: str | None = None
    value: int | None = None
    if solver_decision is not None and not stopped_by_clock:
        decision, source, value = solver_decision, "solver", solver_objective
    if hint is not None and hint_objective is not None:
        if solver_objective is not None and solver_objective < hint_objective:
            flags.append(FLAG_HINT_BETTER)
        if value is None or hint_objective > value:
            decision, source, value = hint, "hint", hint_objective
    return OfficialScoreResult(
        status=status,
        solver_status_name=status_name,
        decision=decision,
        decision_source=source,
        objective_int=value,
        solver_objective_int=solver_objective,
        hint_objective_int=hint_objective,
        bound_int=bound_int,
        deterministic_work=work,
        max_deterministic_time=max_deterministic_time,
        flags=tuple(flags),
    )


# ---------------------------------------------------------------------------------------------
# The relaxation bound
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RelaxationBound:
    """A valid upper bound on the in-sample optimum, and how it was obtained.

    ``bound_int`` is CP-SAT's proven bound on the relaxation, floored. Any proven bound of a
    relaxation bounds the original from above, so the value is valid whether or not the
    relaxation itself was solved to optimality.
    """

    bound_int: int | None
    status_name: str
    relaxed_objective_int: int | None
    deterministic_work: float
    pair_count: int


def relaxation_bound(
    problem: OfficialScoreProblem,
    *,
    max_deterministic_time: float,
    max_time_in_seconds: float,
    linearization_level: int | None = None,
    vice_pairs: bool = True,
) -> RelaxationBound:
    """Bound the official-score optimum by dropping the admission logic.

    Each term is replaced by an upper bound that is linear with pair variables:

    - ``u[k,w]`` by ``max(0, Q[k,w])``; summed over the slots this is
      ``sum_i (x_i - s_i) sum_w max(0, P[i,w])`` over outfield players, so no bench order is
      needed;
    - ``r[w]`` by ``(1 - C[w]) max(0, V[w])``; with a pair variable ``p[i,j] = c_i v_j`` this is
      ``sum_{i,j} p[i,j] sum_w (1 - a[i,w]) max(0, P[j,w])``;
    - ``g[w]`` by ``(1 - GKs[w]) max(0, GKb[w])``, the same with a pair ``q[i,j] = s_i (x_j - s_j)``
      over goalkeepers.

    A pair whose weight is 0 is left out, and the pair constraints are inequalities
    (``sum_j p[i,j] <= c_i``, ``sum_i p[i,j] <= v_j``): the weights are not negative, so this
    keeps every decision's value and the model stays a relaxation.

    The captain pairs number up to n(n - 1): about 275,000 on a pool of 600, too many for
    CP-SAT to presolve within a few deterministic units. ``vice_pairs=False`` drops them and
    bounds the vice-captain term of captain i by ``max_{j != i} sum_w (1 - a[i,w]) max(0,
    P[j,w])`` over the whole pool, a looser bound linear in ``c`` alone. The goalkeeper pairs
    are few and always kept.

    ``bound_int`` is ``None`` when CP-SAT ends ``UNKNOWN``: it then may not have proven any
    bound, and its reported value cannot be told apart from a default.
    """

    _check_integer_range(problem)
    model = cp_model.CpModel()
    squad, starters, captain, vice = _decision_variables(model, problem)
    appear = problem.appear.astype(np.int64)
    positive = np.maximum(problem.points_milli, 0)
    totals = [int(value) for value in problem.points_milli.sum(axis=1).tolist()]
    positions = [player.position for player in problem.players]
    ids = problem.player_ids
    # absent_positive[i, j] = sum_w (1 - a[i,w]) max(0, P[j,w]).
    absent_positive = (1 - appear) @ positive.T
    bench_value = positive.sum(axis=1)

    terms: list[cp_model.LinearExpr] = [_weighted(starters, totals), _weighted(captain, totals)]
    for row, name in enumerate(positions):
        if name != GOALKEEPER and int(bench_value[row]) != 0:
            terms.append(int(bench_value[row]) * (squad[row] - starters[row]))

    keeper_rows = [row for row, name in enumerate(positions) if name == GOALKEEPER]
    keeper_pairs: list[cp_model.IntVar] = []
    pair_count = 0
    for first in keeper_rows:
        for second in keeper_rows:
            weight = int(absent_positive[first, second])
            if first == second or weight == 0:
                continue
            pair = model.new_bool_var(f"q_{ids[first]}_{ids[second]}")
            model.add(pair <= starters[first])
            model.add(pair <= squad[second] - starters[second])
            keeper_pairs.append(pair)
            terms.append(weight * pair)
            pair_count += 1
    if keeper_pairs:
        model.add(cp_model.LinearExpr.sum(keeper_pairs) <= 1)

    if not vice_pairs:
        # The best vice-captain anywhere in the pool for each captain; the diagonal is not one.
        others = absent_positive.copy()
        np.fill_diagonal(others, 0)
        best_vice = [int(value) for value in others.max(axis=1).tolist()]
        terms.append(_weighted(captain, best_vice))
    by_captain: list[list[cp_model.IntVar]] = [[] for _ in ids]
    by_vice: list[list[cp_model.IntVar]] = [[] for _ in ids]
    for first in range(len(ids) if vice_pairs else 0):
        for second in range(len(ids)):
            weight = int(absent_positive[first, second])
            if first == second or weight == 0:
                continue
            pair = model.new_bool_var(f"p_{ids[first]}_{ids[second]}")
            by_captain[first].append(pair)
            by_vice[second].append(pair)
            terms.append(weight * pair)
            pair_count += 1
    for row in range(len(ids)):
        if by_captain[row]:
            model.add(cp_model.LinearExpr.sum(by_captain[row]) <= captain[row])
        if by_vice[row]:
            model.add(cp_model.LinearExpr.sum(by_vice[row]) <= vice[row])

    objective = cp_model.LinearExpr.sum(terms)
    model.maximize(objective)
    solver = _configured_solver(
        problem,
        max_deterministic_time=max_deterministic_time,
        max_time_in_seconds=max_time_in_seconds,
        linearization_level=linearization_level,
    )
    raw_status = _solve(model, solver)
    status_name = _raw_status_name(raw_status)
    if raw_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE, cp_model.UNKNOWN):
        raise SolverExecutionError(f"CP-SAT ended {status_name} on the relaxation.")
    relaxed: int | None = None
    if raw_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        relaxed = int(solver.value(objective))
    return RelaxationBound(
        bound_int=_proven_bound(solver, raw_status),
        status_name=status_name,
        relaxed_objective_int=relaxed,
        deterministic_work=_deterministic_time_used(solver, raw_status),
        pair_count=pair_count,
    )


# ---------------------------------------------------------------------------------------------
# The canonical lineup
# ---------------------------------------------------------------------------------------------


def _ranking(player: PoolPlayer) -> tuple[Decimal, tuple[int, str]]:
    """The surrogate's order: descending expected points, then the lower player id."""

    return (-player.expected_points, identifier_sort_key(player.player_id))


def canonical_lineup(
    problem: OfficialScoreProblem, decision: OfficialScoreDecision
) -> OfficialScoreDecision:
    """Keep the squad, eleven and captain; choose bench order and vice by the in-sample score.

    All six outfield bench orders and every other starter as vice-captain are scored by the
    walk. Among those of the highest score, the bench order whose players come in the
    surrogate's order (descending expected points, then the lower id) earliest wins, then the
    vice-captain first in that order. Players who never appear tie exactly, so a change that
    is only a tie resolves to the surrogate's own choice and is not reported as a change.
    """

    validate_decision(problem, decision)
    rows = {player.player_id: player for player in problem.players}
    vices = sorted(
        (player_id for player_id in decision.starters if player_id != decision.captain),
        key=lambda player_id: _ranking(rows[player_id]),
    )
    best: tuple[int, tuple[object, ...], OfficialScoreDecision] | None = None
    for order in itertools.permutations(decision.bench_outfield):
        for vice in vices:
            candidate = OfficialScoreDecision(
                squad=decision.squad,
                starters=decision.starters,
                captain=decision.captain,
                vice=vice,
                bench_gk=decision.bench_gk,
                bench_outfield=tuple(order),
            )
            value = objective_int(problem, candidate)
            key = (
                tuple(_ranking(rows[player_id]) for player_id in order),
                _ranking(rows[vice]),
            )
            if best is None or value > best[0] or (value == best[0] and key < best[1]):
                best = (value, key, candidate)
    if best is None:
        raise ScenarioValidationError("A decision needs a bench and a vice-captain candidate.")
    return best[2]


# ---------------------------------------------------------------------------------------------
# Conversions
# ---------------------------------------------------------------------------------------------


def frozen_squad_decision(
    problem: OfficialScoreProblem, decision: OfficialScoreDecision
) -> FrozenSquadDecision:
    """The decision as the repository's scorer reads it.

    ``starting_xi`` is in ascending id, the order the scorer walks absent starters in, and the
    bench is the goalkeeper first, then the outfield players in bench order.
    """

    validate_decision(problem, decision)
    rows = [problem.players[problem.index_of(player_id)] for player_id in decision.squad]
    squad = pd.DataFrame(
        {
            "player_id": [row.player_id for row in rows],
            "position": [row.position for row in rows],
            "team_id": [row.club for row in rows],
            "price_tenths": [row.price_tenths for row in rows],
        }
    )
    return FrozenSquadDecision(
        squad=squad,
        starting_xi=tuple(decision.starters),
        bench=(decision.bench_gk, *decision.bench_outfield),
        captain_id=decision.captain,
        vice_captain_id=decision.vice,
        completion_policy=COMPLETION_POLICY,
    )


def scenario_pool(problem: OfficialScoreProblem) -> ScenarioPool:
    """The problem as the study's numpy evaluator reads it (``official_score.ScenarioPool``).

    Points go over as ``milli / 1000``. The shortest float spelling of that value is the
    decimal itself, so the evaluator's own rounding gives back the same milli-points.
    """

    from squadopt.scenarios import official_score

    return official_score.ScenarioPool(
        player_ids=problem.player_ids,
        positions=tuple(player.position for player in problem.players),
        appear=problem.appear.astype(np.bool_),
        points=problem.points_milli.astype(np.float64) / 1000.0,
    )


def to_lineup_decision(
    problem: OfficialScoreProblem, decision: OfficialScoreDecision
) -> LineupDecision:
    """The decision as the study's numpy evaluator reads it (``official_score.LineupDecision``).

    Imported lazily so this module, its model and its tests do not depend on the evaluator.
    ``LineupDecision.from_pool`` reads the positions and the bench goalkeeper from the pool.
    """

    from squadopt.scenarios import official_score

    validate_decision(problem, decision)
    return official_score.LineupDecision.from_pool(
        scenario_pool(problem),
        squad=tuple(decision.squad),
        starters=tuple(decision.starters),
        captain=decision.captain,
        vice=decision.vice,
        bench_outfield=tuple(decision.bench_outfield),
    )

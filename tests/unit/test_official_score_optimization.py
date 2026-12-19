"""Formulation A of #1393 against the repository's scorer (validation items 3, 4, 5 and 8).

The reference everywhere is `score_frozen_squad_decision`, given each player's points rounded
to milli-points and the appearance indicator as minutes, as `score_component_scenario_decision`
does; its float total is read back as ``round(Decimal(repr(total)) * 1000)``.

The brute force (item 5) cannot call the scorer on every decision: one squad has 550 elevens,
6 bench orders and 110 captain pairs, and the scorer costs several milliseconds a call. It
uses `_reference_totals`, a vectorized copy of the scorer's own walk (absent starters in
`starting_xi` order, the first one whose replacement keeps the nominal formation legal), not
the count-only admission rule the model uses, so it is an independent check of that rule.
`test_reference_walk_matches_the_scorer` holds that copy to the scorer, and every brute-force
optimum is scored again by the scorer itself.

Solves pass ``linearization_level=2``, which proves these small optima about ten times sooner
than CP-SAT's default; the optimum does not depend on it.
"""

from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd
import pytest
from ortools.sat.python import cp_model

from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.optimization.models import SolverExecutionError
from squadopt.scenarios.models import ScenarioValidationError
from squadopt.scenarios.official_score_optimization import (
    FLAG_WALL_CLOCK_STOP,
    STATUS_OPTIMAL,
    OfficialScoreDecision,
    OfficialScoreProblem,
    PoolPlayer,
    add_complete_hint,
    build_official_score_model,
    canonical_lineup,
    decision_values,
    fix_decision,
    frozen_squad_decision,
    model_sha256,
    objective_int,
    relaxation_bound,
    serialized_model,
    solve_official_score,
    validate_decision,
    walk_scenarios,
)

CODE = {"GK": 0, "DEF": 1, "MID": 2, "FWD": 3}
MINIMUM = np.array([1, 3, 2, 1])
MAXIMUM = np.array([1, 5, 5, 3])
LEVEL = 2
PROOF_LIMIT = 200.0
SAFETY_SECONDS = 600.0


# ---------------------------------------------------------------------------------------------
# Pools, decisions and the scorer
# ---------------------------------------------------------------------------------------------


def _problem(
    seed: int,
    counts: dict[str, int],
    scenarios: int,
    *,
    clubs: int = 7,
    prices: tuple[int, int] = (45, 72),
    chances: tuple[float, ...] = (0.0, 0.3, 0.7, 0.9, 1.0),
    points: tuple[int, int] = (-3000, 12000),
) -> OfficialScoreProblem:
    """A seeded pool with the real quotas: ids ascend, some players never appear, some score
    below zero, and multiples of a point make exact ties between players."""

    rng = np.random.default_rng(seed)
    players: list[PoolPlayer] = []
    player_id = 100
    for position, count in counts.items():
        for _ in range(count):
            player_id += int(rng.integers(1, 4))
            players.append(
                PoolPlayer(
                    player_id=player_id,
                    position=position,
                    club=f"club{len(players) % clubs}",
                    price_tenths=int(rng.integers(prices[0], prices[1] + 1)),
                    expected_points=Decimal(int(rng.integers(0, 9000))) / 1000,
                )
            )
    players.sort(key=lambda player: player.player_id)
    chance = rng.choice(np.asarray(chances), size=len(players))
    appear = (rng.random((len(players), scenarios)) < chance[:, None]).astype(np.int8)
    raw = rng.integers(points[0], points[1] + 1, size=appear.shape)
    rounded = np.where(rng.random(appear.shape) < 0.3, (raw // 1000) * 1000, raw)
    milli = np.where(appear == 1, rounded, 0).astype(np.int64)
    return OfficialScoreProblem(tuple(players), appear, milli)


def _scorer_totals(problem: OfficialScoreProblem, decision: OfficialScoreDecision) -> list[int]:
    """Per-scenario milli-points by `score_frozen_squad_decision`."""

    frozen = frozen_squad_decision(problem, decision)
    rows = [problem.index_of(player_id) for player_id in decision.squad]
    totals: list[int] = []
    for scenario in range(problem.scenario_count):
        outcomes = pd.DataFrame(
            {
                "player_id": list(decision.squad),
                "total_points": [int(problem.points_milli[row, scenario]) / 1000 for row in rows],
                "minutes": [int(problem.appear[row, scenario]) for row in rows],
            }
        )
        total = score_frozen_squad_decision(frozen, outcomes).total_points
        totals.append(round(Decimal(repr(total)) * 1000))
    return totals


def _legal_squads(problem: OfficialScoreProblem) -> list[tuple[int, ...]]:
    by_position: dict[str, list[int]] = {name: [] for name in CODE}
    for row, player in enumerate(problem.players):
        by_position[player.position].append(row)
    quota = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
    squads: list[tuple[int, ...]] = []
    for parts in itertools.product(
        *(itertools.combinations(by_position[name], quota[name]) for name in CODE)
    ):
        rows = tuple(sorted(itertools.chain.from_iterable(parts)))
        players = [problem.players[row] for row in rows]
        if sum(player.price_tenths for player in players) > problem.budget_tenths:
            continue
        clubs = [player.club for player in players]
        if max(clubs.count(club) for club in clubs) > 3:
            continue
        squads.append(rows)
    return squads


def _elevens(problem: OfficialScoreProblem, squad: tuple[int, ...]) -> list[tuple[int, ...]]:
    code = [CODE[problem.players[row].position] for row in squad]
    keepers = [row for row, value in zip(squad, code, strict=True) if value == 0]
    outfield = [row for row, value in zip(squad, code, strict=True) if value != 0]
    elevens: list[tuple[int, ...]] = []
    for keeper in keepers:
        for combination in itertools.combinations(outfield, 10):
            counts = np.bincount(
                [CODE[problem.players[row].position] for row in combination], minlength=4
            )
            counts[0] = 1
            if ((counts >= MINIMUM) & (counts <= MAXIMUM)).all():
                elevens.append(tuple(sorted((keeper, *combination))))
    return elevens


def _random_decision(problem: OfficialScoreProblem, seed: int) -> OfficialScoreDecision:
    rng = np.random.default_rng(seed)
    by_position: dict[str, list[int]] = {name: [] for name in CODE}
    for row, player in enumerate(problem.players):
        by_position[player.position].append(row)
    quota = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
    formations = [
        (defenders, midfielders, 10 - defenders - midfielders)
        for defenders in range(3, 6)
        for midfielders in range(2, 6)
        if 1 <= 10 - defenders - midfielders <= 3
    ]
    ids = problem.player_ids
    for _ in range(10_000):
        squad = {
            name: sorted(rng.choice(by_position[name], size=quota[name], replace=False).tolist())
            for name in CODE
        }
        rows = sorted(itertools.chain.from_iterable(squad.values()))
        clubs = [problem.players[row].club for row in rows]
        price = sum(problem.players[row].price_tenths for row in rows)
        if price > problem.budget_tenths or max(clubs.count(club) for club in clubs) > 3:
            continue
        shape = formations[int(rng.integers(len(formations)))]
        keeper = int(rng.integers(2))
        starters = [squad["GK"][keeper]]
        for name, count in zip(("DEF", "MID", "FWD"), shape, strict=True):
            starters.extend(rng.choice(squad[name], size=count, replace=False).tolist())
        starters.sort()
        captain, vice = rng.choice(starters, size=2, replace=False).tolist()
        bench = [
            row for row in rows if row not in starters and problem.players[row].position != "GK"
        ]
        order = rng.permutation(bench).tolist()
        return OfficialScoreDecision(
            squad=tuple(ids[row] for row in rows),
            starters=tuple(ids[row] for row in starters),
            captain=ids[captain],
            vice=ids[vice],
            bench_gk=ids[squad["GK"][1 - keeper]],
            bench_outfield=tuple(ids[row] for row in order),
        )
    raise AssertionError("no legal decision drawn")


# ---------------------------------------------------------------------------------------------
# The brute-force reference: the scorer's walk, vectorized over elevens and scenarios
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Best:
    value: int
    decision: OfficialScoreDecision


def _reference_totals(
    problem: OfficialScoreProblem,
    squad: tuple[int, ...],
    elevens: list[tuple[int, ...]],
) -> tuple[npt.NDArray[np.int64], list[OfficialScoreDecision]]:
    """The best total of each eleven over bench orders and captain pairs, by the scorer's walk.

    For every eleven and bench order this walks the bench as `score_frozen_squad_decision`
    does: the goalkeeper swap first, then each outfield substitute who participated replaces
    the first absent outfield starter, in `starting_xi` order, whose replacement keeps the
    nominal formation legal. The captain bonus is the captain's points if he played, else the
    vice-captain's if he is in the final eleven and played.
    """

    appear = problem.appear.astype(bool)
    points = problem.points_milli
    code = np.asarray([CODE[player.position] for player in problem.players])
    ids = problem.player_ids
    count = len(elevens)
    scenarios = problem.scenario_count
    starters = np.asarray(elevens)
    bench = np.asarray([sorted(set(squad) - set(eleven)) for eleven in elevens])
    bench_code = code[bench]
    bench_keeper = bench[np.arange(count), np.argmax(bench_code == 0, axis=1)]
    bench_outfield = np.asarray([[row for row in line if code[row] != 0] for line in bench])
    played = appear[starters]
    scored = points[starters]
    starter_code = code[starters]
    nominal = np.stack([(starter_code == value).sum(axis=1) for value in range(4)], axis=1)
    keeper_column = np.argmax(starter_code == 0, axis=1)
    keeper_played = played[np.arange(count), keeper_column]
    swap = ~keeper_played & appear[bench_keeper]
    base = scored.sum(axis=(1, 2)) + np.where(swap, points[bench_keeper], 0).sum(axis=1)
    captain_part = scored.sum(axis=2)
    one_hot = np.eye(4, dtype=np.int64)

    best = np.full(count, np.iinfo(np.int64).min, dtype=np.int64)
    choice: list[tuple[tuple[int, ...], int, int]] = [((), 0, 0)] * count
    for order in itertools.permutations(range(3)):
        counts = np.broadcast_to(nominal[:, None, :], (count, scenarios, 4)).copy()
        missing = ~played & (starter_code != 0)[:, :, None]
        replaced = np.zeros_like(missing)
        bench_points = np.zeros(count, dtype=np.int64)
        for slot in order:
            substitute = bench_outfield[:, slot]
            participates = appear[substitute]
            placed = np.zeros((count, scenarios), dtype=bool)
            incoming = one_hot[code[substitute]][:, None, :]
            for column in range(11):
                trial = counts - one_hot[starter_code[:, column]][:, None, :] + incoming
                legal = ((trial >= MINIMUM) & (trial <= MAXIMUM)).all(axis=2)
                accepted = missing[:, column, :] & participates & ~placed & legal
                counts = np.where(accepted[:, :, None], trial, counts)
                missing[:, column, :] &= ~accepted
                replaced[:, column, :] |= accepted
                placed |= accepted
            bench_points += np.where(placed, points[substitute], 0).sum(axis=1)
        in_final = played & ~replaced
        vice_points = np.where(in_final, scored, 0)
        vice_part = np.einsum("ecs,evs->ecv", (~played).astype(np.int64), vice_points)
        bonus = captain_part[:, :, None] + vice_part
        bonus[:, np.arange(11), np.arange(11)] = np.iinfo(np.int64).min // 2
        flat = bonus.reshape(count, -1)
        pair = flat.argmax(axis=1)
        total = base + bench_points + flat[np.arange(count), pair]
        better = total > best
        for index in np.flatnonzero(better).tolist():
            choice[index] = (order, int(pair[index]) // 11, int(pair[index]) % 11)
        best = np.where(better, total, best)

    decisions: list[OfficialScoreDecision] = []
    for index, (order, captain, vice) in enumerate(choice):
        decisions.append(
            OfficialScoreDecision(
                squad=tuple(ids[row] for row in squad),
                starters=tuple(ids[row] for row in starters[index]),
                captain=ids[int(starters[index, captain])],
                vice=ids[int(starters[index, vice])],
                bench_gk=ids[int(bench_keeper[index])],
                bench_outfield=tuple(ids[int(bench_outfield[index, slot])] for slot in order),
            )
        )
    return best, decisions


def _brute_force(problem: OfficialScoreProblem) -> tuple[_Best, int]:
    best: _Best | None = None
    squads = _legal_squads(problem)
    for squad in squads:
        totals, decisions = _reference_totals(problem, squad, _elevens(problem, squad))
        index = int(totals.argmax())
        if best is None or int(totals[index]) > best.value:
            best = _Best(int(totals[index]), decisions[index])
    assert best is not None, "the pool has no legal squad"
    return best, len(squads)


# ---------------------------------------------------------------------------------------------
# Item 5: brute force on small pools
# ---------------------------------------------------------------------------------------------

# Formulation A is hard for CP-SAT even on these pools: a proof takes seconds at S = 5 and
# minutes at S = 20 on one worker, so only the smallest cases run in the fast suite.
BRUTE_FORCE_CASES = [
    pytest.param(11, {"GK": 2, "DEF": 6, "MID": 5, "FWD": 3}, 5, {}, id="16p-S5"),
    pytest.param(
        14,
        {"GK": 2, "DEF": 5, "MID": 6, "FWD": 3},
        8,
        {"chances": (0.0, 0.0, 0.5, 1.0), "points": (-6000, 6000)},
        id="16p-S8-blanks-and-negatives",
    ),
]

SLOW_BRUTE_FORCE_CASES = [
    pytest.param(
        10,
        {"GK": 2, "DEF": 6, "MID": 6, "FWD": 3},
        12,
        {"prices": (55, 75), "clubs": 5},
        id="17p-S12-budget-and-clubs",
    ),
    pytest.param(
        20,
        {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5},
        5,
        {"prices": (40, 110), "clubs": 6},
        id="22p-S5-budget",
    ),
    pytest.param(
        15,
        {"GK": 2, "DEF": 5, "MID": 5, "FWD": 4},
        50,
        {"chances": (0.0, 0.95, 1.0, 1.0)},
        id="16p-S50",
    ),
]


def _check_against_brute_force(problem: OfficialScoreProblem) -> None:
    best, squads = _brute_force(problem)
    assert squads >= 1
    built = build_official_score_model(problem)
    result = solve_official_score(
        built,
        max_deterministic_time=PROOF_LIMIT,
        max_time_in_seconds=SAFETY_SECONDS,
        linearization_level=LEVEL,
    )
    assert result.status == STATUS_OPTIMAL
    assert result.objective_int == best.value
    assert result.decision is not None
    # Both optima, scored by the repository's scorer itself.
    assert sum(_scorer_totals(problem, best.decision)) == best.value
    assert sum(_scorer_totals(problem, result.decision)) == best.value
    for vice_pairs in (True, False):
        bound = relaxation_bound(
            problem,
            max_deterministic_time=PROOF_LIMIT,
            max_time_in_seconds=SAFETY_SECONDS,
            linearization_level=LEVEL,
            vice_pairs=vice_pairs,
        )
        assert bound.bound_int is not None and bound.bound_int >= best.value
    assert result.bound_int is not None and result.bound_int >= best.value


@pytest.mark.parametrize(("seed", "counts", "scenarios", "options"), BRUTE_FORCE_CASES)
def test_optimum_equals_the_brute_force_maximum(
    seed: int, counts: dict[str, int], scenarios: int, options: dict[str, object]
) -> None:
    _check_against_brute_force(_problem(seed, counts, scenarios, **options))


@pytest.mark.slow
@pytest.mark.parametrize(("seed", "counts", "scenarios", "options"), SLOW_BRUTE_FORCE_CASES)
def test_optimum_equals_the_brute_force_maximum_on_larger_pools(
    seed: int, counts: dict[str, int], scenarios: int, options: dict[str, object]
) -> None:
    _check_against_brute_force(_problem(seed, counts, scenarios, **options))


def test_the_budget_and_the_club_cap_bind_in_the_brute_force_cases() -> None:
    """At least one pool loses squads to the budget or the club cap, so both are exercised."""

    problem = _problem(10, {"GK": 2, "DEF": 6, "MID": 6, "FWD": 3}, 12, prices=(55, 75), clubs=5)
    assert 1 <= len(_legal_squads(problem)) < 36
    problem = _problem(20, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 5, prices=(40, 110), clubs=6)
    assert 1 <= len(_legal_squads(problem)) < 3 * 21 * 21 * 10


def test_reference_walk_matches_the_scorer() -> None:
    """The brute force's walk equals `score_frozen_squad_decision`, eleven by eleven."""

    problem = _problem(31, {"GK": 2, "DEF": 6, "MID": 5, "FWD": 3}, 12)
    squad = _legal_squads(problem)[0]
    elevens = _elevens(problem, squad)
    rng = np.random.default_rng(5)
    picked = sorted(rng.choice(len(elevens), size=12, replace=False).tolist())
    totals, decisions = _reference_totals(problem, squad, [elevens[index] for index in picked])
    for total, decision in zip(totals.tolist(), decisions, strict=True):
        assert sum(_scorer_totals(problem, decision)) == total


# ---------------------------------------------------------------------------------------------
# Items 1 and 3, model side: a fixed decision is scored as the scorer scores it
# ---------------------------------------------------------------------------------------------


def _fixed_scores(
    problem: OfficialScoreProblem, decision: OfficialScoreDecision
) -> tuple[int, list[int]]:
    """Solve the model with only x, s, c, v and y fixed; read the per-scenario scores back."""

    built = build_official_score_model(problem)
    fix_decision(built, decision)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 60.0
    assert solver.solve(built.model) == cp_model.OPTIMAL
    rows = [problem.index_of(player_id) for player_id in decision.starters]
    captain = problem.index_of(decision.captain)
    scores: list[int] = []
    for scenario, variables in enumerate(built.scenarios):
        value = int(problem.points_milli[rows, scenario].sum())
        value += int(problem.points_milli[captain, scenario])
        value += solver.value(variables.g) + solver.value(variables.r)
        value += sum(solver.value(variable) for variable in variables.u)
        scores.append(value)
    return int(solver.objective_value), scores


def _hand_built() -> tuple[OfficialScoreProblem, OfficialScoreDecision]:
    """A 3-5-2 squad and one scenario per branch of the rules.

    Goalkeepers 1 (starts) and 2; defenders 3-5 start, 6 and 7 on the bench; midfielders
    8-12 start; forwards 13 and 14 start, 15 on the bench. Bench order 15, 6, 7. Captain 13,
    vice 8. Club "blank" holds 3, 9 and 14. A sixteenth player, 16, is in the pool only.
    """

    position = {1: "GK", 2: "GK", 16: "MID"}
    position.update(dict.fromkeys(range(3, 8), "DEF"))
    position.update(dict.fromkeys(range(8, 13), "MID"))
    position.update(dict.fromkeys(range(13, 16), "FWD"))
    club = {player_id: f"c{player_id % 5}" for player_id in range(1, 17)}
    for player_id in (3, 9, 14):
        club[player_id] = "blank"
    for player_id in (8, 13):
        club[player_id] = "c9"
    players = tuple(
        PoolPlayer(player_id, position[player_id], club[player_id], 60, Decimal(player_id))
        for player_id in range(1, 17)
    )
    absent = [
        set(),  # everyone plays
        {1},  # goalkeeper swap
        {1, 2},  # both goalkeepers absent
        {3},  # forward 15 blocked (two defenders), defender 6 admitted
        {3, 6},  # 15 blocked, 6 skipped, 7 admitted
        {8},  # forward 15 comes on with negative points
        {13},  # captain absent, vice present
        {13, 8},  # captain and vice absent
        {8, 4},  # vice absent, captain present
        {3, 9, 14},  # a blank week for a whole club
        {3, 4, 5, 13, 14},  # more absences than the bench can fill
    ]
    appear = np.ones((16, len(absent)), dtype=np.int8)
    for scenario, missing in enumerate(absent):
        for player_id in missing:
            appear[player_id - 1, scenario] = 0
    rng = np.random.default_rng(3)
    points = rng.integers(1000, 9000, size=appear.shape).astype(np.int64)
    points[15 - 1, 5] = -2500
    points = np.where(appear == 1, points, 0)
    decision = OfficialScoreDecision(
        squad=tuple(range(1, 16)),
        starters=(1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14),
        captain=13,
        vice=8,
        bench_gk=2,
        bench_outfield=(15, 6, 7),
    )
    return OfficialScoreProblem(players, appear, points), decision


def test_hand_built_branches_score_as_the_scorer_scores_them() -> None:
    problem, decision = _hand_built()
    expected = _scorer_totals(problem, decision)
    objective, per_scenario = _fixed_scores(problem, decision)
    assert per_scenario == expected
    assert objective == sum(expected)
    assert walk_scenarios(problem, decision).scores.tolist() == expected
    walk = walk_scenarios(problem, decision)
    # The branches the cases name: swap, blocked then admitted, skipped, negative, captain.
    assert walk.g[1] > 0 and walk.g[2] == 0
    assert walk.z[:, 3].tolist() == [0, 1, 0]
    assert walk.z[:, 4].tolist() == [0, 0, 1]
    assert walk.u[0, 5] == -2500
    assert walk.r[6] == problem.points_milli[8 - 1, 6] and walk.r[7] == 0 and walk.r[8] == 0


@pytest.mark.parametrize("seed", range(6))
def test_fixed_random_decision_scores_as_the_scorer(seed: int) -> None:
    """Item 3: the objective with the decision fixed is the scorer's sum, scenario by scenario."""

    problem = _problem(100 + seed, {"GK": 4, "DEF": 9, "MID": 9, "FWD": 6}, 15, prices=(40, 70))
    decision = _random_decision(problem, seed)
    expected = _scorer_totals(problem, decision)
    objective, per_scenario = _fixed_scores(problem, decision)
    assert per_scenario == expected
    assert objective == sum(expected) == objective_int(problem, decision)


# ---------------------------------------------------------------------------------------------
# Item 4: the hint, the bound and the wall clock
# ---------------------------------------------------------------------------------------------


def test_hint_is_complete_and_feasible() -> None:
    problem = _problem(41, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 20, prices=(40, 70))
    decision = _random_decision(problem, 1)
    built = build_official_score_model(problem)
    hinted = add_complete_hint(built, decision)
    proto = built.model.Proto()
    assert sorted(proto.solution_hint.vars) == list(range(len(proto.variables)))

    # Every variable at its hinted value is a solution of the model, of the walk's value.
    fixed = build_official_score_model(problem)
    for variable, value in decision_values(fixed, decision):
        fixed.model.add(variable == value)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    assert solver.solve(fixed.model) == cp_model.OPTIMAL
    assert int(solver.objective_value) == hinted == sum(_scorer_totals(problem, decision))


def test_result_is_never_below_the_hint() -> None:
    problem = _problem(42, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 20, prices=(40, 70))
    hint = canonical_lineup(problem, _random_decision(problem, 2))
    built = build_official_score_model(problem)
    result = solve_official_score(
        built, max_deterministic_time=0.5, max_time_in_seconds=SAFETY_SECONDS, hint=hint
    )
    assert result.hint_objective_int == objective_int(problem, hint)
    assert result.objective_int is not None and result.objective_int >= result.hint_objective_int
    assert result.decision is not None
    assert objective_int(problem, result.decision) == result.objective_int
    assert result.deterministic_work <= 0.5 + 0.5


def test_relaxation_bound_is_above_the_solver_optimum() -> None:
    problem = _problem(43, {"GK": 2, "DEF": 6, "MID": 5, "FWD": 4}, 6)
    result = solve_official_score(
        build_official_score_model(problem),
        max_deterministic_time=PROOF_LIMIT,
        max_time_in_seconds=SAFETY_SECONDS,
        linearization_level=LEVEL,
    )
    paired, unpaired = (
        relaxation_bound(
            problem,
            max_deterministic_time=PROOF_LIMIT,
            max_time_in_seconds=SAFETY_SECONDS,
            vice_pairs=vice_pairs,
        )
        for vice_pairs in (True, False)
    )
    assert result.status == STATUS_OPTIMAL and result.objective_int is not None
    assert paired.status_name == unpaired.status_name == "OPTIMAL"
    assert paired.bound_int is not None and unpaired.bound_int is not None
    # The pairs tighten the bound; both stay above the optimum.
    assert unpaired.bound_int >= paired.bound_int >= result.objective_int
    assert paired.pair_count > unpaired.pair_count


def test_a_wall_clock_stop_does_not_take_the_incumbent() -> None:
    problem = _problem(44, {"GK": 5, "DEF": 15, "MID": 15, "FWD": 10}, 60, prices=(40, 70))
    hint = _random_decision(problem, 3)
    result = solve_official_score(
        build_official_score_model(problem),
        max_deterministic_time=1000.0,
        max_time_in_seconds=0.001,
        hint=hint,
    )
    assert FLAG_WALL_CLOCK_STOP in result.flags
    assert result.status != STATUS_OPTIMAL
    assert result.decision == hint and result.decision_source == "hint"


# ---------------------------------------------------------------------------------------------
# The canonical lineup
# ---------------------------------------------------------------------------------------------


def test_canonical_lineup_is_the_in_sample_maximum_over_bench_and_vice() -> None:
    problem = _problem(51, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 30, prices=(40, 70))
    decision = _random_decision(problem, 4)
    canonical = canonical_lineup(problem, decision)
    assert canonical.squad == decision.squad and canonical.starters == decision.starters
    assert canonical.captain == decision.captain
    best = max(
        objective_int(
            problem,
            OfficialScoreDecision(
                decision.squad, decision.starters, decision.captain, vice, decision.bench_gk, order
            ),
        )
        for order in itertools.permutations(decision.bench_outfield)
        for vice in decision.starters
        if vice != decision.captain
    )
    assert objective_int(problem, canonical) == best
    assert sum(_scorer_totals(problem, canonical)) == best


def test_canonical_lineup_breaks_exact_ties_by_the_surrogate_rule() -> None:
    """Bench players who never appear and a captain who always plays tie every choice."""

    problem, decision = _hand_built()
    appear = problem.appear.copy()
    for player_id in (6, 7, 15):
        appear[player_id - 1] = 0
    appear[13 - 1] = 1
    points = np.where(appear == 1, np.maximum(problem.points_milli, 1000), 0)
    tied = OfficialScoreProblem(problem.players, appear, points)
    canonical = canonical_lineup(tied, decision)
    # Expected points equal the id here, so the rule orders by descending id.
    assert canonical.bench_outfield == (15, 7, 6)
    assert canonical.vice == 14


# ---------------------------------------------------------------------------------------------
# Item 8: determinism, and refusals
# ---------------------------------------------------------------------------------------------


def test_the_same_inputs_build_a_byte_identical_model(tmp_path: Path) -> None:
    first = build_official_score_model(_problem(61, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 25))
    second = build_official_score_model(_problem(61, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 25))
    assert serialized_model(first) == serialized_model(second)
    assert model_sha256(first) == model_sha256(second)
    assert model_sha256(first) == hashlib.sha256(serialized_model(first)).hexdigest()
    # The binary proto CP-SAT writes is identical too.
    first.model.export_to_file(str(tmp_path / "first.pb"))
    second.model.export_to_file(str(tmp_path / "second.pb"))
    assert (tmp_path / "first.pb").read_bytes() == (tmp_path / "second.pb").read_bytes()
    other = build_official_score_model(_problem(62, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 25))
    assert model_sha256(other) != model_sha256(first)


def test_solves_are_repeatable() -> None:
    problem = _problem(63, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 15, prices=(40, 70))
    results = [
        solve_official_score(
            build_official_score_model(problem),
            max_deterministic_time=0.3,
            max_time_in_seconds=SAFETY_SECONDS,
        )
        for _ in range(2)
    ]
    assert results[0].decision == results[1].decision
    assert results[0].objective_int == results[1].objective_int


def test_problem_refuses_bad_inputs() -> None:
    problem = _problem(71, {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}, 3)
    with pytest.raises(ScenarioValidationError, match="ascending"):
        OfficialScoreProblem(problem.players[::-1], problem.appear, problem.points_milli)
    points = problem.points_milli.copy()
    points[problem.appear == 0] = 5
    if bool((problem.appear == 0).any()):
        with pytest.raises(ScenarioValidationError, match="0 where"):
            OfficialScoreProblem(problem.players, problem.appear, points)
    with pytest.raises(ScenarioValidationError, match="shape"):
        OfficialScoreProblem(problem.players, problem.appear, problem.points_milli[:, :2])


def test_decision_check_refuses_a_bench_vice_captain() -> None:
    problem, decision = _hand_built()
    validate_decision(problem, decision)
    bench_vice = OfficialScoreDecision(
        decision.squad, decision.starters, decision.captain, 6, decision.bench_gk, (15, 6, 7)
    )
    with pytest.raises(ScenarioValidationError, match="vice-captain"):
        validate_decision(problem, bench_vice)


def test_model_refuses_points_beyond_the_safe_integer_range() -> None:
    problem, _ = _hand_built()
    points = problem.points_milli.copy()
    points[0, 0] = 1 << 60
    with pytest.raises(SolverExecutionError, match="safe CP-SAT integer range"):
        build_official_score_model(OfficialScoreProblem(problem.players, problem.appear, points))


def test_part_a_evaluator_agrees_when_present() -> None:
    """The converters hand the study's numpy evaluator the same decision and points."""

    official_score = pytest.importorskip("squadopt.scenarios.official_score")
    from squadopt.scenarios.official_score_optimization import scenario_pool, to_lineup_decision

    problem = _problem(81, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 20, prices=(40, 70))
    for seed in range(5):
        decision = _random_decision(problem, seed)
        lineup = to_lineup_decision(problem, decision)
        total = official_score.official_score_total_milli(lineup, scenario_pool(problem))
        assert total == objective_int(problem, decision)

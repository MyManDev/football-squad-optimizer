"""Formulation B of #1393: the exact inner step and the outer neighbourhood search.

The inner step must equal brute force over every lineup of a fixed squad. A literal brute force
scores 550 elevens x 6 bench orders x 110 captain pairs per squad, too many evaluator calls for
a unit test, so `_brute_force` uses the one fact of the rules that needs no search: the captain
bonus never changes who comes on, so a lineup's score is its score with any fixed captain pair,
minus that pair's bonus, plus the bonus of the pair it actually has. Every eleven and bench
order is still scored by the evaluator's own walk (`official_score_total_milli`, which walks
absent starters in identifier order, not the count-only rule the inner step uses), and every
captain pair by a direct sum over the scenarios. The optimum the inner step returns is also
scored once more, whole, by the evaluator.
"""

from __future__ import annotations

import itertools
from decimal import Decimal

import numpy as np
import pytest

from squadopt.scenarios.models import ScenarioValidationError
from squadopt.scenarios.official_score import official_score_total_milli
from squadopt.scenarios.official_score_optimization import (
    STATUS_OPTIMAL,
    OfficialScoreDecision,
    OfficialScoreProblem,
    PoolPlayer,
    build_official_score_model,
    canonical_lineup,
    objective_int,
    scenario_pool,
    solve_official_score,
    to_lineup_decision,
)
from squadopt.scenarios.official_score_search import (
    STOP_MAX_EVALUATIONS,
    STOP_NO_IMPROVING_SWAP,
    LineupSearch,
    best_lineup,
    candidate_lists,
    neighbourhood_search,
    surrogate_relineup,
)

QUOTA = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}


def _problem(
    seed: int,
    counts: dict[str, int],
    scenarios: int,
    *,
    clubs: int = 7,
    prices: tuple[int, int] = (45, 70),
    chances: tuple[float, ...] = (0.0, 0.3, 0.7, 0.9, 1.0),
) -> OfficialScoreProblem:
    """A seeded pool: some players never appear, some score below zero, and whole points make
    exact ties between players."""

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
                    expected_points=Decimal(int(rng.integers(0, 4))),
                )
            )
    players.sort(key=lambda player: player.player_id)
    chance = rng.choice(np.asarray(chances), size=len(players))
    appear = (rng.random((len(players), scenarios)) < chance[:, None]).astype(np.int8)
    raw = rng.integers(-3000, 12000, size=appear.shape)
    rounded = np.where(rng.random(appear.shape) < 0.5, (raw // 1000) * 1000, raw)
    return OfficialScoreProblem(tuple(players), appear, np.where(appear == 1, rounded, 0))


def _squad_problem(seed: int, scenarios: int) -> OfficialScoreProblem:
    return _problem(seed, QUOTA, scenarios, clubs=15)


def _brute_force(problem: OfficialScoreProblem, squad: tuple[int, ...]) -> int:
    """The best objective over every lineup of the squad (see the module docstring)."""

    pool = scenario_pool(problem)
    position = {player.player_id: player.position for player in problem.players}
    appear = problem.appear.astype(bool)
    points = problem.points_milli
    keepers = [player for player in squad if position[player] == "GK"]
    outfield = [player for player in squad if position[player] != "GK"]

    def bonus(captain: int, vice: int) -> int:
        row_c, row_v = problem.index_of(captain), problem.index_of(vice)
        return int(np.where(appear[row_c], points[row_c], points[row_v]).sum())

    best: int | None = None
    for keeper in keepers:
        backup = next(player for player in keepers if player != keeper)
        for bench in itertools.combinations(outfield, 3):
            starters = tuple(sorted((keeper, *(p for p in outfield if p not in bench))))
            counts = [sum(position[p] == name for p in starters) for name in ("DEF", "MID", "FWD")]
            if not (3 <= counts[0] <= 5 and 2 <= counts[1] <= 5 and 1 <= counts[2] <= 3):
                continue
            pair = max(bonus(c, v) for c in starters for v in starters if c != v)
            for order in itertools.permutations(bench):
                decision = OfficialScoreDecision(
                    squad, starters, starters[0], starters[1], backup, tuple(order)
                )
                walked = official_score_total_milli(to_lineup_decision(problem, decision), pool)
                value = walked - bonus(starters[0], starters[1]) + pair
                best = value if best is None else max(best, value)
    assert best is not None
    return best


@pytest.mark.parametrize(("seed", "scenarios"), [(0, 6), (1, 9)])
def test_the_inner_step_equals_brute_force(seed: int, scenarios: int) -> None:
    problem = _squad_problem(seed, scenarios)
    result = best_lineup(problem, problem.player_ids)
    assert result.objective_int == _brute_force(problem, problem.player_ids)
    pool = scenario_pool(problem)
    lineup = to_lineup_decision(problem, result.decision)
    assert official_score_total_milli(lineup, pool) == result.objective_int
    assert objective_int(problem, result.decision) == result.objective_int


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(2, 10))
def test_the_inner_step_equals_brute_force_on_more_squads(seed: int) -> None:
    problem = _squad_problem(seed, 4 + 3 * (seed % 4))
    result = best_lineup(problem, problem.player_ids)
    assert result.objective_int == _brute_force(problem, problem.player_ids)


@pytest.mark.parametrize(
    ("seed", "scenarios"),
    [
        (11, 4),
        pytest.param(12, 8, marks=pytest.mark.slow),
        pytest.param(13, 12, marks=pytest.mark.slow),
    ],
)
def test_the_inner_step_equals_formulation_a_with_the_squad_fixed(
    seed: int, scenarios: int
) -> None:
    """A pool of exactly one legal squad fixes formulation A's squad to it."""

    problem = _squad_problem(seed, scenarios)
    built = build_official_score_model(problem)
    solved = solve_official_score(
        built, max_deterministic_time=200.0, max_time_in_seconds=600.0, linearization_level=2
    )
    assert solved.status == STATUS_OPTIMAL
    assert best_lineup(problem, problem.player_ids).objective_int == solved.objective_int


def test_the_inner_step_works_inside_a_larger_pool() -> None:
    problem = _problem(3, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 4}, 10)
    by_position: dict[str, list[int]] = {name: [] for name in QUOTA}
    for player in problem.players:
        by_position[player.position].append(player.player_id)
    squad = tuple(
        sorted(
            itertools.chain.from_iterable(by_position[name][1 : 1 + QUOTA[name]] for name in QUOTA)
        )
    )
    result = best_lineup(problem, squad)
    assert result.decision.squad == squad
    assert result.objective_int == _brute_force(problem, squad)


def test_a_threshold_only_reports_a_lineup_above_it() -> None:
    problem = _squad_problem(4, 10)
    search = LineupSearch(problem)
    exact = search.best(problem.player_ids)
    assert exact is not None
    assert search.best(problem.player_ids, threshold=exact.objective_int) is None
    below = search.best(problem.player_ids, threshold=exact.objective_int - 1)
    assert below is not None
    assert below.objective_int == exact.objective_int
    assert below.decision == exact.decision


def test_the_canonical_lineup_of_an_inner_step_decision_is_itself() -> None:
    """Ties among bench orders and vice-captains follow the surrogate's rule in both."""

    for seed in range(5):
        problem = _problem(seed, QUOTA, 6, clubs=15, chances=(0.0, 0.0, 1.0))
        decision = best_lineup(problem, problem.player_ids).decision
        assert canonical_lineup(problem, decision) == decision


def test_the_inner_step_refuses_a_squad_off_the_quotas() -> None:
    problem = _problem(5, {"GK": 3, "DEF": 6, "MID": 5, "FWD": 3}, 4)
    keepers = [p.player_id for p in problem.players if p.position == "GK"]
    defenders = [p.player_id for p in problem.players if p.position == "DEF"]
    others = [p.player_id for p in problem.players if p.position in ("MID", "FWD")]
    with pytest.raises(ScenarioValidationError, match="quotas"):
        LineupSearch(problem).best((*keepers, *defenders[:4], *others))


def test_the_relineup_is_the_inner_step_on_the_squad() -> None:
    problem = _squad_problem(6, 7)
    assert surrogate_relineup(problem, problem.player_ids) == best_lineup(
        problem, problem.player_ids
    )


# ---------------------------------------------------------------------------------------------
# The outer search
# ---------------------------------------------------------------------------------------------


def _search_pool(seed: int) -> tuple[OfficialScoreProblem, tuple[int, ...], dict[int, int]]:
    """A pool of 22 with a start squad that keeps the budget and the club cap."""

    problem = _problem(seed, {"GK": 3, "DEF": 7, "MID": 7, "FWD": 5}, 8, clubs=6, prices=(45, 62))
    clubs: dict[str, int] = {}
    left = dict(QUOTA)
    start: list[int] = []
    for player in problem.players:
        if left[player.position] and clubs.get(player.club, 0) < 3:
            start.append(player.player_id)
            left[player.position] -= 1
            clubs[player.club] = clubs.get(player.club, 0) + 1
    assert len(start) == 15
    rank = {player.player_id: index for index, player in enumerate(reversed(problem.players))}
    return problem, tuple(start), rank


def _feasible(problem: OfficialScoreProblem, squad: tuple[int, ...]) -> bool:
    rows = [problem.players[problem.index_of(player)] for player in squad]
    clubs = [row.club for row in rows]
    return (
        sum(row.price_tenths for row in rows) <= problem.budget_tenths
        and max(clubs.count(club) for club in clubs) <= 3
    )


@pytest.mark.parametrize("seed", [20, 21])
def test_the_search_ends_at_a_squad_no_one_player_swap_improves(seed: int) -> None:
    problem, start, rank = _search_pool(seed)
    assert _feasible(problem, start)
    result = neighbourhood_search(problem, start, rank)
    assert result.stop_reason == STOP_NO_IMPROVING_SWAP
    assert result.objective_int >= result.start_objective_int
    assert result.start_objective_int == best_lineup(problem, start).objective_int
    assert objective_int(problem, result.decision) == result.objective_int
    squad = result.decision.squad
    position = {player.player_id: player.position for player in problem.players}
    for outgoing in squad:
        for incoming in problem.player_ids:
            if incoming in squad or position[incoming] != position[outgoing]:
                continue
            neighbour = tuple(sorted((*(p for p in squad if p != outgoing), incoming)))
            if _feasible(problem, neighbour):
                assert best_lineup(problem, neighbour).objective_int <= result.objective_int


def test_the_search_is_deterministic_and_stops_at_its_count() -> None:
    problem, start, rank = _search_pool(22)
    assert _feasible(problem, start)
    first = neighbourhood_search(problem, start, rank)
    assert neighbourhood_search(problem, start, rank) == first
    capped = neighbourhood_search(problem, start, rank, max_evaluations=3)
    assert capped.stop_reason == STOP_MAX_EVALUATIONS
    assert capped.evaluations == 3
    assert capped.objective_int >= capped.start_objective_int


def test_the_search_refuses_an_infeasible_start_and_a_missing_rank() -> None:
    problem, start, rank = _search_pool(23)
    poor = OfficialScoreProblem(problem.players, problem.appear, problem.points_milli, 600)
    with pytest.raises(ScenarioValidationError, match="budget or the club cap"):
        neighbourhood_search(poor, start, rank)
    with pytest.raises(ScenarioValidationError, match="stable_rank"):
        neighbourhood_search(problem, start, {start[0]: 0})


def test_candidate_lists_are_the_top_players_by_summed_points() -> None:
    problem, _, rank = _search_pool(24)
    lists = candidate_lists(problem, rank, length=2)
    totals = problem.points_milli.sum(axis=1)
    for name, rows in lists.items():
        assert len(rows) == 2
        same = [row for row, player in enumerate(problem.players) if player.position == name]
        assert sorted(int(totals[row]) for row in rows) == sorted(
            sorted((int(totals[row]) for row in same), reverse=True)[:2]
        )

"""Pick a squad by its expected official score with a search (issue #1393, formulation B).

Formulation A states the whole decision as one CP-SAT model, which on a full pool and a few
hundred scenarios may not prove its optimum within the week's limit. This module gives the
cheaper route the issue describes, with no solver:

- an exact inner step that, for one fixed squad, finds the best eleven, captain, vice-captain
  and bench order by enumeration with decomposition;
- an outer neighbourhood search over squads that scores every squad by that inner step.

The inner step is exact; the outer search is not, and gives no proof. Its result is a lower
bound on formulation A's optimum, used as A's warm start and, if the pilot rule says so, as the
run's method.

Why the inner step can enumerate. A 2/5/5/3 squad has 2 x 275 legal elevens. Given the eleven,
the bench term does not depend on the captain pair and the captain term does not depend on the
bench order, so each eleven is scored as its starters' summed points, plus the goalkeeper term,
plus its best bench order (6, walked over the scenarios), plus its best captain and vice-captain
pair (110, read off one 15 x 15 matrix). The bench walk is the costly part, and an eleven whose
upper bound cannot beat the best found so far is never walked.

Everything is integer milli-points, the units of formulation A's objective, so the inner step's
objective is exactly what ``official_score_optimization.objective_int`` and
``official_score.official_score_total_milli`` give for the decision it returns.

Ties are broken so that the result never depends on the pruning: among elevens of equal value
the first in a fixed enumeration order wins, and the bench order and the captain pair follow
the surrogate's own rule (descending expected points, then the lower player id), which is the
rule ``canonical_lineup`` applies, so the canonical lineup of an inner-step decision is the
decision itself.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from squadopt.contracts import identifier_sort_key
from squadopt.scenarios.models import ScenarioValidationError
from squadopt.scenarios.official_score_optimization import (
    GOALKEEPER,
    MAX_PER_CLUB,
    OUTFIELD,
    OUTFIELD_MINIMUM,
    SQUAD_QUOTA,
    SQUAD_SIZE,
    OfficialScoreDecision,
    OfficialScoreProblem,
    validate_decision,
)

SEARCH_VERSION: Final = "autosub_official_score_formulation_b_v1"
#: Candidate list length per position for two-player swaps, fixed by the design note.
CANDIDATES_PER_POSITION: Final = 12
#: The outer search's stop count of evaluated squads, fixed by the design note.
MAX_EVALUATIONS: Final = 200_000

STOP_NO_IMPROVING_SWAP: Final = "no_improving_swap"
STOP_MAX_EVALUATIONS: Final = "max_evaluations"

_OUTFIELD_COUNT: Final = 13
_BENCH_OUTFIELD: Final = 3
#: Every choice of three outfield bench players among a squad's 13, in lexicographic order.
_COMBINATIONS: Final = np.array(list(itertools.combinations(range(_OUTFIELD_COUNT), 3)), np.intp)
#: The six orders of three bench slots, in lexicographic order.
_ORDERS: Final = np.array(list(itertools.permutations(range(_BENCH_OUTFIELD))), dtype=np.intp)
#: Formation minimum of DEF, MID and FWD as a column, for the count-only admission test.
_MINIMUM: Final = np.array(OUTFIELD_MINIMUM, dtype=np.int16)[:, None]
#: Rank spread used to fold a two-rank tie-break into one integer key.
_RANK_BASE: Final = 16
#: Elevens whose bench walk is computed in one vectorized batch.
_CHUNK: Final = 24


@dataclass(frozen=True, slots=True)
class InnerResult:
    """The best lineup of one squad and its exact in-sample objective in milli-points.

    ``walked`` counts the elevens whose bench orders were walked over the scenarios and
    ``pruned`` those dismissed by their upper bound; they describe the work, not the answer.
    """

    decision: OfficialScoreDecision
    objective_int: int
    walked: int
    pruned: int


@dataclass(frozen=True, slots=True)
class SearchResult:
    """The outer search's incumbent and why it stopped.

    ``evaluations`` counts the squads the inner step was run on (cache hits are not counted),
    the start squad included. ``stop_reason`` is ``no_improving_swap`` when a full pass over
    the neighbourhood found no better squad and ``max_evaluations`` when the count ran out.
    """

    decision: OfficialScoreDecision
    objective_int: int
    start_objective_int: int
    evaluations: int
    improvements: int
    stop_reason: str


class LineupSearch:
    """The exact inner step of formulation B on one week's problem.

    Arrays that do not depend on the squad (appearance, milli-points, each player's summed and
    positive points, and his rank by the surrogate's order) are computed once here.
    """

    def __init__(self, problem: OfficialScoreProblem) -> None:
        if not isinstance(problem, OfficialScoreProblem):
            raise ScenarioValidationError("problem must be an OfficialScoreProblem.")
        self.problem = problem
        self._appear = problem.appear.astype(np.bool_)
        self._points = problem.points_milli
        self._totals: npt.NDArray[np.int64] = self._points.sum(axis=1, dtype=np.int64)
        self._positive = np.maximum(self._points, 0)
        self._code = np.array(
            [
                0 if player.position == GOALKEEPER else OUTFIELD.index(player.position) + 1
                for player in problem.players
            ],
            dtype=np.intp,
        )
        ordered = sorted(
            range(len(problem.players)),
            key=lambda row: (
                -problem.players[row].expected_points,
                identifier_sort_key(problem.players[row].player_id),
            ),
        )
        rank = np.empty(len(problem.players), dtype=np.int64)
        rank[np.array(ordered, dtype=np.intp)] = np.arange(len(ordered))
        self._rank = rank

    @property
    def totals(self) -> npt.NDArray[np.int64]:
        """Each player's points summed over the scenarios, in milli-points, by pool row."""

        return self._totals

    def rows_of(self, squad: Sequence[int]) -> tuple[int, ...]:
        """Pool rows of a squad given as player ids, ascending, refusing a wrong shape."""

        rows = tuple(sorted(self.problem.index_of(int(player)) for player in squad))
        if len(rows) != SQUAD_SIZE or len(set(rows)) != SQUAD_SIZE:
            raise ScenarioValidationError("A squad must hold 15 distinct pool players.")
        codes = self._code[list(rows)]
        quota = (SQUAD_QUOTA[GOALKEEPER], *(SQUAD_QUOTA[name] for name in OUTFIELD))
        if tuple(int((codes == code).sum()) for code in range(4)) != quota:
            raise ScenarioValidationError(
                "A squad must use the 2 GK / 5 DEF / 5 MID / 3 FWD quotas."
            )
        return rows

    def best(self, squad: Sequence[int], *, threshold: int | None = None) -> InnerResult | None:
        """Return the squad's best lineup, or ``None`` if none scores above ``threshold``.

        With a threshold the step stops as soon as no eleven's bound exceeds it, which is how
        the outer search asks "does this squad beat the incumbent?" cheaply; when the answer is
        yes the lineup returned is still the squad's exact optimum. Only formation and quotas
        are checked here, not budget or club cap: those are properties of the squad, which the
        outer search filters before asking.
        """

        return self._best_rows(self.rows_of(squad), threshold)

    def _best_rows(self, rows: tuple[int, ...], threshold: int | None) -> InnerResult | None:
        index = np.array(rows, dtype=np.intp)
        appear = self._appear[index]
        points = self._points[index]
        totals = self._totals[index]
        code = self._code[index]
        # Ranks within the squad (0 to 14), so two or three of them fold into one integer key.
        rank = np.argsort(np.argsort(self._rank[index], kind="stable"), kind="stable")

        # M[i, j] = sum_w P[i,w] + (1 - a[i,w]) P[j,w]: captain i, vice-captain j.
        absent = (~appear).astype(np.int64)
        absent_points = absent @ points.T
        pair = totals[:, None] + absent_points
        keepers = np.flatnonzero(code == 0)
        outfield = np.flatnonzero(code != 0)
        outfield_code = code[outfield] - 1

        bench_rows = outfield[_COMBINATIONS]
        bench_code = outfield_code[_COMBINATIONS]
        legal = ((bench_code == 0).sum(axis=1) <= 2) & ((bench_code == 2).sum(axis=1) <= 2)
        combinations = np.flatnonzero(legal)
        bench_rows = bench_rows[combinations]
        bench_code = bench_code[combinations]

        # Upper bound of the bench term. The issue's bound is each bench player's positive
        # points summed over all scenarios. In one scenario, though, no more substitutes come
        # on than there are absent outfield starters, so the bench adds at most the largest
        # min(open places, 3) of its players' positive points there. That is never above the
        # issue's bound and still never below the bench term, so pruning by it stays exact.
        absent_outfield = absent[outfield]
        open_place = absent_outfield.sum(axis=0)[None, :] - absent_outfield[
            _COMBINATIONS[combinations]
        ].sum(axis=1)
        positive = np.maximum(points, 0)[bench_rows]
        everything = positive.sum(axis=1)
        largest = (positive.max(axis=1), everything - positive.min(axis=1), everything)
        taken = np.minimum(open_place, _BENCH_OUTFIELD)
        bench_bound = np.select(
            [taken == 1, taken == 2, taken == 3], largest, default=np.int64(0)
        ).sum(axis=1)

        outfield_total = int(totals[outfield].sum())
        bench_totals = totals[bench_rows].sum(axis=1)
        starters_outfield = outfield_total - bench_totals
        keeper_term = np.array(
            [absent_points[keepers[0], keepers[1]], absent_points[keepers[1], keepers[0]]],
            dtype=np.int64,
        )

        # Starter masks of every eleven, goalkeeper choice first, then the bench combination.
        combos = len(combinations)
        by_keeper = np.zeros((2, combos, SQUAD_SIZE), dtype=np.bool_)
        by_keeper[:, :, outfield] = True
        by_keeper[:, np.arange(combos)[:, None], bench_rows] = False
        by_keeper[0, :, keepers[0]] = True
        by_keeper[1, :, keepers[1]] = True
        mask = by_keeper.reshape(2 * combos, SQUAD_SIZE)
        floor = np.int64(np.iinfo(np.int64).min // 4)
        masked = np.where(mask[:, :, None] & mask[:, None, :], pair[None, :, :], floor)
        diagonal = np.arange(SQUAD_SIZE)
        masked[:, diagonal, diagonal] = floor
        best_pair = masked.reshape(2 * combos, -1).max(axis=1)

        combo_of = np.tile(np.arange(combos), 2)
        keeper_of = np.repeat(np.arange(2), combos)
        base = (
            starters_outfield[combo_of]
            + totals[keepers][keeper_of]
            + keeper_term[keeper_of]
            + best_pair
        )
        bound = base + bench_bound[combo_of]

        best_value = threshold if threshold is not None else None
        best_eleven = -1
        bench_value = np.zeros(combos, dtype=np.int64)
        bench_order = np.zeros(combos, dtype=np.intp)
        known = np.zeros(combos, dtype=np.bool_)
        order = np.lexsort((np.arange(2 * combos), -bound))
        walked = 0
        position = 0
        while position < len(order):
            if best_value is not None and int(bound[order[position]]) < best_value:
                break
            chunk = order[position : position + _CHUNK]
            position += len(chunk)
            if best_value is not None:
                chunk = chunk[bound[chunk] >= best_value]
            needed = np.unique(combo_of[chunk])
            needed = needed[~known[needed]]
            if needed.size:
                values, orders = self._walk(
                    appear, points, code, rank, outfield, bench_rows[needed], bench_code[needed]
                )
                bench_value[needed] = values
                bench_order[needed] = orders
                known[needed] = True
                walked += int(needed.size)
            for eleven in chunk.tolist():
                ceiling = int(bound[eleven])
                if best_value is not None and (
                    ceiling < best_value
                    or (ceiling == best_value and (best_eleven < 0 or eleven > best_eleven))
                ):
                    continue
                value = int(base[eleven]) + int(bench_value[combo_of[eleven]])
                if (
                    best_value is None
                    or value > best_value
                    or (value == best_value and best_eleven >= 0 and eleven < best_eleven)
                ):
                    best_value, best_eleven = value, eleven
        pruned = 2 * combos - int(known[combo_of].sum())
        if best_eleven < 0 or best_value is None:
            return None

        combo = int(combo_of[best_eleven])
        keeper = int(keepers[keeper_of[best_eleven]])
        starters_mask = mask[best_eleven]
        starters = np.flatnonzero(starters_mask)
        captain, vice = self._pair(pair, rank, starters)
        slots = bench_rows[combo][_ORDERS[bench_order[combo]]]
        ids = self.problem.player_ids
        squad_ids = tuple(ids[rows[local]] for local in range(SQUAD_SIZE))
        decision = OfficialScoreDecision(
            squad=squad_ids,
            starters=tuple(ids[rows[int(local)]] for local in starters),
            captain=ids[rows[captain]],
            vice=ids[rows[vice]],
            bench_gk=ids[rows[int(keepers[keepers != keeper][0])]],
            bench_outfield=tuple(ids[rows[int(local)]] for local in slots),
        )
        return InnerResult(
            decision=decision, objective_int=int(best_value), walked=walked, pruned=pruned
        )

    @staticmethod
    def _pair(
        pair: npt.NDArray[np.int64], rank: npt.NDArray[np.int64], starters: npt.NDArray[np.intp]
    ) -> tuple[int, int]:
        """The best captain and vice-captain among the starters, ties by the surrogate order."""

        sub = pair[np.ix_(starters, starters)]
        keyed = sub * (_RANK_BASE * _RANK_BASE) - (
            rank[starters][:, None] * _RANK_BASE + rank[starters][None, :]
        )
        np.fill_diagonal(keyed, np.iinfo(np.int64).min)
        flat = int(np.argmax(keyed))
        return int(starters[flat // len(starters)]), int(starters[flat % len(starters)])

    @staticmethod
    def _walk(
        appear: npt.NDArray[np.bool_],
        points: npt.NDArray[np.int64],
        code: npt.NDArray[np.intp],
        rank: npt.NDArray[np.int64],
        outfield: npt.NDArray[np.intp],
        bench_rows: npt.NDArray[np.intp],
        bench_code: npt.NDArray[np.intp],
    ) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.intp]]:
        """Best bench order and its summed bench points for each bench combination.

        The walk is the count-only rule of formulation A, which validation item 2 proves equal
        to the scorer's walk: slot k comes on when its player appears and the empty outfield
        places, less one, cover the places the formation still needs. Counts start from the
        appearing starters and change only when a substitute comes on. Ties between orders go
        to the one whose players come first in the surrogate's order. `bench_code` holds each
        bench player's outfield position: 0 for DEF, 1 for MID, 2 for FWD.
        """

        combos = len(bench_rows)
        scenarios = appear.shape[1]
        # Appearing outfield starters per position: all appearing outfield squad players of the
        # position, less the appearing bench players of it.
        appear_small = appear.astype(np.int16)
        position_all = np.stack(
            [appear_small[outfield[code[outfield] == index + 1]].sum(axis=0) for index in range(3)]
        )
        on_bench = np.zeros((combos, 3, scenarios), dtype=np.int16)
        for slot in range(_BENCH_OUTFIELD):
            np.add.at(
                on_bench,
                (np.arange(combos), bench_code[:, slot]),
                appear_small[bench_rows[:, slot]],
            )
        first = position_all[None, :, :] - on_bench

        slot_rows = bench_rows[:, _ORDERS].reshape(-1, _BENCH_OUTFIELD)
        slot_code = bench_code[:, _ORDERS].reshape(-1, _BENCH_OUTFIELD)
        candidates = len(slot_rows)
        counts = np.repeat(first, len(_ORDERS), axis=0)
        empty = 10 - counts.sum(axis=1)
        gained = np.zeros((candidates, scenarios), dtype=np.int64)
        everyone = np.arange(candidates)
        for slot in range(_BENCH_OUTFIELD):
            incoming = slot_code[:, slot]
            same = (np.arange(3)[None, :] == incoming[:, None]).astype(np.int16)
            needed = np.maximum(0, _MINIMUM[None, :, :] - counts - same[:, :, None]).sum(axis=1)
            comes_on = appear[slot_rows[:, slot]] & (empty - 1 >= needed)
            gained += np.where(comes_on, points[slot_rows[:, slot]], 0)
            counts[everyone, incoming, :] += comes_on
            empty -= comes_on
        values = gained.sum(axis=1).reshape(combos, len(_ORDERS))
        ranks = rank[slot_rows].reshape(combos, len(_ORDERS), _BENCH_OUTFIELD)
        order_key = (ranks[:, :, 0] * _RANK_BASE + ranks[:, :, 1]) * _RANK_BASE + ranks[:, :, 2]
        best = values.max(axis=1)
        tied = values == best[:, None]
        choice = np.where(tied, order_key, np.iinfo(np.int64).max).argmin(axis=1)
        return best.astype(np.int64), choice.astype(np.intp)


def best_lineup(problem: OfficialScoreProblem, squad: Sequence[int]) -> InnerResult:
    """The exact best lineup of one squad on the problem's scenarios."""

    result = LineupSearch(problem).best(squad)
    if result is None:  # pragma: no cover - no threshold, so a lineup always exists
        raise ScenarioValidationError("The squad has no legal lineup.")
    return result


def surrogate_relineup(problem: OfficialScoreProblem, squad: Sequence[int]) -> InnerResult:
    """The ``surrogate_relineup`` objective: the surrogate's squad, lineup by the official score.

    It separates the gain that needs a different squad from the gain of the lineup alone.
    """

    return best_lineup(problem, squad)


# ---------------------------------------------------------------------------------------------
# The outer neighbourhood search
# ---------------------------------------------------------------------------------------------


def candidate_lists(
    problem: OfficialScoreProblem,
    stable_rank: Mapping[int, int],
    *,
    length: int = CANDIDATES_PER_POSITION,
) -> dict[str, tuple[int, ...]]:
    """The top ``length`` pool rows of each position by mean scenario points.

    Fixed from the scenarios alone, before any squad is evaluated, so the lists cannot depend
    on the search. Ties go to the lower ``stable_rank``, then the lower player id.
    """

    totals = problem.points_milli.sum(axis=1)
    lists: dict[str, tuple[int, ...]] = {}
    for name in (GOALKEEPER, *OUTFIELD):
        rows = [row for row, player in enumerate(problem.players) if player.position == name]
        rows.sort(
            key=lambda row: (
                -int(totals[row]),
                _rank_of(stable_rank, problem.players[row].player_id),
                problem.players[row].player_id,
            )
        )
        lists[name] = tuple(rows[:length])
    return lists


def _rank_of(stable_rank: Mapping[int, int], player_id: int) -> int:
    try:
        return int(stable_rank[player_id])
    except KeyError:
        raise ScenarioValidationError(f"Player {player_id} has no stable_rank.") from None


class _Squads:
    """Budget, quota and club-cap checks of a squad held as pool rows."""

    def __init__(self, problem: OfficialScoreProblem) -> None:
        self.price = [int(player.price_tenths) for player in problem.players]
        self.club = [player.club for player in problem.players]
        self.position = [player.position for player in problem.players]
        self.budget = problem.budget_tenths

    def feasible(self, rows: Sequence[int]) -> bool:
        if sum(self.price[row] for row in rows) > self.budget:
            return False
        clubs: dict[str, int] = {}
        for row in rows:
            clubs[self.club[row]] = clubs.get(self.club[row], 0) + 1
            if clubs[self.club[row]] > MAX_PER_CLUB:
                return False
        return True


def _one_swaps(
    squad: tuple[int, ...], squads: _Squads, ranks: list[int], pool: int
) -> Iterator[tuple[int, ...]]:
    """Every one-player swap that keeps the squad legal, in visiting order.

    Incoming players by ascending ``stable_rank``, and for each the outgoing squad players of
    the same position by ascending ``stable_rank``.
    """

    inside = set(squad)
    by_rank = sorted((row for row in range(pool) if row not in inside), key=ranks.__getitem__)
    out_by_rank = sorted(squad, key=ranks.__getitem__)
    for incoming in by_rank:
        for outgoing in out_by_rank:
            if squads.position[outgoing] != squads.position[incoming]:
                continue
            rows = tuple(sorted((*(row for row in squad if row != outgoing), incoming)))
            if squads.feasible(rows):
                yield rows


def _two_swaps(
    squad: tuple[int, ...],
    squads: _Squads,
    ranks: list[int],
    lists: dict[str, tuple[int, ...]],
) -> Iterator[tuple[int, ...]]:
    """Two-player swaps whose incoming players both come from the candidate lists.

    Incoming pairs in ascending ``stable_rank`` order (lexicographic on the pair), outgoing
    pairs likewise; the outgoing positions must be the incoming ones, so quotas hold.
    """

    inside = set(squad)
    candidates = sorted(
        {row for rows in lists.values() for row in rows if row not in inside},
        key=ranks.__getitem__,
    )
    out_by_rank = sorted(squad, key=ranks.__getitem__)
    for first, second in itertools.combinations(candidates, 2):
        wanted = sorted((squads.position[first], squads.position[second]))
        for out_first, out_second in itertools.combinations(out_by_rank, 2):
            if sorted((squads.position[out_first], squads.position[out_second])) != wanted:
                continue
            kept = (row for row in squad if row not in (out_first, out_second))
            rows = tuple(sorted((*kept, first, second)))
            if squads.feasible(rows):
                yield rows


def neighbourhood_search(
    problem: OfficialScoreProblem,
    start_squad: Sequence[int],
    stable_rank: Mapping[int, int],
    *,
    candidates_per_position: int = CANDIDATES_PER_POSITION,
    max_evaluations: int = MAX_EVALUATIONS,
) -> SearchResult:
    """Improve a start squad by one- and two-player swaps, each squad scored exactly.

    First improvement: the neighbourhood of the incumbent is visited in a fixed order (all
    one-player swaps, then the two-player swaps within the candidate lists), and the first
    squad whose best lineup beats the incumbent becomes the incumbent; the visit then starts
    again from the new squad. The search stops when a full visit finds no better squad, or
    when ``max_evaluations`` squads have been evaluated, never on time, so the same inputs
    always give the same result. Inner results are cached per squad; a squad already known
    not to beat a value is not evaluated again.
    """

    if isinstance(max_evaluations, bool) or max_evaluations < 1:
        raise ScenarioValidationError("max_evaluations must be a positive integer.")
    if isinstance(candidates_per_position, bool) or candidates_per_position < 1:
        raise ScenarioValidationError("candidates_per_position must be a positive integer.")
    search = LineupSearch(problem)
    squads = _Squads(problem)
    ranks = [_rank_of(stable_rank, player.player_id) for player in problem.players]
    lists = candidate_lists(problem, stable_rank, length=candidates_per_position)
    start = search.rows_of(start_squad)
    if not squads.feasible(start):
        raise ScenarioValidationError("The start squad breaks the budget or the club cap.")

    exact: dict[tuple[int, ...], InnerResult] = {}
    below: dict[tuple[int, ...], int] = {}
    evaluations = 1
    incumbent = search._best_rows(start, None)
    if incumbent is None:  # pragma: no cover - no threshold, so a lineup always exists
        raise ScenarioValidationError("The start squad has no legal lineup.")
    exact[start] = incumbent
    start_value = incumbent.objective_int
    squad = start
    improvements = 0
    stop = STOP_NO_IMPROVING_SWAP
    while True:
        improved = False
        for generate in ("one", "two"):
            moves = (
                _one_swaps(squad, squads, ranks, len(problem.players))
                if generate == "one"
                else _two_swaps(squad, squads, ranks, lists)
            )
            for rows in moves:
                threshold = incumbent.objective_int
                found = exact.get(rows)
                if found is None:
                    floor = below.get(rows)
                    if floor is not None and floor >= threshold:
                        continue
                    if evaluations >= max_evaluations:
                        stop = STOP_MAX_EVALUATIONS
                        break
                    evaluations += 1
                    found = search._best_rows(rows, threshold)
                    if found is None:
                        below[rows] = threshold
                        continue
                    exact[rows] = found
                elif found.objective_int <= threshold:
                    continue
                incumbent = found
                squad = rows
                improvements += 1
                improved = True
                break
            if improved or stop == STOP_MAX_EVALUATIONS:
                break
        if stop == STOP_MAX_EVALUATIONS or not improved:
            break
    validate_decision(problem, incumbent.decision)
    return SearchResult(
        decision=incumbent.decision,
        objective_int=incumbent.objective_int,
        start_objective_int=start_value,
        evaluations=evaluations,
        improvements=improvements,
        stop_reason=stop,
    )


__all__ = [
    "CANDIDATES_PER_POSITION",
    "MAX_EVALUATIONS",
    "SEARCH_VERSION",
    "STOP_MAX_EVALUATIONS",
    "STOP_NO_IMPROVING_SWAP",
    "InnerResult",
    "LineupSearch",
    "SearchResult",
    "best_lineup",
    "candidate_lists",
    "neighbourhood_search",
    "surrogate_relineup",
]

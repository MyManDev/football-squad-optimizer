"""The official score of one lineup in every scenario of a pool, as arrays (#1393).

`score_frozen_squad_decision` is the reference for the official rules, and it scores one
outcome at a time through pandas, at several milliseconds a call. A search that weighs
thousands of lineups over thousands of scenarios cannot afford that, so this module applies
the same rules to whole scenario matrices with numpy.

The rules are the scorer's, with minutes replaced by the appearance indicator and no cards,
as `score_component_scenario_decision` feeds it:

- the bench goalkeeper replaces the starting goalkeeper only when the starter is absent and he
  appears, and never replaces an outfield player;
- the outfield bench is walked in bench order, and a substitute who appears replaces the first
  absent outfield starter, in ascending identifier, whose replacement keeps the formation legal;
  the position counts start from the nominal eleven, absent starters included, and change only
  when a substitution is made, and a substitute who fits nowhere is skipped;
- the score is the points of the final eleven who appear, plus the captain's points again when
  he appears, else the vice-captain's when he is in the final eleven and appears.

The vice-captain here is always a starter, so he is in the final eleven exactly when he appears:
a starter who appears is never replaced.

Units. `milli_points` turns each scenario value into integer milli-points exactly as
`scale_expected_points(value, 1000)` does, so with ``milli=True`` every per-scenario score is an
exact ``int64`` in milli-points and `official_score_total_milli` is an exact Python integer.
`expected_official_score` always returns points: with ``milli=True`` it is the exact total
divided by ``1000 * S``, with ``milli=False`` the mean of the float scores.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import pairwise
from numbers import Integral
from typing import Final

import numpy as np
import numpy.typing as npt
import pandas as pd

from squadopt.evaluation.models import FrozenSquadDecision
from squadopt.evaluation.scoring import (
    FPL_SQUAD_POSITION_LIMITS,
    FPL_STARTING_POSITION_MAX,
    FPL_STARTING_POSITION_MIN,
)
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.scenarios.models import ScenarioValidationError

#: Milli-points per point, the scale of formulation A's integer coefficients.
MILLI: Final = 1000
#: The completion token stamped on a `FrozenSquadDecision` built from a `LineupDecision`.
LINEUP_COMPLETION_POLICY: Final = "official_score_lineup_v1"
POSITIONS: Final = ("GK", "DEF", "MID", "FWD")
OUTFIELD: Final = ("DEF", "MID", "FWD")
#: The largest absolute scenario value accepted. Its milli-points stay far inside int64, so the
#: sum of a scenario's at most twelve counted terms, and of those sums over any realistic S, is
#: exact.
MAX_ABS_POINTS: Final = 1e9
#: A scaled value this close to a half, relative to its size, is rounded through `Decimal`.
#: The float product ``value * 1000`` is within 1.5 units in the last place of the exact decimal
#: product, about 3.3e-16 relative, so a margin of 1e-9 sends every value whose rounding could
#: differ to the exact path and leaves the rest to `numpy.rint`.
_TIE_MARGIN: Final = 1e-9

_OUTFIELD_MIN: Final = tuple(FPL_STARTING_POSITION_MIN[position] for position in OUTFIELD)
_OUTFIELD_MAX: Final = tuple(FPL_STARTING_POSITION_MAX[position] for position in OUTFIELD)


def _identifier(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ScenarioValidationError(f"{name} must be an integer player identifier.")
    return int(value)


def _identifiers(values: object, name: str) -> tuple[int, ...]:
    if isinstance(values, str | bytes) or not hasattr(values, "__iter__"):
        raise ScenarioValidationError(f"{name} must be a sequence of integer identifiers.")
    return tuple(_identifier(value, name) for value in values)


def _ascending(values: tuple[int, ...]) -> bool:
    return all(left < right for left, right in pairwise(values))


@dataclass(frozen=True, eq=False)
class ScenarioPool:
    """Who appears and what each player scores, per player and scenario.

    Rows follow `player_ids`, which ascend; columns are scenarios. `points` is 0 wherever
    `appear` is false, as the foundation sampler draws it, so a player who does not appear
    scores nothing whatever slot he holds. The arrays are copied and made read-only.
    """

    player_ids: tuple[int, ...]
    positions: tuple[str, ...]
    appear: npt.NDArray[np.bool_]
    points: npt.NDArray[np.float64]
    _rows: dict[int, int] = field(init=False, repr=False, compare=False)
    _cache: dict[str, npt.NDArray[np.int64]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        ids = _identifiers(self.player_ids, "player_ids")
        if not ids:
            raise ScenarioValidationError("A scenario pool needs at least one player.")
        if not _ascending(ids):
            raise ScenarioValidationError("player_ids must be unique and ascending.")
        if isinstance(self.positions, str):
            raise ScenarioValidationError("positions must be a sequence of position codes.")
        positions = tuple(self.positions)
        if len(positions) != len(ids):
            raise ScenarioValidationError("positions must have one entry per player.")
        invalid = sorted({str(value) for value in positions} - set(POSITIONS))
        if invalid or not all(isinstance(value, str) for value in positions):
            raise ScenarioValidationError(f"positions must be GK, DEF, MID or FWD: {invalid!r}.")

        appear = np.asarray(self.appear)
        if appear.dtype != np.bool_:
            raise ScenarioValidationError("appear must be a boolean array.")
        points_in = np.asarray(self.points)
        if points_in.dtype.kind not in "fiu":
            raise ScenarioValidationError("points must be a real numeric array.")
        points = np.array(points_in, dtype=np.float64, copy=True)
        if appear.ndim != 2 or appear.shape[0] != len(ids) or appear.shape[1] < 1:
            raise ScenarioValidationError(
                "appear must have shape (players, scenarios) with at least one scenario."
            )
        if points.shape != appear.shape:
            raise ScenarioValidationError("points must have the same shape as appear.")
        if not bool(np.isfinite(points).all()):
            raise ScenarioValidationError("points must be finite.")
        if bool((np.abs(points) > MAX_ABS_POINTS).any()):
            raise ScenarioValidationError(f"points must lie within +/-{MAX_ABS_POINTS:g}.")
        if bool((points[~appear] != 0).any()):
            raise ScenarioValidationError("points must be 0 wherever a player does not appear.")
        # Normalise -0.0 so that hashes and fingerprints of a pool never depend on its sign.
        points[points == 0] = 0.0
        appear = np.array(appear, dtype=np.bool_, copy=True)
        appear.flags.writeable = False
        points.flags.writeable = False

        object.__setattr__(self, "player_ids", ids)
        object.__setattr__(self, "positions", positions)
        object.__setattr__(self, "appear", appear)
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "_rows", {player: row for row, player in enumerate(ids)})
        object.__setattr__(self, "_cache", {})

    @property
    def scenario_count(self) -> int:
        """Return S, the number of scenario columns."""

        return int(self.appear.shape[1])

    def index_of(self, player_id: int) -> int:
        """Return the row of one player, refusing an identifier the pool does not hold."""

        player = _identifier(player_id, "player_id")
        try:
            return self._rows[player]
        except KeyError:
            raise ScenarioValidationError(f"Player {player} is not in the pool.") from None


def milli_points(pool: ScenarioPool) -> npt.NDArray[np.int64]:
    """Return every scenario value in integer milli-points, 0 where the player is absent.

    Each value equals ``scale_expected_points(value, 1000)``: ``Decimal(repr(value)) * 1000``
    rounded half-up, so a tie below zero rounds away from zero. numpy rounds the values that
    are not near a half; the few that are go through `scale_expected_points` itself. The
    result is cached on the pool and read-only.
    """

    cached = pool._cache.get("milli")
    if cached is not None:
        return cached
    points = pool.points
    scaled = points * float(MILLI)
    distance = np.abs(np.abs(scaled - np.trunc(scaled)) - 0.5)
    near_half = distance <= _TIE_MARGIN * np.maximum(1.0, np.abs(scaled))
    result = np.rint(scaled).astype(np.int64)
    for row, column in zip(*np.nonzero(near_half & pool.appear), strict=True):
        result[row, column] = scale_expected_points(float(points[row, column]), MILLI)
    result[~pool.appear] = 0
    result.flags.writeable = False
    pool._cache["milli"] = result
    return result


@dataclass(frozen=True)
class LineupDecision:
    """A squad with its eleven, captain, vice-captain and ordered bench.

    `squad` and `starters` ascend. `positions` holds the position of each squad player, in
    squad order, so the decision can be checked and handed to the repository scorer without a
    pool; `from_pool` fills it, and the bench goalkeeper, from a pool. The vice-captain is a
    starter other than the captain: the game gives the armband only to the eleven, and the
    repository scorer would accept a bench vice-captain, so the check is made here.
    """

    squad: tuple[int, ...]
    starters: tuple[int, ...]
    captain: int
    vice: int
    bench_gk: int
    bench_outfield: tuple[int, ...]
    positions: tuple[str, ...]

    def __post_init__(self) -> None:
        squad = _identifiers(self.squad, "squad")
        starters = _identifiers(self.starters, "starters")
        bench_outfield = _identifiers(self.bench_outfield, "bench_outfield")
        captain = _identifier(self.captain, "captain")
        vice = _identifier(self.vice, "vice")
        bench_gk = _identifier(self.bench_gk, "bench_gk")
        if isinstance(self.positions, str):
            raise ScenarioValidationError("positions must be a sequence of position codes.")
        positions = tuple(self.positions)

        if len(squad) != 15 or not _ascending(squad):
            raise ScenarioValidationError("squad must hold 15 distinct ascending identifiers.")
        if len(positions) != 15 or any(position not in POSITIONS for position in positions):
            raise ScenarioValidationError("positions must give GK, DEF, MID or FWD per squad id.")
        position_of = dict(zip(squad, positions, strict=True))
        if any(
            positions.count(position) != count
            for position, count in FPL_SQUAD_POSITION_LIMITS.items()
        ):
            raise ScenarioValidationError("squad must use the 2 GK / 5 DEF / 5 MID / 3 FWD quotas.")
        if len(starters) != 11 or not _ascending(starters):
            raise ScenarioValidationError("starters must hold 11 distinct ascending identifiers.")
        if not set(starters) <= set(squad):
            raise ScenarioValidationError("starters must be squad players.")
        counts = {position: 0 for position in POSITIONS}
        for player in starters:
            counts[position_of[player]] += 1
        if not _counts_are_legal(counts):
            raise ScenarioValidationError("starters do not form a legal formation.")
        if captain not in starters:
            raise ScenarioValidationError("captain must be a starter.")
        if vice not in starters or vice == captain:
            raise ScenarioValidationError("vice must be a starter other than the captain.")
        benched = [player for player in squad if player not in set(starters)]
        bench_goalkeepers = [player for player in benched if position_of[player] == "GK"]
        if bench_goalkeepers != [bench_gk]:
            raise ScenarioValidationError(
                "bench_gk must be the squad goalkeeper who does not start."
            )
        outfield = {player for player in benched if position_of[player] != "GK"}
        if len(bench_outfield) != 3 or set(bench_outfield) != outfield:
            raise ScenarioValidationError(
                "bench_outfield must order the three non-starting outfield squad players."
            )

        object.__setattr__(self, "squad", squad)
        object.__setattr__(self, "starters", starters)
        object.__setattr__(self, "captain", captain)
        object.__setattr__(self, "vice", vice)
        object.__setattr__(self, "bench_gk", bench_gk)
        object.__setattr__(self, "bench_outfield", bench_outfield)
        object.__setattr__(self, "positions", positions)

    @classmethod
    def from_pool(
        cls,
        pool: ScenarioPool,
        *,
        squad: tuple[int, ...],
        starters: tuple[int, ...],
        captain: int,
        vice: int,
        bench_outfield: tuple[int, ...],
    ) -> LineupDecision:
        """Build a decision with positions read from the pool and the bench goalkeeper derived.

        `squad` and `starters` may come in any order; they are sorted here.
        """

        ordered_squad = tuple(sorted(_identifiers(squad, "squad")))
        ordered_starters = tuple(sorted(_identifiers(starters, "starters")))
        positions = tuple(pool.positions[pool.index_of(player)] for player in ordered_squad)
        bench_goalkeepers = [
            player
            for player, position in zip(ordered_squad, positions, strict=True)
            if position == "GK" and player not in set(ordered_starters)
        ]
        if len(bench_goalkeepers) != 1:
            raise ScenarioValidationError(
                "The squad must leave exactly one goalkeeper on the bench."
            )
        return cls(
            squad=ordered_squad,
            starters=ordered_starters,
            captain=captain,
            vice=vice,
            bench_gk=bench_goalkeepers[0],
            bench_outfield=tuple(bench_outfield),
            positions=positions,
        )

    def position_of(self, player_id: int) -> str:
        """Return the position of one squad player."""

        return self.positions[self.squad.index(player_id)]


def _counts_are_legal(counts: dict[str, int]) -> bool:
    return all(
        FPL_STARTING_POSITION_MIN[position]
        <= counts[position]
        <= FPL_STARTING_POSITION_MAX[position]
        for position in POSITIONS
    )


def to_frozen_decision(decision: LineupDecision) -> FrozenSquadDecision:
    """Return the same decision in the repository scorer's form.

    The scorer walks absent starters in the order of `starting_xi`, so the eleven goes in
    ascending identifier, as this module walks them; the bench is the goalkeeper, then the
    outfield players in bench order.
    """

    if not isinstance(decision, LineupDecision):
        raise ScenarioValidationError("decision must be a LineupDecision.")
    squad = pd.DataFrame(
        {"player_id": list(decision.squad), "position": list(decision.positions)}
    ).astype({"player_id": "int64", "position": "object"})
    return FrozenSquadDecision(
        squad=squad,
        starting_xi=decision.starters,
        bench=(decision.bench_gk, *decision.bench_outfield),
        captain_id=decision.captain,
        vice_captain_id=decision.vice,
        completion_policy=LINEUP_COMPLETION_POLICY,
    )


@dataclass(frozen=True)
class _Plan:
    """Pool rows of every role in one decision, computed once per evaluation."""

    starters: npt.NDArray[np.intp]
    keeper: int
    bench_keeper: int
    outfield: npt.NDArray[np.intp]
    outfield_position: npt.NDArray[np.intp]
    nominal: tuple[int, int, int]
    bench: tuple[int, ...]
    bench_position: tuple[int, ...]
    captain: int
    vice: int


def _plan(decision: LineupDecision, pool: ScenarioPool) -> _Plan:
    if not isinstance(decision, LineupDecision):
        raise ScenarioValidationError("decision must be a LineupDecision.")
    if not isinstance(pool, ScenarioPool):
        raise ScenarioValidationError("pool must be a ScenarioPool.")
    for player, position in zip(decision.squad, decision.positions, strict=True):
        if pool.positions[pool.index_of(player)] != position:
            raise ScenarioValidationError(
                f"Player {player} is a {position} in the decision but not in the pool."
            )
    row = pool.index_of
    keeper = next(p for p in decision.starters if decision.position_of(p) == "GK")
    # Ascending identifier: the order in which the scorer walks absent starters.
    outfield = [p for p in decision.starters if decision.position_of(p) != "GK"]
    outfield_position = [OUTFIELD.index(decision.position_of(p)) for p in outfield]
    nominal = tuple(outfield_position.count(index) for index in range(3))
    return _Plan(
        starters=np.array([row(p) for p in decision.starters], dtype=np.intp),
        keeper=row(keeper),
        bench_keeper=row(decision.bench_gk),
        outfield=np.array([row(p) for p in outfield], dtype=np.intp),
        outfield_position=np.array(outfield_position, dtype=np.intp),
        nominal=(nominal[0], nominal[1], nominal[2]),
        bench=tuple(row(p) for p in decision.bench_outfield),
        bench_position=tuple(
            OUTFIELD.index(decision.position_of(p)) for p in decision.bench_outfield
        ),
        captain=row(decision.captain),
        vice=row(decision.vice),
    )


def official_scores(
    decision: LineupDecision, pool: ScenarioPool, *, milli: bool
) -> npt.NDArray[np.int64] | npt.NDArray[np.float64]:
    """Return the official score of the decision in each scenario.

    With ``milli=True`` the values are `milli_points` and the result is exact ``int64``
    milli-points; with ``milli=False`` they are the pool's float points and the result is
    ``float64`` points, summed in float arithmetic (the scorer sums decimals, so the two can
    differ in the last bits).
    """

    plan = _plan(decision, pool)
    values: npt.NDArray[np.int64] | npt.NDArray[np.float64] = (
        milli_points(pool) if milli else pool.points
    )
    appear = pool.appear
    scenarios = pool.scenario_count
    zero = values.dtype.type(0)

    # An absent starter's value is 0, so the eleven's sum is the points of those who appear.
    total = values[plan.starters].sum(axis=0)

    keeper_swap = ~appear[plan.keeper] & appear[plan.bench_keeper]
    total = total + np.where(keeper_swap, values[plan.bench_keeper], zero)

    # Open places: absent outfield starters not yet replaced, rows in ascending identifier.
    open_place = ~appear[plan.outfield]
    counts = np.repeat(np.array(plan.nominal, dtype=np.int64)[:, None], scenarios, axis=1)
    columns_all = np.arange(scenarios)
    for row, incoming in zip(plan.bench, plan.bench_position, strict=True):
        plays = appear[row]
        if not bool(plays.any()):
            continue
        # The formation after swapping an outgoing player of each position for this one.
        legal_by_outgoing = np.empty((3, scenarios), dtype=np.bool_)
        for outgoing in range(3):
            legal = np.ones(scenarios, dtype=np.bool_)
            for position in range(3):
                after = counts[position] - int(position == outgoing) + int(position == incoming)
                legal &= (after >= _OUTFIELD_MIN[position]) & (after <= _OUTFIELD_MAX[position])
            legal_by_outgoing[outgoing] = legal
        eligible = open_place & legal_by_outgoing[plan.outfield_position]
        admitted = plays & eligible.any(axis=0)
        columns = columns_all[admitted]
        if columns.size:
            first = eligible[:, columns].argmax(axis=0)
            open_place[first, columns] = False
            counts[plan.outfield_position[first], columns] -= 1
            counts[incoming, columns] += 1
        total = total + np.where(admitted, values[row], zero)

    captain_bonus = np.where(
        appear[plan.captain],
        values[plan.captain],
        np.where(appear[plan.vice], values[plan.vice], zero),
    )
    total = total + captain_bonus
    if milli:
        return np.asarray(total, dtype=np.int64)
    return np.asarray(total, dtype=np.float64)


def official_score_total_milli(decision: LineupDecision, pool: ScenarioPool) -> int:
    """Return the exact sum over scenarios of the official score in milli-points.

    This is formulation A's objective for the decision with every variable fixed.
    """

    scores = official_scores(decision, pool, milli=True)
    return sum(int(value) for value in scores.tolist())


def expected_official_score(decision: LineupDecision, pool: ScenarioPool, *, milli: bool) -> float:
    """Return the mean official score over the pool's scenarios, in points.

    With ``milli=True`` this is `official_score_total_milli` divided by ``1000 * S``, one
    correctly rounded division of exact integers; with ``milli=False`` it is the mean of the
    float scores, summed with `math.fsum`.
    """

    if milli:
        return official_score_total_milli(decision, pool) / (MILLI * pool.scenario_count)
    scores = official_scores(decision, pool, milli=False)
    return math.fsum(scores.tolist()) / pool.scenario_count

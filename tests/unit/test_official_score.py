"""The vectorized official score equals `score_frozen_squad_decision` (#1393, items 1 and 3).

Every comparison is made in integer milli-points: the scorer is given each player's points
rounded to milli-points, and its float total is read back as
``round(Decimal(repr(total)) * 1000)``, which is exact for totals of a few thousand points.
The hand-built cases each cover one branch of the rules and also state the expected score, so
a fault shared by the evaluator and the scorer would still show. The random cases compare the
evaluator with the scorer on many decisions; the full count is marked slow because the scorer
takes several milliseconds a call through pandas.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import numpy as np
import numpy.typing as npt
import pandas as pd
import pytest

from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.scenarios.models import ScenarioValidationError
from squadopt.scenarios.official_score import (
    LineupDecision,
    ScenarioPool,
    expected_official_score,
    milli_points,
    official_score_total_milli,
    official_scores,
    to_frozen_decision,
)

# The hand-built squad: goalkeepers 1-2, defenders 3-7, midfielders 8-12, forwards 13-15.
POSITION_OF = {
    **dict.fromkeys((1, 2), "GK"),
    **dict.fromkeys(range(3, 8), "DEF"),
    **dict.fromkeys(range(8, 13), "MID"),
    **dict.fromkeys(range(13, 16), "FWD"),
}
SQUAD = tuple(range(1, 16))
LEGAL_FORMATIONS = tuple(
    (defenders, midfielders, 10 - defenders - midfielders)
    for defenders in range(3, 6)
    for midfielders in range(2, 6)
    if 1 <= 10 - defenders - midfielders <= 3
)


def _pool(columns: list[dict[int, float | None]]) -> ScenarioPool:
    """Build a pool of the hand-built squad; None marks a player who does not appear."""

    appear = np.array([[column[p] is not None for column in columns] for p in SQUAD])
    points = np.array([[column[p] or 0.0 for column in columns] for p in SQUAD], dtype=float)
    return ScenarioPool(SQUAD, tuple(POSITION_OF[p] for p in SQUAD), appear, points)


def _column(points: float = 2.0, /, **changes: float | None) -> dict[int, float | None]:
    column: dict[int, float | None] = dict.fromkeys(SQUAD, points)
    for key, value in changes.items():
        column[int(key.removeprefix("p"))] = value
    return column


def _decision(
    starters: tuple[int, ...],
    bench_outfield: tuple[int, ...],
    *,
    captain: int,
    vice: int,
    pool: ScenarioPool,
) -> LineupDecision:
    return LineupDecision.from_pool(
        pool,
        squad=SQUAD,
        starters=starters,
        captain=captain,
        vice=vice,
        bench_outfield=bench_outfield,
    )


def _scorer_milli(decision: LineupDecision, pool: ScenarioPool, column: int) -> int:
    """Score one scenario with the repository scorer on the milli-point rounded values."""

    milli = milli_points(pool)
    rows = [pool.index_of(p) for p in decision.squad]
    outcomes = pd.DataFrame(
        {
            "player_id": list(decision.squad),
            "total_points": [int(milli[row, column]) / 1000 for row in rows],
            "minutes": [int(pool.appear[row, column]) for row in rows],
        }
    )
    total = score_frozen_squad_decision(to_frozen_decision(decision), outcomes).total_points
    return round(Decimal(repr(total)) * 1000)


def _scorer_float(decision: LineupDecision, pool: ScenarioPool, column: int) -> float:
    """Score one scenario with the repository scorer on the unrounded values."""

    rows = [pool.index_of(p) for p in decision.squad]
    outcomes = pd.DataFrame(
        {
            "player_id": list(decision.squad),
            "total_points": [float(pool.points[row, column]) for row in rows],
            "minutes": [int(pool.appear[row, column]) for row in rows],
        }
    )
    return score_frozen_squad_decision(to_frozen_decision(decision), outcomes).total_points


def _assert_case(decision: LineupDecision, pool: ScenarioPool, expected: list[float]) -> None:
    """The evaluator, the scorer and the hand count agree in every scenario."""

    scores = official_scores(decision, pool, milli=True)
    assert scores.dtype == np.int64
    assert scores.tolist() == [round(Decimal(repr(value)) * 1000) for value in expected]
    assert scores.tolist() == [
        _scorer_milli(decision, pool, column) for column in range(pool.scenario_count)
    ]
    floats = official_scores(decision, pool, milli=False)
    assert floats.dtype == np.float64
    assert floats.tolist() == pytest.approx(expected, abs=1e-9)


# A 4-4-2: goalkeeper 1, defenders 3-6, midfielders 8-11, forwards 13-14.
FOUR_FOUR_TWO = (1, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14)


def test_the_bench_goalkeeper_replaces_an_absent_starting_goalkeeper() -> None:
    pool = _pool([_column(p1=None, p2=6.0), _column(p1=3.0, p2=6.0)])
    decision = _decision(FOUR_FOUR_TWO, (7, 12, 15), captain=13, vice=14, pool=pool)
    # Ten outfield starters at 2 and the captain at 2 again, plus the goalkeeper who counts.
    _assert_case(decision, pool, [22 + 6.0, 22 + 3.0])


def test_both_goalkeepers_absent_leave_the_place_empty() -> None:
    pool = _pool([_column(p1=None, p2=None)])
    decision = _decision(FOUR_FOUR_TWO, (7, 12, 15), captain=13, vice=14, pool=pool)
    _assert_case(decision, pool, [22.0])


def test_a_substitute_blocked_by_the_formation_is_skipped_and_a_later_one_admitted() -> None:
    # A 3-5-2 losing defender 3: forward 15, first on the bench, would leave two defenders.
    three_five_two = (1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14)
    pool = _pool([_column(p3=None, p15=5.0, p6=4.0, p7=7.0)])
    decision = _decision(three_five_two, (15, 6, 7), captain=13, vice=14, pool=pool)
    # Nine outfield starters and the goalkeeper at 2, the captain again, and defender 6;
    # defender 7 finds no absent starter left.
    _assert_case(decision, pool, [20 + 2 + 4.0])
    assert official_scores(decision, pool, milli=True).tolist() == [26_000]


def test_an_absent_substitute_is_passed_over_for_the_next_one() -> None:
    pool = _pool([_column(p8=None, p12=None, p7=3.0, p15=9.0)])
    decision = _decision(FOUR_FOUR_TWO, (12, 7, 15), captain=13, vice=14, pool=pool)
    # Midfielder 12 does not appear, defender 7 takes midfielder 8's place (4-3-2 plus a
    # defender is 5-3-2), and forward 15 finds nobody left to replace.
    _assert_case(decision, pool, [20 + 2 + 3.0])


def test_a_substitute_with_negative_points_still_comes_on() -> None:
    pool = _pool([_column(p9=None, p12=-1.5, p7=4.0)])
    decision = _decision(FOUR_FOUR_TWO, (12, 7, 15), captain=13, vice=14, pool=pool)
    _assert_case(decision, pool, [20 + 2 - 1.5])


def test_the_first_absent_starter_in_identifier_order_whose_swap_is_legal_goes_out() -> None:
    # A 3-4-3 losing defender 3 and midfielder 8. Midfielder 12 cannot replace defender 3
    # (two defenders) and replaces midfielder 8; defender 6 then replaces defender 3.
    three_four_three = (1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15)
    pool = _pool([_column(p3=None, p8=None, p12=5.0, p6=1.25, p7=8.0)])
    decision = _decision(three_four_three, (12, 6, 7), captain=13, vice=14, pool=pool)
    _assert_case(decision, pool, [16 + 2 + 2 + 5.0 + 1.25])


def test_the_vice_captain_doubles_only_when_the_captain_is_absent() -> None:
    pool = _pool(
        [
            _column(p13=None, p14=5.0),  # captain absent, vice present
            _column(p13=None, p14=None),  # both absent
            _column(p13=4.0, p14=None),  # vice absent, captain present
            _column(p13=4.0, p14=5.0),  # both present
        ]
    )
    decision = _decision(FOUR_FOUR_TWO, (7, 12, 15), captain=13, vice=14, pool=pool)
    # Forward 15 comes on for each absent forward.
    _assert_case(
        decision,
        pool,
        [
            18 + 5.0 + 2 + 5.0,
            18 + 2 + 2,
            18 + 4.0 + 2 + 4.0,
            18 + 4.0 + 5.0 + 4.0,
        ],
    )


def test_a_blank_week_for_a_whole_club() -> None:
    # One club holds defender 3, midfielder 8, forward 13 (the captain) and bench defender 7;
    # none of them appears in any scenario.
    club: dict[str, float | None] = {"p3": None, "p8": None, "p13": None, "p7": None}
    pool = _pool(
        [
            _column(**club),
            _column(**club, p12=None),
            _column(**club, p12=None, p15=None, p14=3.5),
        ]
    )
    decision = _decision(FOUR_FOUR_TWO, (7, 12, 15), captain=13, vice=14, pool=pool)
    _assert_case(
        decision,
        pool,
        [
            16 + 2 + 2 + 2,  # 12 and 15 come on, vice 14 doubles
            16 + 2 + 2,  # only 15 comes on
            14 + 3.5 + 3.5,  # nobody comes on
        ],
    )


def test_milli_points_round_half_up_exactly_as_the_optimizer_does() -> None:
    texts = ["0.0005", "-0.0005", "1.2345", "-2.0015", "0.0015", "123.4565", "-0.0004999"]
    generator = np.random.Generator(np.random.PCG64(1393))
    values = [float(text) for text in texts] + generator.normal(0, 400, 993).tolist()
    values += [round(value, 4) for value in generator.normal(0, 20, 1000).tolist()]
    points = np.array(values).reshape(1, -1)
    pool = ScenarioPool((7,), ("MID",), np.ones_like(points, dtype=bool), points)
    milli = milli_points(pool)
    assert milli.dtype == np.int64
    assert milli[0].tolist() == [scale_expected_points(value, 1000) for value in values]
    assert milli[0, :7].tolist() == [1, -1, 1235, -2002, 2, 123457, 0]
    assert milli_points(pool) is milli


def _random_pool(generator: np.random.Generator, players: int, scenarios: int) -> ScenarioPool:
    ids = np.sort(generator.choice(np.arange(1, 5000), size=players, replace=False))
    positions = ["GK"] * 3 + ["DEF"] * 8 + ["MID"] * 8 + ["FWD"] * 5
    positions += [str(p) for p in generator.choice(["DEF", "MID", "FWD"], players - 24)]
    generator.shuffle(positions)
    chance = generator.choice([0.0, 0.15, 0.5, 0.8, 1.0], size=players)
    appear = generator.random((players, scenarios)) < chance[:, None]
    points = np.round(generator.normal(2.5, 3.0, (players, scenarios)), 6)
    # Exact half-milli values, so the rounding of ties is exercised on both signs.
    ties = generator.random((players, scenarios)) < 0.05
    points[ties] = generator.integers(-5000, 15000, int(ties.sum())) / 1000 + 0.0005
    points[~appear] = 0.0
    return ScenarioPool(tuple(int(i) for i in ids), tuple(positions), appear, points)


def _random_decision(generator: np.random.Generator, pool: ScenarioPool) -> LineupDecision:
    by_position = {
        position: [i for i, p in zip(pool.player_ids, pool.positions, strict=True) if p == position]
        for position in ("GK", "DEF", "MID", "FWD")
    }
    squad = {
        position: [int(i) for i in generator.choice(by_position[position], count, replace=False)]
        for position, count in (("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3))
    }
    defenders, midfielders, forwards = LEGAL_FORMATIONS[
        int(generator.integers(len(LEGAL_FORMATIONS)))
    ]
    starters = [
        squad["GK"][0],
        *squad["DEF"][:defenders],
        *squad["MID"][:midfielders],
        *squad["FWD"][:forwards],
    ]
    bench = [
        *squad["DEF"][defenders:],
        *squad["MID"][midfielders:],
        *squad["FWD"][forwards:],
    ]
    generator.shuffle(bench)
    captain, vice = (int(p) for p in generator.choice(starters, 2, replace=False))
    return LineupDecision.from_pool(
        pool,
        squad=tuple(p for players in squad.values() for p in players),
        starters=tuple(starters),
        captain=captain,
        vice=vice,
        bench_outfield=tuple(bench),
    )


@pytest.mark.parametrize(
    ("decisions", "seed"),
    [(300, 11), pytest.param(10_000, 12, marks=pytest.mark.slow)],
)
def test_random_decisions_match_the_scorer_in_milli_points(decisions: int, seed: int) -> None:
    generator = np.random.Generator(np.random.PCG64(seed))
    per_pool = 100
    checked = 0
    for _ in range(decisions // per_pool):
        pool = _random_pool(generator, players=40, scenarios=32)
        for _ in range(per_pool):
            decision = _random_decision(generator, pool)
            scores = official_scores(decision, pool, milli=True)
            column = int(generator.integers(pool.scenario_count))
            assert int(scores[column]) == _scorer_milli(decision, pool, column)
            checked += 1
    assert checked == decisions


def test_the_expected_score_of_fixed_decisions_is_the_mean_of_the_scorer() -> None:
    generator = np.random.Generator(np.random.PCG64(13))
    pool = _random_pool(generator, players=30, scenarios=60)
    milli = milli_points(pool)
    for _ in range(2):
        decision = _random_decision(generator, pool)
        per_scenario = [_scorer_milli(decision, pool, w) for w in range(pool.scenario_count)]
        total = official_score_total_milli(decision, pool)
        assert total == sum(per_scenario)
        assert official_scores(decision, pool, milli=True).tolist() == per_scenario
        expected = expected_official_score(decision, pool, milli=True)
        assert expected == float(Fraction(sum(per_scenario), 1000 * pool.scenario_count))

        # On the unrounded draw the rounded score is within half a milli-point per counted term,
        # of which there are at most twelve (eleven players and one bonus).
        unrounded = [_scorer_float(decision, pool, w) for w in range(pool.scenario_count)]
        floats = official_scores(decision, pool, milli=False)
        assert floats.tolist() == pytest.approx(unrounded, abs=1e-9)
        assert np.all(np.abs(np.array(per_scenario) / 1000 - np.array(unrounded)) <= 0.0005 * 12)
        assert expected_official_score(decision, pool, milli=False) == pytest.approx(
            float(np.mean(unrounded)), abs=1e-9
        )
        assert int(np.abs(milli[[pool.index_of(p) for p in decision.squad]]).sum()) > 0


def test_the_frozen_decision_keeps_the_eleven_ascending_and_the_bench_in_order() -> None:
    pool = _pool([_column()])
    decision = _decision(
        (14, 13, 11, 10, 9, 8, 6, 5, 4, 3, 1), (15, 7, 12), captain=9, vice=3, pool=pool
    )
    frozen = to_frozen_decision(decision)
    assert frozen.starting_xi == FOUR_FOUR_TWO
    assert frozen.bench == (2, 15, 7, 12)
    assert (frozen.captain_id, frozen.vice_captain_id) == (9, 3)
    assert frozen.squad["player_id"].tolist() == list(SQUAD)
    assert frozen.squad["position"].tolist() == [POSITION_OF[p] for p in SQUAD]


def _arrays(
    appear: list[list[bool]], points: list[list[float]]
) -> tuple[npt.NDArray[np.bool_], npt.NDArray[np.float64]]:
    return np.array(appear, dtype=bool), np.array(points, dtype=float)


@pytest.mark.parametrize(
    ("ids", "positions", "appear", "points", "message"),
    [
        ((2, 1), ("GK", "DEF"), [[True], [True]], [[1.0], [1.0]], "ascending"),
        ((1, 2), ("GK", "CB"), [[True], [True]], [[1.0], [1.0]], "GK, DEF, MID or FWD"),
        ((1, 2), ("GK", "DEF"), [[True], [False]], [[1.0], [1.0]], "0 wherever"),
        ((1, 2), ("GK", "DEF"), [[True], [True]], [[1.0], [float("nan")]], "finite"),
        ((1, 2), ("GK", "DEF"), [[True]], [[1.0]], "shape"),
    ],
)
def test_the_pool_refuses_inconsistent_inputs(
    ids: tuple[int, ...],
    positions: tuple[str, ...],
    appear: list[list[bool]],
    points: list[list[float]],
    message: str,
) -> None:
    appear_array, points_array = _arrays(appear, points)
    with pytest.raises(ScenarioValidationError, match=message):
        ScenarioPool(ids, positions, appear_array, points_array)


def test_the_pool_is_read_only_and_indexes_players() -> None:
    pool = _pool([_column()])
    assert pool.index_of(7) == 6
    with pytest.raises(ScenarioValidationError, match="not in the pool"):
        pool.index_of(99)
    with pytest.raises(ValueError, match="read-only"):
        pool.points[0, 0] = 1.0


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"vice": 13}, "vice must be a starter other than the captain"),
        ({"vice": 7}, "vice must be a starter other than the captain"),
        ({"captain": 7}, "captain must be a starter"),
        ({"bench_gk": 1}, "bench_gk"),
        ({"bench_outfield": (7, 12, 12)}, "bench_outfield"),
        ({"starters": (1, 3, 4, 8, 9, 10, 11, 12, 13, 14, 15)}, "legal formation"),
        ({"starters": FOUR_FOUR_TWO[::-1]}, "ascending"),
        ({"positions": ("GK",) * 3 + ("DEF",) * 4 + ("MID",) * 5 + ("FWD",) * 3}, "quotas"),
    ],
)
def test_the_decision_refuses_what_the_game_does_not_allow(
    changes: dict[str, object], message: str
) -> None:
    fields: dict[str, object] = {
        "squad": SQUAD,
        "starters": FOUR_FOUR_TWO,
        "captain": 13,
        "vice": 14,
        "bench_gk": 2,
        "bench_outfield": (7, 12, 15),
        "positions": tuple(POSITION_OF[p] for p in SQUAD),
    }
    fields.update(changes)
    with pytest.raises(ScenarioValidationError, match=message):
        LineupDecision(**fields)  # type: ignore[arg-type]


def test_a_decision_whose_positions_differ_from_the_pool_is_refused() -> None:
    pool = _pool([_column()])
    swapped = list(POSITION_OF[p] for p in SQUAD)
    swapped[6], swapped[7] = swapped[7], swapped[6]  # player 7 a MID, player 8 a DEF
    decision = LineupDecision(
        squad=SQUAD,
        starters=(1, 3, 4, 5, 6, 7, 9, 10, 11, 13, 14),
        captain=13,
        vice=14,
        bench_gk=2,
        bench_outfield=(8, 12, 15),
        positions=tuple(swapped),
    )
    with pytest.raises(ScenarioValidationError, match="in the decision but not in the pool"):
        official_scores(decision, pool, milli=True)

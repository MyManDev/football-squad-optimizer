"""Formulation A's count-only admission rule agrees with the repository scorer (#1393, item 2).

`scripts/validate_autosub_admission.py` compares the rule with the scorer's walk, transcribed
at position level, on all 1,795,984 cases, and its run is recorded in `validation_autosub.csv`.
Here a seeded sample of those cases is scored by `score_frozen_squad_decision` itself on a
decision built for each case, with the absent and present starters interleaved at random in
identifier order, so the transcription is checked too. The full sample of 20,000 is marked slow
because the scorer takes several milliseconds a call through pandas.
"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd
import pytest
from scripts.validate_autosub_admission import (
    LEGAL_FORMATIONS,
    OUTFIELD,
    AdmissionCase,
    AdmissionCaseSpace,
    AdmissionSummary,
    count_only_admission,
    scorer_walk_admission,
    write_row,
)

from squadopt.evaluation.models import FrozenSquadDecision
from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.scenarios.official_score import LineupDecision, ScenarioPool, official_scores

SPACE = AdmissionCaseSpace()


def test_the_space_covers_every_legal_formation_with_the_quota_bench() -> None:
    assert LEGAL_FORMATIONS == (
        (3, 4, 3),
        (3, 5, 2),
        (4, 3, 3),
        (4, 4, 2),
        (4, 5, 1),
        (5, 2, 3),
        (5, 3, 2),
        (5, 4, 1),
    )
    assert len(SPACE) == 1_795_984
    assert sum(count for _, count in SPACE.per_formation()) == len(SPACE)
    for index, case in enumerate(SPACE):
        assert SPACE.case(index) == case
        if index == 5000:
            break
    last = SPACE.case(len(SPACE) - 1)
    assert last.formation == (5, 4, 1)
    assert sorted(last.bench) == ["FWD", "FWD", "MID"]
    with pytest.raises(IndexError):
        SPACE.case(len(SPACE))


def test_a_rule_that_only_asks_for_an_open_place_would_be_caught() -> None:
    """The comparison can fail: admitting whoever appears while a place is open differs."""

    differences = 0
    for case in SPACE:
        if case.formation != (3, 4, 3):
            break
        open_places = len(case.absent)
        naive = []
        for plays in case.appears:
            comes_on = plays and open_places > 0
            open_places -= comes_on
            naive.append(comes_on)
        differences += tuple(naive) != scorer_walk_admission(case)
    assert differences > 0


def _scored_case(
    case: AdmissionCase, generator: np.random.Generator
) -> tuple[tuple[bool, ...], int, int]:
    """Score one case with the repository scorer and the evaluator.

    Returns which bench slots came on in the scorer's walk, the scorer's total and the
    evaluator's total, both in whole points (every player who appears scores 1).
    """

    present = [
        position
        for position, started in zip(OUTFIELD, case.formation, strict=True)
        for _ in range(started - case.absent.count(position))
    ]
    generator.shuffle(present)
    is_absent = [True] * len(case.absent) + [False] * len(present)
    generator.shuffle(is_absent)
    absent_positions, present_positions = iter(case.absent), iter(present)
    walk = [
        (next(absent_positions), False) if absent else (next(present_positions), True)
        for absent in is_absent
    ]

    ids = sorted(int(i) for i in generator.choice(np.arange(1, 1000), 15, replace=False))
    chosen = {int(i) for i in generator.choice(15, 10, replace=False)}
    outfield_ids = [ids[i] for i in sorted(chosen)]
    others = [ids[i] for i in range(15) if i not in chosen]
    generator.shuffle(others)
    keeper, bench_keeper, *bench_ids = others

    position_of = {keeper: "GK", bench_keeper: "GK"}
    plays_of = {keeper: True, bench_keeper: True}
    for player, (position, plays) in zip(outfield_ids, walk, strict=True):
        position_of[player], plays_of[player] = position, plays
    for player, position, plays in zip(bench_ids, case.bench, case.appears, strict=True):
        position_of[player], plays_of[player] = position, plays

    squad = sorted(position_of)
    starters = tuple(sorted([keeper, *outfield_ids]))
    vice = outfield_ids[int(generator.integers(10))]
    frozen = FrozenSquadDecision(
        squad=pd.DataFrame({"player_id": squad, "position": [position_of[p] for p in squad]}),
        starting_xi=starters,
        bench=(bench_keeper, *bench_ids),
        captain_id=keeper,
        vice_captain_id=vice,
    )
    outcomes = pd.DataFrame(
        {
            "player_id": squad,
            "total_points": [1 if plays_of[p] else 0 for p in squad],
            "minutes": [int(plays_of[p]) for p in squad],
        }
    )
    scored = score_frozen_squad_decision(frozen, outcomes)
    incoming = {player for _, player in scored.autosubs}
    admitted = tuple(player in incoming for player in bench_ids)

    pool = ScenarioPool(
        tuple(squad),
        tuple(position_of[p] for p in squad),
        np.array([[plays_of[p]] for p in squad]),
        np.array([[1.0 if plays_of[p] else 0.0] for p in squad]),
    )
    decision = LineupDecision.from_pool(
        pool,
        squad=tuple(squad),
        starters=starters,
        captain=keeper,
        vice=vice,
        bench_outfield=tuple(bench_ids),
    )
    evaluator = int(official_scores(decision, pool, milli=True)[0]) // 1000
    return admitted, round(scored.total_points), evaluator


@pytest.mark.parametrize(
    ("cases", "seed"),
    [(400, 21), pytest.param(20_000, 22, marks=pytest.mark.slow)],
)
def test_a_seeded_sample_of_cases_matches_the_repository_scorer(cases: int, seed: int) -> None:
    generator = np.random.Generator(np.random.PCG64(seed))
    indices = np.sort(generator.choice(len(SPACE), size=cases, replace=False))
    differences = []
    for index in indices.tolist():
        case = SPACE.case(index)
        reading = count_only_admission(case)
        assert reading.violations == ()
        admitted, scorer_total, evaluator_total = _scored_case(case, generator)
        if admitted != reading.admitted or admitted != scorer_walk_admission(case):
            differences.append((index, case, admitted, reading.admitted))
        assert scorer_total == evaluator_total
    assert differences == []


def test_the_row_is_written_as_the_validation_file_reads_it() -> None:
    summary = AdmissionSummary(
        cases=10,
        passed=9,
        differences=1,
        violations=0,
        per_formation=(((4, 4, 2), 10),),
        first_failure="case 3",
    )
    stream = io.StringIO()
    write_row(summary, stream)
    assert stream.getvalue().splitlines() == [
        "check,cases,passed,failed,detail",
        "count_only_admission,10,9,1,formations=1 [4-4-2:10]; admission_differences=1; "
        "left_out_test_violations=0; first_failure=case 3",
    ]

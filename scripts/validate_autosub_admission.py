"""Check formulation A's count-only admission rule against the scorer's walk (#1393, item 2).

    python -m scripts.validate_autosub_admission [--out <file.csv>]

Formulation A decides whether a bench player comes on from position counts alone:

    E[1] = 10 - sum_p N1[p]
    D[k] = sum_p max(0, min_p - N[p,k] - pos[p,k])
    slot k comes on  iff  it appears and E[k] - 1 >= D[k];  then N[q] += 1 and E -= 1

`score_frozen_squad_decision` instead walks the absent outfield starters in identifier order
and lets the substitute replace the first one whose replacement keeps the formation legal.
`_autosub_multipliers` says in a comment that the two agree; this script checks it before the
model relies on it. A difference would mean the model must encode the scorer's own walk.

The cases are every legal formation; every subset of absent outfield starters, with every
order of their positions in identifier order; every order of the three outfield bench players
by position (the positions the 5/5/3 quotas leave once the eleven is chosen); and every
participation pattern of the bench. Only positions matter to either rule: which absent player
of a position is replaced changes neither the counts nor the score, since an absent player
scores nothing. On every case the script also asserts the two tests formulation A leaves out:
E >= 1 when a slot comes on, and N[q] <= max_q - 1 whenever the slot's player appears.

It prints the counts and its runtime to stderr and writes the header and one row
``check,cases,passed,failed,detail`` to ``--out`` (stdout by default), the row that goes into
``validation_autosub.csv``. It exits 1 when a case fails. It reads no data.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from squadopt.contracts import Position
from squadopt.evaluation.scoring import (
    FPL_STARTING_POSITION_MAX,
    FPL_STARTING_POSITION_MIN,
    _formation_is_legal,
)

CHECK_NAME = "count_only_admission"
OUTFIELD: tuple[Position, Position, Position] = ("DEF", "MID", "FWD")
#: Outfield players of each position in a 5/5/3 squad.
SQUAD_OUTFIELD = (5, 5, 3)
MINIMUM = tuple(FPL_STARTING_POSITION_MIN[position] for position in OUTFIELD)
MAXIMUM = tuple(FPL_STARTING_POSITION_MAX[position] for position in OUTFIELD)
#: Every outfield formation the scorer accepts, as (DEF, MID, FWD). There are eight: the issue
#: says seven, but 5-2-3 is legal too, and the quotas leave it a bench of three midfielders.
LEGAL_FORMATIONS: tuple[tuple[int, int, int], ...] = tuple(
    (defenders, midfielders, forwards)
    for defenders in range(MINIMUM[0], MAXIMUM[0] + 1)
    for midfielders in range(MINIMUM[1], MAXIMUM[1] + 1)
    for forwards in range(MINIMUM[2], MAXIMUM[2] + 1)
    if defenders + midfielders + forwards == 10
)
PATTERNS: tuple[tuple[bool, bool, bool], ...] = tuple(
    (first, second, third)
    for first in (False, True)
    for second in (False, True)
    for third in (False, True)
)


def distinct_orders(counts: Sequence[int]) -> tuple[tuple[Position, ...], ...]:
    """Return every distinct sequence holding `counts[i]` copies of `OUTFIELD[i]`."""

    remaining = list(counts)
    sequences: list[tuple[Position, ...]] = []
    prefix: list[Position] = []

    def extend() -> None:
        if not any(remaining):
            sequences.append(tuple(prefix))
            return
        for index, position in enumerate(OUTFIELD):
            if remaining[index]:
                remaining[index] -= 1
                prefix.append(position)
                extend()
                prefix.pop()
                remaining[index] += 1

    extend()
    return tuple(sequences)


@dataclass(frozen=True)
class AdmissionCase:
    """One case at position level.

    `absent` lists the positions of the absent outfield starters in identifier order, `bench`
    the positions of the three outfield bench players in bench order, and `appears` whether
    each of them appears.
    """

    formation: tuple[int, int, int]
    absent: tuple[Position, ...]
    bench: tuple[Position, ...]
    appears: tuple[bool, bool, bool]


@dataclass(frozen=True)
class CountOnlyReading:
    """What the count-only rule admits, and which left-out tests failed on the way."""

    admitted: tuple[bool, ...]
    violations: tuple[str, ...]


class AdmissionCaseSpace:
    """Every case, addressable by index so a test can draw a uniform sample without listing them."""

    def __init__(self) -> None:
        self._blocks: list[
            tuple[
                tuple[int, int, int],
                tuple[tuple[Position, ...], ...],
                tuple[tuple[Position, ...], ...],
            ]
        ] = []
        for formation in LEGAL_FORMATIONS:
            absent = tuple(
                sequence
                for defenders in range(formation[0] + 1)
                for midfielders in range(formation[1] + 1)
                for forwards in range(formation[2] + 1)
                for sequence in distinct_orders((defenders, midfielders, forwards))
            )
            bench = distinct_orders(
                tuple(
                    squad - started
                    for squad, started in zip(SQUAD_OUTFIELD, formation, strict=True)
                )
            )
            self._blocks.append((formation, absent, bench))

    def __len__(self) -> int:
        return sum(len(absent) * len(bench) * len(PATTERNS) for _, absent, bench in self._blocks)

    def per_formation(self) -> tuple[tuple[tuple[int, int, int], int], ...]:
        """Return the number of cases of each formation."""

        return tuple(
            (formation, len(absent) * len(bench) * len(PATTERNS))
            for formation, absent, bench in self._blocks
        )

    def case(self, index: int) -> AdmissionCase:
        """Return the case at one index, in the order `__iter__` yields them."""

        if not 0 <= index < len(self):
            raise IndexError(index)
        for formation, absent, bench in self._blocks:
            size = len(absent) * len(bench) * len(PATTERNS)
            if index >= size:
                index -= size
                continue
            index, pattern = divmod(index, len(PATTERNS))
            absent_index, bench_index = divmod(index, len(bench))
            return AdmissionCase(
                formation, absent[absent_index], bench[bench_index], PATTERNS[pattern]
            )
        raise IndexError(index)

    def __iter__(self) -> Iterator[AdmissionCase]:
        for formation, absent, bench in self._blocks:
            for sequence in absent:
                for order in bench:
                    for pattern in PATTERNS:
                        yield AdmissionCase(formation, sequence, order, pattern)


def count_only_admission(case: AdmissionCase) -> CountOnlyReading:
    """Apply formulation A's rule, asserting the two tests it leaves out."""

    appearing = [
        started - case.absent.count(position)
        for started, position in zip(case.formation, OUTFIELD, strict=True)
    ]
    empty = 10 - sum(appearing)
    admitted: list[bool] = []
    violations: list[str] = []
    for slot, (position, plays) in enumerate(zip(case.bench, case.appears, strict=True)):
        incoming = OUTFIELD.index(position)
        needed = sum(
            max(0, MINIMUM[index] - appearing[index] - int(index == incoming)) for index in range(3)
        )
        if plays and appearing[incoming] > MAXIMUM[incoming] - 1:
            violations.append(f"slot {slot + 1}: N[{position}] > max - 1")
        comes_on = plays and empty - 1 >= needed
        if comes_on and empty < 1:
            violations.append(f"slot {slot + 1}: E < 1")
        if comes_on:
            appearing[incoming] += 1
            empty -= 1
        admitted.append(comes_on)
    return CountOnlyReading(tuple(admitted), tuple(violations))


def scorer_walk_admission(case: AdmissionCase) -> tuple[bool, ...]:
    """Apply the outfield loop of `score_frozen_squad_decision` at position level."""

    nominal: dict[Position, int] = {"GK": 1}
    for position, started in zip(OUTFIELD, case.formation, strict=True):
        nominal[position] = started
    missing = list(case.absent)
    admitted: list[bool] = []
    for position, plays in zip(case.bench, case.appears, strict=True):
        comes_on = False
        if plays:
            for outgoing in tuple(missing):
                candidate = nominal.copy()
                candidate[outgoing] -= 1
                candidate[position] += 1
                if not _formation_is_legal(candidate):
                    continue
                nominal = candidate
                # The first absent starter of this position is the one the loop reached:
                # every absent starter of one position passes or fails the test alike.
                missing.remove(outgoing)
                comes_on = True
                break
        admitted.append(comes_on)
    return tuple(admitted)


@dataclass(frozen=True)
class AdmissionSummary:
    """Counts of one full run."""

    cases: int
    passed: int
    differences: int
    violations: int
    per_formation: tuple[tuple[tuple[int, int, int], int], ...]
    first_failure: str

    @property
    def failed(self) -> int:
        return self.cases - self.passed

    def detail(self) -> str:
        formations = " ".join(
            f"{defenders}-{midfielders}-{forwards}:{count}"
            for (defenders, midfielders, forwards), count in self.per_formation
        )
        text = (
            f"formations={len(self.per_formation)} [{formations}]; "
            f"admission_differences={self.differences}; "
            f"left_out_test_violations={self.violations}"
        )
        if self.first_failure:
            text += f"; first_failure={self.first_failure}"
        return text


def run_check(space: AdmissionCaseSpace) -> AdmissionSummary:
    """Compare the two rules on every case of the space."""

    cases = passed = differences = violations = 0
    first_failure = ""
    for case in space:
        cases += 1
        reading = count_only_admission(case)
        walk = scorer_walk_admission(case)
        differs = reading.admitted != walk
        differences += differs
        violations += bool(reading.violations)
        if differs or reading.violations:
            if not first_failure:
                first_failure = (
                    f"{case!r} count_only={reading.admitted} walk={walk} "
                    f"violations={reading.violations}"
                )
            continue
        passed += 1
    return AdmissionSummary(
        cases, passed, differences, violations, space.per_formation(), first_failure
    )


def write_row(summary: AdmissionSummary, stream: TextIO) -> None:
    """Write the header and the check's row."""

    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("check", "cases", "passed", "failed", "detail"))
    writer.writerow((CHECK_NAME, summary.cases, summary.passed, summary.failed, summary.detail()))


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--out", type=Path, default=None, help="CSV file to write (default: stdout)."
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    started = time.perf_counter()
    summary = run_check(AdmissionCaseSpace())
    seconds = time.perf_counter() - started
    print(
        f"{CHECK_NAME}: cases={summary.cases} passed={summary.passed} failed={summary.failed} "
        f"differences={summary.differences} violations={summary.violations} "
        f"seconds={seconds:.1f}",
        file=sys.stderr,
    )
    for (defenders, midfielders, forwards), count in summary.per_formation:
        print(f"  {defenders}-{midfielders}-{forwards}: {count} cases", file=sys.stderr)
    if arguments.out is None:
        write_row(summary, sys.stdout)
    else:
        with arguments.out.open("w", encoding="utf-8", newline="") as stream:
            write_row(summary, stream)
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

"""The chance that the admission reading ends without a pass when every solve is fast.

The declaration states this chance under an assumed profile; this module computes it with
the record builder's own search, check, attempt and verdict rules, from fixed seeds, so the
same command gives the same shares on any machine and with any number of processes.

The model: every solve takes 10 s and is complete and equal to its reference; the slowdown
at a rate is the assumed anchor (the slowdown at rate 63) times 63 over the rate; a
calibration pair's slowdown is the median of five capped repeats, each drawn from
N(mu, (s mu)^2), over an exact full-rate time; an attempt's probe is one such draw. Every
sitting runs its owed work in order and then its closing check, and nothing stops a sitting.

    python -m tests.unit.device_horizon_admission_notpass figures
    python -m tests.unit.device_horizon_admission_notpass grid --processes 8

`figures` gives the shares at the assumed anchor 3.946 from 40,000 readings per spread;
`grid` gives them for the anchors 3.90 to 4.10 in steps of 0.01, from 5,000 readings per
anchor at a spread of 1 percent and 10,000 at 1.5 and 2 percent, and the largest share at
each spread.
"""

from __future__ import annotations

import argparse
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from typing import Any

from tests.unit import device_horizon_admission_record as rules
from tests.unit.device_horizon_stages_record import four

FULL_MS = 1000.0
ANCHOR = 3.946
SPREADS = (0.01, 0.015, 0.02)
CHUNK = 1000
FIGURE_READINGS = 40_000
GRID_READINGS = {0.01: 5_000, 0.015: 10_000, 0.02: 10_000}
GRID_ANCHORS = tuple(round(3.90 + step / 100, 2) for step in range(21))
TIERS = {"objective_scaled": 100, "captain": 2, "starter": 3, "squad": 4}
PLAN = [{"squad": [1], "starting_xi": [1], "transfers_in": [], "transfers_out": [], "captain": 1}]
RECORDS = [{"stage": s, "status": "Optimal"} for s in ("primary", "captain", "starter", "squad")]
ORDER = rules.timing_order()
REFERENCES = {
    cell: {"four": four(TIERS), "plan": None, "unique": False, "service": None}
    for cell in rules.cell_order()
}


def sample(run: int, slowdown: float) -> dict[str, Any]:
    """A fast, complete and equal attempt whose probe shows the given slowdown."""
    return {
        "event": "stage_sample",
        "label": {"run": run, "cell": ORDER[run]["cell"]},
        "reply": {"kind": "answer", "answer": {"plan_weeks": PLAN}},
        "records": RECORDS,
        "tiers": TIERS,
        "elapsed_seconds": 10.0,
        "outer_elapsed_seconds": 10.5,
        "probe": {"milliseconds": slowdown * FULL_MS},
        "load": {"p_other_busy_pct": 1.0},
        "sleep": {"events": []},
    }


def judge(attempt: dict[str, Any], fact: dict[str, Any]) -> None:
    """The attempt's status under rules 2 to 11, and under its sitting's state, as the
    record builder gives them."""
    attempt["judged"] = rules.run_status(attempt, fact, REFERENCES)
    attempt["status"] = rules.attempt_status(attempt, fact, REFERENCES, attempt["judged"])


def reading(spread: float, rng: random.Random, anchor: float) -> list[str]:
    """One simulated reading: its two class verdicts."""

    def mu(rate: int) -> float:
        return anchor * rules.FIRST_RATE / rate

    def measure(rate: int, role: str, attempt: int) -> dict[str, Any]:
        m = mu(rate)
        ratio = statistics.median(rng.gauss(m, spread * m) for _ in range(5))
        return {"rate": rate, "ratio": ratio, "base_repeats_ms": [FULL_MS] * 5}

    attempts: dict[int, list[dict[str, Any]]] = {run["run"]: [] for run in ORDER}
    frozen = None
    for k in range(rules.MAX_SITTINGS):
        owed = [run for run, items in attempts.items() if rules.run_verdict(items)[0] == "owed"]
        if not owed:
            break
        if frozen is None:
            rate, _ = rules.search(measure)
            if rate is None:
                continue
            frozen = rate
        elif not rules.check(measure, frozen)[0]:
            continue
        valid = {"state": "valid", "full_rate_ms": FULL_MS, "stop": None}
        made: list[dict[str, Any]] = []
        for run in owed:
            mine: list[dict[str, Any]] = []
            while len(mine) < 2:
                slowdown = rng.gauss(mu(frozen), spread * mu(frozen))
                attempt: dict[str, Any] = {"sitting": k, "run": run, "line_crossed": None}
                attempt["sample"] = sample(run, slowdown)
                judge(attempt, valid)
                mine.append(attempt)
                if rules.run_verdict(attempts[run] + mine)[0] != "owed":
                    break
            made += mine
        if not rules.check(measure, frozen)[0]:
            for attempt in made:
                judge(attempt, valid | {"state": "void"})
        for attempt in made:
            attempts[attempt["run"]].append(attempt)
    classes = []
    for name in rules.CLASS_NAMES:
        states = []
        for entry in ORDER:
            if rules.cell_class(entry["cell"], {}) != name:
                continue
            verdict = rules.run_verdict(attempts[entry["run"]])[0]
            states.append("not determined" if verdict in ("owed", "pending") else verdict)
        classes.append(rules.class_verdict(states, []))
    return classes


def chunk(anchor: float, spread: float, index: int) -> int:
    """How many of one chunk's readings end without a pass; its seed names the chunk."""
    rng = random.Random(f"admission-notpass:{anchor:.3f}:{spread}:{index}")
    return sum(
        any(verdict != "pass" for verdict in reading(spread, rng, anchor)) for _ in range(CHUNK)
    )


def shares(
    cells: list[tuple[float, float, int]], processes: int
) -> dict[tuple[float, float], float]:
    """The not-pass share of each (anchor, spread, readings) cell."""
    jobs = [
        (anchor, spread, index)
        for anchor, spread, readings in cells
        for index in range(readings // CHUNK)
    ]
    with ProcessPoolExecutor(processes) as pool:
        counts = list(pool.map(chunk, *zip(*jobs, strict=True), chunksize=1))
    found: dict[tuple[float, float], int] = {}
    for (anchor, spread, _), count in zip(jobs, counts, strict=True):
        found[anchor, spread] = found.get((anchor, spread), 0) + count
    return {
        (anchor, spread): found[anchor, spread] / readings for anchor, spread, readings in cells
    }


def main() -> None:  # pragma: no cover - a long computation, run by hand
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=("figures", "grid"))
    parser.add_argument("--processes", type=int, default=1)
    args = parser.parse_args()
    if args.what == "figures":
        found = shares([(ANCHOR, s, FIGURE_READINGS) for s in SPREADS], args.processes)
        for spread in SPREADS:
            print(f"anchor {ANCHOR} spread {spread}: not pass {found[ANCHOR, spread]:.4%}")
        return
    cells = [(a, s, GRID_READINGS[s]) for a in GRID_ANCHORS for s in SPREADS]
    found = shares(cells, args.processes)
    for anchor in GRID_ANCHORS:
        row = "  ".join(f"{found[anchor, s]:.4%}" for s in SPREADS)
        print(f"anchor {anchor:.2f}: {row}")
    for spread in SPREADS:
        worst = max(GRID_ANCHORS, key=lambda a: found[a, spread])
        print(f"spread {spread}: largest {found[worst, spread]:.4%} at anchor {worst:.2f}")


if __name__ == "__main__":
    main()

"""The admission reading's declared rules on synthetic logs, before any log exists."""

from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from tests.unit import device_horizon_admission_notpass as notpass
from tests.unit import device_horizon_admission_record as rules
from tests.unit import device_horizon_stages as stages
from tests.unit.device_horizon_stages_record import committed_text, four

FULL_MS = 1000.0
FILES = {"assets/stages.worker.js": "a" * 64}
TIERS = {"objective_scaled": 100, "captain": 2, "starter": 3, "squad": 4}
PLAN = [{"squad": [1], "starting_xi": [1], "transfers_in": [], "transfers_out": [], "captain": 1}]
OTHER_PLAN = [
    {"squad": [2], "starting_xi": [2], "transfers_in": [], "transfers_out": [], "captain": 2}
]
# A System-log check that found a sleep, stamped after the line row's check below ended.
LINE_TO = "2026-12-15T10:01:00.500+00:00"
SLEEP: dict[str, Any] = {
    "from": "2026-12-15T10:00:00.000Z",
    "to": "2026-12-15T10:16:00.000+00:00",
    "events": [
        {
            "provider": "Microsoft-Windows-Kernel-Power",
            "id": 42,
            "time": "2026-12-15T10:05:00.0000000Z",
        }
    ],
}
# The same check with its sleep stamped before the line row's check ended.
EARLY = SLEEP | {"events": [SLEEP["events"][0] | {"time": "2026-12-15T10:00:30.1234567Z"}]}


def records(last: str = "Optimal") -> list[dict[str, Any]]:
    """The four stage records, the last with the given status."""
    return [
        {
            "stage": stage,
            "status": "Optimal" if index < 3 else last,
            "seconds": 1.0,
            "nodes": 1,
            "lp_iterations": 1,
            "dual_bound": 1.0,
            "incumbents": 1,
            "first_incumbent_seconds": 0.1,
            "last_incumbent_seconds": 0.1,
            "start_accepted": None,
        }
        for index, stage in enumerate(("primary", "captain", "starter", "squad"))
    ]


def probe(slowdown: float) -> dict[str, Any]:
    return {"milliseconds": slowdown * FULL_MS, "checksum": 1}


def sample(run: int, **change: Any) -> dict[str, Any]:
    """A complete attempt of the declared order that passes unless changed."""
    row: dict[str, Any] = {
        "event": "stage_sample",
        "label": {"run": run, "cell": rules.timing_order()[run]["cell"]},
        "reply": {"kind": "answer", "answer": {"plan_weeks": PLAN}},
        "records": records(),
        "tiers": TIERS,
        "elapsed_seconds": 10.0,
        "outer_elapsed_seconds": 10.5,
        "worker_seconds": 9.0,
        "probe": probe(4.0),
        "load": {"p_other_busy_pct": 1.0},
        "sleep": {"events": []},
    }
    for key, value in change.items():
        row[key] = value
    return row


def light(run: int, **change: Any) -> dict[str, Any]:
    """An attempt whose probe lies below 3.80: light when it would pass."""
    return sample(run, probe=probe(3.79), **change)


def crossed(run: int, **change: Any) -> dict[str, Any]:
    """The controller's row when its outer clock reached the line, with the driver's load
    up to it and its System-log check."""
    row = {"event": "line_crossed", "label": {"run": run}, "seconds": 60.0}
    check = {"from": "2026-12-15T10:00:00.000Z", "to": LINE_TO, "events": []}
    return row | {"load": {"p_other_busy_pct": 1.0}, "sleep": check} | change


def scaled(run: int, **change: Any) -> dict[str, Any]:
    """An attempt whose probe lies just below the band and whose scaled outer timer reaches
    the line while the measured one does not: 59.5 x 3.90 / 3.85 = 60.27 s."""
    return sample(run, **({"probe": probe(3.85), "outer_elapsed_seconds": 59.5} | change))


def outcome(purpose: str, procedure: str, accepted: bool = True) -> dict[str, Any]:
    return {
        "event": "calibration_outcome",
        "purpose": purpose,
        "procedure": procedure,
        "rate": 63,
        "accepted": accepted,
        "full_rate_ms": FULL_MS,
    }


def pair(purpose: str, role: str, ratio: float, **change: Any) -> dict[str, Any]:
    """A calibration pair, of the check of the frozen rate unless changed."""
    row: dict[str, Any] = {
        "event": "calibration_pair",
        "purpose": purpose,
        "procedure": "check",
        "attempt": 0,
        "role": role,
        "try": 0,
        "rate": 63,
        "base_repeats_ms": [FULL_MS] * 5,
        "capped_repeats_ms": [ratio * FULL_MS] * 5,
        "ratio": ratio,
        "load": {"p_other_busy_pct": 1.0},
        "sleep": {"events": []},
    }
    return row | change


def sitting(
    index: int,
    runs: list[Any],
    *,
    closing: bool | None = True,
    stop: str | None = None,
    opening: bool | None = True,
) -> list[dict[str, Any]]:
    """One sitting's log: each entry of runs is a sample, a line row, or a run number
    started and never reported. An opening of None left no outcome."""
    log: list[dict[str, Any]] = [
        {"event": "protocol", "plan": "timing", "sitting": index},
        {"event": "worker_files", "files": FILES},
    ]
    if opening is not None:
        log.append(outcome("opening", "search" if index == 0 else "check", opening))
    for item in runs:
        if isinstance(item, dict) and item["event"] == "line_crossed":
            log.append(item)
            continue
        number = item if isinstance(item, int) else item["label"]["run"]
        log.append({"event": "run_started", "run": number, "reason": None})
        if not isinstance(item, int):
            log.append(item)
    if stop is not None:
        log.append({"event": "stop", "cause": stop, "reason": "test"})
    if closing is not None:
        log.append(outcome("closing", "check", closing))
    return log


REFERENCES = {
    cell: {"four": four(TIERS), "plan": None, "unique": False, "service": None}
    for cell in rules.cell_order()
}


def states(
    logs: list[list[dict[str, Any]]], references: dict[str, Any] = REFERENCES
) -> dict[int, dict[str, Any]]:
    return rules.run_verdicts(logs, references, provisional_last=False)


def verdict(logs: list[list[dict[str, Any]]], run: int = 0) -> str:
    return str(states(logs)[run]["verdict"])


def owed(logs: list[list[dict[str, Any]]]) -> list[tuple[int, Any]]:
    return [(item["run"], item["reason"]) for item in rules.owed_work(logs, REFERENCES)]


# The declared constants and edges.


def test_the_declared_constants_are_pinned() -> None:
    assert rules.SEEDS == (0, 17, 29)
    assert rules.MEMBERS == 15
    assert rules.WINDOW == 3
    assert rules.BAND == (3.90, 4.10)
    assert rules.SEARCH_BAND == (3.95, 4.05)
    assert rules.LIGHT_FLOOR == 3.80
    assert rules.ADMISSION_LINE_SECONDS == 60.0
    assert rules.TIMING_CAP_SECONDS == 120
    assert rules.KERNEL == {"count": 1_200_000_000, "warmup": 50_000_000}
    assert (rules.FIRST_RATE, rules.RATE_ATTEMPTS, rules.MAX_SITTINGS) == (63, 6, 4)
    assert rules.CALIBRATION_TRIES == 3
    assert rules.QUIET_PCORE_PCT == stages.QUIET_PCORE_PCT == 10.0
    assert rules.SLEEP_EVENTS == (
        ("Microsoft-Windows-Kernel-Power", 42),
        ("Microsoft-Windows-Kernel-Power", 107),
        ("Microsoft-Windows-Power-Troubleshooter", 1),
    )


def test_the_band_and_the_line_are_strict_where_declared() -> None:
    assert rules.in_band(3.90) and rules.in_band(4.10)
    assert not rules.in_band(3.8999) and not rules.in_band(4.1001)
    assert rules.both_under({"elapsed_seconds": 59.999, "outer_elapsed_seconds": 59.999}, 60)
    assert not rules.both_under({"elapsed_seconds": 59.0, "outer_elapsed_seconds": 60.0}, 60)
    assert not rules.both_under({"elapsed_seconds": None, "outer_elapsed_seconds": 1.0}, 60)


# The calibration.


def fake(ratios: dict[int, list[float]]) -> tuple[rules.Measure, list[tuple[int, str]]]:
    """A calibration whose pairs at each rate give the listed slowdowns in turn."""
    seen: list[tuple[int, str]] = []

    def measure(rate: int, role: str, attempt: int) -> dict[str, Any]:
        seen.append((rate, role))
        ratio = ratios[rate].pop(0)
        return {"rate": rate, "ratio": ratio, "base_repeats_ms": [FULL_MS] * 5}

    return measure, seen


def test_the_opening_search_accepts_a_confirmed_rate() -> None:
    measure, seen = fake({63: [3.95, 4.05]})
    rate, pairs = rules.search(measure)
    assert rate == 63 and [pair["ratio"] for pair in pairs] == [3.95, 4.05]
    assert seen == [(63, "first"), (63, "confirming")]


def test_the_search_scales_the_rate_both_ways() -> None:
    measure, _ = fake({63: [4.8], 76: [4.0, 4.0]})
    assert rules.search(measure)[0] == 76
    measure, _ = fake({63: [3.2], 50: [4.0, 4.0]})
    assert rules.search(measure)[0] == 50


def test_a_failed_confirmation_rescales_by_the_confirming_pair() -> None:
    measure, seen = fake({63: [4.0, 4.3], 68: [4.0, 4.0]})
    assert rules.search(measure)[0] == 68
    assert seen == [(63, "first"), (63, "confirming"), (68, "first"), (68, "confirming")]


def test_the_search_accepts_a_rate_only_in_the_centre_of_the_band() -> None:
    assert rules.search(fake({63: [3.95, 4.05]})[0])[0] == 63
    assert rules.search(fake({63: [4.05, 3.95]})[0])[0] == 63
    # 63 x 3.949 / 4 = 62.2: a first pair just outside the centre moves the rate.
    measure, seen = fake({63: [3.949], 62: [4.0, 4.0]})
    assert rules.search(measure)[0] == 62 and seen[0] == (63, "first")
    # 63 x 4.051 / 4 = 63.8: so does a confirming pair.
    measure, seen = fake({63: [4.0, 4.051], 64: [4.0, 4.0]})
    assert rules.search(measure)[0] == 64 and seen[:2] == [(63, "first"), (63, "confirming")]
    # The checks of the frozen rate keep the whole band.
    assert rules.check(fake({63: [3.90, 4.10]})[0], 63)[0]


def test_the_search_ends_after_six_rates() -> None:
    measure, seen = fake({rate: [5.0] for rate in range(1, 10001)})
    assert rules.search(measure) == (None, [])
    assert len(seen) == rules.RATE_ATTEMPTS


def test_the_next_rate_always_moves() -> None:
    assert rules.next_rate(10, 4.12) == 11
    assert rules.next_rate(10, 3.88) == 9
    assert rules.next_rate(63, 4.8) == 76


def test_a_check_needs_both_pairs_and_ends_at_a_first_pair_outside_the_band() -> None:
    assert rules.check(fake({63: [3.9, 4.1]})[0], 63)[0]
    assert not rules.check(fake({63: [4.0, 4.2]})[0], 63)[0]
    measure, seen = fake({63: [3.8, 4.0]})
    accepted, pairs = rules.check(measure, 63)
    assert not accepted and len(pairs) == 1 and seen == [(63, "first")]


def test_the_full_rate_time_is_the_median_of_both_pairs_repeats() -> None:
    pairs = [
        {"base_repeats_ms": [1.0, 2.0, 3.0, 4.0, 100.0]},
        {"base_repeats_ms": [5.0, 6.0, 7.0, 8.0, 9.0]},
    ]
    assert rules.full_rate_ms(pairs) == 5.5


def test_the_full_rate_time_is_recomputed_from_the_accepting_pairs() -> None:
    log = sitting(0, [sample(0)])
    log[2:2] = [
        pair("opening", "first", 4.3, procedure="search", base_repeats_ms=[500.0] * 5),
        pair("opening", "first", 4.0, procedure="search", attempt=1),
        pair("opening", "confirming", 4.0, attempt=1, load={"p_other_busy_pct": 50.0}),
        pair("opening", "confirming", 4.0, attempt=1, base_repeats_ms=[1010.0] * 5),
    ]
    fact = rules.sitting_facts([log], provisional_last=False)[0]
    assert fact["full_rate_recomputed_ms"] == 1005.0 and fact["full_rate_agrees"] is False
    log[2:6] = [pair("opening", "first", 4.0), pair("opening", "confirming", 4.0)]
    assert rules.sitting_facts([log], provisional_last=False)[0]["full_rate_agrees"] is True
    # Only a pair that was not void accepts, wherever a void try is logged.
    loaded = {"p_other_busy_pct": 50.0}
    log.insert(4, pair("opening", "confirming", 4.0, load=loaded, base_repeats_ms=[9.0] * 5))
    assert rules.sitting_facts([log], provisional_last=False)[0]["full_rate_agrees"] is True


def test_the_probe_is_judged_against_the_opening_full_rate_time() -> None:
    log = sitting(0, [sample(0)])
    log[-1] = log[-1] | {"full_rate_ms": 1100.0}
    assert verdict([log]) == "pass"


# One attempt.


def test_a_run_passes_only_below_the_line_on_both_timers() -> None:
    assert verdict([sitting(0, [sample(0, elapsed_seconds=59.999)])]) == "pass"
    assert verdict([sitting(0, [sample(0, elapsed_seconds=60.0)])]) == "fail"
    assert verdict([sitting(0, [sample(0, outer_elapsed_seconds=None)])]) == "fail"
    assert verdict([sitting(0, [sample(0, reply={"kind": "timeout"})])]) == "fail"
    unproved = records("Time limit reached")
    assert verdict([sitting(0, [sample(0, records=unproved)])]) == "fail"
    assert verdict([sitting(0, [sample(0, records=records()[:3])])]) == "fail"


def test_identity_fails_a_run_and_a_missing_reference_settles_nothing() -> None:
    other = TIERS | {"squad": 5}
    assert verdict([sitting(0, [sample(0, tiers=other)])]) == "fail"
    assert states([sitting(0, [sample(0)])], {})[0]["verdict"] == "not determined"


def test_a_unique_cell_fails_a_run_with_another_plan() -> None:
    unique = {
        cell: {"four": four(TIERS), "plan": "another plan", "unique": True, "service": None}
        for cell in rules.cell_order()
    }
    assert states([sitting(0, [sample(0)])], unique)[0]["verdict"] == "fail"


def test_a_run_the_service_contradicts_is_a_failure() -> None:
    mine = four(TIERS)
    assert mine is not None
    service = {
        "status": "OPTIMAL",
        "tiebreak_completed": True,
        "unique_moves": False,
        "four": [mine[0], mine[1] + 1, *mine[2:]],
        "plan_sha256": None,
    }
    references = {cell: ref | {"service": service} for cell, ref in REFERENCES.items()}
    assert states([sitting(0, [sample(0)])], references)[0]["verdict"] == "fail"


def test_a_light_run_that_would_pass_is_repeated_once() -> None:
    assert verdict([sitting(0, [sample(0, probe=probe(3.90))])]) == "pass"
    assert owed([sitting(0, [light(0)], closing=None)])[0] == (1, None)
    assert (0, "light") in owed([sitting(0, [light(0)], closing=None)])
    assert verdict([sitting(0, [light(0), sample(0)])]) == "pass"
    assert verdict([sitting(0, [light(0), sample(0, elapsed_seconds=61.0)])]) == "fail"
    assert verdict([sitting(0, [light(0), light(0)])]) == "not determined"
    missing = sample(0, probe={"milliseconds": None, "error": "no worker"})
    assert (0, "light") in owed([sitting(0, [missing], closing=None)])


def test_a_light_run_that_would_fail_is_a_failure() -> None:
    assert verdict([sitting(0, [light(0, elapsed_seconds=60.0)])]) == "fail"
    assert verdict([sitting(0, [light(0, reply={"kind": "timeout"})])]) == "fail"
    assert verdict([sitting(0, [light(0, tiers=TIERS | {"squad": 5})])]) == "fail"
    assert states([sitting(0, [light(0)])], {})[0]["verdict"] == "not determined"


def test_a_probe_just_below_the_band_scales_the_timers_to_its_edge() -> None:
    # 60 x 3.85 / 3.90 = 59.23 s: a larger timer above that is scaled, one below it passes.
    over = sample(0, probe=probe(3.85), outer_elapsed_seconds=59.3)
    assert (0, "scaled") in owed([sitting(0, [over], closing=None)])
    under = sample(0, probe=probe(3.85), outer_elapsed_seconds=59.1)
    assert verdict([sitting(0, [under])]) == "pass"
    assert verdict([sitting(0, [sample(0, probe=probe(3.80))])]) == "pass"
    edge = sample(0, probe=probe(3.90), outer_elapsed_seconds=59.9)
    assert verdict([sitting(0, [edge])]) == "pass"
    assert (0, "light") in owed([sitting(0, [sample(0, probe=probe(3.799))], closing=None)])
    judged = rules.judged_timers(sample(0, outer_elapsed_seconds=58.5), 3.85)
    assert judged["outer"] == pytest.approx(58.5 * 3.90 / 3.85)
    assert rules.judged_timers(sample(0), 3.79) == rules.timers(sample(0))
    # The convention only raises timers, and only below the band: 58.46 s is its reach.
    below = rules.judged_timers(sample(0, outer_elapsed_seconds=58.4), 3.80)["outer"]
    above = rules.judged_timers(sample(0, outer_elapsed_seconds=58.5), 3.80)["outer"]
    assert below is not None and above is not None and below < 60.0 < above


def test_a_scaled_attempt_is_repeated_once_and_a_scaled_repeat_fails() -> None:
    assert (0, "scaled") in owed([sitting(0, [scaled(0)], closing=None)])
    assert verdict([sitting(0, [scaled(0)])]) == "owed"
    assert verdict([sitting(0, [scaled(0), sample(0)])]) == "pass"
    assert verdict([sitting(0, [scaled(0), scaled(0)])]) == "fail"
    assert verdict([sitting(0, [light(0), scaled(0)])]) == "fail"
    assert verdict([sitting(0, [scaled(0), light(0)])]) == "not determined"
    assert verdict([sitting(0, [scaled(0), sample(0, load={"p_other_busy_pct": 50.0})])]) == (
        "not determined"
    )
    # A probe of 3.799 is light, never scaled; a measured timer at 60 s fails at once.
    assert (0, "light") in owed([sitting(0, [light(0, outer_elapsed_seconds=59.5)], closing=None)])
    at_line = sample(0, probe=probe(3.85), outer_elapsed_seconds=60.0)
    assert verdict([sitting(0, [at_line])]) == "fail"
    unproved = sample(0, probe=probe(3.85), records=records("Time limit reached"))
    assert verdict([sitting(0, [unproved])]) == "fail"
    # A void sitting sets a scaled first attempt aside like a light one.
    assert (0, "void_sitting") in owed([sitting(0, [scaled(0)], closing=False), sitting(1, [])])


def test_a_cell_with_no_reference_is_not_determined_before_the_scaled_rule() -> None:
    assert states([sitting(0, [scaled(0)])], {})[0]["verdict"] == "not determined"
    assert states([sitting(0, [scaled(0), scaled(0)])], {})[0]["verdict"] == "not determined"


def test_a_probe_of_exactly_the_light_floor_is_scaled() -> None:
    # 59.0 x 3.90 / 3.80 = 60.55 s; the probe's slowdown is exactly the floor.
    assert rules.probe_slowdown({"probe": probe(3.80)}, FULL_MS) == rules.LIGHT_FLOOR
    edge = sample(0, probe=probe(3.80), outer_elapsed_seconds=59.0)
    found = states([sitting(0, [edge])])[0]
    assert (found["verdict"], found["owed_reason"]) == ("owed", "scaled")
    assert verdict([sitting(0, [edge, edge])]) == "fail"


def test_a_run_under_load_is_void_and_owed_once() -> None:
    loaded = {"p_other_busy_pct": 10.5}
    assert verdict([sitting(0, [sample(0, load=loaded), sample(0)])]) == "pass"
    assert verdict([sitting(0, [sample(0, load=loaded), sample(0, load=loaded)])]) == (
        "not determined"
    )
    assert verdict([sitting(0, [sample(0, load={"p_other_busy_pct": 10.0})])]) == "pass"
    slow = sample(0, load={"p_other_busy_pct": 50.0}, elapsed_seconds=70.0)
    assert verdict([sitting(0, [slow, sample(0)])]) == "pass"


def test_a_sleep_in_an_attempt_voids_it_before_the_timer_rule() -> None:
    asleep = sample(0, sleep=SLEEP, elapsed_seconds=900.0, outer_elapsed_seconds=900.0)
    assert (0, "void_sleep") in owed([sitting(0, [asleep], closing=None)])
    assert verdict([sitting(0, [asleep, sample(0)])]) == "pass"
    assert verdict([sitting(0, [asleep, asleep])]) == "not determined"
    unknown = sample(0, sleep={"events": None, "error": "x"})
    assert verdict([sitting(0, [unknown])]) == "pass"


def test_an_unreported_run_is_a_failure_unless_the_process_ended_from_outside() -> None:
    assert verdict([sitting(0, [0], stop="exception", closing=None), sitting(1, [])]) == "fail"
    outside = [sitting(0, [0], closing=None), sitting(1, [sample(0)])]
    assert verdict(outside) == "pass"
    twice = [sitting(0, [0], closing=None), sitting(1, [0], closing=None), sitting(2, [])]
    assert verdict(twice) == "fail"
    assert verdict([sitting(0, [light(0), 0], closing=None), sitting(1, [])]) == "not determined"
    # Only a second outside end fails the run; an outside end then any other void or light
    # repeat leaves it not determined.
    loaded = sample(0, load={"p_other_busy_pct": 50.0})
    assert verdict([sitting(0, [0], closing=None), sitting(1, [loaded])]) == "not determined"
    assert verdict([sitting(0, [0], closing=None), sitting(1, [light(0)])]) == "not determined"


def test_an_unreported_run_past_the_line_is_a_failure_whatever_ended_it() -> None:
    past = [sitting(0, [0, crossed(0)], closing=None), sitting(1, [sample(0)])]
    assert verdict(past) == "fail"
    asleep = [sitting(0, [0, crossed(0, sleep=EARLY)], closing=None), sitting(1, [sample(0)])]
    assert verdict(asleep) == "pass"
    other_run = [sitting(0, [0, crossed(1)], closing=None), sitting(1, [sample(0)])]
    assert verdict(other_run) == "pass"


# The repeat: a scaled repeat and a second outside end stand whatever their sitting does.


def test_a_scaled_repeat_stands_whatever_happens_to_its_sitting() -> None:
    # (a) The repeat's sitting fails its closing.
    later = [
        sitting(0, [scaled(0)]),
        sitting(1, [scaled(0)], closing=False),
        sitting(2, [sample(0)]),
    ]
    assert verdict(later) == "fail"
    # (b) The first attempt and its repeat share a sitting that fails its closing: they stay
    # first and repeat.
    shared = [sitting(0, [scaled(0), scaled(0)], closing=False), sitting(1, [sample(0)])]
    found = states(shared)[0]
    assert found["verdict"] == "fail"
    assert [a["status"] for a in found["attempts"]] == ["scaled", "fail", "pass"]
    # (c) The same sitting, stopped before its closing and never closed.
    assert verdict([sitting(0, [scaled(0), scaled(0)], stop="operator", closing=None)]) == "fail"
    # (e) A light first attempt, then a scaled repeat, in one void sitting.
    light_first = [sitting(0, [light(0), scaled(0)], closing=False), sitting(1, [sample(0)])]
    assert verdict(light_first) == "fail"
    # The repeat is the attempt that settled the run.
    decided = rules.decisive(states(later)[0])
    assert decided is not None and decided["sitting"] == 1


def test_a_second_outside_end_stands_whatever_happens_to_its_sitting() -> None:
    # (d) The second outside end's sitting opened, and the opening after it failed.
    refused = sitting(2, [], opening=False, closing=None, stop="calibration")
    ends = [sitting(0, [0], closing=None), sitting(1, [0], closing=None), refused]
    assert verdict([*ends, sitting(3, [sample(0)])]) == "fail"


def test_a_standing_failure_decides_past_an_attempt_that_waits_for_its_closing() -> None:
    # (f) A load-void first attempt, then a repeat measured at 61 s, in a sitting never closed.
    loaded = sample(0, load={"p_other_busy_pct": 50.0})
    slow = sample(0, elapsed_seconds=61.0)
    found = states([sitting(0, [loaded, slow], stop="operator", closing=None)])[0]
    assert found["verdict"] == "fail"
    assert [a["status"] for a in found["attempts"]] == ["void_load", "fail"]


def test_an_earlier_void_sitting_still_sets_a_first_attempt_aside() -> None:
    # (g) A light first attempt in a void sitting, then a scaled attempt in a later sitting:
    # the scaled attempt is the run's first that counts, so the run is owed once more.
    found = states([sitting(0, [light(0)], closing=False), sitting(1, [scaled(0)])])[0]
    assert (found["verdict"], found["owed_reason"]) == ("owed", "scaled")
    # (h) A first outside end in a sitting voided by a failed next opening, then an outside
    # end in a later sitting: the later end is the first that counts.
    refused = sitting(1, [], opening=False, closing=None, stop="calibration")
    ends = [sitting(0, [0], closing=None), refused, sitting(2, [0], closing=None), sitting(3, [])]
    found = states(ends)[0]
    assert (found["verdict"], found["owed_reason"]) == ("owed", "void_outside")


def reported(line: dict[str, Any], report: dict[str, Any]) -> list[list[dict[str, Any]]]:
    """Run 0 with a line row and then its report, and a later sitting where it would pass."""
    log = sitting(0, [0, line])
    log.insert(-1, report)
    return [log, sitting(1, [sample(0)])]


def test_a_line_row_settles_its_attempt_whatever_follows() -> None:
    slow = {"elapsed_seconds": 70.0, "outer_elapsed_seconds": 70.5}
    assert verdict(reported(crossed(0), sample(0, **slow))) == "fail"
    # A sleep stamped after the line row's check ended, or load after the line, voids nothing.
    assert verdict(reported(crossed(0), sample(0, sleep=SLEEP, **slow))) == "fail"
    loaded = {"p_other_busy_pct": 50.0}
    assert verdict(reported(crossed(0), sample(0, load=loaded, **slow))) == "fail"
    # A sleep stamped before it voids the attempt, whichever of its checks found it.
    assert verdict(reported(crossed(0, sleep=EARLY), sample(0, **slow))) == "pass"
    assert verdict(reported(crossed(0), sample(0, sleep=EARLY, **slow))) == "pass"
    # So does load up to the line row.
    assert verdict(reported(crossed(0, load={"p_other_busy_pct": 10.5}), sample(0, **slow))) == (
        "pass"
    )
    # A report whose check could not be read leaves the line row's own check to judge.
    unread = {"from": "2026-12-15T10:00:00.000Z", "to": LINE_TO, "events": None, "error": "x"}
    assert verdict(reported(crossed(0, sleep=EARLY), sample(0, sleep=unread, **slow))) == "pass"
    assert verdict(reported(crossed(0), sample(0, sleep=unread, **slow))) == "fail"
    # An event with no time, or a line row whose check has no end, voids nothing.
    stampless = SLEEP | {"events": [SLEEP["events"][0] | {"time": None}]}
    assert verdict(reported(crossed(0), sample(0, sleep=stampless, **slow))) == "fail"
    endless = crossed(0, sleep=EARLY | {"to": None})
    assert verdict(reported(endless, sample(0, **slow))) == "fail"


def test_a_different_complete_answer_fails_whatever_else_it_shows() -> None:
    wrong = TIERS | {"squad": 5}
    assert verdict(
        [sitting(0, [sample(0, tiers=wrong, sleep=SLEEP)]), sitting(1, [sample(0)])]
    ) == ("fail")
    loaded = {"p_other_busy_pct": 50.0}
    assert verdict(
        [sitting(0, [sample(0, tiers=wrong, load=loaded)]), sitting(1, [sample(0)])]
    ) == ("fail")
    assert verdict(reported(crossed(0, sleep=EARLY), sample(0, tiers=wrong))) == "fail"
    assert verdict([sitting(0, [light(0, tiers=wrong)])]) == "fail"


def test_an_event_stamped_when_the_line_rows_check_ended_is_not_before_it() -> None:
    slow = {"elapsed_seconds": 70.0, "outer_elapsed_seconds": 70.5}
    at_end = SLEEP | {"events": [SLEEP["events"][0] | {"time": "2026-12-15T10:01:00.5000000Z"}]}
    assert verdict(reported(crossed(0), sample(0, sleep=at_end, **slow))) == "fail"
    before = SLEEP | {"events": [SLEEP["events"][0] | {"time": "2026-12-15T10:01:00.4999990Z"}]}
    assert verdict(reported(crossed(0), sample(0, sleep=before, **slow))) == "pass"


def test_only_a_complete_answer_fails_identity_before_the_sleep_and_load_rules() -> None:
    # An attempt that is not complete is judged by the sleep and load rules, whatever its
    # tiers: other tiers, or none, as a timeout's reply carries.
    unproved = records("Time limit reached")
    wrong = {"tiers": TIERS | {"squad": 5}, "records": unproved}
    timeout = {"tiers": None, "records": unproved, "reply": {"kind": "timeout"}}
    for change in (wrong, timeout):
        asleep = sample(0, sleep=SLEEP, **change)
        assert verdict([sitting(0, [asleep]), sitting(1, [sample(0)])]) == "pass"
        loaded = sample(0, load={"p_other_busy_pct": 50.0}, **change)
        assert verdict([sitting(0, [loaded]), sitting(1, [sample(0)])]) == "pass"
        assert verdict([sitting(0, [sample(0, **change)])]) == "fail"


def test_times_are_read_with_their_zone_to_the_microsecond() -> None:
    utc = datetime.UTC
    assert rules.instant("2026-12-15T10:00:30.1234567Z") == datetime.datetime(
        2026, 12, 15, 10, 0, 30, 123456, tzinfo=utc
    )
    assert rules.instant(LINE_TO) == datetime.datetime(2026, 12, 15, 10, 1, 0, 500000, tzinfo=utc)
    assert rules.instant("2026-12-15T13:00:00+03:00") == datetime.datetime(
        2026, 12, 15, 10, tzinfo=utc
    )
    assert rules.instant("2026-12-15T10:00:00") is None
    assert rules.instant("t") is None and rules.instant(None) is None
    assert rules.instant("2026-02-30T10:00:00Z") is None
    assert rules.instant("2026-12-15T25:00:00Z") is None


# Sittings.


def test_a_failed_closing_voids_the_sitting_once() -> None:
    void = sitting(0, [sample(0)], closing=False)
    assert owed([void, sitting(1, [], closing=None)])[-1] == (0, "void_sitting")
    assert verdict([void, sitting(1, [sample(0)])]) == "pass"
    twice = [void, sitting(1, [sample(0)], closing=False), sitting(2, [])]
    assert verdict(twice) == "not determined"
    assert verdict([sitting(0, [sample(0)], closing=None)]) == "pending"
    both = sitting(0, [light(0), sample(0)], closing=False)
    assert (0, "void_sitting") in owed([both, sitting(1, [], closing=None)])


def test_a_failure_measured_on_the_profile_stands_whatever_its_sitting() -> None:
    slow = sample(5, elapsed_seconds=61.0)
    assert verdict([sitting(0, [slow], closing=False), sitting(1, [sample(5)])], 5) == "fail"
    assert verdict([sitting(0, [slow], stop="operator", closing=None)], 5) == "fail"
    refused = sitting(1, [], opening=False, closing=None, stop="calibration")
    assert verdict([sitting(0, [slow], stop="operator", closing=None), refused], 5) == "fail"
    heavier = sample(5, elapsed_seconds=61.0, probe=probe(4.3))
    void = [sitting(0, [heavier], closing=False), sitting(1, [], closing=None)]
    assert (5, "void_sitting") in owed(void)
    # A probe of exactly 4.10 is not heavier than the band.
    edge = sample(5, elapsed_seconds=61.0, probe=probe(4.10))
    assert rules.probe_slowdown(edge, FULL_MS) == rules.BAND[1]
    assert verdict([sitting(0, [edge], closing=False), sitting(1, [], closing=None)], 5) == "fail"
    wrong = sample(5, tiers=TIERS | {"squad": 5}, probe=probe(4.3))
    assert verdict([sitting(0, [wrong], closing=False)], 5) == "fail"
    # A wrong answer stands on a heavier profile even when it was slow too.
    slow_wrong = sample(5, tiers=TIERS | {"squad": 5}, elapsed_seconds=61.0, probe=probe(4.3))
    assert verdict([sitting(0, [slow_wrong], closing=False), sitting(1, [sample(5)])], 5) == "fail"
    # A line row's failure is a failure on time: a heavier probe lets a void sitting set it aside.
    line_heavier = sitting(0, [5, crossed(5)], closing=False)
    line_heavier.insert(-1, sample(5, elapsed_seconds=70.0, probe=probe(4.3)))
    assert (5, "void_sitting") in owed([line_heavier, sitting(1, [], closing=None)])
    assert verdict([sitting(0, [5, crossed(5)], closing=False), sitting(1, [sample(5)])], 5) == (
        "fail"
    )
    assert verdict([sitting(0, [light(5, elapsed_seconds=61.0)], closing=False)], 5) == "fail"
    assert verdict([sitting(0, [5], stop="exception", closing=False)], 5) == "fail"
    # A failure with no probe stands: nothing shows a heavier profile.
    unprobed = sample(5, elapsed_seconds=61.0, probe=None)
    assert verdict([sitting(0, [unprobed], closing=False), sitting(1, [sample(5)])], 5) == "fail"
    assert verdict([sitting(0, [sample(5)], closing=False)], 5) == "owed"


def test_a_stopped_sitting_is_closed_by_the_next_check() -> None:
    stopped = sitting(0, [sample(0)], stop="operator", closing=None)
    assert verdict([stopped, sitting(1, [], closing=None)]) == "pass"
    failed = sitting(1, [], closing=None, opening=False, stop="calibration")
    assert verdict([stopped, failed]) == "owed"
    with pytest.raises(ValueError, match="no closing"):
        rules.owed_work([sitting(0, [sample(0)], closing=None), [], []], REFERENCES)


def test_a_stopped_resumed_sitting_is_voided_by_the_next_failed_check() -> None:
    first = sitting(0, [sample(run) for run in range(60)], stop="load_limit", closing=None)
    second = sitting(1, [sample(60)], stop="operator", closing=None)
    third = sitting(2, [], closing=None, opening=False, stop="calibration")
    found = states([first, second, third, sitting(3, [], closing=None)])
    assert found[0]["verdict"] == "pass"
    assert (found[60]["verdict"], found[60]["owed_reason"]) == ("owed", "void_sitting")


def test_a_stopped_sitting_is_closed_by_the_next_opening_not_its_closing() -> None:
    first = sitting(0, [sample(0)], stop="operator", closing=None)
    found = states([first, sitting(1, [sample(1)], closing=False)])
    assert found[0]["verdict"] == "pass" and found[1]["verdict"] == "owed"


def test_a_check_cut_short_is_judged_on_its_logged_pairs() -> None:
    stop = {"event": "stop", "cause": "operator", "reason": "test"}
    closing_cut = [*sitting(0, [sample(0)], closing=None), pair("closing", "first", 3.70), stop]
    found = states([closing_cut, sitting(1, [], closing=None)])
    assert (found[0]["verdict"], found[0]["owed_reason"]) == ("owed", "void_sitting")
    stopped = sitting(0, [sample(0)], stop="operator", closing=None)
    opening_cut = [*sitting(1, [], opening=None, closing=None), pair("opening", "first", 4.3), stop]
    found = states([stopped, opening_cut, sitting(2, [], closing=None)])
    assert (found[0]["verdict"], found[0]["owed_reason"]) == ("owed", "void_sitting")
    void_pairs = [
        pair("closing", "first", 3.70, load={"p_other_busy_pct": 50.0}),
        pair("closing", "first", 3.70, sleep=SLEEP),
        pair("closing", "first", 4.0),
    ]
    quiet_cut = [*sitting(0, [sample(0)], closing=None), *void_pairs, stop]
    assert verdict([quiet_cut, sitting(1, [], closing=None)]) == "pass"
    assert verdict([quiet_cut]) == "pending"
    # A first pair in the band and a confirming pair outside it fail a check cut short.
    confirming_cut = [
        *sitting(0, [sample(0)], closing=None),
        pair("closing", "first", 4.0),
        pair("closing", "confirming", 4.3),
        stop,
    ]
    found = states([confirming_cut, sitting(1, [], closing=None)])
    assert (found[0]["verdict"], found[0]["owed_reason"]) == ("owed", "void_sitting")


def test_a_check_cut_short_keeps_the_whole_band() -> None:
    # A logged pair at 3.92 or 4.08 lies in the band, so the cut check decides nothing and
    # the next opening closes the sitting.
    stop = {"event": "stop", "cause": "operator", "reason": "test"}
    for ratio in (3.92, 4.08):
        cut = [*sitting(0, [sample(0)], closing=None), pair("closing", "first", ratio), stop]
        assert verdict([cut, sitting(1, [], closing=None)]) == "pass"


def test_a_sitting_with_other_worker_files_is_set_aside() -> None:
    first = sitting(0, [sample(0)], stop="operator", closing=None)
    second = sitting(1, [sample(1)])
    second[1] = {"event": "worker_files", "files": {"assets/stages.worker.js": "b" * 64}}
    found = states([first, second])
    assert found[0]["verdict"] == "pass" and found[1]["verdict"] == "owed"


def test_attempts_after_a_refused_opening_are_set_aside() -> None:
    assert verdict([sitting(0, [sample(0)], opening=False)]) == "owed"
    assert verdict([sitting(0, [sample(0, elapsed_seconds=70.0)], opening=False)]) == "owed"


def test_the_work_runs_new_runs_then_void_repeats_then_light_repeats() -> None:
    log = sitting(
        0, [light(0), sample(1, load={"p_other_busy_pct": 50.0}), sample(2)], closing=None
    )
    work = owed([log])
    assert work[:2] == [(3, None), (4, None)] and len(work) == 89
    assert work[-2:] == [(1, "void_load"), (0, "light")]


def test_scaled_repeats_wait_with_the_light_ones_in_run_order() -> None:
    log = sitting(
        0, [scaled(0), light(1), sample(2, load={"p_other_busy_pct": 50.0})], closing=None
    )
    work = owed([log])
    assert work[0] == (3, None) and len(work) == 90
    assert work[-3:] == [(2, "void_load"), (0, "scaled"), (1, "light")]


def test_scenario_a_a_light_run_before_the_hour_limit_is_repeated_next_sitting() -> None:
    first = [light(12) if run == 12 else sample(run) for run in range(60)]
    logs = [sitting(0, first, stop="load_limit", closing=None), sitting(1, [], closing=None)]
    assert owed(logs) == [(run, None) for run in range(60, 90)] + [(12, "light")]


def test_scenario_b_an_owed_light_repeat_survives_a_stop() -> None:
    first = [light(run) if run in (12, 40) else sample(run) for run in range(90)]
    logs = [
        sitting(0, [*first, sample(12)], stop="operator", closing=None),
        sitting(1, [], closing=None),
    ]
    assert owed(logs) == [(40, "light")]


def closing_only(accepted: bool = True) -> list[dict[str, Any]]:
    return [
        {"event": "protocol", "plan": "close", "sitting": None},
        {"event": "worker_files", "files": FILES},
        outcome("closing", "check", accepted),
    ]


def test_four_sittings_then_one_closing_only_invocation() -> None:
    searched = sitting(0, [], closing=None, opening=False, stop="calibration")
    loaded = sitting(1, [sample(run) for run in range(50)], stop="load_limit", closing=None)
    loaded[2] = outcome("opening", "search")  # no earlier sitting froze a rate
    refused = sitting(2, [], closing=None, opening=False, stop="calibration")
    owed_runs = [*range(50, 90), *range(50)]
    fourth = sitting(3, [sample(run) for run in owed_runs], stop="operator", closing=None)
    logs = [searched, loaded, refused, fourth]
    assert owed([searched, loaded, refused, sitting(3, [], closing=None)])[:1] == [(50, None)]
    assert rules.next_plan(logs, [], REFERENCES) == "close"
    assert {state["verdict"] for state in states(logs).values()} == {"pending"}
    closed = states([*logs, closing_only()])
    assert {state["verdict"] for state in closed.values()} == {"pass"}
    assert rules.next_plan(logs, [closing_only()], REFERENCES) is None
    failed = states([*logs, closing_only(False)])
    assert {failed[run]["verdict"] for run in range(50, 90)} == {"owed"}
    assert {failed[run]["verdict"] for run in range(50)} == {"not determined"}


def test_the_reading_goes_on_while_work_is_owed_or_a_sitting_waits_for_its_closing() -> None:
    assert rules.next_plan([], [], REFERENCES) == "timing"
    done = sitting(0, [sample(run) for run in range(90)])
    assert rules.next_plan([done], [], REFERENCES) is None
    stopped = sitting(0, [sample(run) for run in range(90)], stop="operator", closing=None)
    assert rules.next_plan([stopped], [], REFERENCES) == "timing"
    part = sitting(0, [sample(run) for run in range(10)], stop="load_limit", closing=None)
    assert rules.next_plan([part, sitting(1, [], closing=None)], [], REFERENCES) == "timing"
    empty = [sitting(k, [], closing=None, opening=False) for k in range(4)]
    assert rules.next_plan(empty, [], REFERENCES) is None
    # A fourth sitting follows three, refused or stopped.
    assert rules.next_plan(empty[:3], [], REFERENCES) == "timing"
    third = sitting(2, [sample(run) for run in range(90)], stop="operator", closing=None)
    assert rules.next_plan([*empty[:2], third], [], REFERENCES) == "timing"
    # A third sitting left unclosed by a fourth whose opening ended without a decision.
    cut_opening = sitting(3, [], opening=None, closing=None, stop="exception")
    logs = [*empty[:2], third, cut_opening]
    assert rules.next_plan(logs, [], REFERENCES) == "close"
    assert rules.next_plan(logs, [closing_only()], REFERENCES) is None


# The classes.


def test_the_classes_need_every_run_and_step0_whole() -> None:
    assert rules.class_verdict(["pass"] * 45, []) == "pass"
    assert rules.class_verdict(["pass"] * 44 + ["not determined"], []) == "not determined"
    assert rules.class_verdict(["pass"] * 44 + ["fail"], ["x"]) == "fail"
    assert rules.class_verdict(["pass"] * 45, ["no device reference"]) == "not determined"


# The population.


def fingerprint() -> tuple[dict[str, Any], dict[str, Any]]:
    counts = [1, 2, 1, 5, 5, 3, 4, 1, 2, 3, 5, 5, 3, 5, 5]
    provenance = {
        key: rules.POPULATION[key]
        for key in (
            "source_snapshot_id",
            "projection_handoff_fingerprint",
            "document_sha256",
            "players",
        )
    } | {
        "members": [
            {
                "member": f"gw15-member{index}",
                "free_transfers": count,
                "entry_sha256": f"{index:064x}",
            }
            for index, count in enumerate(counts, start=1)
        ]
    }
    return provenance, rules.population_fingerprint(provenance, 15)


def test_a_population_other_than_the_declared_one_is_refused() -> None:
    provenance, found = fingerprint()
    problems = rules.population_problems(found)
    # Synthetic entries: only the cohort digest differs from the declared population.
    assert [problem.split(":")[0] for problem in problems] == ["cohort_sha256"]
    assert found["free_transfers"] == rules.POPULATION["free_transfers"]
    bigger = rules.population_fingerprint(provenance, 16)
    assert rules.population_problems(bigger)[0].startswith("league_members")
    for key in ("source_snapshot_id", "projection_handoff_fingerprint", "document_sha256"):
        changed = rules.population_problems(found | {key: "other"})
        assert any(problem.startswith(key) for problem in changed), key
    assert any(p.startswith("players") for p in rules.population_problems(found | {"players": 1}))


def test_the_cohort_digest_joins_the_entry_digests_without_a_separator() -> None:
    provenance, found = fingerprint()
    joined = "".join(member["entry_sha256"] for member in provenance["members"])
    assert found["cohort_sha256"] == hashlib.sha256(joined.encode()).hexdigest()


# Step 0.


def node(purpose: str, cell: str, budget: str, **change: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "event": "node_stage_sample",
        "label": {"task": 0, "purpose": purpose, "cell": cell, "budget": budget},
        "reply": {"kind": "answer", "answer": {"plan_weeks": PLAN}},
        "records": records(),
        "tiers": TIERS,
        "worker_seconds": 1.0,
        "uniqueness": {"verdict": "NOT_UNIQUE"} if budget == "plain" else None,
    }
    for key, value in change.items():
        row[key] = value
    return row


def step0_log(**changes: dict[str, Any]) -> list[dict[str, Any]]:
    """A finished step 0 in which every reference agrees, unless a key's row is changed."""
    provenance, found = fingerprint()
    log: list[dict[str, Any]] = [
        {"event": "protocol", "plan": "step0", "population": provenance}
        | {"population_fingerprint": found}
    ]
    for cell in rules.cell_order():
        for budget in ("plain", "transport"):
            log.append(node("reference", cell, budget, **changes.get(f"{cell}/{budget}", {})))
        log.append(
            {
                "event": "service_reference",
                "cell": cell,
                "status": "OPTIMAL",
                "objective_scaled": 100,
                "tiers": [2, 3, 4],
                "tiebreak_completed": True,
                "unique_moves": False,
                "weeks": PLAN,
            }
            | changes.get(f"{cell}/service", {})
        )
    for ordinal in range(1, 16):
        for count in rules.FREE_TRANSFER_COUNTS:
            cell = f"gw15-member{ordinal}-ft{count}"
            log.append(node("class_check", cell, "transport", **changes.get(cell, {})))
    return [*log, {"event": "step0_finished"}]


def conditions(
    log: list[dict[str, Any]], earlier: list[list[dict[str, Any]]] | None = None
) -> dict[str, list[str]]:
    provenance = log[0]["population"]
    own = {m["member"]: m["free_transfers"] for m in provenance["members"]}
    found = [rules.step0_summary(other, found_only=True) for other in earlier or []]
    return rules.class_conditions(rules.step0_summary(log), own, found)


def test_a_whole_step0_leaves_both_classes_open() -> None:
    assert conditions(step0_log()) == {"ft0": [], "ft1-5": []}


def test_step0_stops_on_a_rows_difference_an_invalid_witness_or_the_service() -> None:
    differ = {"gw15-member3-ft0/transport": {"tiers": TIERS | {"captain": 9}}}
    assert "differs from the plain one" in conditions(step0_log(**differ))["ft1-5"][0]
    witness = {"gw15-member3-own/plain": {"uniqueness": {"verdict": "INVALID_WITNESS"}}}
    assert "invalid witness" in conditions(step0_log(**witness))["ft0"][0]
    primary = {"gw15-member3-own/service": {"objective_scaled": 99}}
    assert "service differ" in conditions(step0_log(**primary))["ft0"][0]
    feasible = {"gw15-member3-own/service": {"tiebreak_completed": False, "tiers": [2, 3, 5]}}
    assert conditions(step0_log(**feasible)) == {"ft0": [], "ft1-5": []}
    unproved = {"gw15-member3-own/service": {"status": "FEASIBLE"}}
    assert conditions(step0_log(**unproved)) == {"ft0": [], "ft1-5": []}


def test_step0_reads_the_service_rule_as_declared() -> None:
    smaller = {"gw15-member3-own/service": {"tiebreak_completed": False, "tiers": [2, 3, 3]}}
    assert "service differ" in conditions(step0_log(**smaller))["ft0"][0]
    later = {"gw15-member3-own/service": {"tiebreak_completed": False, "tiers": [3, 1, 1]}}
    assert conditions(step0_log(**later)) == {"ft0": [], "ft1-5": []}
    ranks = {"gw15-member3-own/service": {"tiers": [2, 3, 5]}}
    assert "service differ" in conditions(step0_log(**ranks))["ft0"][0]
    unique_plan: dict[str, dict[str, Any]] = {
        "gw15-member3-own/plain": {"uniqueness": {"verdict": "UNIQUE"}},
        "gw15-member3-own/service": {"weeks": OTHER_PLAN},
    }
    assert "service differ" in conditions(step0_log(**unique_plan))["ft0"][0]


def test_step0_compares_plans_only_where_the_cell_is_unique() -> None:
    other_answer: dict[str, Any] = {
        "reply": {"kind": "answer", "answer": {"plan_weeks": OTHER_PLAN}}
    }
    plans: dict[str, dict[str, Any]] = {
        "gw15-member3-own/plain": {"uniqueness": {"verdict": "UNIQUE"}},
        "gw15-member3-own/transport": other_answer,
    }
    assert "differs from the plain one" in conditions(step0_log(**plans))["ft0"][0]
    counts: dict[str, dict[str, Any]] = {
        "gw15-member2-own/plain": {"uniqueness": {"verdict": "UNIQUE"}},
        "gw15-member2-ft3": other_answer,
    }
    found = conditions(step0_log(**counts))
    assert found["ft0"] == [] and "plan differs between counts" in found["ft1-5"][0]
    assert conditions(step0_log(**{"gw15-member2-ft3": other_answer})) == {"ft0": [], "ft1-5": []}


def test_an_unproved_reference_or_class_count_leaves_its_class_open() -> None:
    slow = records("Time limit reached")
    found = conditions(step0_log(**{"gw15-member2-ft0/plain": {"records": slow}}))
    assert found["ft1-5"] == [] and "no device reference" in found["ft0"][0]
    found = conditions(step0_log(**{"gw15-member2-ft4": {"records": slow}}))
    assert found["ft0"] == [] and "not proved within 900 s" in found["ft1-5"][0]
    found = conditions(step0_log(**{"gw15-member2-ft4": {"tiers": TIERS | {"starter": 1}}}))
    assert "differ between counts" in found["ft1-5"][0]


def test_step0_uses_the_last_attempt_of_a_retried_task() -> None:
    log = step0_log()
    failed = node("reference", "gw15-member2-ft0", "plain", reply={"kind": "failed"}, tiers=None)
    index = next(
        i
        for i, row in enumerate(log)
        if row["event"] == "node_stage_sample"
        and row["label"]["cell"] == "gw15-member2-ft0"
        and row["label"]["budget"] == "plain"
    )
    log.insert(index, failed)
    assert conditions(log) == {"ft0": [], "ft1-5": []}
    assert "step 0 did not finish" in rules.step0_summary(log[:-1])["stops"]


def cut(log: list[dict[str, Any]], before: str) -> list[dict[str, Any]]:
    """A step 0 log that ended from outside just before the first row of the given cell."""
    index = next(i for i, row in enumerate(log) if (row.get("label") or {}).get("cell") == before)
    return log[:index]


def test_what_an_earlier_step0_log_found_binds_but_not_what_it_lacks() -> None:
    whole = step0_log()
    assert conditions(whole, [cut(step0_log(), "gw15-member2-ft0")]) == {"ft0": [], "ft1-5": []}
    witness = {"gw15-member1-ft0/plain": {"uniqueness": {"verdict": "INVALID_WITNESS"}}}
    found = conditions(whole, [cut(step0_log(**witness), "gw15-member2-ft0")])
    assert found["ft0"] == found["ft1-5"] != []
    assert found["ft0"][0].startswith("earlier step 0: gw15-member1-ft0")
    slow = {"gw15-member1-ft0/plain": {"records": records("Time limit reached")}}
    found = conditions(whole, [cut(step0_log(**slow), "gw15-member2-ft0")])
    assert found["ft1-5"] == [] and "no device reference" in found["ft0"][0]
    aborted = {"gw15-member1-ft0/plain": {"reply": {"kind": "failed"}, "tiers": None}}
    once = cut(step0_log(**aborted), "gw15-member2-ft0")
    assert conditions(whole, [once]) == {"ft0": [], "ft1-5": []}
    count = {"gw15-member1-ft2": {"records": records("Time limit reached")}}
    found = conditions(whole, [cut(step0_log(**count), "gw15-member2-ft1")])
    assert found["ft0"] == [] and "not proved" in found["ft1-5"][0]


def test_step0_runs_once_more_only_after_an_outside_end() -> None:
    assert rules.step0_state([])[0] == "open"
    outside = step0_log()[:10]
    assert rules.step0_state([outside])[0] == "open"
    stopped = [*outside, {"event": "stop", "cause": "operator", "reason": "x"}]
    assert rules.step0_state([stopped])[:2] == ("ended", stopped)
    assert rules.step0_state([outside, outside[:5]])[0] == "ended"
    whole = step0_log()
    assert rules.step0_state([outside, whole]) == ("finished", whole, [outside])


# The log directory and the record's refusals.


def protocol(plan: str, sitting: int | None = None, **change: Any) -> dict[str, Any]:
    _, found = fingerprint()
    return {
        "event": "protocol",
        "plan": plan,
        "sitting": sitting,
        "declaration": rules.DECLARATION,
        "declaration_sha256": "d",
        "code_sha256": {"c": "1"},
        "build_sha256": {"worker_files": FILES, "node_bundle": "n"},
        "load_rule": {"script_sha256": "s"},
        "step0_log": {"file": "step0.jsonl", "sha256": "z"} if plan != "step0" else None,
        "population_fingerprint": found,
    } | change


def test_the_record_refuses_logs_that_differ_or_exceed_the_declaration() -> None:
    step0 = [protocol("step0"), {"event": "step0_finished"}]
    timing = [[protocol("timing", k)] for k in range(4)]
    assert rules.log_problems([step0], timing, [], "z", {"c": "1"}) == []
    # The closing-only log does not count toward the four.
    assert rules.log_problems([step0], timing, [[protocol("close")]], "z", {"c": "1"}) == []
    assert rules.log_problems([step0], timing, [], "y", None)
    assert rules.log_problems([step0], [*timing, [protocol("timing", 4)]], [], "z", None)
    assert rules.log_problems([step0], timing[1:], [], "z", None)
    assert rules.log_problems([step0], timing[:3], [[protocol("close")]], "z", None)
    assert rules.log_problems([step0], timing, [], "z", {"c": "2"}) == [
        "the logs ran other code than this checkout holds"
    ]
    for key, value in (
        ("declaration_sha256", "e"),
        ("head", "another commit"),
        ("code_sha256", {"c": "2"}),
        ("build_sha256", {"worker_files": {}, "node_bundle": "n"}),
        ("load_rule", {"script_sha256": "t"}),
        ("log_directory", "C:/elsewhere/device-admission-w3"),
    ):
        changed = [*timing[:3], [protocol("timing", 3, **{key: value})]]
        assert rules.log_problems([step0], changed, [], "z", None), key
    assert rules.log_problems([step0, step0], timing, [], "z", None)


def test_every_file_of_the_log_directory_is_read(tmp_path: Path) -> None:
    named = tmp_path / "sitting0.txt"
    named.write_text(json.dumps(protocol("timing", 0)) + "\n", "utf-8")
    (tmp_path / "empty.jsonl").write_text("", "utf-8")
    (tmp_path / "notes.log").write_text("not a log\n", "utf-8")
    (tmp_path / rules.STOP_NAME).write_text("stop\n", "utf-8")
    (tmp_path / "folder").mkdir()
    logs, other = rules.reading_logs(tmp_path)
    assert list(logs) == [named.resolve()]
    assert sorted(path.name for path in other) == ["empty.jsonl", "folder", "notes.log"]
    assert list(rules.logs_in(tmp_path, "timing")) == [named.resolve()]
    assert rules.logs_in(tmp_path, "step0") == {}


def test_only_what_an_outside_end_leaves_is_rowless(tmp_path: Path) -> None:
    rows = [protocol("timing", 0), *sitting(0, [sample(5, elapsed_seconds=75.0)])[1:]]
    text = "".join(json.dumps(row) + "\n" for row in rows)
    (tmp_path / "utf16.jsonl").write_text(text, encoding="utf-16")
    (tmp_path / "copy.jsonl.gz").write_bytes(gzip.compress(text.encode()))
    (tmp_path / "notes.txt").write_text("the owner needed the PC\n", "utf-8")
    (tmp_path / "zeros.jsonl").write_bytes(b"\x00" * 64)
    (tmp_path / "cut.jsonl").write_text(json.dumps(protocol("timing", 1))[:40], "utf-8")
    (tmp_path / "empty.jsonl").write_bytes(b"")
    names = ("utf16.jsonl", "copy.jsonl.gz", "notes.txt", "zeros.jsonl", "cut.jsonl", "empty.jsonl")
    assert [rules.rowless(tmp_path / name) for name in names] == [False] * 4 + [True] * 2
    logs, other = rules.reading_logs(tmp_path)
    assert logs == {} and sorted(path.name for path in other) == sorted(names)
    # A line break, or bytes that are not strict UTF-8, make a file that is not rowless.
    broken = tmp_path / "two.jsonl"
    broken.write_bytes(b'{"event": "proto\n{"event": "wor')
    latin = tmp_path / "latin.jsonl"
    latin.write_bytes(b'{"event": "caf\xe9')
    assert not rules.rowless(broken) and not rules.rowless(latin)
    # A whole first row without its newline is a row: its file is a log, not rowless.
    whole = tmp_path / "whole.jsonl"
    whole.write_text(json.dumps(protocol("timing", 0)), "utf-8")
    assert not rules.rowless(whole) and rules.read_log(whole) == ([protocol("timing", 0)], 0)


def test_a_log_may_be_cut_only_at_its_end(tmp_path: Path) -> None:
    rows = [protocol("timing", 0), {"event": "worker_files", "files": FILES}]
    text = "".join(json.dumps(row) + "\n" for row in rows)
    cut = tmp_path / "cut.jsonl"
    cut.write_text(text + '{"event": "run_st', "utf-8")
    assert rules.read_log(cut) == (rows, 1)
    crlf = tmp_path / "crlf.jsonl"
    crlf.write_bytes(text.replace("\n", "\r\n").encode())
    assert rules.read_log(crlf) == (rows, 0)
    for name, damaged in (
        ("early.jsonl", '{"event": "run_st\n' + text),
        ("ended.jsonl", text + '{"event": "run_st\n'),
    ):
        (tmp_path / name).write_text(damaged, "utf-8")
        with pytest.raises(ValueError, match="not a row before its end"):
            rules.read_log(tmp_path / name)
    with pytest.raises(ValueError, match="not a row before its end"):
        rules.reading_logs(tmp_path)


def test_the_reading_ends_only_where_its_rules_end_it() -> None:
    whole = step0_log()
    assert rules.reading_end([], [], []) is None
    assert rules.reading_end([whole[:10]], [], []) is None
    stopped = [*whole[:10], {"event": "stop", "cause": "exception", "reason": "x"}]
    assert rules.reading_end([stopped], [], []) == "step 0 ended early and cannot run again"
    unproved = step0_log(**{"gw15-member2-ft4": {"records": records("x")}})
    assert "left a class not determined" in str(rules.reading_end([unproved], [], []))
    assert rules.reading_end([whole], [], []) is None
    done = sitting(0, [sample(run) for run in range(90)])
    assert "nothing is owed" in str(rules.reading_end([whole], [done], []))
    fourth = [sitting(k, [], opening=False, closing=None) for k in range(3)]
    fourth.append(sitting(3, [sample(0)], stop="operator", closing=None))
    assert rules.reading_end([whole], fourth, []) is None
    assert rules.reading_end([whole], fourth, [closing_only()]) is not None


def test_code_files_are_hashed_as_committed() -> None:
    found = rules.code_sha256()
    assert list(found) == list(rules.CODE_FILES)
    assert all(len(value) == 64 for value in found.values())


# The record.


def timing_protocol(step0: list[dict[str, Any]], index: int, **change: Any) -> dict[str, Any]:
    return {
        "event": "protocol",
        "plan": "timing",
        "sitting": index,
        "head": "h",
        "declaration_sha256": "d",
        "population_fingerprint": step0[0]["population_fingerprint"],
    } | change


def built(
    monkeypatch: pytest.MonkeyPatch,
    logs: list[list[dict[str, Any]]],
    step0: list[dict[str, Any]] | None = None,
    patch: bool = True,
) -> dict[str, Any]:
    step0 = step0 or step0_log()
    if patch:
        monkeypatch.setattr(rules, "POPULATION", step0[0]["population_fingerprint"])
    named = [[timing_protocol(step0, k), *log[1:]] for k, log in enumerate(logs)]
    return rules.build_record(step0, named)


def test_the_record_reads_the_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    record = built(monkeypatch, [sitting(0, [sample(run) for run in range(90)])])
    assert record["classes"]["ft0"]["runs"] == {"pass": 45}
    assert record["classes"]["ft1-5"]["both_timers_under"] == {
        "30.0": 45,
        "60.0": 45,
        "120.0": 45,
    }
    assert [record["classes"][name]["verdict"] for name in rules.CLASS_NAMES] == ["pass", "pass"]
    assert record["reading"] == "pass" and record["contract_version"] == 3
    slow = sitting(
        0, [sample(run, elapsed_seconds=60.0 if run == 5 else 10.0) for run in range(90)]
    )
    record = built(monkeypatch, [slow])
    failed = rules.cell_class(rules.timing_order()[5]["cell"], {})
    assert record["classes"][failed]["verdict"] == "fail" and record["reading"] == "no pass"
    committed_text(record)


def test_a_profile_inside_the_band_with_probe_noise_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    noisy = [sample(run, probe=probe(3.95 * (0.98 if run % 2 else 1.02))) for run in range(90)]
    record = built(monkeypatch, [sitting(0, noisy)])
    assert record["reading"] == "pass"
    spread = record["sittings"][0]["probe_slowdown_spread"]
    assert spread["n"] == 90 and spread["min"] == pytest.approx(3.871)
    assert spread["max"] == pytest.approx(4.029)


def test_the_record_reports_the_capped_repeat_spreads(monkeypatch: pytest.MonkeyPatch) -> None:
    log = sitting(0, [sample(run) for run in range(90)])
    log[2:2] = [
        pair("opening", "first", 4.0, procedure="search", capped_repeats_ms=[3900.0] * 5),
        pair("opening", "confirming", 4.0, procedure="search", capped_repeats_ms=[4100.0] * 5),
    ]
    log[-1:-1] = [pair("closing", "first", 4.0), pair("closing", "confirming", 4.0)]
    entry = built(monkeypatch, [log])["sittings"][0]
    opening = entry["capped_repeat_spread"]["opening"]
    assert (opening["n"], opening["median"], opening["min"], opening["max"]) == (
        10,
        4000.0,
        3900.0,
        4100.0,
    )
    assert opening["relative_sd"] == pytest.approx(0.02635, rel=1e-3)
    assert entry["capped_repeat_spread"]["closing"]["relative_sd"] == 0.0
    assert entry["full_rate_agrees"] is True
    assert entry["calibration_pairs"][0]["base_repeats_ms"] == [FULL_MS] * 5


def test_the_record_leaves_a_never_closed_last_sitting_not_determined(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log = sitting(0, [sample(run) for run in range(90)], stop="operator", closing=None)
    record = built(monkeypatch, [log])
    assert [record["classes"][n]["verdict"] for n in rules.CLASS_NAMES] == ["not determined"] * 2
    assert record["reading"] == "no pass"
    assert record["runs"][0]["verdict"] == "not determined"
    assert record["runs"][0]["not_determined_reason"] == "its sitting was never closed"
    owing = built(monkeypatch, [sitting(0, [sample(run) for run in range(89)])])
    assert owing["runs"][89]["not_determined_reason"] == "owed once more (not yet run)"


def test_the_record_refuses_another_population(monkeypatch: pytest.MonkeyPatch) -> None:
    log = sitting(0, [sample(run) for run in range(90)])
    assert built(monkeypatch, [log], patch=False)["reading"] == "no pass"
    step0 = step0_log()
    monkeypatch.setattr(rules, "POPULATION", step0[0]["population_fingerprint"])
    other = timing_protocol(step0, 0, population_fingerprint={"players": 1})
    assert rules.build_record(step0, [[other, *log[1:]]])["reading"] == "no pass"


def test_a_step0_problem_of_one_class_leaves_the_other_class_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step0 = step0_log(**{"gw15-member2-ft4": {"tiers": TIERS | {"starter": 1}}})
    record = built(monkeypatch, [sitting(0, [sample(run) for run in range(90)])], step0=step0)
    assert [record["classes"][n]["verdict"] for n in rules.CLASS_NAMES] == [
        "pass",
        "not determined",
    ]
    assert record["reading"] == "no pass"


def test_a_logged_full_rate_time_that_differs_from_its_pairs_settles_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log = sitting(0, [sample(run) for run in range(90)])
    log[2:2] = [
        pair("opening", "first", 4.0, procedure="search", base_repeats_ms=[900.0] * 5),
        pair("opening", "confirming", 4.0, procedure="search", base_repeats_ms=[900.0] * 5),
    ]
    record = built(monkeypatch, [log])
    assert record["reading"] == "no pass"
    assert "full-rate kernel time differs" in record["classes"]["ft0"]["problems"][0]


def test_descriptive_counts_read_the_settling_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    runs: list[Any] = []
    for run in range(90):
        if run == 5:
            runs.append(sample(run, elapsed_seconds=60.0))
        elif run == 7:
            runs.append(light(run, elapsed_seconds=50.0, outer_elapsed_seconds=50.5))
        else:
            runs.append(sample(run))
    runs.append(sample(7))  # the light run's repeat
    record = built(monkeypatch, [sitting(0, runs)])
    failed = rules.cell_class(rules.timing_order()[5]["cell"], {})
    assert record["classes"][failed]["counting_runs"] == 45
    assert record["classes"][failed]["both_timers_under"]["60.0"] == 44
    repeated = rules.cell_class(rules.timing_order()[7]["cell"], {})
    assert repeated != failed
    assert record["classes"][repeated]["timers"]["page"]["largest"] == 10.0
    assert record["classes"][repeated]["timers"]["outer"]["largest"] == 10.5


def test_a_full_rate_disagreement_leaves_both_classes_not_determined_before_a_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repeat: list[Any] = [sample(run) for run in range(90)]
    repeat[5] = scaled(5)
    repeat.append(scaled(5))
    slow: list[Any] = [sample(run, elapsed_seconds=61.0 if run == 5 else 10.0) for run in range(90)]
    for runs in (repeat, slow):
        log = sitting(0, runs)
        log[2:2] = [
            pair("opening", "first", 4.0, procedure="search", base_repeats_ms=[900.0] * 5),
            pair("opening", "confirming", 4.0, procedure="search", base_repeats_ms=[900.0] * 5),
        ]
        record = built(monkeypatch, [log])
        assert record["runs"][5]["verdict"] == "fail"
        verdicts = [record["classes"][n]["verdict"] for n in rules.CLASS_NAMES]
        assert verdicts == ["not determined"] * 2


def test_the_repeat_that_failed_a_run_is_its_settling_attempt() -> None:
    # 59.4 and 59.6 x 3.90 / 3.85 are 60.17 and 60.37 s: both scaled.
    first = scaled(0, outer_elapsed_seconds=59.4)
    again = scaled(0, outer_elapsed_seconds=59.6)
    for logs in (
        [sitting(0, [first, again])],
        # A void sitting before the first attempt, or between it and the repeat, is set
        # aside.
        [sitting(0, [sample(0)], closing=False), sitting(1, [first]), sitting(2, [again])],
        [sitting(0, [first]), sitting(1, [sample(0)], closing=False), sitting(2, [again])],
        # The repeat stands in its own void sitting.
        [sitting(0, [first]), sitting(1, [again], closing=False), sitting(2, [sample(0)])],
    ):
        state = states(logs)[0]
        decided = rules.decisive(state)
        assert state["verdict"] == "fail" and decided is not None
        assert decided["sample"]["outer_elapsed_seconds"] == 59.6


def test_a_record_counts_the_failing_scaled_repeat(monkeypatch: pytest.MonkeyPatch) -> None:
    runs: list[Any] = [sample(run) for run in range(90)]
    runs[5] = scaled(5, outer_elapsed_seconds=59.4)
    repeat = scaled(5, outer_elapsed_seconds=59.6)
    failed = rules.cell_class(rules.timing_order()[5]["cell"], {})
    for logs in (
        [sitting(0, [*runs, repeat])],
        # A void sitting between the first attempt and its repeat.
        [sitting(0, runs), sitting(1, [sample(5)], closing=False), sitting(2, [repeat])],
        # The repeat stands in its own void sitting.
        [sitting(0, runs), sitting(1, [repeat], closing=False), sitting(2, [])],
    ):
        record = built(monkeypatch, logs)
        assert record["classes"][failed]["verdict"] == "fail"
        assert record["classes"][failed]["counting_runs"] == 45
        assert record["classes"][failed]["timers"]["outer"]["largest"] == 59.6


def test_the_record_keeps_each_attempts_line_row(monkeypatch: pytest.MonkeyPatch) -> None:
    line = crossed(0, utc="2026-12-15T10:01:00.600+00:00")
    record = built(monkeypatch, [sitting(0, [0, line, *[sample(run) for run in range(1, 90)]])])
    first = record["runs"][0]["attempts"][0]
    assert first["reported"] is False and record["runs"][0]["verdict"] == "fail"
    assert first["line_row"] == {
        "seconds": 60.0,
        "load": line["load"],
        "sleep": line["sleep"],
        "utc": line["utc"],
    }
    assert record["runs"][1]["attempts"][0]["line_row"] is None


def test_the_not_pass_simulation_runs_on_the_record_rules() -> None:
    # With no probe noise the search accepts rate 62 and every run passes.
    assert notpass.reading(0.0, random.Random(0), notpass.ANCHOR) == ["pass", "pass"]
    assert notpass.GRID_ANCHORS[0] == 3.90 and notpass.GRID_ANCHORS[-1] == 4.10
    assert len(notpass.GRID_ANCHORS) == 21


def test_a_reading_that_ended_at_step0_is_not_determined(monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = step0_log()[:40], step0_log()[:70]
    monkeypatch.setattr(rules, "POPULATION", first[0]["population_fingerprint"])
    state, read, others = rules.step0_state([first, second])
    assert state == "ended" and read is second
    record = rules.build_record(second, [], earlier_step0=others)
    assert [record["classes"][n]["verdict"] for n in rules.CLASS_NAMES] == ["not determined"] * 2
    assert "step 0 did not finish" in record["classes"]["ft0"]["problems"]
    assert record["reading"] == "no pass" and len(record["earlier_step0"]) == 1


# The record builder's own refusals, on a log directory.


def write_log(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")
    return path


def reading_folder(tmp_path: Path, sittings: list[list[dict[str, Any]]]) -> tuple[Path, list[Path]]:
    """A log directory whose step 0 and sittings agree on every fixed value, with the code
    hashes the builder computes when every file reads b"x"."""
    logs = tmp_path / "logs"
    logs.mkdir()
    code = {path: hashlib.sha256(b"x").hexdigest() for path in rules.CODE_FILES}
    step0 = step0_log()
    shared = {
        "declaration": rules.DECLARATION,
        "declaration_sha256": "d",
        "head": "h",
        "code_sha256": code,
        "build_sha256": {"worker_files": FILES, "node_bundle": "n"},
        "load_rule": {"script_sha256": "s"},
        "log_directory": str(logs),
        "population_fingerprint": step0[0]["population_fingerprint"],
    }
    step0[0] |= shared | {"utc": "2026-12-15T09:00:00+00:00"}
    step0_path = write_log(logs / "step0.jsonl", step0)
    pointer = {"file": "step0.jsonl", "sha256": hashlib.sha256(step0_path.read_bytes()).hexdigest()}
    timing = []
    for k, log in enumerate(sittings):
        log[0] = log[0] | shared | {"step0_log": pointer, "utc": f"2026-12-15T1{k}:00:00+00:00"}
        timing.append(write_log(logs / f"sitting{k}.jsonl", log))
    return step0_path, timing


def build(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *argv: str) -> dict[str, Any]:
    def check_output(args: list[str], **kwargs: Any) -> Any:
        return "" if "status" in args else b"x"

    output = tmp_path / "record.json"
    monkeypatch.setattr(subprocess, "check_output", check_output)
    monkeypatch.setattr(sys, "argv", ["record", *argv, "--output", str(output)])
    rules.main()
    return dict(json.loads(output.read_text("utf-8")))


def stopped_at(utc: str) -> list[dict[str, Any]]:
    log = sitting(0, [sample(run) for run in range(10)], stop="operator", closing=None)
    log[-1] = log[-1] | {"utc": utc}
    return log


def test_the_builder_needs_every_timing_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first = sitting(0, [], closing=None, opening=False, stop="calibration")
    step0, timing = reading_folder(tmp_path, [first, sitting(1, [], closing=None)])
    with pytest.raises(ValueError, match="--timing must name every timing log"):
        build(monkeypatch, tmp_path, "--step0", str(step0), "--timing", str(timing[0]))


def test_the_builder_waits_for_the_reading_to_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    step0, timing = reading_folder(tmp_path, [stopped_at("2026-12-15T11:30:00+00:00")])
    with pytest.raises(ValueError, match="still owes work"):
        build(monkeypatch, tmp_path, "--step0", str(step0), "--timing", str(timing[0]))
    assert not (tmp_path / "record.json").exists()


def test_the_builder_refuses_what_the_driver_refuses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    step0, timing = reading_folder(tmp_path, [sitting(0, [sample(run) for run in range(90)])])
    argv = ("--step0", str(step0), "--timing", str(timing[0]))
    (step0.parent / "notes.txt").write_text('{"event": "note"}\n', "utf-8")
    with pytest.raises(ValueError, match=r"not logs of this reading: notes\.txt"):
        build(monkeypatch, tmp_path, *argv)
    (step0.parent / "notes.txt").unlink()
    # The reading has ended under its rules, so it is not built as abandoned.
    abandoned = ("--ended-early", "x", "--decided-at", "2026-12-15T12:00:00Z")
    with pytest.raises(ValueError, match="ended under its rules"):
        build(monkeypatch, tmp_path, *argv, *abandoned)
    record = build(monkeypatch, tmp_path, *argv)
    assert record["end"].startswith("nothing is owed") and "ended_early" not in record


def test_decided_at_without_ended_early_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    step0, timing = reading_folder(tmp_path, [sitting(0, [sample(run) for run in range(90)])])
    argv = ("--step0", str(step0), "--timing", str(timing[0]))
    with pytest.raises(ValueError, match="both or neither"):
        build(monkeypatch, tmp_path, *argv, "--decided-at", "2026-12-15T12:00:00Z")
    assert not (tmp_path / "record.json").exists()


def test_an_abandoned_reading_records_its_cause_and_both_times(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    step0, timing = reading_folder(tmp_path, [stopped_at("2026-12-15T11:30:00+00:00")])
    cut = step0.parent / "cut.jsonl"
    cut.write_text('{"event": "proto', "utf-8")
    argv = ("--step0", str(step0), "--timing", str(timing[0]), "--ended-early", "the PC")
    with pytest.raises(ValueError, match="both or neither"):
        build(monkeypatch, tmp_path, *argv)
    for when in ("tomorrow", "2026-02-30T12:00:00Z"):
        with pytest.raises(ValueError, match="must be a time with its zone"):
            build(monkeypatch, tmp_path, *argv, "--decided-at", when)
    record = build(monkeypatch, tmp_path, *argv, "--decided-at", "2026-12-15T12:00:00Z")
    assert record["end"] == "ended early: the PC"
    assert record["ended_early"] == {
        "cause": "the PC",
        "decided_at": "2026-12-15T12:00:00Z",
        "last_row_utc": "2026-12-15T11:30:00+00:00",
    }
    assert record["logs"]["other_entries"] == [
        {"file": "cut.jsonl", "bytes": 16, "sha256": hashlib.sha256(cut.read_bytes()).hexdigest()}
    ]
    assert record["runs"][0]["not_determined_reason"] == "its sitting was never closed"

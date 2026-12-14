"""The admission reading's declared rules on synthetic logs, before any log exists."""

from __future__ import annotations

from typing import Any

import pytest
from tests.unit import device_horizon_admission_record as rules
from tests.unit import device_horizon_stages as stages
from tests.unit.device_horizon_stages_record import committed_text, four

FULL_MS = 1000.0
FILES = {"assets/stages.worker.js": "a" * 64}
TIERS = {"objective_scaled": 100, "captain": 2, "starter": 3, "squad": 4}
PLAN = [{"squad": [1], "starting_xi": [1], "transfers_in": [], "transfers_out": [], "captain": 1}]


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


def sample(run: int, **change: Any) -> dict[str, Any]:
    """A complete run of the declared order that passes unless changed."""
    row: dict[str, Any] = {
        "event": "stage_sample",
        "label": {"run": run, "cell": rules.timing_order()[run]["cell"]},
        "reply": {"kind": "answer", "answer": {"plan_weeks": PLAN}},
        "records": records(),
        "tiers": TIERS,
        "elapsed_seconds": 10.0,
        "outer_elapsed_seconds": 10.5,
        "worker_seconds": 9.0,
        "probe": {"milliseconds": 4.0 * FULL_MS, "checksum": 1},
        "load": {"p_other_busy_pct": 1.0},
    }
    for key, value in change.items():
        row[key] = value
    return row


def outcome(purpose: str, procedure: str, accepted: bool = True) -> dict[str, Any]:
    return {
        "event": "calibration_outcome",
        "purpose": purpose,
        "procedure": procedure,
        "rate": 63,
        "accepted": accepted,
        "full_rate_ms": FULL_MS,
    }


def sitting(
    index: int,
    runs: list[Any],
    *,
    closing: bool | None = True,
    stop: str | None = None,
    opening: bool = True,
) -> list[dict[str, Any]]:
    """One sitting's log: each entry of runs is a sample, or a run number started and never
    reported."""
    log: list[dict[str, Any]] = [
        {"event": "protocol", "plan": "timing", "sitting": index},
        {"event": "worker_files", "files": FILES},
        outcome("opening", "search" if index == 0 else "check", opening),
    ]
    for item in runs:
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


def verdict(logs: list[list[dict[str, Any]]], run: int = 0) -> str:
    states = rules.run_verdicts(logs, REFERENCES, provisional_last=False)
    return str(states[run]["verdict"])


def owed(logs: list[list[dict[str, Any]]]) -> list[tuple[int, Any]]:
    return [(item["run"], item["reason"]) for item in rules.owed_work(logs, REFERENCES)]


def test_the_declared_constants_are_pinned() -> None:
    assert rules.SEEDS == (0, 17, 29)
    assert rules.MEMBERS == 15
    assert rules.WINDOW == 3
    assert rules.BAND == (3.90, 4.10)
    assert rules.ADMISSION_LINE_SECONDS == 60.0
    assert rules.TIMING_CAP_SECONDS == 120
    assert rules.KERNEL == {"count": 1_200_000_000, "warmup": 50_000_000}
    assert (rules.FIRST_RATE, rules.RATE_ATTEMPTS, rules.MAX_SITTINGS) == (63, 6, 4)
    assert rules.QUIET_PCORE_PCT == stages.QUIET_PCORE_PCT == 10.0


def test_the_band_and_the_line_are_strict_where_declared() -> None:
    assert rules.in_band(3.90) and rules.in_band(4.10)
    assert not rules.in_band(3.8999) and not rules.in_band(4.1001)
    assert rules.both_under({"elapsed_seconds": 59.999, "outer_elapsed_seconds": 59.999}, 60)
    assert not rules.both_under({"elapsed_seconds": 59.0, "outer_elapsed_seconds": 60.0}, 60)
    assert not rules.both_under({"elapsed_seconds": None, "outer_elapsed_seconds": 1.0}, 60)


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


def test_the_search_ends_after_six_rates() -> None:
    measure, seen = fake({rate: [5.0] for rate in range(1, 10001)})
    assert rules.search(measure) == (None, [])
    assert len(seen) == rules.RATE_ATTEMPTS


def test_the_next_rate_always_moves() -> None:
    assert rules.next_rate(10, 4.12) == 11
    assert rules.next_rate(10, 3.88) == 9
    assert rules.next_rate(63, 4.8) == 76


def test_a_check_needs_both_pairs_in_the_band() -> None:
    assert rules.check(fake({63: [3.9, 4.1]})[0], 63)[0]
    assert not rules.check(fake({63: [4.0, 4.2]})[0], 63)[0]
    accepted, pairs = rules.check(fake({63: [3.8, 4.0]})[0], 63)
    assert not accepted and len(pairs) == 2


def test_a_run_passes_only_below_the_line_on_both_timers() -> None:
    assert verdict([sitting(0, [sample(0, elapsed_seconds=59.999)])]) == "pass"
    assert verdict([sitting(0, [sample(0, elapsed_seconds=60.0)])]) == "fail"
    assert verdict([sitting(0, [sample(0, outer_elapsed_seconds=None)])]) == "fail"
    assert verdict([sitting(0, [sample(0, reply={"kind": "timeout"})])]) == "fail"
    unproved = records("Time limit reached")
    assert verdict([sitting(0, [sample(0, records=unproved)])]) == "fail"


def test_identity_fails_a_run_and_a_missing_reference_settles_nothing() -> None:
    other = TIERS | {"squad": 5}
    assert verdict([sitting(0, [sample(0, tiers=other)])]) == "fail"
    states = rules.run_verdicts([sitting(0, [sample(0)])], {}, provisional_last=False)
    assert states[0]["verdict"] == "not determined"


def light(run: int, **change: Any) -> dict[str, Any]:
    return sample(run, probe={"milliseconds": 3.89 * FULL_MS, "checksum": 1}, **change)


def test_a_light_run_that_would_pass_is_repeated_once() -> None:
    assert verdict([sitting(0, [sample(0, probe={"milliseconds": 3900.0})])]) == "pass"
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


def test_a_run_under_load_is_void_and_owed_once() -> None:
    loaded = {"p_other_busy_pct": 10.5}
    assert verdict([sitting(0, [sample(0, load=loaded), sample(0)])]) == "pass"
    assert verdict([sitting(0, [sample(0, load=loaded), sample(0, load=loaded)])]) == (
        "not determined"
    )


def test_an_unreported_run_is_a_failure_unless_the_process_ended_from_outside() -> None:
    assert verdict([sitting(0, [0], stop="exception", closing=None), sitting(1, [])]) == "fail"
    outside = [sitting(0, [0], closing=None), sitting(1, [sample(0)])]
    assert verdict(outside) == "pass"
    twice = [sitting(0, [0], closing=None), sitting(1, [0], closing=None), sitting(2, [])]
    assert verdict(twice) == "fail"


def test_a_failed_closing_voids_the_sitting_once() -> None:
    void = sitting(0, [sample(0)], closing=False)
    assert owed([void, sitting(1, [], closing=None)])[-1] == (0, "void_sitting")
    assert verdict([void, sitting(1, [sample(0)])]) == "pass"
    twice = [void, sitting(1, [sample(0)], closing=False), sitting(2, [])]
    assert verdict(twice) == "not determined"
    assert verdict([sitting(0, [sample(0)], closing=None)]) == "pending"


def test_a_stopped_sitting_is_closed_by_the_next_check() -> None:
    stopped = sitting(0, [sample(0)], stop="operator", closing=None)
    assert verdict([stopped, sitting(1, [], closing=None)]) == "pass"
    failed = sitting(1, [], closing=None, opening=False, stop="calibration")
    assert verdict([stopped, failed]) == "owed"
    with pytest.raises(ValueError, match="no closing"):
        rules.owed_work([sitting(0, [sample(0)], closing=None), [], []], REFERENCES)


def test_the_work_runs_new_runs_then_void_repeats_then_light_repeats() -> None:
    log = sitting(
        0, [light(0), sample(1, load={"p_other_busy_pct": 50.0}), sample(2)], closing=None
    )
    work = owed([log])
    assert work[:2] == [(3, None), (4, None)] and len(work) == 89
    assert work[-2:] == [(1, "void_load"), (0, "light")]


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


def test_the_classes_need_every_run_and_step0_whole() -> None:
    assert rules.class_verdict(["pass"] * 45, []) == "pass"
    assert rules.class_verdict(["pass"] * 44 + ["not determined"], []) == "not determined"
    assert rules.class_verdict(["pass"] * 44 + ["fail"], ["x"]) == "fail"
    assert rules.class_verdict(["pass"] * 45, ["no device reference"]) == "not determined"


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


def conditions(log: list[dict[str, Any]]) -> dict[str, list[str]]:
    provenance = log[0]["population"]
    own = {m["member"]: m["free_transfers"] for m in provenance["members"]}
    return rules.class_conditions(rules.step0_summary(log), own)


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


def test_an_unproved_reference_or_class_count_leaves_its_class_open() -> None:
    slow = records("Time limit reached")
    found = conditions(step0_log(**{"gw15-member2-ft0/plain": {"records": slow}}))
    assert found["ft1-5"] == [] and "no device reference" in found["ft0"][0]
    found = conditions(step0_log(**{"gw15-member2-ft4": {"records": slow}}))
    assert found["ft0"] == [] and "not proved within 900 s" in found["ft1-5"][0]
    found = conditions(step0_log(**{"gw15-member2-ft4": {"tiers": TIERS | {"starter": 1}}}))
    assert "differ between counts" in found["ft1-5"][0]


def test_the_record_reads_the_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    step0 = step0_log()
    monkeypatch.setattr(rules, "POPULATION", step0[0]["population_fingerprint"])
    protocol = {
        "event": "protocol",
        "plan": "timing",
        "sitting": 0,
        "head": "h",
        "declaration_sha256": "d",
        "population_fingerprint": step0[0]["population_fingerprint"],
    }
    log = sitting(0, [sample(run) for run in range(90)])
    record = rules.build_record(step0, [[protocol, *log[1:]]])
    assert record["classes"]["ft0"]["runs"] == {"pass": 45}
    assert record["classes"]["ft1-5"]["both_timers_under"] == {
        "30.0": 45,
        "60.0": 45,
        "120.0": 45,
    }
    assert [record["classes"][name]["verdict"] for name in rules.CLASS_NAMES] == ["pass", "pass"]
    assert record["reading"] == "pass"
    slow = sitting(
        0, [sample(run, elapsed_seconds=60.0 if run == 5 else 10.0) for run in range(90)]
    )
    record = rules.build_record(step0, [[protocol, *slow[1:]]])
    failed = rules.cell_class(rules.timing_order()[5]["cell"], {})
    assert record["classes"][failed]["verdict"] == "fail" and record["reading"] == "no pass"
    committed_text(record)

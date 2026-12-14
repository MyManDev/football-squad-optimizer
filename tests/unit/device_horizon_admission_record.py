"""Rules and record of the three-week admission reading of the device plan with the budget rows.

Declared in docs/research/device_window_admission_w3_prereg.md. The driver
(tests/unit/device_horizon_admission.py) uses these rules to choose the work each sitting
owes, and this module's record builder applies the same rules to the logs afterwards, so
no rule is written after the data are in. Reads only the logs it is given.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tests.unit.device_horizon_stages_record import (
    committed_text,
    four,
    manifest,
    plan_sha256,
    service_identity,
    stage_rows,
)

DECLARATION = "docs/research/device_window_admission_w3_prereg.md"
WEEK = 15
MEMBERS = 15
WINDOW = 3
SEEDS = (0, 17, 29)
CLASSES = ("ft0", "own")
CLASS_NAMES = ("ft0", "ft1-5")
FREE_TRANSFER_COUNTS = (1, 2, 3, 4, 5)
# The device's production ceiling for the whole request; the page stops 15 s later.
TIMING_CAP_SECONDS = 120
ADMISSION_LINE_SECONDS = 60.0
DESCRIPTIVE_LINES_SECONDS = (30.0, 60.0, 120.0)
# The worker profile: the kernel's slowdown under the cap, against the full rate.
BAND = (3.90, 4.10)
KERNEL = {"count": 1_200_000_000, "warmup": 50_000_000}
CALIBRATION_REPEATS = 5
FIRST_RATE = 63
RATE_ATTEMPTS = 6
FULL_RATE = 10000
CALIBRATION_LOAD_TRIES = 3
MAX_SITTINGS = 4
QUIET_PCORE_PCT = 10.0
POPULATION = {
    "source_snapshot_id": "fpl-live-20261207T091556Z-3878282eeb4f",
    "projection_handoff_fingerprint": (
        "bc0b9ee32a7e283e1d276b880528f183093d4943254ed67320fdfea25846bc3c"
    ),
    "document_sha256": "85e6725133622d42e4f69e48bbf4709d2a97a8614ed7e23f479aaa542cd18104",
    "players": 679,
    "league_members": 15,
    "free_transfers": {"1": 3, "2": 2, "3": 3, "4": 1, "5": 6},
    "cohort_sha256": "0178c3cd17cae9cbf016b129e6b5595c964e02b6e490dbfd054295b17e02cfda",
}
# The service comparisons that hold; any other is an identity failure.
SERVICE_AGREES = ("equal", "equal primary, ranks no larger", "service primary not proved")
# Statuses that settle a run, and what they settle it to. A run in a sitting that has no
# closing check yet is pending: the driver never plans on one, and a record that still has
# one leaves the run not determined.
FINAL = {"pass": "pass", "fail": "fail", "unreferenced": "not determined", "pending": "pending"}
VOID_REASONS = ("void_load", "void_outside", "void_sitting")


# The declared design.


def cell_order() -> list[str]:
    """Member by member, each member's FT0 cell before its Own cell."""
    return [
        f"gw{WEEK}-member{ordinal}-{name}" for ordinal in range(1, MEMBERS + 1) for name in CLASSES
    ]


def timing_order() -> list[dict[str, Any]]:
    """Blocks 0, 1 and 2 for seeds 0, 17 and 29; a member's two cells in a row, FT0 first
    where the member's ordinal plus the block's number is even."""
    runs: list[dict[str, Any]] = []
    for block, seed in enumerate(SEEDS):
        for ordinal in range(1, MEMBERS + 1):
            names = CLASSES if (ordinal + block) % 2 == 0 else CLASSES[::-1]
            for name in names:
                runs.append({"seed": seed, "cell": f"gw{WEEK}-member{ordinal}-{name}"})
    for index, run in enumerate(runs):
        run["run"] = index
    return runs


def member_of(cell: str) -> str:
    return cell.rsplit("-", 1)[0]


def cell_class(cell: str, own_free: dict[str, int]) -> str:
    """FT0 for a constructed FT0 cell and for an Own cell whose count is 0, else FT1 to FT5."""
    if cell.endswith("-ft0") or own_free.get(member_of(cell)) == 0:
        return "ft0"
    return "ft1-5"


# The population.


def population_fingerprint(provenance: dict[str, Any], league_members: int) -> dict[str, Any]:
    members = provenance["members"]
    counts = Counter(int(member["free_transfers"]) for member in members)
    return {
        "source_snapshot_id": provenance["source_snapshot_id"],
        "projection_handoff_fingerprint": provenance["projection_handoff_fingerprint"],
        "document_sha256": provenance["document_sha256"],
        "players": provenance["players"],
        "league_members": league_members,
        "free_transfers": {str(count): counts[count] for count in sorted(counts)},
        "cohort_sha256": hashlib.sha256(
            "".join(member["entry_sha256"] for member in members).encode()
        ).hexdigest(),
    }


def population_problems(fingerprint: dict[str, Any]) -> list[str]:
    """Every declared population value the reading found different."""
    return [
        f"{key}: declared {POPULATION[key]!r}, found {fingerprint.get(key)!r}"
        for key in POPULATION
        if fingerprint.get(key) != POPULATION[key]
    ]


# The worker profile.


def in_band(ratio: float) -> bool:
    return BAND[0] <= ratio <= BAND[1]


def next_rate(rate: int, ratio: float) -> int:
    """The next rate tried: scaled by the measured slowdown over 4, and moved by at least
    one in the direction the slowdown asks for."""
    proposed = max(1, min(FULL_RATE, round(rate * ratio / 4.0)))
    if proposed == rate:
        proposed = max(1, min(FULL_RATE, rate + (1 if ratio > 4.0 else -1)))
    return proposed


Measure = Callable[[int, str, int], dict[str, Any]]


def search(measure: Measure) -> tuple[int | None, list[dict[str, Any]]]:
    """A first sitting's opening: from rate 63, at most six rates. A rate is accepted when
    its pair and a confirming pair both lie in the band; after a pair outside the band the
    next rate is scaled by that pair's slowdown."""
    rate = FIRST_RATE
    for attempt in range(RATE_ATTEMPTS):
        first = measure(rate, "first", attempt)
        ratio = first["ratio"]
        if in_band(ratio):
            confirming = measure(rate, "confirming", attempt)
            if in_band(confirming["ratio"]):
                return rate, [first, confirming]
            ratio = confirming["ratio"]
        rate = next_rate(rate, ratio)
    return None, []


def check(measure: Measure, rate: int) -> tuple[bool, list[dict[str, Any]]]:
    """The check of a frozen rate (every closing, and every resumed opening): a pair and a
    confirming pair, both in the band."""
    first = measure(rate, "first", 0)
    confirming = measure(rate, "confirming", 0)
    return in_band(first["ratio"]) and in_band(confirming["ratio"]), [first, confirming]


def full_rate_ms(pairs: list[dict[str, Any]]) -> float:
    """The kernel's full-rate time: the median of every full-rate repeat of the pairs."""
    return float(statistics.median(ms for pair in pairs for ms in pair["base_repeats_ms"]))


def probe_slowdown(sample: dict[str, Any], full_ms: float | None) -> float | None:
    """A run's probe time over its sitting's full-rate kernel time (the same kernel)."""
    milliseconds = (sample.get("probe") or {}).get("milliseconds")
    if milliseconds is None or not full_ms:
        return None
    return float(milliseconds) / float(full_ms)


# One run.


def complete(sample: dict[str, Any]) -> bool:
    """An answer, with the first four stage records (primary, captain, starter, squad)
    proved optimal."""
    records = sample.get("records") or []
    return (
        (sample.get("reply") or {}).get("kind") == "answer"
        and len(records) >= 4
        and all(record.get("status") == "Optimal" for record in records[:4])
    )


def timers(sample: dict[str, Any]) -> dict[str, float | None]:
    """The page timer and the outer timer; the worker's own clock is descriptive only."""
    return {"page": sample.get("elapsed_seconds"), "outer": sample.get("outer_elapsed_seconds")}


def both_under(sample: dict[str, Any], line: float) -> bool:
    """Both timers strictly below the line; a missing timer is not below it."""
    return all(value is not None and value < line for value in timers(sample).values())


def answer_plan(sample: dict[str, Any]) -> str | None:
    answer = (sample.get("reply") or {}).get("answer")
    return plan_sha256(answer["plan_weeks"]) if answer else None


def identity(sample: dict[str, Any], reference: dict[str, Any] | None) -> str:
    """'equal', 'different' or 'unreferenced' for a complete run."""
    if reference is None:
        return "unreferenced"
    mine = four(sample.get("tiers"))
    plan = answer_plan(sample)
    if mine != reference["four"] or (reference["unique"] and plan != reference["plan"]):
        return "different"
    service = reference.get("service")
    if service is not None and (
        service_identity(mine, plan, service, reference["unique"]) not in SERVICE_AGREES
    ):
        return "different"
    return "equal"


# Sittings and attempts.


def attempts_of(sitting: int, log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each started run of a sitting, with its report when the sitting wrote one."""
    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for row in log:
        if row["event"] == "run_started":
            if current is not None:
                out.append(current)
            current = {"sitting": sitting, "run": row["run"], "reason": row.get("reason")}
            current["sample"] = None
        elif (
            row["event"] == "stage_sample"
            and current is not None
            and row["label"]["run"] == current["run"]
        ):
            current["sample"] = row
            out.append(current)
            current = None
    if current is not None:
        out.append(current)
    return out


def calibration_outcomes(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in log if row["event"] == "calibration_outcome"]


def sitting_facts(logs: list[list[dict[str, Any]]], provisional_last: bool) -> list[dict[str, Any]]:
    """Each sitting's opening, its closing (its own, or else the first check of the frozen
    rate in a later sitting), its stop and whether its runs can count."""
    first_files = next(
        (row["files"] for log in logs for row in log if row["event"] == "worker_files"), None
    )
    facts = []
    for k, log in enumerate(logs):
        outcomes = calibration_outcomes(log)
        opening = next((row for row in outcomes if row["purpose"] == "opening"), None)
        closing = next((row for row in outcomes if row["purpose"] == "closing"), None)
        if closing is None:
            closing = next(
                (
                    row
                    for later in logs[k + 1 :]
                    for row in calibration_outcomes(later)
                    if row["procedure"] == "check"
                ),
                None,
            )
        files = next((row["files"] for row in log if row["event"] == "worker_files"), None)
        if opening is None or not opening["accepted"]:
            state = "no opening"
        elif files != first_files:
            state = "void"
        elif closing is None:
            state = "provisional" if provisional_last and k == len(logs) - 1 else "pending"
        else:
            state = "valid" if closing["accepted"] else "void"
        facts.append(
            {
                "sitting": k,
                "state": state,
                "opening": opening,
                "closing": closing,
                "full_rate_ms": (opening or {}).get("full_rate_ms"),
                "stop": next((row for row in log if row["event"] == "stop"), None),
                "worker_files_match": files == first_files,
            }
        )
    return facts


def attempt_status(
    attempt: dict[str, Any], fact: dict[str, Any], references: dict[str, Any]
) -> str:
    """One attempt under the declared rules, in their order: the sitting, the stop, the
    load, then the run itself."""
    if fact["state"] in ("void", "no opening"):
        return "void_sitting"
    if fact["state"] == "pending":
        return "pending"
    sample = attempt["sample"]
    if sample is None:
        # Started and never reported: void only when the process ended from outside.
        return "void_outside" if fact["stop"] is None else "fail"
    if (sample.get("load") or {}).get("p_other_busy_pct", 0.0) > QUIET_PCORE_PCT:
        return "void_load"
    if not complete(sample) or not both_under(sample, ADMISSION_LINE_SECONDS):
        return "fail"
    verdict = identity(sample, references.get(sample["label"]["cell"]))
    if verdict == "different":
        return "fail"
    if verdict == "unreferenced":
        return "unreferenced"
    slowdown = probe_slowdown(sample, fact["full_rate_ms"])
    if slowdown is None or slowdown < BAND[0]:
        return "light"
    return "pass"


def run_verdict(attempts: list[dict[str, Any]]) -> tuple[str, str | None]:
    """A run's verdict, and why it is owed another attempt when it is. Attempts in a void
    sitting are set aside, once per run; of the rest, the first two are judged."""
    discarded = {a["sitting"] for a in attempts if a["status"] == "void_sitting"}
    judged = [a["status"] for a in attempts if a["status"] != "void_sitting"]
    for index, status in enumerate(judged[:2]):
        if status in FINAL:
            return FINAL[status], None
        if index == 1:
            if judged[0] == status == "void_outside":
                return "fail", None
            return "not determined", None
    if len(discarded) >= 2:
        return "not determined", None
    if judged:
        return "owed", judged[0]
    return "owed", "void_sitting" if attempts else None


def run_verdicts(
    logs: list[list[dict[str, Any]]], references: dict[str, Any], provisional_last: bool
) -> dict[int, dict[str, Any]]:
    facts = sitting_facts(logs, provisional_last)
    attempts: dict[int, list[dict[str, Any]]] = {run["run"]: [] for run in timing_order()}
    for k, log in enumerate(logs):
        for attempt in attempts_of(k, log):
            attempt["status"] = attempt_status(attempt, facts[k], references)
            attempts.setdefault(attempt["run"], []).append(attempt)
    out = {}
    for run, items in attempts.items():
        verdict, reason = run_verdict(items)
        out[run] = {"verdict": verdict, "owed_reason": reason, "attempts": items}
    return out


def owed_work(logs: list[list[dict[str, Any]]], references: dict[str, Any]) -> list[dict[str, Any]]:
    """What the current (last) sitting still owes, in the declared order: runs not yet run,
    then repeats of void runs, then repeats of light runs, each by run number."""
    verdicts = run_verdicts(logs, references, provisional_last=True)
    if any(state["verdict"] == "pending" for state in verdicts.values()):
        raise ValueError("An earlier sitting has no closing check yet")
    rank: dict[str | None, int] = {None: 0, "light": 2} | {reason: 1 for reason in VOID_REASONS}
    owed = [
        (rank[state["owed_reason"]], run, state["owed_reason"])
        for run, state in verdicts.items()
        if state["verdict"] == "owed"
    ]
    return [{"run": run, "reason": reason} for _, run, reason in sorted(owed)]


# Step 0.


def final_samples(
    log: list[dict[str, Any]],
) -> tuple[dict[tuple[str, str, str], Any], Counter[tuple[str, str, str]]]:
    """The last attempt of each step 0 task (an aborted solve is retried once)."""
    final: dict[tuple[str, str, str], dict[str, Any]] = {}
    tries: Counter[tuple[str, str, str]] = Counter()
    for row in log:
        if row["event"] == "node_stage_sample":
            label = row["label"]
            key = (label["purpose"], label["cell"], label["budget"])
            final[key] = row
            tries[key] += 1
    return final, tries


def service_row(service: dict[str, Any] | None) -> dict[str, Any] | None:
    if service is None:
        return None
    proved = (
        service["status"] == "OPTIMAL"
        and service.get("tiers") is not None
        and service.get("objective_scaled") is not None
    )
    return {
        "status": service["status"],
        "tiebreak_completed": service["tiebreak_completed"],
        "unique_moves": service.get("unique_moves"),
        "four": [service["objective_scaled"], *service["tiers"]] if proved else None,
        "plan_sha256": plan_sha256(service["weeks"]) if proved else None,
    }


def step0_summary(log: list[dict[str, Any]]) -> dict[str, Any]:
    """References, stop conditions and the free-transfer class check."""
    final, tries = final_samples(log)
    services = {row["cell"]: row for row in log if row["event"] == "service_reference"}
    stops: list[str] = []
    if not any(row["event"] == "step0_finished" for row in log):
        stops.append("step 0 did not finish")
    cells: dict[str, Any] = {}
    references: dict[str, Any] = {}
    for cell in cell_order():
        plain = final.get(("reference", cell, "plain"))
        transport = final.get(("reference", cell, "transport"))
        uniqueness = ((plain or {}).get("uniqueness") or {}).get("verdict")
        unique = uniqueness == "UNIQUE"
        if uniqueness == "INVALID_WITNESS":
            stops.append(f"{cell}: the uniqueness check returned an invalid witness")
        proved = {
            name: sample is not None and complete(sample)
            for name, sample in (("plain", plain), ("rows", transport))
        }
        service = service_row(services.get(cell))
        row: dict[str, Any] = {
            "proved": proved,
            "uniqueness": uniqueness,
            "service": service,
            "attempts": {
                name: tries[("reference", cell, budget)]
                for name, budget in (("plain", "plain"), ("rows", "transport"))
            },
        }
        reference = None
        if plain is not None and transport is not None and all(proved.values()):
            mine, theirs = four(plain.get("tiers")), four(transport.get("tiers"))
            plain_plan, rows_plan = answer_plan(plain), answer_plan(transport)
            if mine != theirs or (unique and plain_plan != rows_plan):
                stops.append(f"{cell}: the rows' reference differs from the plain one")
                row["rows_agree"] = False
            else:
                row["rows_agree"] = True
                reference = {"four": mine, "plan": plain_plan, "unique": unique}
                reference["service"] = service
                if service is not None:
                    comparison = service_identity(mine, plain_plan, service, unique)
                    row["service_comparison"] = comparison
                    if comparison not in SERVICE_AGREES:
                        stops.append(f"{cell}: the device reference and the service differ")
        else:
            row["rows_agree"] = None
        row["reference"] = (
            None if reference is None else {k: reference[k] for k in ("four", "plan", "unique")}
        )
        cells[cell] = row
        references[cell] = reference
    class_check: dict[str, Any] = {}
    problems: list[str] = []
    for ordinal in range(1, MEMBERS + 1):
        member = f"gw{WEEK}-member{ordinal}"
        samples = {
            count: final.get(("class_check", f"{member}-ft{count}", "transport"))
            for count in FREE_TRANSFER_COUNTS
        }
        counted = {c: s for c, s in samples.items() if s is not None and complete(s)}
        unproved = [c for c in FREE_TRANSFER_COUNTS if c not in counted]
        fours = {c: four(s.get("tiers")) for c, s in counted.items()}
        plans = {c: answer_plan(s) for c, s in counted.items()}
        unique = cells[f"{member}-own"]["uniqueness"] == "UNIQUE"
        if unproved:
            problems.append(f"{member}: counts {unproved} not proved within 900 s")
        elif len({tuple(v or []) for v in fours.values()}) != 1:
            problems.append(f"{member}: the four integers differ between counts")
        elif unique and len(set(plans.values())) != 1:
            problems.append(f"{member}: the plan differs between counts")
        class_check[member] = {
            "unproved": unproved,
            "fours": {str(c): v for c, v in fours.items()},
            "worker_seconds": {
                str(c): round(float(s["worker_seconds"]), 3)
                for c, s in samples.items()
                if s is not None and s.get("worker_seconds") is not None
            },
        }
    return {
        "cells": cells,
        "references": references,
        "stops": stops,
        "class_check": class_check,
        "class_check_problems": problems,
    }


def class_conditions(step0: dict[str, Any], own_free: dict[str, int]) -> dict[str, list[str]]:
    """Step 0's conditions on each class: every cell referenced, and for FT1 to FT5 the
    class check whole. FT0 has no class-check condition."""
    out: dict[str, list[str]] = {name: list(step0["stops"]) for name in CLASS_NAMES}
    for cell in cell_order():
        if step0["references"].get(cell) is None:
            out[cell_class(cell, own_free)].append(f"{cell}: no device reference")
    out["ft1-5"].extend(step0["class_check_problems"])
    return out


def class_verdict(run_states: list[str], problems: list[str]) -> str:
    """A fail settles the class; a pass needs every run to pass and no step 0 problem."""
    if "fail" in run_states:
        return "fail"
    if problems or any(state != "pass" for state in run_states):
        return "not determined"
    return "pass"


# The record.

PAIR_FIELDS = (
    "purpose",
    "procedure",
    "attempt",
    "role",
    "try",
    "rate",
    "base_ms",
    "capped_ms",
    "ratio",
    "load",
    "utc",
)


def read_log(path: Path) -> tuple[list[dict[str, Any]], int]:
    """A log's complete rows; a last line cut by an outside end is counted, not read."""
    out, cut = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            cut += 1
    return out, cut


def decisive(state: dict[str, Any]) -> dict[str, Any] | None:
    """The reported attempt that settled a run, if one did."""
    if state["verdict"] not in ("pass", "fail"):
        return None
    attempts: list[dict[str, Any]] = state["attempts"]
    return next((a for a in attempts if a["status"] == state["verdict"]), None)


def timer_summary(samples: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ("page", "outer"):
        values = [v for v in (timers(s)[name] for s in samples) if v is not None]
        out[name] = {
            "median": round(statistics.median(values), 3) if values else None,
            "largest": round(max(values), 3) if values else None,
        }
    return out


def build_record(
    step0_log: list[dict[str, Any]], logs: list[list[dict[str, Any]]]
) -> dict[str, Any]:
    step0_protocol = next(row for row in step0_log if row["event"] == "protocol")
    step0 = step0_summary(step0_log)
    population = step0_protocol["population_fingerprint"]
    own_free = {
        member["member"]: int(member["free_transfers"])
        for member in step0_protocol["population"]["members"]
    }
    problems = class_conditions(step0, own_free)
    for log in logs:
        protocol = next(row for row in log if row["event"] == "protocol")
        if protocol["population_fingerprint"] != population:
            for name in CLASS_NAMES:
                problems[name].append(f"sitting {protocol['sitting']}: another population")
    if population_problems(population):
        for name in CLASS_NAMES:
            problems[name].extend(population_problems(population))
    facts = sitting_facts(logs, provisional_last=False)
    verdicts = run_verdicts(logs, step0["references"], provisional_last=False)
    order = timing_order()
    runs = []
    for run in order:
        state = verdicts[run["run"]]
        cell = run["cell"]
        attempts = []
        for attempt in state["attempts"]:
            sample = attempt["sample"] or {}
            fact = facts[attempt["sitting"]]
            attempts.append(
                {
                    "sitting": attempt["sitting"],
                    "reason": attempt["reason"],
                    "status": attempt["status"],
                    "reported": attempt["sample"] is not None,
                    "timers": timers(sample) if sample else None,
                    "worker_seconds": sample.get("worker_seconds"),
                    "probe_slowdown": probe_slowdown(sample, fact["full_rate_ms"])
                    if sample
                    else None,
                    "four": four(sample.get("tiers")) if sample else None,
                    "stages": stage_rows(sample) if sample else None,
                    "load": sample.get("load"),
                }
            )
        runs.append(
            {
                "run": run["run"],
                "cell": cell,
                "class": cell_class(cell, own_free),
                "seed": run["seed"],
                "verdict": state["verdict"],
                "attempts": attempts,
            }
        )
    classes = {}
    for name in CLASS_NAMES:
        mine = [r for r in runs if r["class"] == name]
        settled = [verdicts[r["run"]] for r in mine]
        counted = [d["sample"] for d in (decisive(s) for s in settled) if d and d["sample"]]
        by_cell = {}
        for cell in sorted({r["cell"] for r in mine}):
            cell_samples = [
                d["sample"]
                for r in mine
                if r["cell"] == cell
                for d in [decisive(verdicts[r["run"]])]
                if d and d["sample"]
            ]
            by_cell[cell] = timer_summary(cell_samples)
        classes[name] = {
            "verdict": class_verdict([s["verdict"] for s in settled], problems[name]),
            "problems": problems[name],
            "runs": Counter(s["verdict"] for s in settled),
            "counting_runs": len(counted),
            "both_timers_under": {
                str(line): sum(both_under(s, line) for s in counted)
                for line in DESCRIPTIVE_LINES_SECONDS
            },
            "timers": timer_summary(counted),
            "timers_by_cell": by_cell,
        }
    largest_by_count: dict[str, float] = {}
    for r in runs:
        attempt = decisive(verdicts[r["run"]])
        if r["class"] != "ft1-5" or attempt is None or attempt["sample"] is None:
            continue
        count = str(own_free[member_of(r["cell"])])
        values = [v for v in timers(attempt["sample"]).values() if v is not None]
        if values:
            largest_by_count[count] = round(max([max(values), largest_by_count.get(count, 0.0)]), 3)
    reading = "pass" if all(classes[n]["verdict"] == "pass" for n in CLASS_NAMES) else "no pass"
    return {
        "kind": "device_window_admission_w3",
        "contract_version": 1,
        "declaration": DECLARATION,
        "population": population,
        "step0": {k: v for k, v in step0.items() if k != "references"},
        "sittings": [
            {
                "sitting": fact["sitting"],
                "state": fact["state"],
                "opening": fact["opening"],
                "closing": fact["closing"],
                "calibration_pairs": [
                    {k: row.get(k) for k in PAIR_FIELDS}
                    for row in log
                    if row["event"] == "calibration_pair"
                ],
                "stop": fact["stop"],
                "worker_files_match": fact["worker_files_match"],
                "head": next(r["head"] for r in log if r["event"] == "protocol"),
                "declaration_sha256": next(
                    r["declaration_sha256"] for r in log if r["event"] == "protocol"
                ),
            }
            for fact, log in zip(facts, logs, strict=True)
        ],
        "runs": runs,
        "classes": classes,
        "largest_timer_by_own_count": largest_by_count,
        "reading": reading,
    }


def main() -> None:  # pragma: no cover - opt-in record builder
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step0", type=Path, required=True)
    parser.add_argument(
        "--timing", type=Path, action="append", default=[], help="every sitting's log, in order"
    )
    parser.add_argument(
        "--other-log",
        type=Path,
        action="append",
        default=[],
        help="any other log of this reading, such as a step 0 that ended early; cited only",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    step0_log, _ = read_log(args.step0)
    if not any(row["event"] == "step0_finished" for row in step0_log):
        raise ValueError("The record reads the finished step 0")
    logs: list[list[dict[str, Any]]] = []
    cuts: list[int] = []
    for path in args.timing:
        log, cut = read_log(path)
        protocol = next(row for row in log if row["event"] == "protocol")
        if protocol["declaration"] != DECLARATION or protocol["sitting"] != len(logs):
            raise ValueError(f"{path.name} is not sitting {len(logs)} of this reading")
        logs.append(log)
        cuts.append(cut)
    record = build_record(step0_log, logs)
    record["logs"] = {
        "step0": manifest(args.step0),
        "timing": [
            manifest(path) | {"cut_lines": cut} for path, cut in zip(args.timing, cuts, strict=True)
        ],
        "other": [manifest(path) for path in args.other_log],
    }
    text = committed_text(record)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(f"{len(text)} bytes")


if __name__ == "__main__":
    main()

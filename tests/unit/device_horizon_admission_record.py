"""Rules and record of the three-week admission reading of the device plan with the budget rows.

Declared in docs/research/device_window_admission_w3_prereg.md. The driver
(tests/unit/device_horizon_admission.py) uses these rules to choose the work each sitting
owes, and this module's record builder applies the same rules to the logs afterwards, so
no rule is written after the data are in. Reads only the reading's log directory and the
code files it hashes.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import re
import statistics
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable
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

ROOT = Path(__file__).resolve().parents[2]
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
# The worker profile: the kernel's slowdown under the cap, against the full rate. Every check
# of the frozen rate needs the band; the opening search accepts a rate only in its centre.
BAND = (3.90, 4.10)
SEARCH_BAND = (3.95, 4.05)
# A probe from here to the band's lower edge has its timers scaled to that edge; a probe
# below it, or none, makes an attempt that would pass light.
LIGHT_FLOOR = 3.80
KERNEL = {"count": 1_200_000_000, "warmup": 50_000_000}
CALIBRATION_REPEATS = 5
FIRST_RATE = 63
RATE_ATTEMPTS = 6
FULL_RATE = 10000
CALIBRATION_TRIES = 3
MAX_SITTINGS = 4
QUIET_PCORE_PCT = 10.0
# The System log's sleep and resume events; an attempt or a calibration pair whose
# interval holds one is void.
SLEEP_EVENTS = (
    ("Microsoft-Windows-Kernel-Power", 42),
    ("Microsoft-Windows-Kernel-Power", 107),
    ("Microsoft-Windows-Power-Troubleshooter", 1),
)
# The code the reading runs, fixed at step 0: every log records each file's SHA-256 as
# committed, and no sitting and no record accepts another.
CODE_FILES = (
    "web/src/features/league/device/benchmark/controller.mjs",
    "web/src/features/league/device/benchmark/watchdog.mjs",
    "tests/unit/device_horizon_admission.py",
    "tests/unit/device_horizon_admission_record.py",
    "tests/unit/device_horizon_stages.py",
    "tests/unit/device_horizon_stages_record.py",
    "tests/unit/device_horizon_benchmark.py",
)
# The operator's stop file, the one entry of the log directory that is not a log.
STOP_NAME = "STOP"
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
# closing check yet is pending: the driver never plans on one, and the record reports it
# as not determined.
FINAL = {"pass": "pass", "fail": "fail", "unreferenced": "not determined", "pending": "pending"}
VOID_REASONS = ("void_load", "void_outside", "void_sitting", "void_sleep")
# Statuses that owe a run one repeat for its profile: a probe below the light floor, or a
# probe just below the band whose scaled timers reach the line while the measured ones do not.
REPEATED = ("light", "scaled")
# A first attempt with one of these statuses owes its run one repeat.
OWES_REPEAT = ("void_load", "void_outside", "void_sleep", *REPEATED)
# Sittings whose attempts rule 1 sets aside whatever they show.
SET_ASIDE = ("no opening", "other build")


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


def in_band(ratio: float, band: tuple[float, float] = BAND) -> bool:
    return band[0] <= ratio <= band[1]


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
    its pair and a confirming pair both lie in the search band, 3.95 to 4.05; after a pair
    outside it the next rate is scaled by that pair's slowdown."""
    rate = FIRST_RATE
    for attempt in range(RATE_ATTEMPTS):
        first = measure(rate, "first", attempt)
        ratio = first["ratio"]
        if in_band(ratio, SEARCH_BAND):
            confirming = measure(rate, "confirming", attempt)
            if in_band(confirming["ratio"], SEARCH_BAND):
                return rate, [first, confirming]
            ratio = confirming["ratio"]
        rate = next_rate(rate, ratio)
    return None, []


def check(measure: Measure, rate: int) -> tuple[bool, list[dict[str, Any]]]:
    """The check of a frozen rate (every closing, and every resumed opening): a pair and a
    confirming pair, both in the band. A first pair outside the band fails it at once."""
    first = measure(rate, "first", 0)
    if not in_band(first["ratio"]):
        return False, [first]
    confirming = measure(rate, "confirming", 0)
    return in_band(confirming["ratio"]), [first, confirming]


def full_rate_ms(pairs: list[dict[str, Any]]) -> float:
    """The kernel's full-rate time: the median of every full-rate repeat of the pairs."""
    return float(statistics.median(ms for pair in pairs for ms in pair["base_repeats_ms"]))


def slept(row: dict[str, Any]) -> bool:
    """Whether the System log showed a sleep or a resume in the row's interval. A check that
    could not read the log found nothing, so it voids nothing."""
    return bool((row.get("sleep") or {}).get("events"))


def loaded(row: dict[str, Any]) -> bool:
    """Whether the performance cores outside the timed set were busier than the quiet line."""
    return bool((row.get("load") or {}).get("p_other_busy_pct", 0.0) > QUIET_PCORE_PCT)


def pair_void(pair: dict[str, Any]) -> bool:
    """A calibration pair that saw load outside the timed set, or a sleep, and is tried again."""
    return loaded(pair) or slept(pair)


def instant(text: Any) -> datetime.datetime | None:
    """A time with its zone from a log row or a System-log event, to the microsecond; None
    for anything else."""
    if not isinstance(text, str):
        return None
    found = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)", text)
    if found is None:
        return None
    whole, fraction, zone = found.groups()
    try:
        stamp = datetime.datetime.fromisoformat(whole + ("+00:00" if zone == "Z" else zone))
    except ValueError:
        return None
    return stamp.replace(microsecond=int((fraction or "").ljust(6, "0")[:6]))


def asleep_before_line(attempt: dict[str, Any]) -> bool:
    """Whether a check of an attempt with a line row found a sleep or resume event stamped
    before the line row's own check ended. The report's later check is read too, for an
    event logged late; an event stamped after that leaves the crossing standing."""
    line = attempt["line_crossed"]
    cutoff = instant((line.get("sleep") or {}).get("to"))
    if cutoff is None:
        return False
    for row in (line, attempt["sample"] or {}):
        for event in (row.get("sleep") or {}).get("events") or []:
            stamp = instant(event.get("time"))
            if stamp is not None and stamp < cutoff:
                return True
    return False


def probe_slowdown(sample: dict[str, Any], full_ms: float | None) -> float | None:
    """An attempt's probe time over its sitting's full-rate kernel time (the same kernel)."""
    milliseconds = (sample.get("probe") or {}).get("milliseconds")
    if milliseconds is None or not full_ms:
        return None
    return float(milliseconds) / float(full_ms)


# One attempt.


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


def judged_timers(sample: dict[str, Any], slowdown: float | None) -> dict[str, float | None]:
    """The timers the line is applied to: as measured, or, for a probe slowdown from 3.80 to
    below 3.90, scaled by 3.90 over it (the declaration's adjustment toward the band's edge)."""
    measured = timers(sample)
    if slowdown is None or not LIGHT_FLOOR <= slowdown < BAND[0]:
        return measured
    factor = BAND[0] / slowdown
    return {name: None if value is None else value * factor for name, value in measured.items()}


def under_line(sample: dict[str, Any], slowdown: float | None) -> bool:
    return all(
        value is not None and value < ADMISSION_LINE_SECONDS
        for value in judged_timers(sample, slowdown).values()
    )


def answer_plan(sample: dict[str, Any]) -> str | None:
    answer = (sample.get("reply") or {}).get("answer")
    return plan_sha256(answer["plan_weeks"]) if answer else None


def identity(sample: dict[str, Any], reference: dict[str, Any] | None) -> str:
    """'equal', 'different' or 'unreferenced' for a complete attempt."""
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


def protocol_of(log: list[dict[str, Any]]) -> dict[str, Any]:
    return next(row for row in log if row["event"] == "protocol")


def attempts_of(sitting: int, log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each started run of a sitting, with its report and its line row when it has them."""
    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for row in log:
        if row["event"] == "run_started":
            if current is not None:
                out.append(current)
            current = {"sitting": sitting, "run": row["run"], "reason": row.get("reason")}
            current |= {"sample": None, "line_crossed": None}
        elif (
            current is not None
            and row["event"] in ("stage_sample", "line_crossed")
            and row["label"]["run"] == current["run"]
        ):
            if row["event"] == "line_crossed":
                current["line_crossed"] = row
                continue
            current["sample"] = row
            out.append(current)
            current = None
    if current is not None:
        out.append(current)
    return out


def calibration_outcomes(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in log if row["event"] == "calibration_outcome"]


def checks_of(sitting: int, log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checks of the frozen rate in a log that decided something, in order (its
    opening, then its closing): each by its outcome or, for a check cut short, failed by a
    logged pair outside the band that was not void. A check cut short with no such pair
    decides nothing and waits for the next check."""
    out = []
    for purpose in ("opening", "closing"):
        outcome = next(
            (row for row in calibration_outcomes(log) if row["purpose"] == purpose), None
        )
        if outcome is not None:
            if outcome["procedure"] == "check":
                out.append(
                    {"sitting": sitting, "purpose": purpose, "accepted": bool(outcome["accepted"])}
                    | {"cut_short": False}
                )
            continue
        pairs = [
            row
            for row in log
            if row["event"] == "calibration_pair"
            and row["purpose"] == purpose
            and row["procedure"] == "check"
            and not pair_void(row)
        ]
        if any(not in_band(pair["ratio"]) for pair in pairs):
            out.append(
                {"sitting": sitting, "purpose": purpose, "accepted": False, "cut_short": True}
            )
    return out


def accepting_pairs(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pairs that accepted an opening: at its last rate tried, the pair and the
    confirming pair that were not void."""
    pairs = [
        row
        for row in log
        if row["event"] == "calibration_pair" and row["purpose"] == "opening" and not pair_void(row)
    ]
    if not pairs:
        return []
    last = max(pair["attempt"] for pair in pairs)
    chosen = []
    for role in ("first", "confirming"):
        tries = [pair for pair in pairs if pair["attempt"] == last and pair["role"] == role]
        if tries:
            chosen.append(tries[-1])
    return chosen


def sitting_facts(logs: list[list[dict[str, Any]]], provisional_last: bool) -> list[dict[str, Any]]:
    """Each sitting's opening, its closing (its own check, or else the first later check of
    the frozen rate that decided something), its stop and whether its runs can count."""
    first_files = next(
        (row["files"] for log in logs for row in log if row["event"] == "worker_files"), None
    )
    checks = [checks_of(k, log) for k, log in enumerate(logs)]
    facts = []
    for k, log in enumerate(logs):
        opening = next(
            (row for row in calibration_outcomes(log) if row["purpose"] == "opening"), None
        )
        accepted = opening is not None and bool(opening["accepted"])
        own = [check for check in checks[k] if check["purpose"] == "closing"]
        later = [check for found in checks[k + 1 :] for check in found]
        closing = next(iter(own + later), None)
        files = next((row["files"] for row in log if row["event"] == "worker_files"), None)
        if not accepted:
            state = "no opening"
        elif files != first_files:
            state = "other build"
        elif closing is None:
            state = "provisional" if provisional_last and k == len(logs) - 1 else "pending"
        else:
            state = "valid" if closing["accepted"] else "void"
        logged = opening.get("full_rate_ms") if accepted and opening is not None else None
        pairs = accepting_pairs(log) if accepted else []
        recomputed = full_rate_ms(pairs) if len(pairs) == 2 else None
        facts.append(
            {
                "sitting": k,
                "state": state,
                "opening": opening,
                "closing": closing,
                "full_rate_ms": logged,
                "full_rate_recomputed_ms": recomputed,
                "full_rate_agrees": None
                if recomputed is None or logged is None
                else math.isclose(recomputed, float(logged), rel_tol=1e-9),
                "stop": next((row for row in log if row["event"] == "stop"), None),
                "worker_files_match": files == first_files,
            }
        )
    return facts


def wrong_answer(sample: dict[str, Any] | None, references: dict[str, Any]) -> bool:
    """A complete attempt whose answer fails identity: no sleep, load or profile explains it."""
    return (
        sample is not None
        and complete(sample)
        and identity(sample, references.get(sample["label"]["cell"])) == "different"
    )


def run_status(attempt: dict[str, Any], fact: dict[str, Any], references: dict[str, Any]) -> str:
    """Rules 2 to 11 of the decision rule, in their order."""
    sample = attempt["sample"]
    line = attempt.get("line_crossed")
    if wrong_answer(sample, references):
        return "fail"
    if line is not None:
        # The controller's own clock reached the line: judged there, whatever followed.
        if asleep_before_line(attempt):
            return "void_sleep"
        return "void_load" if loaded(line) else "fail"
    if sample is None:
        return "void_outside" if fact["stop"] is None else "fail"
    if slept(sample):
        return "void_sleep"
    if loaded(sample):
        return "void_load"
    if not complete(sample) or not both_under(sample, ADMISSION_LINE_SECONDS):
        return "fail"
    if identity(sample, references.get(sample["label"]["cell"])) == "unreferenced":
        return "unreferenced"
    slowdown = probe_slowdown(sample, fact["full_rate_ms"])
    if not under_line(sample, slowdown):
        return "scaled"
    if slowdown is None or slowdown < LIGHT_FLOOR:
        return "light"
    return "pass"


def failure_stands(
    attempt: dict[str, Any], fact: dict[str, Any], references: dict[str, Any]
) -> bool:
    """Whether a recorded failure stands whatever happens to its sitting: every failure but
    a reported attempt that failed on completeness or time while its probe showed a profile
    heavier than the band. A complete answer that fails identity stands on any profile."""
    sample = attempt["sample"]
    if sample is None or wrong_answer(sample, references):
        return True
    slowdown = probe_slowdown(sample, fact["full_rate_ms"])
    return slowdown is None or slowdown <= BAND[1]


def attempt_status(
    attempt: dict[str, Any],
    fact: dict[str, Any],
    references: dict[str, Any],
    judged: str | None = None,
) -> str:
    """One attempt under the declared rules: the sitting (rule 1), then rules 2 to 11
    (`judged`, when run_status has already given it). A repeat that stands is settled with
    the run's other attempts (see settle)."""
    if fact["state"] in SET_ASIDE:
        return "void_sitting"
    status = judged if judged is not None else run_status(attempt, fact, references)
    if fact["state"] in ("valid", "provisional"):
        return status
    # A failed closing check, or none yet: a recorded failure stands; the rest is set
    # aside or waits for the closing.
    if status == "fail" and failure_stands(attempt, fact, references):
        return "fail"
    return "void_sitting" if fact["state"] == "void" else "pending"


def settle(attempts: list[dict[str, Any]]) -> None:
    """Give a run's attempts, in order, their final statuses.

    Each attempt carries its sitting, its status under rule 1 and its sitting's state
    ("status") and its status under rules 2 to 11 ("judged", None in a sitting rule 1 sets
    aside whatever it shows). An attempt is the run's repeat when exactly one earlier attempt
    counts and that one owes a repeat (void, light or scaled): attempts of earlier void
    sittings do not count, but those of its own sitting do, so a first attempt and its repeat
    in one sitting stay first and repeat whatever that sitting's closing does. A scaled
    repeat, and a second outside end, are recorded failures that stand whatever happens to
    their sitting. When a failure stands in a sitting that is void or not yet closed, the
    earlier attempts of its sitting keep their judged statuses, so the failure decides the
    run past them."""
    for index, attempt in enumerate(attempts):
        judged = attempt["judged"]
        if judged is None:
            continue
        own = [a for a in attempts[:index] if a["sitting"] == attempt["sitting"]]
        earlier = [
            a["status"]
            for a in attempts[:index]
            if a["sitting"] != attempt["sitting"] and a["status"] != "void_sitting"
        ] + [a["judged"] for a in own]
        if (
            len(earlier) == 1
            and earlier[0] in OWES_REPEAT
            and (judged == "scaled" or earlier[0] == judged == "void_outside")
        ):
            attempt["status"] = "fail"
        if attempt["status"] == "fail":
            for first in own:
                if first["judged"] in OWES_REPEAT:
                    first["status"] = first["judged"]


def run_verdict(attempts: list[dict[str, Any]]) -> tuple[str, str | None]:
    """A run's verdict, and why it is owed another attempt when it is. The attempts are
    settled first (see settle); attempts set aside by a void sitting do not count, once per
    run; of the rest, the first two are judged, and a repeat that does not settle the run
    leaves it not determined."""
    settle(attempts)
    discarded = {a["sitting"] for a in attempts if a["status"] == "void_sitting"}
    judged = [a["status"] for a in attempts if a["status"] != "void_sitting"]
    for index, status in enumerate(judged[:2]):
        if status in FINAL:
            return FINAL[status], None
        if index == 1:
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
        fact = facts[k]
        for attempt in attempts_of(k, log):
            judged = None if fact["state"] in SET_ASIDE else run_status(attempt, fact, references)
            attempt["judged"] = judged
            attempt["status"] = attempt_status(attempt, fact, references, judged)
            attempts.setdefault(attempt["run"], []).append(attempt)
    out = {}
    for run, items in attempts.items():
        verdict, reason = run_verdict(items)
        out[run] = {"verdict": verdict, "owed_reason": reason, "attempts": items}
    return out


def owed_work(logs: list[list[dict[str, Any]]], references: dict[str, Any]) -> list[dict[str, Any]]:
    """What the current (last) sitting still owes, in the declared order: runs not yet run,
    then repeats of void runs, then repeats of light and scaled runs, each by run number."""
    verdicts = run_verdicts(logs, references, provisional_last=True)
    if any(state["verdict"] == "pending" for state in verdicts.values()):
        raise ValueError("An earlier sitting has no closing check yet")
    rank: dict[str | None, int] = (
        {None: 0} | {reason: 1 for reason in VOID_REASONS} | {reason: 2 for reason in REPEATED}
    )
    owed = [
        (rank[state["owed_reason"]], run, state["owed_reason"])
        for run, state in verdicts.items()
        if state["verdict"] == "owed"
    ]
    return [{"run": run, "reason": reason} for _, run, reason in sorted(owed)]


def next_plan(
    timing: list[list[dict[str, Any]]],
    closes: list[list[dict[str, Any]]],
    references: dict[str, Any],
) -> str | None:
    """What the reading runs next once step 0 allows timed sittings: another sitting while a
    run is owed or waits for a closing, within four sittings; after the fourth, one
    closing-only invocation while a run still waits for a closing; otherwise nothing."""
    if closes:
        return None
    verdicts = run_verdicts(timing, references, provisional_last=False)
    found = {state["verdict"] for state in verdicts.values()}
    if len(timing) >= MAX_SITTINGS:
        return "close" if "pending" in found else None
    return "timing" if found & {"owed", "pending"} else None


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


def step0_summary(log: list[dict[str, Any]], found_only: bool = False) -> dict[str, Any]:
    """References, stop conditions and the free-transfer class check.

    With ``found_only``, for a step 0 log other than the one read: only what its finished
    tasks found (a stop, a reference or a count not complete, counts that differ), never
    what the log lacks because it ended early.
    """
    final, tries = final_samples(log)

    def finished(key: tuple[str, str, str]) -> bool:
        row = final.get(key)
        return row is not None and (
            (row.get("reply") or {}).get("kind") != "failed" or tries[key] >= 2
        )

    services = {row["cell"]: row for row in log if row["event"] == "service_reference"}
    stops: list[str] = []
    if not found_only and not any(row["event"] == "step0_finished" for row in log):
        stops.append("step 0 did not finish")
    cells: dict[str, Any] = {}
    references: dict[str, Any] = {}
    missing: dict[str, str] = {}
    for cell in cell_order():
        keys = {"plain": ("reference", cell, "plain"), "rows": ("reference", cell, "transport")}
        plain, transport = final.get(keys["plain"]), final.get(keys["rows"])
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
            "attempts": {name: tries[key] for name, key in keys.items()},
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
        not_complete = [name for name, key in keys.items() if finished(key) and not proved[name]]
        if reference is None and (not found_only or not_complete):
            missing[cell] = "no device reference" + (
                f" ({' and '.join(not_complete)} not complete within 900 s)" if not_complete else ""
            )
    class_check: dict[str, Any] = {}
    problems: list[str] = []
    for ordinal in range(1, MEMBERS + 1):
        member = f"gw{WEEK}-member{ordinal}"
        keys_by_count = {
            count: ("class_check", f"{member}-ft{count}", "transport")
            for count in FREE_TRANSFER_COUNTS
        }
        samples = {count: final.get(key) for count, key in keys_by_count.items()}
        counted = {c: s for c, s in samples.items() if s is not None and complete(s)}
        unproved = [
            c
            for c in FREE_TRANSFER_COUNTS
            if c not in counted and (not found_only or finished(keys_by_count[c]))
        ]
        fours = {c: four(s.get("tiers")) for c, s in counted.items()}
        plans = {c: answer_plan(s) for c, s in counted.items()}
        unique = cells[f"{member}-own"]["uniqueness"] == "UNIQUE"
        if unproved:
            problems.append(f"{member}: counts {unproved} not proved within 900 s")
        elif len({tuple(v or []) for v in fours.values()}) > 1:
            problems.append(f"{member}: the four integers differ between counts")
        elif unique and len(set(plans.values())) > 1:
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
        "missing": missing,
        "stops": stops,
        "class_check": class_check,
        "class_check_problems": problems,
    }


def class_conditions(
    step0: dict[str, Any], own_free: dict[str, int], earlier: Iterable[dict[str, Any]] = ()
) -> dict[str, list[str]]:
    """Step 0's conditions on each class: every cell referenced, and for FT1 to FT5 the
    class check whole. What an earlier step 0 log found binds as well. FT0 has no
    class-check condition."""
    out: dict[str, list[str]] = {name: list(step0["stops"]) for name in CLASS_NAMES}
    for cell, reason in step0["missing"].items():
        out[cell_class(cell, own_free)].append(f"{cell}: {reason}")
    out["ft1-5"].extend(step0["class_check_problems"])
    for found in earlier:
        for name in CLASS_NAMES:
            out[name].extend(f"earlier step 0: {stop}" for stop in found["stops"])
        for cell, reason in found["missing"].items():
            out[cell_class(cell, own_free)].append(f"earlier step 0: {cell}: {reason}")
        out["ft1-5"].extend(f"earlier step 0: {item}" for item in found["class_check_problems"])
    return out


def step0_state(
    logs: list[list[dict[str, Any]]],
) -> tuple[str, list[dict[str, Any]] | None, list[list[dict[str, Any]]]]:
    """Where step 0 stands, with the log that is read and the others, in time order:
    'finished', reading the finished log; 'ended' when it can no longer finish (a stop row,
    or a second log that ended early); or 'open' while it may run (no log yet, or one log
    that ended from outside). An unfinished step 0 reads its last log."""
    ordered = sorted(logs, key=lambda log: str(protocol_of(log).get("utc", "")))
    finished = [log for log in ordered if any(row["event"] == "step0_finished" for row in log)]
    if finished:
        return "finished", finished[0], [log for log in ordered if log is not finished[0]]
    stopped = any(any(row["event"] == "stop" for row in log) for log in ordered)
    state = "ended" if len(ordered) >= 2 or stopped else "open"
    return state, ordered[-1] if ordered else None, ordered[:-1]


# The log directory.


def parsed_row(line: bytes) -> dict[str, Any] | None:
    """One line of a log as a row, or None when it is not a whole row."""
    try:
        row = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return row if isinstance(row, dict) and "event" in row else None


def read_log(path: Path) -> tuple[list[dict[str, Any]], int]:
    """A file's complete rows, and how many of its lines are not rows. In a log, a line that
    is not a row is accepted only as its last line with no newline after it, where an outside
    end cuts one; a log with such a line anywhere else is refused."""
    lines = path.read_bytes().split(b"\n")
    rows: list[dict[str, Any]] = []
    others: list[int] = []
    for index, line in enumerate(lines):
        if index == len(lines) - 1 and not line:
            break
        row = parsed_row(line)
        if row is None:
            others.append(index)
        else:
            rows.append(row)
    if rows and any(index != len(lines) - 1 for index in others):
        raise ValueError(f"{path.name} has a line that is not a row before its end")
    return rows, len(others)


def rowless(path: Path) -> bool:
    """What an outside end leaves as an invocation creates its log: an empty file, or the
    start of its first row (one UTF-8 line with no newline that begins with '{' and is not a
    whole row). It is listed in the record and is not a sitting; nothing else is rowless."""
    if not path.is_file():
        return False
    data = path.read_bytes()
    if not data:
        return True
    if b"\n" in data or not data.startswith(b"{"):
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not read_log(path)[0]


def reading_logs(directory: Path) -> tuple[dict[Path, list[dict[str, Any]]], list[Path]]:
    """Every log of this declaration in the directory, whatever its name, and every other
    entry but the stop file."""
    logs: dict[Path, list[dict[str, Any]]] = {}
    other: list[Path] = []
    for path in sorted(directory.iterdir()):
        if path.name == STOP_NAME:
            continue
        rows = read_log(path)[0] if path.is_file() else []
        protocol = next((row for row in rows if row["event"] == "protocol"), None)
        if protocol is not None and protocol.get("declaration") == DECLARATION:
            logs[path.resolve()] = rows
        else:
            other.append(path)
    return logs, other


def logs_in(directory: Path, plan: str) -> dict[Path, list[dict[str, Any]]]:
    """The logs of this declaration and plan in the directory, read whole."""
    return {
        path: rows
        for path, rows in reading_logs(directory)[0].items()
        if protocol_of(rows)["plan"] == plan
    }


def code_sha256(root: Path = ROOT) -> dict[str, str]:
    """The SHA-256 of each code file of the reading as committed at the checkout's head."""
    return {
        path: hashlib.sha256(
            subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=root)
        ).hexdigest()
        for path in CODE_FILES
    }


def log_problems(
    step0_logs: list[list[dict[str, Any]]],
    timing: list[list[dict[str, Any]]],
    closes: list[list[dict[str, Any]]],
    step0_file_sha256: str,
    own_code: dict[str, str] | None,
) -> list[str]:
    """Why the record refuses the reading's logs: more logs than the declaration allows,
    sittings out of order or on another step 0 log, or logs that differ in the text, the
    commit, the code, the build or the load script, or from this builder's own code."""
    problems = []
    if sum(any(row["event"] == "step0_finished" for row in log) for log in step0_logs) > 1:
        problems.append("more than one finished step 0 log")
    if len(step0_logs) > 2:
        problems.append("more than two step 0 logs")
    if len(timing) > MAX_SITTINGS:
        problems.append(f"more than {MAX_SITTINGS} timing logs")
    if len(closes) > 1 or (closes and len(timing) < MAX_SITTINGS):
        problems.append("a closing-only log that does not follow a fourth sitting")
    for index, log in enumerate(timing):
        if protocol_of(log)["sitting"] != index:
            problems.append(f"timing log {index} is sitting {protocol_of(log)['sitting']}")
    for log in [*timing, *closes]:
        if (protocol_of(log).get("step0_log") or {}).get("sha256") != step0_file_sha256:
            problems.append(f"a {protocol_of(log)['plan']} log ran on another step 0 log")
    protocols = [protocol_of(log) for log in [*step0_logs, *timing, *closes]]
    for key in ("declaration_sha256", "head", "code_sha256", "build_sha256", "log_directory"):
        if len({json.dumps(protocol.get(key), sort_keys=True) for protocol in protocols}) > 1:
            problems.append(f"the logs differ in {key}")
    scripts = {(protocol.get("load_rule") or {}).get("script_sha256") for protocol in protocols}
    if len(scripts) > 1:
        problems.append("the logs differ in the load script")
    if protocols and own_code is not None and protocols[0].get("code_sha256") != own_code:
        problems.append("the logs ran other code than this checkout holds")
    return problems


def reading_end(
    step0_logs: list[list[dict[str, Any]]],
    timing: list[list[dict[str, Any]]],
    closes: list[list[dict[str, Any]]],
) -> str | None:
    """Why the reading has ended, or None while the declaration still owes work."""
    state, read, others = step0_state(step0_logs)
    if state == "open":
        return None
    if state == "ended":
        return "step 0 ended early and cannot run again"
    assert read is not None
    own_free = {
        member["member"]: int(member["free_transfers"])
        for member in protocol_of(read)["population"]["members"]
    }
    summary = step0_summary(read)
    earlier = [step0_summary(log, found_only=True) for log in others]
    conditions = class_conditions(summary, own_free, earlier)
    if any(conditions[name] for name in CLASS_NAMES):
        return "step 0 left a class not determined, so no timed sitting runs"
    if next_plan(timing, closes, summary["references"]) is None:
        return "nothing is owed and every sitting is closed, or the sittings are spent"
    return None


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
    "base_repeats_ms",
    "capped_repeats_ms",
    "ratio",
    "load",
    "sleep",
    "utc",
)


def decisive(state: dict[str, Any]) -> dict[str, Any] | None:
    """The attempt that settled a run, if one did: the one whose settled status is the run's
    verdict, a failing repeat included."""
    if state["verdict"] not in ("pass", "fail"):
        return None
    attempts: list[dict[str, Any]] = state["attempts"]
    return next((a for a in attempts if a["status"] == state["verdict"]), None)


def line_row(attempt: dict[str, Any]) -> dict[str, Any] | None:
    line = attempt["line_crossed"]
    return None if line is None else {k: line.get(k) for k in ("seconds", "load", "sleep", "utc")}


def timer_summary(samples: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ("page", "outer"):
        values = [v for v in (timers(s)[name] for s in samples) if v is not None]
        out[name] = {
            "median": round(statistics.median(values), 3) if values else None,
            "largest": round(max(values), 3) if values else None,
        }
    return out


def spread(values: list[float]) -> dict[str, Any] | None:
    """The median, least and largest of some measurements, and their relative SD."""
    if not values:
        return None
    mean = statistics.fmean(values)
    return {
        "n": len(values),
        "median": round(statistics.median(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "relative_sd": round(statistics.stdev(values) / mean, 5)
        if len(values) > 1 and mean
        else None,
    }


def not_determined_reason(state: dict[str, Any]) -> str | None:
    if state["verdict"] == "owed":
        return f"owed once more ({state['owed_reason'] or 'not yet run'})"
    if state["verdict"] == "pending":
        return "its sitting was never closed"
    return None


def build_record(
    step0_log: list[dict[str, Any]],
    logs: list[list[dict[str, Any]]],
    *,
    earlier_step0: list[list[dict[str, Any]]] | None = None,
    close: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    step0_protocol = protocol_of(step0_log)
    step0 = step0_summary(step0_log)
    others = list(earlier_step0 or [])
    earlier = [step0_summary(log, found_only=True) for log in others]
    population = step0_protocol["population_fingerprint"]
    own_free = {
        member["member"]: int(member["free_transfers"])
        for member in step0_protocol["population"]["members"]
    }
    problems = class_conditions(step0, own_free, earlier)
    sequence = [*logs, close] if close is not None else list(logs)
    for log in [*others, *sequence]:
        protocol = protocol_of(log)
        if protocol["population_fingerprint"] != population:
            for name in CLASS_NAMES:
                problems[name].append(
                    f"{protocol['plan']} log {protocol.get('sitting')}: another population"
                )
    for name in CLASS_NAMES:
        problems[name].extend(population_problems(population))
    facts = sitting_facts(sequence, provisional_last=False)
    disagrees = any(fact["full_rate_agrees"] is False for fact in facts)
    for fact in facts:
        if fact["full_rate_agrees"] is False:
            for name in CLASS_NAMES:
                problems[name].append(
                    f"sitting {fact['sitting']}: the logged full-rate kernel time differs"
                    " from its accepting pairs"
                )
    verdicts = run_verdicts(sequence, step0["references"], provisional_last=False)
    runs = []
    for run in timing_order():
        state = verdicts[run["run"]]
        cell = run["cell"]
        attempts = []
        for attempt in state["attempts"]:
            sample = attempt["sample"] or {}
            fact = facts[attempt["sitting"]]
            slowdown = probe_slowdown(sample, fact["full_rate_ms"]) if sample else None
            attempts.append(
                {
                    "sitting": attempt["sitting"],
                    "reason": attempt["reason"],
                    "status": attempt["status"],
                    "reported": attempt["sample"] is not None,
                    "line_row": line_row(attempt),
                    "timers": timers(sample) if sample else None,
                    "judged_timers": judged_timers(sample, slowdown) if sample else None,
                    "worker_seconds": sample.get("worker_seconds"),
                    "probe_slowdown": slowdown,
                    "four": four(sample.get("tiers")) if sample else None,
                    "stages": stage_rows(sample) if sample else None,
                    "load": sample.get("load"),
                    "sleep": sample.get("sleep"),
                }
            )
        verdict = FINAL.get(state["verdict"], state["verdict"])
        runs.append(
            {
                "run": run["run"],
                "cell": cell,
                "class": cell_class(cell, own_free),
                "seed": run["seed"],
                "verdict": "not determined" if verdict in ("owed", "pending") else verdict,
                "not_determined_reason": not_determined_reason(state),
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
            "verdict": class_verdict([r["verdict"] for r in mine], problems[name], disagrees),
            "problems": problems[name],
            "runs": Counter(r["verdict"] for r in mine),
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
    sittings = []
    for fact, log in zip(facts, sequence, strict=True):
        protocol = protocol_of(log)
        opening_pairs = accepting_pairs(log) if fact["state"] != "no opening" else []
        closing_pairs = [
            row
            for row in log
            if row["event"] == "calibration_pair"
            and row["purpose"] == "closing"
            and not pair_void(row)
        ]
        probes = [
            slowdown
            for attempt in attempts_of(fact["sitting"], log)
            if attempt["sample"] is not None
            for slowdown in [probe_slowdown(attempt["sample"], fact["full_rate_ms"])]
            if slowdown is not None
        ]
        sittings.append(
            {
                "sitting": fact["sitting"],
                "plan": protocol["plan"],
                "state": fact["state"],
                "opening": fact["opening"],
                "closing": fact["closing"],
                "full_rate_ms": fact["full_rate_ms"],
                "full_rate_recomputed_ms": fact["full_rate_recomputed_ms"],
                "full_rate_agrees": fact["full_rate_agrees"],
                "capped_repeat_spread": {
                    "opening": spread([ms for p in opening_pairs for ms in p["capped_repeats_ms"]]),
                    "closing": spread([ms for p in closing_pairs for ms in p["capped_repeats_ms"]]),
                },
                "probe_slowdown_spread": spread(probes),
                "calibration_pairs": [
                    {k: row.get(k) for k in PAIR_FIELDS}
                    for row in log
                    if row["event"] == "calibration_pair"
                ],
                "stop": fact["stop"],
                "worker_files_match": fact["worker_files_match"],
                "head": protocol.get("head"),
                "declaration_sha256": protocol.get("declaration_sha256"),
            }
        )
    return {
        "kind": "device_window_admission_w3",
        "contract_version": 3,
        "declaration": DECLARATION,
        "population": population,
        "step0": {k: v for k, v in step0.items() if k != "references"}
        | {
            "head": step0_protocol.get("head"),
            "declaration_sha256": step0_protocol.get("declaration_sha256"),
        },
        "earlier_step0": [
            {
                "head": protocol_of(log).get("head"),
                "declaration_sha256": protocol_of(log).get("declaration_sha256"),
                "found": {k: found[k] for k in ("stops", "missing", "class_check_problems")},
            }
            for log, found in zip(others, earlier, strict=True)
        ],
        "code_sha256": step0_protocol.get("code_sha256"),
        "build_sha256": step0_protocol.get("build_sha256"),
        "sittings": sittings,
        "runs": runs,
        "classes": classes,
        "largest_timer_by_own_count": largest_by_count,
        "reading": reading,
    }


def class_verdict(run_states: list[str], problems: list[str], disagrees: bool = False) -> str:
    """A sitting whose logged full-rate kernel time disagrees with its accepting pairs leaves
    the class not determined, before anything else; then a fail settles the class; a pass
    needs every run to pass and no problem."""
    if disagrees:
        return "not determined"
    if "fail" in run_states:
        return "fail"
    if problems or any(state != "pass" for state in run_states):
        return "not determined"
    return "pass"


def main() -> None:  # pragma: no cover - opt-in record builder
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step0", type=Path, required=True, help="the step 0 log that is read")
    parser.add_argument(
        "--timing", type=Path, action="append", default=[], help="every sitting's log, in order"
    )
    parser.add_argument("--close", type=Path, help="the closing-only log, if one ran")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--ended-early",
        help="the cause, outside the reading's outcomes, when the reading was abandoned",
    )
    parser.add_argument(
        "--decided-at",
        help="when the reading was abandoned, a time with its zone, such as 2026-12-15T18:00:00Z",
    )
    args = parser.parse_args()
    directory = args.step0.resolve().parent
    found, other = reading_logs(directory)
    by_plan: dict[str, list[Path]] = {}
    for path, rows in found.items():
        by_plan.setdefault(protocol_of(rows)["plan"], []).append(path)
    step0_paths = by_plan.get("step0", [])
    step0_logs = [found[path] for path in step0_paths]
    _, read, others = step0_state(step0_logs)
    timing = [path.resolve() for path in args.timing]
    closes = [args.close.resolve()] if args.close else []
    refusals = []
    if read is None or read is not found.get(args.step0.resolve()):
        refusals.append("--step0 must name the step 0 log the reading reads")
    if sorted(timing) != sorted(by_plan.get("timing", [])):
        refusals.append("--timing must name every timing log in the log directory")
    if closes != by_plan.get("close", []):
        refusals.append("--close must name the closing-only log in the log directory, if any")
    foreign = [path.name for path in other if not rowless(path)]
    if foreign:
        refusals.append(
            "the log directory holds entries that are not logs of this reading: "
            + ", ".join(foreign)
        )
    if bool(args.ended_early) != bool(args.decided_at):
        refusals.append("--ended-early gives the cause and --decided-at its time; both or neither")
    elif args.decided_at and instant(args.decided_at) is None:
        refusals.append("--decided-at must be a time with its zone, such as 2026-12-15T18:00:00Z")
    if refusals:
        raise ValueError("The record refuses:\n- " + "\n- ".join(refusals))
    assert read is not None
    timing_logs = [found[path] for path in timing]
    close_logs = [found[path] for path in closes]
    status = subprocess.check_output(
        ["git", "status", "--porcelain", "--", *CODE_FILES], cwd=ROOT, text=True
    )
    own = code_sha256() if not status.strip() else None
    refusals = log_problems(
        step0_logs, timing_logs, close_logs, manifest(args.step0)["sha256"], own
    )
    if own is None:
        refusals.append("the reading's code files have changes that are not committed")
    end = reading_end(step0_logs, timing_logs, close_logs)
    if end is None and not args.ended_early:
        refusals.append("the reading still owes work; build the record when it has ended")
    if end is not None and args.ended_early:
        refusals.append("the reading has ended under its rules; build it without --ended-early")
    if refusals:
        raise ValueError("The record refuses:\n- " + "\n- ".join(refusals))
    record = build_record(
        read, timing_logs, earlier_step0=others, close=close_logs[0] if close_logs else None
    )
    cuts = {path: read_log(path)[1] for path in found}
    record["end"] = end or f"ended early: {args.ended_early}"
    if args.ended_early:
        stamps = [
            (stamp, row["utc"])
            for rows in found.values()
            for row in rows
            for stamp in [instant(row.get("utc"))]
            if stamp is not None
        ]
        record["ended_early"] = {
            "cause": args.ended_early,
            "decided_at": args.decided_at,
            "last_row_utc": max(stamps)[1] if stamps else None,
        }
    record["builder_code_sha256"] = own
    record["logs"] = {
        "step0": [manifest(path) | {"cut_lines": cuts[path]} for path in step0_paths],
        "timing": [manifest(path) | {"cut_lines": cuts[path]} for path in timing],
        "close": [manifest(path) | {"cut_lines": cuts[path]} for path in closes],
        "other_entries": [manifest(path) for path in other],
    }
    text = committed_text(record)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(f"{len(text)} bytes")


if __name__ == "__main__":
    main()

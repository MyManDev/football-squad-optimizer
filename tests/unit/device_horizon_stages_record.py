"""Build the committed record of the stage-start reading from its raw logs.

Applies the identity and decision rules of docs/research/device_window_start_prereg.md
to the step 0 and timing logs that tests/unit/device_horizon_stages.py wrote. Reads
nothing else and changes nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
from collections.abc import Iterable
from pathlib import Path
from typing import Any

STAGES = ("primary", "captain", "starter", "squad")
GROUPS = ((0, 3), (1, 3), (0, 5), (1, 5))
HARD_SHAPES = (4, 5)
CONTROL_SHAPES = (1, 2, 3)
SEEDS = (0, 17, 29)
TIMING_CAP_SECONDS = 300.0
PROBE_FLAG = 1.15


def rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def manifest(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    return {"file": path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def committed_text(record: dict[str, Any]) -> str:
    """The record as committed: compact, keys sorted, and a stage row without the counters
    its arm does not record (A records none in timed runs), so the file stays small."""

    def pruned(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: [{k: v for k, v in row.items() if v is not None} for row in item]
                if key == "stages" and isinstance(item, list)
                else pruned(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [pruned(item) for item in value]
        return value

    return json.dumps(pruned(record), separators=(",", ":"), allow_nan=False, sort_keys=True)


def sittings(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The timed logs joined in order, each row tagged with its sitting, and their protocols."""
    joined: list[dict[str, Any]] = []
    protocols = []
    for index, path in enumerate(paths):
        log = rows(path)
        protocols.append(next(row for row in log if row["event"] == "protocol"))
        joined += [row | {"sitting": index} for row in log]
    return joined, protocols


def latest_complete(found: list[dict[str, Any]], size: int) -> list[dict[str, Any]]:
    """A cell's rows for one attempt; a cell that ran again in full after a partial sitting
    keeps only its latest sitting's rows."""
    if len(found) <= size:
        return found
    last = max(row.get("sitting", 0) for row in found)
    return [row for row in found if row.get("sitting", 0) == last]


def probe_medians(samples: list[dict[str, Any]]) -> dict[int, float]:
    """The median probe of each sitting; a run is flagged against its own sitting's."""
    by: dict[int, list[float]] = {}
    for row in samples:
        if row.get("probe"):
            by.setdefault(row.get("sitting", 0), []).append(row["probe"]["milliseconds"])
    return {sitting: statistics.median(values) for sitting, values in by.items()}


def worker_files(paths: list[Path]) -> dict[str, Any] | None:
    """Each sitting's worker files from a sha256sum listing, and whether all sittings match."""
    if not paths:
        return None
    listings = []
    for path in paths:
        files = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                digest, name = line.split(maxsplit=1)
                files[name.lstrip("*").removeprefix("./")] = digest
        listings.append(files)
    return {"by_sitting": listings, "match": all(files == listings[0] for files in listings)}


def plan_of(weeks: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = ("squad", "starting_xi", "transfers_in", "transfers_out")
    return [
        {key: sorted(int(i) for i in week[key]) for key in keys} | {"captain": int(week["captain"])}
        for week in weeks
    ]


def plan_sha256(weeks: Iterable[dict[str, Any]]) -> str:
    text = json.dumps(plan_of(weeks), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def four(tiers: dict[str, int] | None) -> list[int] | None:
    if tiers is None:
        return None
    return [tiers["objective_scaled"], tiers["captain"], tiers["starter"], tiers["squad"]]


TABLE = re.compile(
    r"^\s*(?:[A-Za-z]\s+)?(\d+)\s+(\d+)\s+(\d+)\s+[\d.]+%\s+(\S+)\s+(\S+)\s+\S+"
    r"(?:\s+\S+){4}\s+([\d.]+)s\s*$"
)


def parse_log(lines: list[str]) -> dict[str, Any]:
    """Nodes, simplex iterations, root bound and first incumbent from one HiGHS MIP log."""
    nodes = iterations = None
    root_bound = first_incumbent = None
    for line in lines:
        if match := re.match(r"^\s*Nodes\s+(\d+)\s*$", line):
            nodes = int(match.group(1))
        elif match := re.match(r"^\s*LP iterations\s+(\d+)", line):
            iterations = int(match.group(1))
        elif match := TABLE.match(line):
            processed, bound, incumbent, seconds = (
                int(match.group(1)),
                match.group(4),
                match.group(5),
                float(match.group(6)),
            )
            if processed == 0:
                root_bound = float(bound)
            if first_incumbent is None and incumbent not in ("-inf", "inf"):
                first_incumbent = seconds
    return {
        "nodes": nodes,
        "lp_iterations": iterations,
        "root_bound": root_bound,
        "first_incumbent_seconds": first_incumbent,
    }


def stage_rows(sample: dict[str, Any], with_log: bool = False) -> list[dict[str, Any]]:
    records = sample.get("records") or []
    out = []
    for index, record in enumerate(records[:4]):
        row = {
            "stage": record["stage"],
            "status": record["status"],
            "seconds": round(record["seconds"], 4),
            "nodes": record["nodes"],
            "lp_iterations": record["lp_iterations"],
            "dual_bound": record["dual_bound"],
            "incumbents": record["incumbents"],
            "first_incumbent_seconds": record["first_incumbent_seconds"],
            "last_incumbent_seconds": record["last_incumbent_seconds"],
            "start_accepted": record["start_accepted"],
        }
        if with_log and sample.get("logs"):
            row["log"] = parse_log(sample["logs"][index])
        out.append(row)
    return out


def outcome(sample: dict[str, Any]) -> tuple[str, str | None, float, bool]:
    """Outcome, the stage a refusal stopped in, the total, and whether it is censored."""
    reply = sample["reply"]
    kind = reply["kind"]
    total = sample.get("worker_seconds")
    if total is None:
        total = sample.get("elapsed_seconds") or TIMING_CAP_SECONDS
    stopped = next(
        (
            record["stage"]
            for record in sample.get("records") or []
            if record["status"] != "Optimal"
        ),
        None,
    )
    if kind == "answer":
        return "complete", None, float(total), False
    return kind, stopped, float(total), True


def interval(num: tuple[float, bool], den: tuple[float, bool]) -> tuple[float, float]:
    (a, a_censored), (b, b_censored) = num, den
    if not a_censored and not b_censored:
        return a / b, a / b
    if not a_censored:
        return 0.0, a / b
    if not b_censored:
        return a / b, math.inf
    return 0.0, math.inf


def median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    low, high = ordered[middle - 1], ordered[middle]
    return math.inf if math.isinf(high) else (low + high) / 2


def finite(value: float) -> float | None:
    return None if math.isinf(value) else round(value, 4)


def compare(
    runs: dict[tuple[int, int, str], dict[str, Any]],
    num: str,
    den: str,
    keys: list[tuple[int, int]],
) -> dict[str, Any]:
    pairs = []
    for key in keys:
        a, b = runs.get((key[0], key[1], num)), runs.get((key[0], key[1], den))
        if a is None or b is None:
            continue
        low, high = interval(
            (a["total_seconds"], a["censored"]), (b["total_seconds"], b["censored"])
        )
        pairs.append({"shape": key[0], "seed": key[1], "low": finite(low), "high": finite(high)})
    lows = [math.inf if p["low"] is None else p["low"] for p in pairs]
    highs = [math.inf if p["high"] is None else p["high"] for p in pairs]
    return {
        "pairs": pairs,
        "median_low": finite(median(lows)) if pairs else None,
        "median_high": finite(median(highs)) if pairs else None,
        "median_high_is_unbounded": bool(pairs) and math.isinf(median(highs)),
    }


def lever_verdict(comparison: dict[str, Any], proofs_num: int, proofs_den: int) -> str:
    high = comparison["median_high"]
    low = comparison["median_low"]
    unbounded = comparison["median_high_is_unbounded"]
    if not unbounded and high is not None and high <= 0.80 and proofs_num >= proofs_den:
        return "helps"
    if (low is not None and low >= 1.25) or proofs_num < proofs_den:
        return "hurts"
    return "no effect shown"


def instrument_verdict(comparison: dict[str, Any], proofs_b0: int, proofs_a: int) -> str:
    high, low = comparison["median_high"], comparison["median_low"]
    if (
        not comparison["median_high_is_unbounded"]
        and low is not None
        and high is not None
        and low >= 0.90
        and high <= 1.10
        and proofs_b0 == proofs_a
    ):
        return "neutral"
    return "not neutral"


def step0_summary(log: list[dict[str, Any]]) -> dict[str, Any]:
    samples = [row for row in log if row["event"] == "node_stage_sample"]
    final: dict[tuple[str, int, int, int], dict[str, Any]] = {}
    attempts = []
    for sample in samples:
        label = sample["label"]
        key = (label["purpose"], label["free_transfers"], label["window"], label["shape"])
        attempts.append(
            {"task": label["task"], "attempt": sample.get("attempt", 0)}
            | {"reply": sample["reply"]["kind"]}
        )
        final[key] = sample
    references: dict[tuple[int, int, int], dict[str, Any]] = {}
    reference_rows = []
    for (purpose, free, window, shape), sample in sorted(final.items()):
        if purpose != "reference":
            continue
        kind, stopped, total, _ = outcome(sample)
        answer = sample["reply"].get("answer")
        row = {
            "free_transfers": free,
            "window": window,
            "shape": shape,
            "outcome": kind,
            "stopped_in": stopped,
            "total_seconds": round(total, 3),
            "four": four(sample.get("tiers")),
            "plan_sha256": plan_sha256(answer["plan_weeks"]) if answer else None,
            "uniqueness": sample.get("uniqueness"),
            "stages": stage_rows(sample, with_log=True),
            "attempts": sum(1 for a in attempts if a["task"] == sample["label"]["task"]),
        }
        reference_rows.append(row)
        references[free, window, shape] = row | {
            "plan": plan_of(answer["plan_weeks"]) if answer else None
        }
    free_check = []
    for window in (3, 5):
        for shape in (*CONTROL_SHAPES, *HARD_SHAPES):
            base = references.get((1, window, shape))
            for free in (2, 3, 4, 5):
                other = references.get((free, window, shape))
                if base is None or other is None or base["four"] is None or other["four"] is None:
                    verdict = "UNKNOWN"
                elif base["four"] != other["four"]:
                    verdict = "DIFFERENT"
                elif (base["uniqueness"] or {}).get("verdict") == "UNIQUE":
                    verdict = (
                        "EQUAL" if base["plan_sha256"] == other["plan_sha256"] else "DIFFERENT"
                    )
                else:
                    verdict = "EQUAL_FOUR"
                free_check.append(
                    {"window": window, "shape": shape, "free_transfers": free, "verdict": verdict}
                )
    instrument = []
    for (purpose, free, window, shape), sample in sorted(final.items()):
        if purpose != "instrument":
            continue
        reference = references.get((free, window, shape))
        b0 = stage_rows(sample)
        a = reference["stages"] if reference else []
        same = (
            bool(a)
            and len(a) == len(b0)
            and all(
                x.get("log", {}).get("nodes") == y["nodes"]
                and x.get("log", {}).get("lp_iterations") == y["lp_iterations"]
                for x, y in zip(a, b0, strict=True)
            )
        )
        instrument.append(
            {
                "free_transfers": free,
                "window": window,
                "shape": shape,
                "four_equal": four(sample.get("tiers")) == (reference or {}).get("four"),
                "counters_equal": same,
                "a_log": [x.get("log", {}).get("nodes") for x in a],
                "b0": [y["nodes"] for y in b0],
                "a_lp_iterations": [x.get("log", {}).get("lp_iterations") for x in a],
                "b0_lp_iterations": [y["lp_iterations"] for y in b0],
            }
        )
    services = []
    service_index: dict[tuple[int, int, int], dict[str, Any]] = {}
    for row in log:
        if row["event"] != "service_reference":
            continue
        free = int(row["member"].split("-ft")[1].split("-")[0])
        shape = int(row["member"].rsplit("shape", 1)[1])
        entry = {
            "free_transfers": free,
            "window": row["window"],
            "shape": shape,
            "status": row["status"],
            "tiebreak_completed": row["tiebreak_completed"],
            "unique_moves": row["unique_moves"],
            "uniqueness_status": row["uniqueness_status"],
            "elapsed_seconds": round(row["elapsed_seconds"], 3),
            "four": [row["objective_scaled"], *row["tiers"]] if row["tiers"] else None,
            "plan_sha256": plan_sha256(row["weeks"]) if row["status"] == "OPTIMAL" else None,
        }
        services.append(entry)
        service_index[free, row["window"], shape] = entry
    for entry in services:
        reference = references.get((entry["free_transfers"], entry["window"], entry["shape"]))
        entry["device_reference_agrees"] = service_identity(
            reference["four"] if reference else None,
            reference["plan_sha256"] if reference else None,
            entry,
            ((reference or {}).get("uniqueness") or {}).get("verdict") == "UNIQUE",
        )
    return {
        "references": reference_rows,
        "attempts": attempts,
        "free_transfers_2_to_5": free_check,
        "instrument": instrument,
        "service": services,
        "_references": references,
        "_services": service_index,
    }


def service_identity(
    device: list[int] | None, device_plan: str | None, service: dict[str, Any], unique: bool
) -> str:
    """The declared comparison of a complete device answer with the service's."""
    if device is None:
        return "no device answer"
    if service["status"] != "OPTIMAL" or service["four"] is None:
        return "service primary not proved"
    if device[0] != service["four"][0]:
        return "different primary"
    if service["tiebreak_completed"]:
        if device[1:] != service["four"][1:]:
            return "different rank sums"
        if unique and device_plan != service["plan_sha256"]:
            return "different plan"
        return "equal"
    return (
        "equal primary, ranks no larger"
        if device[1:] <= service["four"][1:]
        else ("device ranks larger than the service's feasible tie-break")
    )


def group_verdicts(subset: list[dict[str, Any]], keys: list[tuple[int, int]]) -> dict[str, Any]:
    """The lever, the instrument and the lever against A over one group's hard pairs."""
    by = {(r["shape"], r["seed"], r["arm"]): r for r in subset}
    proofs = {
        arm: sum(r["outcome"] == "complete" for r in subset if r["arm"] == arm)
        for arm in ("A", "B0", "B")
    }
    lever = compare(by, "B", "B0", keys)
    instrument = compare(by, "B0", "A", keys)
    against_a = compare(by, "B", "A", keys)
    return {
        "lever": lever | {"verdict": lever_verdict(lever, proofs["B"], proofs["B0"])},
        "instrument": instrument
        | {"verdict": instrument_verdict(instrument, proofs["B0"], proofs["A"])},
        "lever_against_a": against_a
        | {"verdict": lever_verdict(against_a, proofs["B"], proofs["A"])},
        "proofs": proofs,
    }


QUIET_PCORE_PCT = 10.0


def kept_samples(log: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Each cell's first attempt that is not void, and every void attempt for the record."""
    attempts: dict[tuple[Any, ...], dict[bool, list[dict[str, Any]]]] = {}
    for row in log:
        if row["event"] != "stage_sample":
            continue
        label = row["label"]
        key = tuple(label[k] for k in ("kind", "seed", "free_transfers", "window", "shape"))
        attempts.setdefault(key, {}).setdefault(bool(row.get("repeat")), []).append(row)
    kept, void = [], []
    for key, by_repeat in attempts.items():
        chosen = None
        for repeat in (False, True):
            rows = latest_complete(by_repeat.get(repeat) or [], 3)
            if not rows:
                continue
            if any(r.get("load", {}).get("p_other_busy_pct", 0) > QUIET_PCORE_PCT for r in rows):
                void.append(
                    {"cell": list(key), "repeat": repeat, "runs": [r["label"]["run"] for r in rows]}
                )
            elif chosen is None:
                chosen = rows
        kept.extend(chosen or [])
    return kept, void


def timing_summary(log: list[dict[str, Any]], step0: dict[str, Any]) -> dict[str, Any]:
    samples, void_cells = kept_samples(log)
    load_checks = [
        {k: row[k] for k in ("cell_runs", "attempt", "pcore_busy_pct", "ecore_busy_pct")}
        for row in log
        if row["event"] == "load_check"
    ]
    medians = probe_medians(samples)
    references = step0["_references"]
    services = step0["_services"]
    runs = []
    for sample in samples:
        label = sample["label"]
        kind, stopped, total, censored = outcome(sample)
        answer = sample["reply"].get("answer")
        cell = (label["free_transfers"], label["window"], label["shape"])
        reference = references.get(cell)
        service = services.get(cell)
        unique = ((reference or {}).get("uniqueness") or {}).get("verdict") == "UNIQUE"
        mine = four(sample.get("tiers"))
        plan = plan_sha256(answer["plan_weeks"]) if answer else None
        identity = None
        if mine is not None:
            identity = {
                "device_reference": None
                if reference is None or reference["four"] is None
                else (
                    "equal"
                    if mine == reference["four"]
                    and (not unique or plan == reference["plan_sha256"])
                    else "different"
                ),
                "service": service_identity(mine, plan, service, unique) if service else None,
            }
        probe = sample.get("probe", {}).get("milliseconds")
        median = medians.get(sample.get("sitting", 0))
        runs.append(
            {
                "run": label["run"],
                "sitting": sample.get("sitting", 0),
                "kind": label["kind"],
                "seed": label["seed"],
                "free_transfers": label["free_transfers"],
                "window": label["window"],
                "shape": label["shape"],
                "arm": label["arm"],
                "outcome": kind,
                "stopped_in": stopped,
                "total_seconds": round(total, 4),
                "censored": censored,
                "start_seconds": sample.get("start_seconds"),
                "stages": stage_rows(sample),
                "publication_seconds": round(
                    sum(r["seconds"] for r in (sample.get("records") or [])[4:]), 4
                ),
                "four": mine,
                "plan_sha256": plan,
                "identity": identity,
                "probe_milliseconds": probe,
                "probe_flagged": bool(probe and median and probe > PROBE_FLAG * median),
                "load": sample.get("load"),
                "load_before": (sample.get("load_before") or {}).get("line"),
                "repeat": bool(sample.get("repeat")),
            }
        )
    # Cells with no proved device reference: every complete run must agree.
    agreement = []
    for free, window in GROUPS:
        for shape in (*CONTROL_SHAPES, *HARD_SHAPES):
            reference = references.get((free, window, shape))
            if reference is not None and reference["four"] is not None:
                continue
            complete = [
                r["four"]
                for r in runs
                if (r["free_transfers"], r["window"], r["shape"]) == (free, window, shape)
                and r["four"] is not None
            ]
            agreement.append(
                {
                    "free_transfers": free,
                    "window": window,
                    "shape": shape,
                    "complete_runs": len(complete),
                    "verdict": "unreferenced"
                    if len(complete) < 2
                    else "agree"
                    if all(x == complete[0] for x in complete)
                    else "disagree",
                }
            )
    groups = []
    for free, window in GROUPS:
        hard = [
            r
            for r in runs
            if r["kind"] == "hard" and (r["free_transfers"], r["window"]) == (free, window)
        ]
        keys = [(shape, seed) for shape in HARD_SHAPES for seed in SEEDS]
        proofs = {
            arm: sum(r["outcome"] == "complete" for r in hard if r["arm"] == arm)
            for arm in ("A", "B0", "B")
        }

        flagged = {(r["shape"], r["seed"]) for r in hard if r["probe_flagged"]}
        all_runs = group_verdicts(hard, keys)
        unflagged = group_verdicts(
            [r for r in hard if (r["shape"], r["seed"]) not in flagged], keys
        )
        determined = all(
            all_runs[name]["verdict"] == unflagged[name]["verdict"]
            for name in ("lever", "instrument", "lever_against_a")
        )
        split = {}
        for arm in ("A", "B0", "B"):
            arm_runs = [r for r in hard if r["arm"] == arm]
            split[arm] = {
                stage: {
                    "proved": sum(
                        len(r["stages"]) > i and r["stages"][i]["status"] == "Optimal"
                        for r in arm_runs
                    ),
                    "stopped": sum(r["stopped_in"] == stage for r in arm_runs),
                    "median_seconds_when_proved": (
                        round(
                            statistics.median(
                                r["stages"][i]["seconds"]
                                for r in arm_runs
                                if len(r["stages"]) > i and r["stages"][i]["status"] == "Optimal"
                            ),
                            3,
                        )
                        if any(
                            len(r["stages"]) > i and r["stages"][i]["status"] == "Optimal"
                            for r in arm_runs
                        )
                        else None
                    ),
                }
                for i, stage in enumerate(STAGES)
            } | {
                "median_total_seconds": round(
                    statistics.median(r["total_seconds"] for r in arm_runs), 3
                )
                if arm_runs
                else None
            }
        groups.append(
            {
                "free_transfers": free,
                "window": window,
                "proofs_within_cap": proofs,
                "verdicts": all_runs,
                "verdicts_without_flagged_probes": unflagged,
                "flagged_pairs": sorted(flagged),
                "determined": determined,
                "stage_split": split,
            }
        )
    controls = []
    for free, window in GROUPS:
        for shape in CONTROL_SHAPES:
            arms = {
                r["arm"]: r
                for r in runs
                if r["kind"] == "control"
                and (r["free_transfers"], r["window"], r["shape"]) == (free, window, shape)
            }
            if not arms:
                continue
            a, b = arms.get("A"), arms.get("B")
            controls.append(
                {
                    "free_transfers": free,
                    "window": window,
                    "shape": shape,
                    "totals": {arm: r["total_seconds"] for arm, r in arms.items()},
                    "outcomes": {arm: r["outcome"] for arm, r in arms.items()},
                    "named": bool(a and b and b["total_seconds"] > 1.25 * a["total_seconds"] + 1.0),
                }
            )
    return {
        "probe_median_milliseconds_by_sitting": {str(k): v for k, v in medians.items()},
        "void_cells": void_cells,
        "load_checks": load_checks,
        "runs": runs,
        "unreferenced_cell_agreement": agreement,
        "groups": groups,
        "controls": controls,
        "identity_failures": [
            {k: r[k] for k in ("run", "free_transfers", "window", "shape", "arm", "seed")}
            | {"identity": r["identity"]}
            for r in runs
            if r["identity"]
            and (
                r["identity"]["device_reference"] == "different"
                or (
                    r["identity"]["service"] is not None
                    and r["identity"]["service"].startswith(("different", "device ranks"))
                )
            )
        ],
    }


def main() -> None:  # pragma: no cover - opt-in record builder
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step0", type=Path, required=True)
    parser.add_argument(
        "--timing", type=Path, action="append", default=[], help="each sitting's log, in order"
    )
    parser.add_argument("--extra-log", type=Path, action="append", default=[])
    parser.add_argument(
        "--worker-files",
        type=Path,
        action="append",
        default=[],
        help="each sitting's sha256sum listing of the browser worker's files, in order",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    step0_log = rows(args.step0)
    protocol = next(row for row in step0_log if row["event"] == "protocol")
    step0 = step0_summary(step0_log)
    timing = None
    timing_protocols: list[dict[str, Any]] = []
    if args.timing:
        timing_log, timing_protocols = sittings(args.timing)
        timing = timing_summary(timing_log, step0)
    timing_protocol = timing_protocols[0] if timing_protocols else None
    for key in ("_references", "_services"):
        step0.pop(key)
    record = {
        "kind": "device_window_starts",
        "contract_version": 1,
        "declaration": "docs/research/device_window_start_prereg.md",
        "repository_commit": (timing_protocol or protocol)["head"],
        "step0_repository_commit": protocol["head"],
        "declaration_sha256_at_runs": {
            "step0": protocol["declaration_sha256"],
            "timing": [p["declaration_sha256"] for p in timing_protocols],
        },
        "timing_sittings": [
            {"head": p["head"], "resumed_from": p.get("resumed_from", [])} for p in timing_protocols
        ],
        "worker_files": worker_files(args.worker_files),
        "population": protocol["population"],
        "environment": {
            key: (timing_protocol or protocol).get(key)
            for key in (
                "solver_threading",
                "logical_cpu_affinity",
                "selected_cpu_topology",
                "logical_cpus",
                "physical_cpus",
            )
        },
        "raw_logs": [manifest(path) for path in (args.step0, *args.timing, *args.extra_log)],
        "step0": step0,
        "timing": timing,
    }
    text = committed_text(record)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(f"{len(text)} bytes")


if __name__ == "__main__":
    main()

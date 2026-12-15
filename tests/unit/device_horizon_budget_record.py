"""Build the committed record of the budget-row reading from its raw logs.

Applies the identity and decision rules of docs/research/device_budget_rows_prereg.md to
the step 0 and timing logs that tests/unit/device_horizon_budget.py wrote. Reads nothing
else and changes nothing.
"""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path
from typing import Any

from tests.unit.device_horizon_stages_record import (
    PROBE_FLAG,
    STAGES,
    committed_text,
    compare,
    four,
    latest_complete,
    lever_verdict,
    manifest,
    outcome,
    plan_sha256,
    probe_medians,
    rows,
    service_identity,
    sittings,
    stage_rows,
    worker_files,
)

ARMS = ("A", "T")
SEEDS = (0, 17, 29)
WINDOWS = (3, 5)
QUIET_PCORE_PCT = 10.0
# The 7 December phone profile's recorded relation, phone over desktop worker time.
PHONE_RELATION = (4.4, 5.8)
PHONE_LINE_SECONDS = 60.0


def step0_summary(log: list[dict[str, Any]]) -> dict[str, Any]:
    final: dict[tuple[str, str], dict[str, Any]] = {}
    attempts = []
    for sample in (row for row in log if row["event"] == "node_stage_sample"):
        label = sample["label"]
        attempts.append(
            {"task": label["task"], "attempt": sample.get("attempt", 0)}
            | {"reply": sample["reply"]["kind"]}
        )
        final[label["cell"], label["arm"]] = sample
    services = {row["cell"]: row for row in log if row["event"] == "service_reference"}
    cells = sorted({cell for cell, _ in final} | set(services))
    out = []
    references: dict[str, dict[str, Any]] = {}
    for cell in cells:
        arms: dict[str, dict[str, Any]] = {}
        for arm in ARMS:
            found = final.get((cell, arm))
            if found is None:
                continue
            sample = found
            kind, stopped, total, _ = outcome(sample)
            answer = sample["reply"].get("answer")
            arms[arm] = {
                "outcome": kind,
                "stopped_in": stopped,
                "total_seconds": round(total, 3),
                "four": four(sample.get("tiers")),
                "plan_sha256": plan_sha256(answer["plan_weeks"]) if answer else None,
                "uniqueness": sample.get("uniqueness"),
                "stages": stage_rows(sample, with_log=arm == "A"),
                "attempts": sum(1 for a in attempts if a["task"] == sample["label"]["task"]),
            }
        plain, lever = arms.get("A"), arms.get("T")
        unique = ((plain or {}).get("uniqueness") or {}).get("verdict") == "UNIQUE"
        if plain is None or plain["four"] is None or lever is None or lever["four"] is None:
            lever_agrees = "unknown"
        elif plain["four"] != lever["four"]:
            lever_agrees = "different"
        elif unique and plain["plan_sha256"] != lever["plan_sha256"]:
            lever_agrees = "different plan"
        else:
            lever_agrees = "equal"
        service = services.get(cell)
        service_row = None
        if service is not None:
            service_row = {
                "status": service["status"],
                "tiebreak_completed": service["tiebreak_completed"],
                "unique_moves": service["unique_moves"],
                "uniqueness_status": service["uniqueness_status"],
                "elapsed_seconds": round(service["elapsed_seconds"], 3),
                "four": [service["objective_scaled"], *service["tiers"]]
                if service["tiers"]
                else None,
                "plan_sha256": plan_sha256(service["weeks"])
                if service["status"] == "OPTIMAL"
                else None,
            }
        # The device reference is the plain one; where it is not proved, the lever's
        # reference stands in only when the service proved and completed the same answer.
        reference = None
        if plain is not None and plain["four"] is not None:
            reference = {"source": "plain", "four": plain["four"], "plan": plain["plan_sha256"]}
        elif (
            lever is not None
            and lever["four"] is not None
            and service_row is not None
            and service_identity(lever["four"], lever["plan_sha256"], service_row, False) == "equal"
        ):
            reference = {"source": "lever and service", "four": lever["four"], "plan": None}
        for row in arms.values():
            if service_row is not None:
                row["service"] = service_identity(
                    row["four"], row["plan_sha256"], service_row, unique
                )
        out.append(
            {
                "cell": cell,
                "arms": arms,
                "unique": unique,
                "lever_reference_agrees": lever_agrees,
                "service": service_row,
                "reference": reference,
            }
        )
        references[cell] = (reference or {}) | {"unique": unique}
    return {"cells": out, "attempts": attempts, "_references": references}


def kept_samples(log: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Each cell's first pair that is not void, and every void pair for the record."""
    attempts: dict[tuple[Any, ...], dict[bool, list[dict[str, Any]]]] = {}
    for row in log:
        if row["event"] != "stage_sample":
            continue
        key = (row["label"]["seed"], row["label"]["cell"])
        attempts.setdefault(key, {}).setdefault(bool(row.get("repeat")), []).append(row)
    kept, void = [], []
    for key, by_repeat in attempts.items():
        chosen = None
        for repeat in (False, True):
            pair = latest_complete(by_repeat.get(repeat) or [], len(ARMS))
            if not pair:
                continue
            if any(r.get("load", {}).get("p_other_busy_pct", 0) > QUIET_PCORE_PCT for r in pair):
                void.append(
                    {"cell": list(key), "repeat": repeat, "runs": [r["label"]["run"] for r in pair]}
                )
            elif chosen is None:
                chosen = pair
        kept.extend(chosen or [])
    return kept, void


def stage_split(arm_runs: list[dict[str, Any]]) -> dict[str, Any]:
    split: dict[str, Any] = {}
    for i, stage in enumerate(STAGES):
        proved = [
            r["stages"][i]["seconds"]
            for r in arm_runs
            if len(r["stages"]) > i and r["stages"][i]["status"] == "Optimal"
        ]
        split[stage] = {
            "proved": len(proved),
            "stopped": sum(r["stopped_in"] == stage for r in arm_runs),
            "median_seconds_when_proved": round(statistics.median(proved), 3) if proved else None,
        }
    split["median_total_seconds"] = (
        round(statistics.median(r["total_seconds"] for r in arm_runs), 3) if arm_runs else None
    )
    return split


def verdict(
    chosen: list[dict[str, Any]], index: dict[str, int], keys: list[tuple[int, int]]
) -> dict[str, Any]:
    """The lever (T over A) on one window's pairs, by the declared rule."""
    by = {(index[r["cell"]], r["seed"], r["arm"]): r for r in chosen}
    proofs = {a: sum(r["outcome"] == "complete" for r in chosen if r["arm"] == a) for a in ARMS}
    comparison = compare(by, "T", "A", keys)
    return comparison | {"verdict": lever_verdict(comparison, proofs["T"], proofs["A"])}


def timing_summary(log: list[dict[str, Any]], step0: dict[str, Any]) -> dict[str, Any]:
    samples, void_cells = kept_samples(log)
    medians = probe_medians(samples)
    references = step0["_references"]
    runs = []
    for sample in samples:
        label = sample["label"]
        kind, stopped, total, censored = outcome(sample)
        answer = sample["reply"].get("answer")
        reference = references.get(label["cell"], {})
        mine = four(sample.get("tiers"))
        plan = plan_sha256(answer["plan_weeks"]) if answer else None
        identity = None
        if mine is not None and reference.get("four") is not None:
            same_plan = not reference["unique"] or reference.get("plan") in (None, plan)
            identity = "equal" if mine == reference["four"] and same_plan else "different"
        probe = sample.get("probe", {}).get("milliseconds")
        median = medians.get(sample.get("sitting", 0))
        runs.append(
            {
                "run": label["run"],
                "sitting": sample.get("sitting", 0),
                "cell": label["cell"],
                "week": label["week"],
                "window": label["window"],
                "seed": label["seed"],
                "arm": label["arm"],
                "outcome": kind,
                "stopped_in": stopped,
                "total_seconds": round(total, 4),
                "censored": censored,
                "stages": stage_rows(sample),
                "rows": (sample.get("records") or [{}])[0].get("rows"),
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
    agreement = []
    for cell, reference in references.items():
        if reference.get("four") is not None:
            continue
        complete = [r["four"] for r in runs if r["cell"] == cell and r["four"] is not None]
        agreement.append(
            {
                "cell": cell,
                "complete_runs": len(complete),
                "verdict": "unreferenced"
                if len(complete) < 2
                else "agree"
                if all(x == complete[0] for x in complete)
                else "disagree",
            }
        )
    groups = []
    for window in WINDOWS:
        subset = [r for r in runs if r["window"] == window]
        cells = sorted({r["cell"] for r in subset})
        index = {cell: position for position, cell in enumerate(cells)}
        keys = [(index[cell], seed) for cell in cells for seed in SEEDS]
        proofs = {
            arm: sum(r["outcome"] == "complete" for r in subset if r["arm"] == arm) for arm in ARMS
        }
        flagged = {(index[r["cell"]], r["seed"]) for r in subset if r["probe_flagged"]}

        everything = verdict(subset, index, keys)
        unflagged = verdict(
            [r for r in subset if (index[r["cell"]], r["seed"]) not in flagged], index, keys
        )
        # Descriptive only: cells whose median lever total, times the recorded phone
        # relation, stays within the phone line.
        within = {}
        for factor in PHONE_RELATION:
            count = 0
            for cell in cells:
                totals = [
                    r["total_seconds"] if not r["censored"] else float("inf")
                    for r in subset
                    if r["cell"] == cell and r["arm"] == "T"
                ]
                if totals and statistics.median(totals) * factor <= PHONE_LINE_SECONDS:
                    count += 1
            within[str(factor)] = count
        groups.append(
            {
                "window": window,
                "cells": cells,
                "proofs_within_cap": proofs,
                "verdict": everything,
                "verdict_without_flagged_probes": unflagged,
                "flagged_pairs": sorted(flagged),
                "determined": everything["verdict"] == unflagged["verdict"],
                "stage_split": {
                    arm: stage_split([r for r in subset if r["arm"] == arm]) for arm in ARMS
                },
                "cells_with_lever_median_within_phone_line": within,
            }
        )
    return {
        "probe_median_milliseconds_by_sitting": {str(k): v for k, v in medians.items()},
        "void_cells": void_cells,
        "load_checks": [
            {k: row[k] for k in ("cell_runs", "attempt", "pcore_busy_pct", "ecore_busy_pct")}
            for row in log
            if row["event"] == "load_check"
        ],
        "runs": runs,
        "unreferenced_cell_agreement": agreement,
        "groups": groups,
        "identity_failures": [
            {k: r[k] for k in ("run", "cell", "arm", "seed", "four")}
            for r in runs
            if r["identity"] == "different"
        ],
    }


def main() -> None:  # pragma: no cover - opt-in record builder
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step0", type=Path, required=True)
    parser.add_argument(
        "--timing", type=Path, action="append", default=[], help="each sitting's log, in order"
    )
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
    step0.pop("_references")
    record = {
        "kind": "device_budget_rows",
        "contract_version": 1,
        "declaration": "docs/research/device_budget_rows_prereg.md",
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
        "raw_logs": [manifest(path) for path in (args.step0, *args.timing)],
        "step0": step0,
        "timing": timing,
    }
    text = committed_text(record)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(f"{len(text)} bytes")


if __name__ == "__main__":
    main()

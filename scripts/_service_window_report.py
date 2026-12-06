"""Publish the complete registered service-window baseline from the per-solve receipts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from statistics import median
from typing import Any

from scripts.measure_service_window_speed import CAPTURES, SEEDS


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def phases(row: dict[str, Any]) -> dict[str, float]:
    """Mutually exclusive wall-clock intervals. Proof activity also occurs during search."""
    t = dict(build=row["model_build"], presolve=0.0, search=0.0, proof=0.0, unproved=0.0)
    for call in row["cp"]:
        t["presolve"] += call["presolve"]
        t["search"] += call["search_until_last_incumbent"]
        key = "proof" if call["status"] == "OPTIMAL" else "unproved"
        t[key] += call["after_last_incumbent"]
    native = row["native"]
    if native and not {"presolve", "solve", "run_wall", "status"}.issubset(native):
        # Child termination can lose the internal log. Preserve the spent wall time
        # and account independently for each subsequent CP fallback phase.
        t["unproved"] += native["wall"]
    elif native:
        t["presolve"] += native["presolve"]
        if "last_incumbent" in native:
            before_last = min(
                native["solve"], max(0.0, native["last_incumbent"] - native["presolve"])
            )
            t["search"] += before_last
            t["proof" if native["status"] == "Optimal" else "unproved"] += (
                native["solve"] - before_last
            )
        else:
            # With no observed incumbent the split inside HiGHS search is unidentified.
            t["unproved"] += native["solve"]
    t["other"] = row["wall"] - sum(t.values())
    if t["other"] < -0.02:
        raise ValueError("Solver phases exceed the measured entry-point time.")
    return {k: round(v, 6) for k, v in t.items()}


def summarize(files: Path) -> dict[str, Any]:
    rows = [json.loads(path.read_bytes()) for path in sorted(files.glob("baseline-*.json"))]
    expected = {
        ("service", gw, m, n, s)
        for gw in CAPTURES
        for m in range(1, 6)
        for n in (3, 5)
        for s in SEEDS
    }
    expected.update(("reference", 9, 2, n, 0) for n in (3, 5))
    keys = [(r["mode"], r["gameweek"], r["member"], r["window"], r["seed"]) for r in rows]
    if len(keys) != len(expected) or set(keys) != expected:
        raise ValueError("Expected every registered service and reference solve exactly once.")
    if len({json.dumps(r["meta"], sort_keys=True) for r in rows}) != 1:
        raise ValueError("Receipts came from different benchmark configurations.")
    records = []
    fingerprints: dict[int, str] = {}
    for row in rows:
        gw = row["gameweek"]
        if (
            row["capture"] != CAPTURES[gw]
            or not re.fullmatch(r"[0-9a-f]{64}", row["handoff"])
            or fingerprints.setdefault(gw, row["handoff"]) != row["handoff"]
        ):
            raise ValueError("A case does not match its cohort's capture and handoff.")
        ident = row["identity"]
        if ident["weeks"]:
            if [w["gameweek"] for w in ident["weeks"]] != list(range(gw, gw + row["window"])):
                raise ValueError("The returned plan covers a different window.")
            for w in ident["weeks"]:
                xi, bench, squad = set(w["xi"]), set(w["bench"]), set(w["squad"])
                if (
                    len(xi) != 11
                    or len(bench) != 4
                    or len(squad) != 15
                    or xi | bench != squad
                    or w["captain"] == w["vice"]
                    or not {w["captain"], w["vice"]} <= xi
                ):
                    raise ValueError("A weekly plan has an incomplete fifteen or named lineup.")
        trace = {
            k: row[k]
            for k in (
                "mode",
                "gameweek",
                "member",
                "window",
                "seed",
                "players",
                "backend",
            )
        }
        cp_fields = {
            "phase",
            "wall",
            "presolve",
            "search_until_last_incumbent",
            "after_last_incumbent",
            "objective",
            "best_bound",
            "deterministic_time",
            "status",
        }
        native_fields = {
            "wall",
            "run_wall",
            "presolve",
            "solve",
            "postsolve",
            "last_incumbent",
            "status",
            "version",
        }
        trace.update(
            cp=[{k: c[k] for k in cp_fields if k in c} for c in row["cp"]],
            native={k: v for k, v in row["native"].items() if k in native_fields},
            weekly_plan_sha256=[_digest(w) for w in ident["weeks"]],
            objective_integer=ident["objective_integer"],
            tie_rank_sums=ident.get("tie_rank_sums"),
            native_fallback=bool((row.get("native_window") or {}).get("fallback_reason")),
            primary_status=ident["status"],
            tie_status=ident["tiebreak_status"],
            tie_proven=ident["tiebreak_completed"],
            seconds=round(row["wall"], 6),
            phases=phases(row),
        )
        records.append(trace)
    return {
        "contract": "service_window_baseline_v1",
        "repository_commit": rows[0]["meta"]["revision"],
        "refusal_wrapper": {
            "sha256": "df01b9b6abb867a342a573da277296f458c564a3b3f8801d5b2a6a4a3012007a",
            "first_case": {"gameweek": 9, "member": 1, "window": 3, "seed": 17},
        },
        "captures": {
            str(gw): {
                "capture": capture,
                "handoff": next(r["handoff"] for r in rows if r["gameweek"] == gw),
            }
            for gw, capture in CAPTURES.items()
        },
        "meta": {
            k: v
            for k, v in rows[0]["meta"].items()
            if k
            in {
                "revision",
                "dirty",
                "arm",
                "cpu",
                "machine",
                "python",
                "ortools",
                "highspy",
                "benchmark_sha256",
            }
        },
        "runs": records,
    }


def markdown(doc: dict[str, Any]) -> str:
    runs = doc["runs"]
    service = [r for r in runs if r["mode"] == "service"]
    native_count = sum(r["backend"] == "highs-native" for r in service)
    primary_count = sum(r["primary_status"] == "OPTIMAL" for r in service)
    tie_count = sum(r["tie_proven"] for r in service)
    missing_objectives = sum(r["objective_integer"] is None for r in service)
    incomplete_native = sum(bool(r["native"]) and "presolve" not in r["native"] for r in service)
    lines = [
        "# Member service window timing",
        "",
        f"The service used native HiGHS in {native_count} of 90 measurements. "
        f"It proved {primary_count} primary optima and {tie_count} tie-breaks. "
        f"Median total wall time was {median(r['seconds'] for r in service):.2f} seconds.",
        f"An exact integer primary objective was available for {90 - missing_objectives} cases. "
        f"{incomplete_native} native traces lacked a presolve reading.",
        "",
        "Each capture supplied the first five members by ascending entry identifier in league "
        "352490. The GW9 reference team is member 2. Each window ran with seeds 0, 17 and 29 "
        "on a single logical CPU. Timing starts with the captured picks and assembled horizon "
        "and ends when the service solve returns the plan.",
        "",
        "All three decision captures match the public 2026-27 forecast record. Their version "
        "is `phase_c_control_components_v1`. Each handoff also exists under its own SHA-256 "
        "in the retained capture store.",
        "",
        "An excluded GW9 instrumentation dry run handed complete ordinary entry-history "
        "documents to the existing parser, which decodes earlier-season summaries before "
        "selecting current-season fields. No earlier-season values were inspected or used "
        "in the comparison. Every reported run used an adapter that verifies the file digest "
        "and decodes only the current gameweek records and chip array.",
        "",
        "The worker binds its native executor on these requests. CP-SAT builds the model, runs "
        "the hold probe, checks the native witness and solves the tie-break. The primary falls "
        "back to CP-SAT when native certification fails. The two reference rows use the unbound "
        "single-thread CP-SAT route from the earlier timing.",
        "",
        "## Measurements",
        "",
        "| GW | Window | Runs | Median wall (s) | Median build (s) | Median presolve (s) "
        "| Median search (s) | Median proof tail (s) | Median unresolved (s) | Median other (s) "
        "| Primary proved | Tie proved |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for gw in CAPTURES:
        for n in (3, 5):
            group = [r for r in service if (r["gameweek"], r["window"]) == (gw, n)]
            cols = [
                median(r["seconds"] for r in group),
                *(
                    median(r["phases"][p] for r in group)
                    for p in ("build", "presolve", "search", "proof", "unproved", "other")
                ),
            ]
            lines.append(
                f"| {gw} | {n} | {len(group)} | "
                + " | ".join(f"{v:.2f}" for v in cols)
                + f" | {sum(r['primary_status'] == 'OPTIMAL' for r in group)} "
                + f"| {sum(r['tie_proven'] for r in group)} |"
            )
    lines.extend(
        [
            "",
            "Median elapsed seconds by solver call across all 45 requests at each horizon. "
            "A call that was unnecessary contributes zero for that request.",
            "",
            "| Window | Wall | Hold | Native child | CP certificate | CP primary | Tie-break |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for n in (3, 5):
        group = [r for r in service if r["window"] == n]
        calls = {
            stage: median(sum(c["wall"] for c in r["cp"] if c["phase"] == stage) for r in group)
            for stage in ("hold", "certificate", "primary", "tie")
        }
        lines.append(
            f"| {n} | {median(r['seconds'] for r in group):.2f} | {calls['hold']:.2f} "
            f"| {median(r['native'].get('wall', 0.0) for r in group):.2f} "
            f"| {calls['certificate']:.2f} | {calls['primary']:.2f} | {calls['tie']:.2f} |"
        )
    lines.extend(
        [
            "",
            "Phase medians are independent. Build times the CP model constructor. CP presolve "
            "includes validation and initialization up to the search marker, or until return "
            "for a presolve-only solution. HiGHS reports its own presolve and solve times. "
            "Search extends to the last improved incumbent. Proof tail is the subsequent search "
            "on a phase that returned OPTIMAL. Bound tightening also runs during earlier search. "
            "The unresolved column covers truncated tails and native searches without an "
            "observed incumbent. Other time includes input validation, model translation, child "
            "startup and communication, model clones, postsolve and result extraction.",
            "",
            "| Route | GW | Member | Weeks | Seed | Wall (s) | Build | Presolve | Search "
            "| Proof tail | Unresolved | Other | Primary | Tie |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: "
            "| ---: | --- | --- |",
        ]
    )
    for r in sorted(
        runs, key=lambda r: (r["mode"], r["gameweek"], r["member"], r["window"], r["seed"])
    ):
        values = [
            r["seconds"],
            *(
                r["phases"][k]
                for k in ("build", "presolve", "search", "proof", "unproved", "other")
            ),
        ]
        lines.append(
            f"| {r['mode']} | {r['gameweek']} | {r['member']} | {r['window']} | {r['seed']} | "
            + " | ".join(f"{v:.2f}" for v in values)
            + f" | {r['primary_status']} | {r['tie_status'] or 'unattempted'} |"
        )
    meta = doc["meta"]
    lines.extend(
        [
            "",
            f"Python {meta['python']}, OR-Tools {meta['ortools']}, HiGHS {meta['highspy']}, "
            f"{meta['machine']}, Intel Core i9-13900HX. The solver, native child and BLAS "
            f"used one logical CPU ({meta['cpu']}). Large browser suites excluded CPUs 4 and 5. "
            "Short validation processes could share the host and the measured CPU. "
            f"Service source `{meta['revision']}`. The scripts "
            f"were added locally before running. Their concatenated SHA-256 is "
            f"`{meta['benchmark_sha256']}` in main-script-then-native-trace order. The published "
            "runner selects the reference by verified league ordinal, adds type checks and "
            "requires explicit reduction diagnostics when invoked for a candidate. The archived "
            "producer selected the same reference member using its identifier.",
            "",
            "The reduced trial registered the first publication of the JSON at "
            "`4f79912e29e1b1f359054f71b32ccc67bffe0a6f`, SHA-256 "
            "`6a7c076a4f42c3eb1c8704822a4abee2e0be6a88ec7cc2f8906b571b40d872ae` "
            "with LF line endings. The current JSON also exposes the measured service "
            "revision under the canonical repository_commit key.",
            "",
            "After the first 10 service cases, an outer measurement wrapper retained service "
            "wall-limit refusals as timed no-plan rows. The producer and both solver budgets "
            "were identical across all cases.",
            "",
            "The [machine-readable record](service_window_speed_baseline.json) includes each CP "
            "and native phase, the primary integer objective, original rank sums and a SHA-256 "
            "per weekly decision over sorted-key UTF-8 JSON with compact separators. The "
            "[declaration](service_window_speed_prereg.md) fixes the comparison.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    doc = summarize(args.receipts)
    (args.output_directory / "service_window_speed_baseline.md").write_text(
        markdown(doc), encoding="utf-8", newline="\n"
    )
    (args.output_directory / "service_window_speed_baseline.json").write_text(
        json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()

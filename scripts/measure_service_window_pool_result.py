"""Compare local full plans in all registered pairs and emit a roster-free trial record."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

GAMEWEEKS = (9, 10, 12)
SEEDS = (0, 17, 29)
PROTOCOL_COMMIT = "4f79912e29e1b1f359054f71b32ccc67bffe0a6f"
SERVICE_BASE = "bd0bb66fcb03f43c03bd7d794bc54b97b6de89ff"
TRIAL_COMMIT = "b65fefa362df9c9b2eb53d342ec24026c997d4be"
BASELINE_PR = "https://github.com/MyManDev/football-squad-optimizer/pull/1620"
CONTROL_PRODUCER = "0cbf1514157de5cbb19b5209e6b4c45116fbaec3548629ec7c7e44cc4dea4699"
TRIAL_PRODUCER = "0def1ff930e2642b7ac2c3ba9ce377bf8a0eeaf013523336a42b33f6e78fab84"


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def certificate(row: dict[str, Any], *, tie: bool = False) -> dict[str, Any]:
    """Retain bound, feasible witness and independently checked integer proof separately."""
    wanted = {"tie"} if tie else {"primary", "certificate"}
    call = next((c for c in reversed(row["cp"]) if c["phase"] in wanted), None)
    if call is None:
        return {"status": None, "integer": None, "bound": None, "proved": False}
    value, bound = call["objective"], call["best_bound"]
    integer = (
        int(value)
        if value is not None and math.isfinite(value) and abs(value) < 2**53 and value == int(value)
        else None
    )
    verified = bool(
        integer is not None
        and math.isfinite(bound)
        and abs(bound - integer) < 0.5
        and call["status"] == "OPTIMAL"
    )
    if not tie:
        verified = verified and integer == row["identity"]["objective_integer"]
        if call["phase"] == "certificate":
            verified = (
                verified
                and row["backend"] == "highs-native"
                and (
                    row["native"].get("status") == "Optimal"
                    and (row.get("native_window") or {}).get("selected") is True
                )
            )
    return {"status": call["status"], "integer": integer, "bound": bound, "proved": bool(verified)}


def call_times(row: dict[str, Any]) -> dict[str, float]:
    fields = {
        name: sum(c["wall"] for c in row["cp"] if c["phase"] == name)
        for name in ("hold", "certificate", "primary", "tie")
    }
    fields["model_build"] = row["model_build"]
    fields["native_child"] = row["native"].get("wall", 0.0)
    fields["reduction"] = row.get("pool", {}).get("seconds", 0.0)
    fields["other"] = row["wall"] - sum(fields.values())
    return {name: float(value) for name, value in fields.items()}


def compare_decisions(bi: dict[str, Any], ci: dict[str, Any]) -> dict[str, bool]:
    same = {}

    def same_fields(*names: str) -> bool:
        return (
            bool(ci["weeks"])
            and len(ci["weeks"]) == len(bi["weeks"])
            and all(
                all(left[n] == right[n] for n in names)
                for left, right in zip(bi["weeks"], ci["weeks"], strict=True)
            )
        )

    same["primary_integer"] = (
        ci["objective_integer"] is not None and bi["objective_integer"] == ci["objective_integer"]
    )
    same["reported_objective"] = ci["objective"] is not None and ci["objective"] == bi["objective"]
    same["squad"] = same_fields("squad")
    same["transfers"] = same_fields("in", "out")
    same["xi"] = same_fields("xi")
    same["bench"] = same_fields("bench")
    same["armbands"] = same_fields("captain", "vice")
    same["resources"] = same_fields(
        "gameweek", "chip", "hits", "bank_after", "free_before", "free_after"
    )
    same["original_tiers"] = (
        ci["tie_rank_sums"] is not None and ci["tie_rank_sums"] == bi["tie_rank_sums"]
    )
    same["all_weekly_fields"] = bool(ci["weeks"]) and ci["weeks"] == bi["weeks"]
    return same


def report(args: argparse.Namespace) -> dict[str, Any]:
    manifest = json.loads((args.candidate / "trial_run_manifest.json").read_bytes())
    published_bytes = args.registered.read_bytes()
    registration = json.loads(published_bytes)
    if (
        hashlib.sha256(published_bytes.replace(b"\r\n", b"\n")).hexdigest()
        != manifest["baseline_public_record_sha256"]
        or manifest["baseline_commit"] != PROTOCOL_COMMIT
        or manifest["trial_commit"] != TRIAL_COMMIT
        or manifest["cpu"] != 4
        or registration["meta"]["revision"] != SERVICE_BASE
    ):
        raise ValueError("The public full-pool record changed.")

    def key(r: dict[str, Any]) -> tuple[int, ...]:
        return (r["gameweek"], r["member"], r["window"], r["seed"])

    expected = {
        (gw, m, w, s) for gw in GAMEWEEKS for m in range(1, 6) for w in (3, 5) for s in SEEDS
    }

    def by_key(rows: list[dict[str, Any]]) -> dict[tuple[int, ...], dict[str, Any]]:
        m = {key(r): r for r in rows}
        if len(rows) != 90 or set(m) != expected:
            raise ValueError("Both arms require every registered pair exactly once.")
        return m

    published = by_key([r for r in registration["runs"] if r["mode"] == "service"])

    def local(root: Path, arm: str) -> dict[tuple[int, ...], dict[str, Any]]:
        return by_key([json.loads(p.read_bytes()) for p in root.glob(f"{arm}-service-*.json")])

    baseline, candidate = local(args.baseline, "baseline"), local(args.candidate, "reduced")
    rows = []
    for k in sorted(expected):
        b, c, p = baseline[k], candidate[k], published[k]
        bi, ci = b["identity"], c["identity"]
        if (
            b["capture"] != c["capture"]
            or b["capture"] != registration["captures"][str(k[0])]["capture"]
            or b["handoff"] != c["handoff"]
            or b["handoff"] != registration["captures"][str(k[0])]["handoff"]
            or b["players"] != c["players"]
            or b["meta"]["benchmark_sha256"] != CONTROL_PRODUCER
            or c["meta"]["benchmark_sha256"] != TRIAL_PRODUCER
            or b["meta"]["revision"] != SERVICE_BASE
            or c["meta"]["cpu"] != 4
            or any(
                b["meta"][f] != c["meta"][f]
                for f in ("cpu", "machine", "python", "ortools", "highspy")
            )
            or c["meta"]["revision"] != manifest["trial_commit"]
            or c["meta"]["dirty"]
            or [digest(w) for w in bi["weeks"]] != p["weekly_plan_sha256"]
            or bi["objective_integer"] != p["objective_integer"]
            or bi["tie_rank_sums"] != p["tie_rank_sums"]
            or bi["status"] != p["primary_status"]
            or bi["tiebreak_status"] != p["tie_status"]
            or round(b["wall"], 6) != p["seconds"]
        ):
            raise ValueError(
                "A trial input or a local control decision differs from the registered evidence."
            )
        same = compare_decisions(bi, ci)
        bp, cp = certificate(b), certificate(c)
        bt, ct = certificate(b, tie=True), certificate(c, tie=True)
        same["tie_integer"] = bt["integer"] is not None and bt["integer"] == ct["integer"]
        pool = c["pool"]
        canonical_pool = {
            n: pool[n]
            for n in (
                "eligible",
                "applied",
                "before",
                "after",
                "seconds",
                "observer_seconds",
                "observed",
                "failure_type",
            )
            if n in pool
        }
        if "after" not in canonical_pool:
            canonical_pool["observed"] = False
        rows.append(
            {
                "gameweek": k[0],
                "member": k[1],
                "window": k[2],
                "seed": k[3],
                "pool": canonical_pool,
                "baseline_seconds": b["wall"],
                "candidate_seconds": c["wall"],
                "baseline_week_sha256": p["weekly_plan_sha256"],
                "candidate_week_sha256": [digest(w) for w in ci["weeks"]],
                "baseline_objective_integer": bi["objective_integer"],
                "candidate_objective_integer": ci["objective_integer"],
                "baseline_tie_rank_sums": bi["tie_rank_sums"],
                "candidate_tie_rank_sums": ci["tie_rank_sums"],
                "baseline_primary": bi["status"],
                "candidate_primary": ci["status"],
                "baseline_tie": bi["tiebreak_status"],
                "candidate_tie": ci["tiebreak_status"],
                "baseline_backend": b["backend"],
                "candidate_backend": c["backend"],
                "baseline_primary_certificate": bp,
                "candidate_primary_certificate": cp,
                "baseline_tie_certificate": bt,
                "candidate_tie_certificate": ct,
                "same": same,
                "identity_equal": all(same.values()),
                "candidate_proved": ci["status"] == "OPTIMAL"
                and ci["tiebreak_completed"]
                and cp["proved"]
                and ct["proved"],
                "baseline_proved": bi["status"] == "OPTIMAL"
                and bi["tiebreak_completed"]
                and bp["proved"]
                and bt["proved"],
                "candidate_call_seconds": call_times(c),
                "baseline_call_seconds": call_times(b),
            }
        )

    def group(data: list[dict[str, Any]]) -> dict[str, Any]:
        first = median(r["baseline_seconds"] for r in data)
        second = median(r["candidate_seconds"] for r in data)
        return {
            "cases": len(data),
            "baseline_seconds": first,
            "candidate_seconds": second,
            "candidate_over_baseline": second / first,
            "speedup_factor": first / second,
            "baseline_sum": sum(r["baseline_seconds"] for r in data),
            "candidate_sum": sum(r["candidate_seconds"] for r in data),
            "identical": sum(r["identity_equal"] for r in data),
            "candidate_primary_optimal": sum(
                r["candidate_primary"] == "OPTIMAL" and r["candidate_primary_certificate"]["proved"]
                for r in data
            ),
            "candidate_tie_proved": sum(r["candidate_proved"] for r in data),
            "baseline_tie_proved": sum(r["baseline_proved"] for r in data),
            "both_proved": sum(r["baseline_proved"] and r["candidate_proved"] for r in data),
            "proof_strengthened": sum(
                not r["baseline_proved"] and r["candidate_proved"] for r in data
            ),
            "proof_lost": sum(r["baseline_proved"] and not r["candidate_proved"] for r in data),
            "neither_proved": sum(
                not r["baseline_proved"] and not r["candidate_proved"] for r in data
            ),
            "refusals": sum(not r["candidate_week_sha256"] for r in data),
            "pool_applied": sum(r["pool"].get("applied") is True for r in data),
            "pool_abstained": sum(r["pool"].get("eligible") is False for r in data),
            "pool_unobserved": sum(r["pool"].get("observed") is not True for r in data),
            "component_matches": {
                name: sum(r["same"][name] for r in data) for name in data[0]["same"]
            },
        }

    total = group(rows)
    criteria = {
        "wall_halved": total["candidate_seconds"] <= total["baseline_seconds"] / 2,
        "all_identical": total["identical"] == 90,
        "all_proven": total["candidate_tie_proved"] == 90,
    }
    return {
        "contract": "service_window_pool_result_v1",
        "repository_commit": TRIAL_COMMIT,
        "comparison_source_sha256": hashlib.sha256(
            Path(__file__).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "manifest": manifest,
        "service_base": SERVICE_BASE,
        "captures": {
            gw: {name: v[name] for name in ("capture", "handoff")}
            for gw, v in registration["captures"].items()
        },
        "timing_producer_sha256": {"control": CONTROL_PRODUCER, "trial": TRIAL_PRODUCER},
        "environment": {
            name: next(iter(baseline.values()))["meta"][name]
            for name in ("cpu", "machine", "python", "ortools", "highspy")
        },
        "baseline_pr": BASELINE_PR,
        "half_baseline_threshold_seconds": total["baseline_seconds"] / 2,
        "summary": total,
        "gate": criteria,
        "passed": all(criteria.values()),
        "by_window": {n: group([r for r in rows if r["window"] == n]) for n in (3, 5)},
        "by_seed": {s: group([r for r in rows if r["seed"] == s]) for s in SEEDS},
        "by_capture_window": {
            f"{gw}-{n}": group([r for r in rows if r["window"] == n and r["gameweek"] == gw])
            for gw in GAMEWEEKS
            for n in (3, 5)
        },
        "cases": rows,
    }


def markdown(doc: dict[str, Any]) -> str:
    total, gate = doc["summary"], doc["gate"]
    outcome = "passed" if doc["passed"] else "failed"
    lines = [
        "# Member service window pool reduction",
        "",
        f"The predeclared gate **{outcome}**. The candidate preserved the exact control "
        f"decision on **{total['identical']} of 90** paired requests and proved the primary "
        f"optimum and deterministic tie-break on **{total['candidate_tie_proved']} of 90**. "
        f"The median changed from **{total['baseline_seconds']:.3f} s** to "
        f"**{total['candidate_seconds']:.3f} s** including reduction, a "
        f"{total['speedup_factor']:.2f}x speed-up. The registered ceiling was half the control "
        f"median, {doc['half_baseline_threshold_seconds']:.3f} s.",
        "",
        f"Speed {'passed' if gate['wall_halved'] else 'failed'}, full decision identity "
        f"{'passed' if gate['all_identical'] else 'failed'} and the proof requirement "
        f"{'passed' if gate['all_proven'] else 'failed'}. Control and trial solve times summed "
        f"to {total['baseline_sum']:.2f} s and {total['candidate_sum']:.2f} s. All registered "
        f"pairs are included, with {total['refusals']} candidate refusals.",
        (
            "The predeclared rule admits the separate phone-profile measurement."
            if doc["passed"]
            else "Under the declaration the reduction stays research-only and the phone-profile "
            "measurement is skipped."
        ),
        "",
        "## Paired measurements",
        "",
        "| Cases | Count | Full median (s) | Reduced median (s) | Speed-up | Same plan | "
        "Primary proved | Both tiers proved |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    groups = [("All", total)]
    groups.extend((f"{k} weeks", v) for k, v in doc["by_window"].items())
    groups.extend((f"Seed {k}", v) for k, v in doc["by_seed"].items())
    groups.extend(
        (f"GW{k.split('-')[0]}, {k.split('-')[1]} weeks", v)
        for k, v in doc["by_capture_window"].items()
    )
    for name, r in groups:
        lines.append(
            f"| {name} | {r['cases']} | {r['baseline_seconds']:.3f} | "
            f"{r['candidate_seconds']:.3f} | {r['speedup_factor']:.2f}x | {r['identical']} | "
            f"{r['candidate_primary_optimal']} | {r['candidate_tie_proved']} |"
        )
    lines += [
        "",
        f"Both arms proved both tiers in {total['both_proved']} requests. The candidate "
        f"strengthened {total['proof_strengthened']} control results, lost a complete "
        f"control proof in {total['proof_lost']} and left both arms without a complete "
        f"proof in {total['neither_proved']}. The control proved both tiers in "
        f"{total['baseline_tie_proved']} cases. The identity check compares decisions and "
        "original full-pool tier sums independently of these certificate counts.",
        "",
        "| Component | Matched out of 90 |",
        "| --- | ---: |",
    ]
    for name, count in total["component_matches"].items():
        lines.append(f"| {name.replace('_', ' ')} | {count} |")
    lines.extend(
        [
            "",
            f"The service applied a reduction on {total['pool_applied']} requests, abstained "
            f"on {total['pool_abstained']} and supplied no observed pool for "
            f"{total['pool_unobserved']}. Pool eligibility requires the ordinary plain "
            "three- or five-week service request, flat buy and sell schedules with known sale "
            "accounting, a stable position and club, a legal held club count and at most one "
            "transfer each week. Chips, weighted or additional preference and overlap constraints "
            "and other unsupported policies retain the original pool. This includes chip tails, "
            "first-week exclusions or transfer caps, fixed or excluded squads, incumbent or "
            "phase-bounded searches, transfer packages, two banked free moves and dated caps. "
            "Changing market rows or ineligible selling prices also cause abstention.",
            "",
            "| GW | Weeks | Full pool | Reduced min | Reduced median | Reduced max | "
            "Median reduction (s) |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for gw in GAMEWEEKS:
        for w in (3, 5):
            pools = [
                r["pool"]
                for r in doc["cases"]
                if (r["gameweek"], r["window"]) == (gw, w) and r["pool"].get("after") is not None
            ]
            if pools:
                before = sorted({p["before"] for p in pools})
                after = [p["after"] for p in pools]
                lines.append(
                    f"| {gw} | {w} | {', '.join(map(str, before))} | {min(after)} | "
                    f"{median(after):g} | {max(after)} | "
                    f"{median(p.get('seconds', 0.0) for p in pools):.4f} |"
                )
    lines += [
        "",
        "## Every paired request",
        "",
        "| GW | Member | Weeks | Seed | Full (s) | Trial (s) | Pool | Decision differences | "
        "Full tie | Trial primary | Trial tie |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |",
    ]
    for r in doc["cases"]:
        differences = [
            k.replace("_", " ") for k, v in r["same"].items() if not v and k != "all_weekly_fields"
        ]
        if not r["identity_equal"] and not differences:
            differences = ["weekly fields"]
        pool = r["pool"]
        lines.append(
            f"| {r['gameweek']} | {r['member']} | {r['window']} | {r['seed']} | "
            f"{r['baseline_seconds']:.2f} | {r['candidate_seconds']:.2f} | "
            f"{pool.get('before', '?')} → {pool.get('after', '?')} | "
            f"{', '.join(differences) or 'none'} | {r['baseline_tie'] or 'unattempted'} | "
            f"{r['candidate_primary']} | {r['candidate_tie'] or 'unattempted'} |"
        )
    lines.extend(
        [
            "",
            f"The [registered control and declaration]({BASELINE_PR}) preceded the trial. "
            f"Service control commit `{SERVICE_BASE}`, timing harness commit `{PROTOCOL_COMMIT}`, "
            f"trial commit `{TRIAL_COMMIT}`. Both arms used logical CPU 4, the same captured "
            "markets, holdings, worker path, seeds and solver budgets. The gate uses unrounded "
            "timings and the medians of all 90 service requests. The two unbound CP-SAT "
            "references in the baseline are outside this comparison.",
            "The timing process was pinned to one logical CPU and its native child inherited "
            "that affinity. The solvers and BLAS used one thread. Other checks ran concurrently. "
            "Large browser suites excluded CPUs 4 and 5. Some short checks had no affinity mask.",
            "",
            "The [paired JSON record](service_window_pool_result.json) provides the local-plan "
            "digest for each week, both integer objectives and bounds, original tier sums, timings "
            "including reduction, and the proof and identity decisions for each case.",
            "",
            "## Reproduction",
            "",
            "Run the archived adapter in a clean trial checkout. Put that checkout's `src`, its "
            "root and the clean timing-harness checkout on `PYTHONPATH`, in that order. Set "
            "`OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` and `MKL_NUM_THREADS` to 1. The adapter "
            "verifies both revisions and the resolved service module paths before reading a "
            "capture. It enters the experimental service context inside the timed call and "
            "checks the actual survivor count against the solver's diagnostics.",
            "Use the [archived timing adapter](../../experiments/run_service_window_pool_trial.py) "
            "and the [table generator](../../scripts/measure_service_window_pool_result.py). "
            "The original local control and trial receipts and the published baseline reproduce "
            "the complete table. Use the registered baseline at the timing-harness commit. "
            "Source, adapter and registered input file digests use LF line endings. "
            "The public JSON suffices to recompute the aggregate gate.",
            "",
            "```text",
            "python <archived-adapter> --trial-revision <trial-commit> --cpu 4 "
            "--data-root <capture-data> --output-directory <private-trial-receipts>",
            "python -m scripts.measure_service_window_pool_result --baseline "
            "<private-control-receipts> --candidate <private-trial-receipts> --registered "
            "<baseline-checkout>/docs/research/service_window_speed_baseline.json "
            "--output-directory docs/research",
            "```",
            "",
            f"Archived adapter SHA-256 `{doc['manifest'].get('adapter_sha256', 'unavailable')}`. "
            "The comparator validates the complete paired key set, archived handoffs, "
            "environment, public control hashes and producer revisions. Each public weekly "
            "digest covers sorted-key UTF-8 JSON with compact separators.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "registered", "output-directory"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    result = report(args)
    args.output_directory.mkdir(exist_ok=True, parents=True)
    (args.output_directory / "service_window_pool_result.json").write_text(
        json.dumps(result, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (args.output_directory / "service_window_pool_result.md").write_text(
        markdown(result), encoding="utf-8", newline="\n"
    )
    print(
        json.dumps(
            {"gate": result["gate"], "summary": result["summary"], "passed": result["passed"]},
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()

"""Evaluate the independent service-pool declaration using the original decision checks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import runpy
from itertools import product
from pathlib import Path
from statistics import median
from typing import Any

REGISTRATION = "590e14ff2566be1b0dd08fe5909797b5c313fb2f"
CONTROL = "4f79912e29e1b1f359054f71b32ccc67bffe0a6f"
REDUCED = "b65fefa362df9c9b2eb53d342ec24026c997d4be"
COMPARATOR_BLOB = "4456402938bb33e1d80e1fa97edb4d46b828b737"
ADAPTER_SHA256 = "0f4b5db127c7b60ae24e2a07f78d040f68f389d4f90e91090d0ae4b6de9235e9"
EXECUTED_ADAPTER = "2a8545c76fbc91665c09ae7a46b6c0ea3222e8c4"
CAPTURES = {
    11: (
        "fpl-live-20261121T030214Z-3d3cac1a09b8",
        "97cc7ccad1c649a380fc1164a1f90c6cfa82f299f6cb337d40ed77f6aad05bd9",
    ),
    13: (
        "fpl-live-20261201T020056Z-abde764d066b",
        "9008b2b064b2c290951fad7ba21506e413a6727701c32d9487926534a4ce6ef1",
    ),
    14: (
        "fpl-live-20261205T030227Z-750d418e1ffd",
        "94dc5a7124a16e05b6b215b8d2602bea41f786528dc92e17dc7258ffb12c73fd",
    ),
}
KEYS = tuple(product(CAPTURES, range(6, 11), (3, 5), (0, 17, 29)))


def registered_receipt(root: Path, arm: str, key: tuple[int, int, int, int]) -> dict[str, Any]:
    gw, member, window, seed = key
    path = root / arm / f"{arm}-service-gw{gw:02d}-m{member}-w{window}-s{seed}.json"
    row: dict[str, Any] = json.loads(path.read_bytes())
    if (
        tuple(row[field] for field in ("gameweek", "member", "window", "seed")) != key
        or (row["capture"], row["handoff"]) != CAPTURES[gw]
        or row["arm"] != arm
        or row["revision"] != {"baseline": CONTROL, "reduced": REDUCED}[arm]
        or row["cpu"] != 4
        or not math.isfinite(row["wall"])
        or row["wall"] <= 0
    ):
        raise ValueError(f"Invalid registered receipt for {arm}, {key}")
    return row


def evaluate_pair(
    left: dict[str, Any], right: dict[str, Any], original: dict[str, Any]
) -> dict[str, Any]:
    if left["players"] != right["players"]:
        raise ValueError("The two arms started with different markets.")
    lb, rb = left["identity"], right["identity"]
    expected = [left["gameweek"] + i for i in range(left["window"])]
    for result in (lb, rb):
        if result["weeks"] and [week["gameweek"] for week in result["weeks"]] != expected:
            raise ValueError("Incomplete weekly decision in a returned plan")
    fields = original["compare_decisions"](lb, rb)
    cert = original["certificate"]
    proofs = {
        phase: [cert(t, tie=phase == "tie") for t in (left, right)] for phase in ("primary", "tie")
    }
    lt, rt = proofs["tie"]
    fields["tie_integer"] = lt["integer"] is not None and lt["integer"] == rt["integer"]
    lost = [k for k, (a, b) in proofs.items() if a["proved"] and not b["proved"]]
    candidate_pool = right.get("pool")
    if candidate_pool is None:
        if right["failure"] is None:
            raise ValueError("Missing evidence of the reduced arm's eligibility")
        applied = False
    else:
        applied = candidate_pool["applied"]
        if candidate_pool["before"] != left["players"] or (
            applied != (0 < candidate_pool["after"] < candidate_pool["before"])
        ):
            raise ValueError("Invalid reduced pool")
    return {
        **{name: left[name] for name in ("gameweek", "member", "window", "seed")},
        "full_seconds": left["wall"],
        "raw_reduced_seconds": right["wall"],
        "charged_reduced_seconds": right["wall"] if applied else left["wall"],
        "full_status": lb["status"],
        "reduced_status": rb["status"],
        "full_failure": left["failure"],
        "reduced_failure": right["failure"],
        "pool": candidate_pool,
        "fields_equal": fields,
        "proofs": proofs,
        "lost_proofs": lost,
        "weekly_hashes": [[original["digest"](w) for w in arm["weeks"]] for arm in (lb, rb)],
        "neither_proved_tie": not lt["proved"] and not rt["proved"],
        "original_tier_sums": [lb["tie_rank_sums"], rb["tie_rank_sums"]],
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    full = median(row["full_seconds"] for row in rows)
    reduced = median(row["charged_reduced_seconds"] for row in rows)
    identical = sum(all(row["fields_equal"].values()) for row in rows)
    losses = sum(bool(row["lost_proofs"]) for row in rows)
    return {
        "requests": len(rows),
        "full_median_seconds": full,
        "reduced_median_seconds": reduced,
        "same_plan": identical,
        "lost_proof_requests": losses,
        "proved": {
            phase: [sum(row["proofs"][phase][arm]["proved"] for row in rows) for arm in (0, 1)]
            for phase in ("primary", "tie")
        },
        "matches": {
            field: sum(row["fields_equal"][field] for row in rows)
            for field in rows[0]["fields_equal"]
        },
        "neither_proved_tie": sum(row["neither_proved_tie"] for row in rows),
        "eligible": sum(bool(row["pool"] and row["pool"]["eligible"]) for row in rows),
        "applied": sum(bool(row["pool"] and row["pool"]["applied"]) for row in rows),
        "abstained": sum(bool(row["pool"] and not row["pool"]["eligible"]) for row in rows),
        "missing_pool": sum(row["pool"] is None for row in rows),
        "passes": identical == len(rows) and losses == 0 and reduced <= full / 2,
    }


def report(receipts: Path, comparator: Path, first: Path) -> dict[str, Any]:
    source = comparator.read_bytes().replace(b"\r\n", b"\n")
    blob = hashlib.sha1(
        f"blob {len(source)}\0".encode() + source, usedforsecurity=False
    ).hexdigest()
    if blob != COMPARATOR_BLOB:
        raise ValueError("Supply the original comparator from #1621.")
    original = runpy.run_path(str(comparator))
    base = json.loads(first.read_bytes())
    first_keys = {
        (r["gameweek"], r["member"], r["window"], r["seed"])
        for r in base["runs"]
        if r["mode"] == "service"
    }
    if first_keys != set(product((9, 10, 12), range(1, 6), (3, 5), (0, 17, 29))):
        raise ValueError("The original 90 registered requests are required.")
    if first_keys.intersection(KEYS):
        raise ValueError("Confirmation overlaps the original reading.")
    rows = [
        evaluate_pair(
            registered_receipt(receipts, "baseline", k),
            registered_receipt(receipts, "reduced", k),
            original,
        )
        for k in KEYS
    ]
    return {
        "repository_commit": EXECUTED_ADAPTER,
        "trial_commit": REDUCED,
        "timing_producer_commit": CONTROL,
        "registration_commit": REGISTRATION,
        "first_push_utc": "2026-12-07T07:11:54Z",
        "executed_local_adapter_sha256": ADAPTER_SHA256,
        "overlap_with_first_90": 0,
        "solver": {
            "wall_ceiling_seconds": 1800,
            "deterministic_units_per_week": 20,
            "workers": 1,
            "seeds": [0, 17, 29],
            "logical_cpu": 4,
        },
        "captures": CAPTURES,
        "overall": summarize(rows),
        "windows": {n: summarize([r for r in rows if r["window"] == n]) for n in (3, 5)},
        "pairs": rows,
    }


def markdown(result: dict[str, Any]) -> str:
    overall = result["overall"]
    outcome = "passed" if overall["passes"] else "failed"
    lines = [
        "# Independent confirmation of the service window pool",
        "",
        f"The three-part gate **{outcome}** on 90 new paired requests. "
        f"{overall['same_plan']} returned identical plans. "
        f"{overall['lost_proof_requests']} requests lost a previous proof. "
        f"Neither arm proved the tie-break on {overall['neither_proved_tie']} requests.",
        "",
        f"The control and reduced arms respectively proved the primary optimum on "
        f"{overall['proved']['primary'][0]} and {overall['proved']['primary'][1]} requests "
        f"and the tie-break on {overall['proved']['tie'][0]} and {overall['proved']['tie'][1]}.",
        "",
        f"The reduced arm applied the rule on {overall['applied']} requests, found "
        f"{overall['eligible']} eligible, abstained on {overall['abstained']} and lacked "
        f"pool evidence on {overall['missing_pool']}. Each unaltered pool takes its "
        "full-arm time in the registered reading.",
        "",
        "| Window | Pairs | Full median, s | Reduced median, s | Same plan | Lost proof |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, group in [("All", overall), *result["windows"].items()]:
        lines.append(
            f"| {label} | {group['requests']} | {group['full_median_seconds']:.3f} | "
            f"{group['reduced_median_seconds']:.3f} | {group['same_plan']} | "
            f"{group['lost_proof_requests']} |"
        )
    if overall["passes"]:
        lines.extend(
            [
                "",
                "The reading admits the separate default-off service trial. The next "
                "condition is byte equality of all 180 member answers before measuring the "
                "phone worker.",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "The registered stop applies. The service retains its full pool, and "
                "the phone comparison is not reached.",
            ]
        )
    for row in result["pairs"]:
        differences = [k for k, same in row["fields_equal"].items() if not same]
        if not (differences or row["lost_proofs"]):
            continue
        primary = "/".join(str(p["status"]) for p in row["proofs"]["primary"])
        ties = "/".join(str(p["status"]) for p in row["proofs"]["tie"])
        lines.extend(
            [
                "",
                f"GW{row['gameweek']}, member {row['member']}, {row['window']} weeks, "
                f"seed {row['seed']}. Full/reduced primary statuses {primary}, tie statuses "
                f"{ties}. Differing fields: {', '.join(differences) or 'none'}. "
                f"Lost proofs: {', '.join(row['lost_proofs']) or 'none'}.",
            ]
        )
    lines.extend(
        [
            "",
            "## All requests",
            "",
            "| GW | Member | Weeks | Seed | Full, s | Reduced, s | Changed fields | Lost proofs |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for row in result["pairs"]:
        changed = ", ".join(k for k, equal in row["fields_equal"].items() if not equal)
        lines.append(
            f"| {row['gameweek']} | {row['member']} | {row['window']} | {row['seed']} | "
            f"{row['full_seconds']:.3f} | {row['charged_reduced_seconds']:.3f} | "
            f"{changed or 'none'} | {', '.join(row['lost_proofs']) or 'none'} |"
        )
    lines.extend(
        [
            "",
            "The [registration](https://github.com/MyManDev/football-squad-optimizer/pull/1624) "
            "preceded every solve. None of the first 90 request coordinates recurs here. "
            "The [machine-readable record](service_window_pool_confirmation.json) includes "
            "the two sets of weekly decision hashes, all eleven comparisons, the integer "
            "witnesses and bounds, raw times and both proof statuses.",
            "",
            "## Reproduction",
            "",
            "Use clean checkouts of the timing producer at "
            + f"`{CONTROL}` and the trial at `{REDUCED}`. "
            "Provide the six locally verified decision handoff and snapshot directories for the "
            "three registered weeks. The pinned input reader checks the snapshot manifest and "
            "decodes only the current-season and chip arrays in ordinary entry histories. "
            "The two arms run sequentially on logical CPU 4 with one solver worker. "
            "The service ceiling is 1,800 seconds with 20 deterministic units per week.",
            "",
            "```text",
            "python experiments/replay_service_window_pool_confirmation.py --lab <producer-root> "
            "--trial <trial-root> --data <local-data-root> --out <private-receipts>",
            "python experiments/service_window_pool_confirmation.py --receipts <private-receipts> "
            "--comparator <1621-root>/scripts/measure_service_window_pool_result.py "
            "--first <producer-root>/docs/research/service_window_speed_baseline.json "
            "--output-directory docs/research",
            "```",
            "",
            "The replay adapter accepts explicit directories. The local adapter that produced "
            "the receipts fixed those same directories on the measurement machine. Its exact "
            f"source is archived at `{EXECUTED_ADAPTER}`. The JSON retains its SHA-256. "
            "The comparator verifies the Git blob of the original 11 "
            "comparison and certificate routines before loading them. Re-running the second "
            "command on the retained receipts reconstructs this record.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("receipts", "comparator", "first", "output-directory"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    result = report(args.receipts, args.comparator, args.first)
    target = args.output_directory / "service_window_pool_confirmation"
    target.with_suffix(".json").write_text(
        json.dumps(result, separators=(",", ":")) + "\n", encoding="utf8"
    )
    target.with_suffix(".md").write_text(markdown(result), encoding="utf8")


if __name__ == "__main__":
    main()

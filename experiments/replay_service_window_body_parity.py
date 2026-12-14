"""Reproduce the registered full-body comparison of the plain service windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from functools import partial
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REVISION = "c4e1e9413e95a88d52e5735df876f8dec9b7bbdb"
SWITCH = "squadopt.application.advice.SERVICE_WINDOW_POOL_REDUCTION_ENABLED"
SEASON = "2026-27"
LEAGUE = 352490
FIRST = (9, 10, 12)
SECOND = (11, 13, 14)
WEEKS = sorted(FIRST + SECOND)
NAMES = ("gameweek", "member", "window", "seed")
WITNESS = ("weeks", "tie_rank_sums", "objective", "status")
ARMS = ("off", "on")
REGISTERED_WITNESSES = "5a38eb4e73cc3297f425529a491c4a292c249406125a83e32a974e68b7ebde13"
PUBLIC_DIGESTS = (
    "519f51943f05cc831fa3b5bc764c5efff562eacce79445ab891368316e2f0809",
    "c69492d435f508f9c6748027a33adf07b2aba70aa28e931937839a79fc1e0ed7",
)
CLEAN = re.compile(r"[a-f0-9]{64}")


def require(truth, explanation):
    if not truth:
        raise ValueError(explanation)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def value_digest(value):
    return digest(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    )


def case_key(week, position, window, seed):
    return f"gw{week:02d}-m{position}-w{window}-s{seed}"


def positions(week):
    return range(1, 6) if week in FIRST else range(6, 11)


def expected_cases():
    return {
        case_key(*coords): coords
        for week in WEEKS
        for coords in product([week], positions(week), (3, 5), (0, 17, 29))
    }


def arm_witness(identity):
    # Preserve the reported (floating) objective as well as every weekly decision field.
    return value_digest({field: identity[field] for field in WITNESS})


def write_document(path, value):
    from tempfile import NamedTemporaryFile

    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf-8", newline="\n", delete=False
    ) as tmp:
        json.dump(value, tmp, indent=2, allow_nan=False)
        tmp.write("\n")
    os.replace(tmp.name, path)


def read_document(path):
    return json.loads(path.read_bytes())


def prepare(args):
    """Make portable commitments without publishing private witness documents."""
    records = []
    for path, fingerprint in zip(
        (args.first_record, args.second_record), PUBLIC_DIGESTS, strict=True
    ):
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        require(
            digest(raw) == fingerprint, "Supply the original two published measurement records."
        )
        records.append(json.loads(raw))
    original, confirmation = records
    require(
        confirmation["overall"]["passes"] is True and confirmation["overlap_with_first_90"] == 0,
        "The registered independent reading must have passed before replay.",
    )
    cases = {}
    captures = {}
    for first, source, left, right in (
        (True, original, args.first_baseline, args.first_reduced),
        (False, confirmation, args.second_baseline, args.second_reduced),
    ):
        for row in source["cases" if first else "pairs"]:
            coords = tuple(row[n] for n in NAMES)
            week = coords[0]
            key = case_key(*coords)
            require(key in expected_cases() and key not in cases, "Unexpected request coordinate.")
            ref = source["captures"][str(week)]
            capture, handoff = (ref["capture"], ref["handoff"]) if first else ref
            captures[str(week)] = {"capture": capture, "handoff": handoff}
            committed = {}
            for i, (output_name, arm, root) in enumerate(
                zip(ARMS, ("baseline", "reduced"), (left, right), strict=True)
            ):
                candidate = read_document(root / f"{arm}-service-{key}.json")
                require(
                    tuple(candidate[n] for n in NAMES) == coords
                    and candidate["capture"] == capture
                    and candidate["handoff"] == handoff
                    and not candidate.get("failure"),
                    f"Input mismatch for {key}, {arm}.",
                )
                identity = candidate["identity"]
                prefix = "baseline" if i == 0 else "candidate"
                if first:
                    weekly = row[f"{prefix}_week_sha256"]
                    ranks = row[f"{prefix}_tie_rank_sums"]
                    status = row[f"{prefix}_primary"]
                else:
                    weekly = row["weekly_hashes"][i]
                    ranks = row["original_tier_sums"][i]
                    status = row["full_status" if i == 0 else "reduced_status"]
                require(
                    [value_digest(w) for w in identity["weeks"]] == weekly
                    and identity["tie_rank_sums"] == ranks
                    and identity["status"] == status,
                    f"Local witness differs from the published reading for {key}, {arm}.",
                )
                if arm == "reduced":
                    require(
                        candidate["pool"]["applied"] is row["pool"]["applied"],
                        f"Local reduction evidence differs for {key}.",
                    )
                committed[output_name] = arm_witness(identity)
            cases[key] = {"witness_sha256": committed, "reduction_applied": row["pool"]["applied"]}
    require(set(cases) == set(expected_cases()), "Expected all 180 registered pairs.")
    result = dict(
        repository_commit=REVISION,
        switch=SWITCH,
        source_record_sha256=list(PUBLIC_DIGESTS),
        captures=captures,
        cases=cases,
    )
    require(
        value_digest([captures, cases]) == REGISTERED_WITNESSES,
        "The local receipts diverge from the registered witnesses.",
    )
    write_document(args.out, result)


def read_registered(path):
    doc = read_document(path)
    require(
        doc["repository_commit"] == REVISION
        and doc["switch"] == SWITCH
        and doc["source_record_sha256"] == list(PUBLIC_DIGESTS),
        "Unexpected measurement provenance.",
    )
    require(
        set(doc["cases"]) == set(expected_cases()) and set(doc["captures"]) == set(map(str, WEEKS)),
        "Expected the registered 180 distinct requests and six captures.",
    )
    for week in WEEKS:
        ref = doc["captures"][str(week)]
        require(
            re.fullmatch(r"fpl-live-2026\d{4}T\d{6}Z-[a-f0-9]{12}", ref["capture"])
            and CLEAN.fullmatch(ref["handoff"]),
            "Invalid ordinary capture or handoff.",
        )
    for key, row in doc["cases"].items():
        require(
            set(row["witness_sha256"]) == set(ARMS)
            and all(CLEAN.fullmatch(row["witness_sha256"][a]) for a in ARMS)
            and type(row["reduction_applied"]) is bool,
            f"Invalid witness for {key}.",
        )
    doc["cases"] = {
        key: {
            "witness_sha256": row["witness_sha256"],
            "reduction_applied": row["reduction_applied"],
        }
        for key, row in doc["cases"].items()
    }
    require(
        value_digest([doc["captures"], doc["cases"]]) == REGISTERED_WITNESSES,
        "The registered capture or witness commitments changed.",
    )
    return doc


def load_service(path):
    root = path.resolve()
    git = ["git", "-C", str(root)]
    require(
        subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip() == REVISION
        and not subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=no"]),
        "Supply the clean pinned service checkout named in --help.",
    )
    os.chdir(root)
    sys.path[:0] = [str(root / "src"), str(root)]
    from scripts import measure_service_window_speed as instrument

    from squadopt.application import advice

    require(
        Path(advice.__file__).resolve().is_relative_to(root / "src")
        and Path(instrument.__file__).resolve().is_relative_to(root / "scripts"),
        "Unexpected runtime imports.",
    )
    return instrument


def load_context(instrument, data, week, capture, members):
    from squadopt.contracts.injuries import OFFICIAL_INJURY_SOURCE_ENABLED
    from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
    from squadopt.data.snapshots import CapturedSnapshot
    from squadopt.platform import capture_context
    from squadopt.platform.backend_runtime import configuration_fingerprint

    require(not OFFICIAL_INJURY_SOURCE_ENABLED, "Unexpected external input enabled.")
    archive = instrument._Captures(data)
    meta = archive.metadata(capture)
    fixed = {"bootstrap-static.json", "fixtures.json", *(f"entry-{m}.json" for m in members)}
    prefixes = tuple(f"entry-{m}-" for m in members)
    payloads = {}
    for name, checksum in meta.checksums.items():
        if (
            name not in fixed
            and not name.startswith(prefixes)
            and not re.fullmatch(r"event-gw\d+-live\.json", name)
        ):
            continue
        if name.endswith("-history.json"):
            # The timing producer streams the checksum and only decodes current and chips.
            payloads[name] = instrument._season_history(
                data / "snapshots" / capture / "payloads" / name, checksum
            )
        else:
            payloads[name] = archive.payload(capture, name)
    observed = CapturedSnapshot(meta, payloads)
    with patch.object(capture_context, "read_snapshot", return_value=observed):
        identity = capture_context.load_capture_identity(
            snapshot_root=data / "snapshots",
            snapshot_id=capture,
            handoff_root=data / "handoffs",
            advice_contract_version=LEAGUE_VIEW_CONTRACT_VERSION,
            repository_commit=REVISION,
            configuration_fingerprint=configuration_fingerprint(),
            season=SEASON,
        )
    require(
        identity.context.gameweek == week and identity.context.capture_snapshot_id == capture,
        "Materialized context does not match the registered capture.",
    )
    return capture_context.load_capture_context(identity)


def worker_arm(instrument, context, member, window, seed, enabled, expected):
    from squadopt.application import advice
    from squadopt.optimization import OptimizationConfig
    from squadopt.platform.advice_cache import advice_cache_key
    from squadopt.platform.advice_job_spec import AdviceJobSpec
    from squadopt.platform.advice_worker import build_advice_compute
    from squadopt.platform.jobs_contract import AdviceJob

    spec = AdviceJobSpec(
        league_id=LEAGUE,
        entry_id=member,
        strategy="saf-puan",
        window=window,
        context=context.context,
    )
    key = advice_cache_key(
        **asdict(context.context),
        league_id=LEAGUE,
        entry_id=member,
        strategy=spec.strategy,
        window=window,
    )
    stamp = context.inputs.captured_at_utc
    job = AdviceJob(
        job_id=f"advice-{key[:16]}-1",
        status="running",
        cache_key=key,
        request_fingerprint=key,
        attempt=1,
        created_at_utc=stamp,
        updated_at_utc=stamp,
    )
    contexts = SimpleNamespace(capture=lambda ctx: context if ctx == context.context else None)
    store = SimpleNamespace(get=lambda address: spec if address == key else None)
    compute = build_advice_compute(contexts, store)
    original = advice.solve_window_plan
    switch = advice.SERVICE_WINDOW_POOL_REDUCTION_ENABLED
    require(isinstance(switch, bool), "Service switch missing.")
    checked = []

    def observe(picks, inputs, rules, horizon, **options):
        plan = original(picks, inputs, rules, horizon, **options)
        if options["window"] == window:
            witness = instrument.identity(plan, horizon, SimpleNamespace(calls=[]))
            arm = "on" if enabled else "off"
            issues = []
            if arm_witness(witness) != expected["witness_sha256"][arm]:
                issues.append("measured_plan")
            if (plan.diagnostics.get("pool_reduction_applied") is True) != (
                enabled and expected["reduction_applied"]
            ):
                issues.append("reduction_applied")
            checked.append(issues)
        return plan

    with (
        patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", enabled),
        patch.object(
            advice, "OptimizationConfig", partial(OptimizationConfig, deterministic_seed=seed)
        ),
        patch.object(advice, "solve_window_plan", observe),
    ):
        raw = compute(job)
    require(isinstance(raw, bytes) and raw, "Worker returned no serialized advice body.")
    return raw, checked


def receipt(key, left, right):
    a, b = left[0], right[0]
    return dict(
        key=key,
        revision=REVISION,
        switch=SWITCH,
        bytes_equal=a == b,
        sizes=[len(a), len(b)],
        sha256=[digest(a), digest(b)],
        witness_differences=[left[1], right[1]],
    )


def verify_receipt(row, key):
    require(
        row["revision"] == REVISION and row["switch"] == SWITCH and row["key"] == key,
        f"Unexpected receipt identity for {key}.",
    )
    sha, sizes, observed = row["sha256"], row["sizes"], row["witness_differences"]
    require(
        len(sha) == len(sizes) == len(observed) == 2
        and all(CLEAN.fullmatch(v) for v in sha)
        and all(type(n) is int and n > 0 for n in sizes),
        f"Malformed body pair for {key}.",
    )
    require(
        row["bytes_equal"] is (sha[0] == sha[1] and sizes[0] == sizes[1]),
        f"Inconsistent equality flag for {key}.",
    )
    require(
        all(
            isinstance(arm, list) and all(isinstance(observation, list) for observation in arm)
            for arm in observed
        ),
        f"Missing witness observations for {key}.",
    )
    return {
        name: dict(bytes=sizes[i], sha256=sha[i], witness_matches=observed[i] == [[]])
        for i, name in enumerate(ARMS)
    }


def replay(args):
    import psutil

    data, output = args.data.resolve(), args.receipts.resolve()
    registered = read_registered(args.registered)
    instrument = load_service(args.service_root)
    psutil.Process().cpu_affinity([args.cpu])
    require(psutil.Process().cpu_affinity() == [args.cpu], "Could not bind single CPU.")
    reference = registered["captures"][str(args.week)]
    capture = reference["capture"]
    members = sorted(instrument.captured_members(data, capture))
    require(len(members) == 15, "Ordinary registered league must contain 15 members.")
    selected = [members[i - 1] for i in positions(args.week)]
    context = load_context(instrument, data, args.week, capture, selected)
    require(
        context.context.projection_handoff_fingerprint == reference["handoff"],
        "Handoff fingerprint differs.",
    )
    for key, (week, position, window, seed) in expected_cases().items():
        if week != args.week:
            continue
        path = output / f"{key}.json"
        if path.exists():
            verify_receipt(read_document(path), key)
            continue
        witness = registered["cases"][key]
        arms = [
            worker_arm(instrument, context, members[position - 1], window, seed, on, witness)
            for on in (False, True)
        ]
        row = receipt(key, *arms)
        verify_receipt(row, key)
        write_document(path, row)
        print(key, "identical" if row["bytes_equal"] else "different", flush=True)


def assemble(args):
    registered = read_registered(args.registered)
    keys = expected_cases()
    files = list(args.receipts.glob("*.json"))
    require(
        {p.stem for p in files} == set(keys),
        "Assembly requires exactly 180 unique registered receipt filenames.",
    )
    published = {}
    identical = verified = 0
    for key in keys:
        row = read_document(args.receipts / f"{key}.json")
        arms = verify_receipt(row, key)
        verified += all(a["witness_matches"] for a in arms.values())
        identical += row["bytes_equal"]
        published[key] = {
            **registered["cases"][key],
            "off": arms["off"],
            "on": arms["on"],
            "bytes_equal": row["bytes_equal"],
        }
    passed = identical == verified == len(keys)
    result = dict(
        repository_commit=REVISION,
        switch=SWITCH,
        source_record_sha256=list(PUBLIC_DIGESTS),
        captures=registered["captures"],
        assembled_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
        serializer="squadopt.platform.advice_worker.build_advice_compute returned bytes",
        matched_complete_bodies=identical,
        matched_registered_witness_pairs=verified,
        checked_pairs=len(keys),
        passed=passed,
        cases=published,
    )
    write_document(args.out, result)
    print(
        f"Pairs {len(keys)}, byte-identical {identical}, witness matches {verified}, pass={passed}."
    )
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(
        description=__doc__ + " No member or player identifiers are written."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser(
        "prepare",
        help="Derive witness hashes from both public readings and four local receipt directories.",
    )
    for name in (
        "first-record",
        "second-record",
        "first-baseline",
        "first-reduced",
        "second-baseline",
        "second-reduced",
        "out",
    ):
        prep.add_argument("--" + name, type=Path, required=True)
    run = commands.add_parser(
        "replay",
        help="Compute all 30 full, unmodified worker bodies per arm for one registered week.",
    )
    run.add_argument(
        "--service-root", type=Path, required=True, help=f"Clean service checkout at {REVISION}."
    )
    run.add_argument(
        "--registered",
        type=Path,
        required=True,
        help="Prepared witness file or the published 180-row parity manifest.",
    )
    run.add_argument(
        "--data",
        type=Path,
        required=True,
        help="Local data directory containing ordinary snapshots and handoffs.",
    )
    run.add_argument("--week", type=int, choices=WEEKS, required=True)
    run.add_argument(
        "--cpu",
        type=int,
        required=True,
        help="One logical CPU number for the solver and its child.",
    )
    run.add_argument(
        "--receipts",
        type=Path,
        required=True,
        help="Per-case outputs. Use an empty directory for an independent replay.",
    )
    gather = commands.add_parser(
        "assemble",
        help="Verify all 180 receipts and write a shareable manifest.",
    )
    gather.add_argument("--registered", type=Path, required=True)
    gather.add_argument("--receipts", type=Path, required=True)
    gather.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Write the public manifest. A failed reading exits with status 1.",
    )
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args)
    elif args.command == "replay":
        try:
            replay(args)
        except Exception as error:
            # Captured input and solver exceptions can contain private identifiers.
            raise SystemExit(f"Replay failed for GW{args.week} ({type(error).__name__}).") from None
    else:
        return assemble(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

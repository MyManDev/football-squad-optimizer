"""Repeat the registered solves using isolated checkouts of both measured revisions."""

import argparse
import json
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

PINS = {
    "baseline": "4f79912e29e1b1f359054f71b32ccc67bffe0a6f",
    "reduced": "b65fefa362df9c9b2eb53d342ec24026c997d4be",
}
CASES = {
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


def run(arm, gw, lab, trial, data, out):
    import psutil
    from scripts import measure_service_window_speed as instrument

    from squadopt.application import advice

    path = trial if arm == "reduced" else lab
    if not Path(advice.__file__).resolve().is_relative_to(path / "src"):
        raise RuntimeError("The service was loaded from the wrong checkout.")
    if not Path(instrument.__file__).resolve().is_relative_to(lab):
        raise RuntimeError("The timing producer must come from the original baseline.")
    if (advice.WINDOW_WALL_CEILING_SECONDS, advice.WINDOW_DETERMINISTIC_UNITS_PER_WEEK) != (
        1800,
        20,
    ):
        raise RuntimeError("The service budget differs from the baseline.")
    for folder, name in [(lab, "baseline"), (path, arm)]:
        revision = subprocess.check_output(
            ["git", "-C", folder, "rev-parse", "HEAD"], text=True
        ).strip()
        if revision != PINS[name] or subprocess.check_output(
            ["git", "-C", folder, "status", "--porcelain"]
        ):
            raise RuntimeError("source differs from its pin")
    proc = psutil.Process()
    proc.cpu_affinity([4])
    if proc.cpu_affinity() != [4]:
        raise RuntimeError("The service must be bound to logical CPU 4.")
    capture, registered_fingerprint = CASES[gw]
    member_ids = sorted(instrument.captured_members(data, capture))
    if len(member_ids) != 15:
        raise ValueError("The captured standings no longer match the registered population.")
    with (
        patch.object(instrument, "CAPTURES", {gw: capture}),
        patch.object(instrument, "captured_members", return_value=member_ids[5:10]),
    ):
        inputs, rules, picks, horizons, fingerprint = instrument.inputs_for(data, gw)
    if (
        fingerprint != registered_fingerprint
        or [item.entry_id for item in picks] != member_ids[5:10]
        or set(horizons) != {3, 5}
    ):
        raise ValueError("The handoff, picks or windows differ from the registered sample.")
    output = out / arm
    output.mkdir(exist_ok=True, parents=True)
    for seed in (0, 17, 29):
        for ordinal, squad in enumerate(picks, 6):
            for window, horizon in horizons.items():
                key = f"{arm}-service-gw{gw:02d}-m{ordinal}-w{window}-s{seed}"
                receipt = output / f"{key}.json"
                fixed = dict(
                    capture=capture,
                    handoff=fingerprint,
                    gameweek=gw,
                    member=ordinal,
                    window=window,
                    seed=seed,
                    arm=arm,
                    revision=PINS[arm],
                    cpu=4,
                )
                if receipt.exists():
                    previous = json.loads(receipt.read_bytes())
                    if any(previous.get(k) != v for k, v in fixed.items()):
                        raise RuntimeError("incompatible receipt")
                    continue
                trace = instrument.Trace()
                players = len(horizon.table) // window
                gate = advice.service_window_pool_trial() if arm == "reduced" else nullcontext()
                with trace.measure(seed, True), gate:
                    started = perf_counter()
                    failure = None
                    try:
                        plan = advice.solve_window_plan(
                            squad, inputs, rules, horizon, window=window
                        )
                    except Exception as exc:
                        failure = type(exc).__name__
                    elapsed = perf_counter() - started
                row = dict(
                    fixed,
                    wall=elapsed,
                    model_build=trace.build,
                    players=players,
                    cp=trace.calls,
                    native=trace.native,
                    failure=failure,
                )
                if failure is None:
                    row.update(
                        backend=plan.diagnostics.get("solver_backend"),
                        native_window=plan.diagnostics.get("native_window"),
                        identity=instrument.identity(plan, horizon, trace),
                    )
                    if arm == "reduced":
                        row["pool"] = instrument.reduction_evidence(plan, players)
                        row["pool"]["seconds"] = plan.diagnostics["pool_reduction_seconds"]
                else:
                    row.update(
                        backend=None,
                        native_window=None,
                        identity=dict(
                            status="NO_PLAN",
                            objective=None,
                            objective_integer=None,
                            tie_rank_sums=None,
                            tiebreak_completed=False,
                            tiebreak_status=None,
                            weeks=[],
                        ),
                    )
                stage = receipt.with_suffix(".tmp")
                stage.write_text(
                    json.dumps(row, sort_keys=True, allow_nan=False) + "\n", encoding="utf8"
                )
                os.replace(stage, receipt)
                print(key, f"{elapsed:.2f}", failure or row["identity"]["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=PINS)
    parser.add_argument("--gw", type=int, choices=CASES)
    for name in ("lab", "trial", "data", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    opts = parser.parse_args()
    lab, trial, data, out = (getattr(opts, n).resolve() for n in ("lab", "trial", "data", "out"))
    if opts.arm:
        run(opts.arm, opts.gw, lab, trial, data, out)
    else:
        # Each child loads its own revision. Run both arms sequentially on each capture.
        for gw in CASES:
            for arm, tree in [("baseline", lab), ("reduced", trial)]:
                env = os.environ.copy()
                env.update(
                    PYTHONPATH=os.pathsep.join(map(str, [tree / "src", lab, tree])),
                    OMP_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    NUMEXPR_NUM_THREADS="1",
                    PYTHONUTF8="1",
                )
                subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--lab",
                        str(lab),
                        "--trial",
                        str(trial),
                        "--data",
                        str(data),
                        "--out",
                        str(out),
                        "--arm",
                        arm,
                        "--gw",
                        str(gw),
                    ],
                    cwd=tree,
                    env=env,
                    check=True,
                )

"""Run the two pinned arms on the independent, registered member sample."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / ".codex-tmp"
LAB = TMP / "worktrees/brief13-speed"
TRIAL = TMP / "worktrees/brief13-pool-trial"
OUT = TMP / "brief13a-confirm"
PINS = {
    "baseline": "4f79912e29e1b1f359054f71b32ccc67bffe0a6f",
    "reduced": "b65fefa362df9c9b2eb53d342ec24026c997d4be",
}
CASES = {
    11: ("fpl-live-20261121T030214Z-3d3cac1a09b8", "97cc7ccad1c649a380fc1164a1f90c6cfa82f299f6cb337d40ed77f6aad05bd9"),
    13: ("fpl-live-20261201T020056Z-abde764d066b", "9008b2b064b2c290951fad7ba21506e413a6727701c32d9487926534a4ce6ef1"),
    14: ("fpl-live-20261205T030227Z-750d418e1ffd", "94dc5a7124a16e05b6b215b8d2602bea41f786528dc92e17dc7258ffb12c73fd"),
}

def run(arm, gw):
    import psutil
    path = TRIAL if arm == "reduced" else LAB
    from scripts import measure_service_window_speed as p
    from squadopt.application import advice
    if not Path(advice.__file__).resolve().is_relative_to(path / "src"):
        raise RuntimeError("wrong service")
    if not Path(p.__file__).resolve().is_relative_to(LAB):
        raise RuntimeError("wrong instrument")
    for folder, name in [(LAB, "baseline"), (path, arm)]:
        revision = subprocess.check_output(["git", "-C", folder, "rev-parse", "HEAD"], text=True).strip()
        if revision != PINS[name] or subprocess.check_output(["git","-C",folder,"status","--porcelain"]):
            raise RuntimeError("source differs from its pin")
    proc = psutil.Process()
    proc.cpu_affinity([4])
    assert proc.cpu_affinity() == [4]
    capture, fp = CASES[gw]
    p.CAPTURES = {gw: capture}
    data = ROOT / "data"
    member_ids = sorted(p.captured_members(data, capture))
    assert len(member_ids) == 15
    with patch.object(p, "captured_members", return_value=member_ids[5:10]):
        inputs, rules, picks, horizons, fingerprint = p.inputs_for(data, gw)
    assert fp == fingerprint
    assert [item.entry_id for item in picks] == member_ids[5:10]
    assert set(horizons) == {3,5}
    output = OUT / arm
    output.mkdir(exist_ok=True, parents=True)
    for seed in (0,17,29):
        for ordinal, squad in enumerate(picks, 6):
            for window, horizon in horizons.items():
                key = f"{arm}-service-gw{gw:02d}-m{ordinal}-w{window}-s{seed}"
                receipt = output / f"{key}.json"
                fixed = dict(capture=capture, handoff=fp, gameweek=gw, member=ordinal,
                             window=window, seed=seed, arm=arm, revision=PINS[arm], cpu=4)
                if receipt.exists():
                    previous = json.loads(receipt.read_bytes())
                    if any(previous.get(k) != v for k,v in fixed.items()):
                        raise RuntimeError("incompatible receipt")
                    continue
                trace = p.Trace()
                players = len(horizon.table) // window
                gate = advice.service_window_pool_trial() if arm == "reduced" else nullcontext()
                with trace.measure(seed, True), gate:
                    started = perf_counter()
                    failure = None
                    try:
                        plan = advice.solve_window_plan(squad, inputs, rules, horizon, window=window)
                    except Exception as exc:
                        failure = type(exc).__name__
                    elapsed = perf_counter() - started
                row = dict(fixed, wall=elapsed, model_build=trace.build, players=players, cp=trace.calls,
                           native=trace.native, failure=failure)
                if failure is None:
                    row.update(backend=plan.diagnostics.get("solver_backend"),
                               native_window=plan.diagnostics.get("native_window"),
                               identity=p.identity(plan, horizon, trace))
                    if arm == "reduced":
                        row["pool"] = p.reduction_evidence(plan, players)
                        row["pool"]["seconds"] = plan.diagnostics["pool_reduction_seconds"]
                else:
                    row.update(backend=None, native_window=None, identity=dict(status="NO_PLAN",
                               objective=None, objective_integer=None, tie_rank_sums=None,
                               tiebreak_completed=False, tiebreak_status=None, weeks=[]))
                stage = receipt.with_suffix(".tmp")
                stage.write_text(json.dumps(row, sort_keys=True, allow_nan=False)+"\n", encoding="utf8")
                os.replace(stage, receipt)
                print(key, f"{elapsed:.2f}", failure or row["identity"]["status"], flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=PINS)
    parser.add_argument("--gw", type=int, choices=CASES)
    opts = parser.parse_args()
    if opts.arm:
        run(opts.arm, opts.gw)
    else:
        # Each child loads its own revision. Run both arms sequentially on each capture.
        for gw in CASES:
            for arm, tree in [("baseline", LAB), ("reduced", TRIAL)]:
                env = os.environ.copy()
                env.update(PYTHONPATH=os.pathsep.join(map(str,[tree/"src",LAB,tree])),
                           OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                           NUMEXPR_NUM_THREADS="1", PYTHONUTF8="1")
                subprocess.run([sys.executable, __file__, "--arm", arm, "--gw", str(gw)],
                               cwd=tree, env=env, check=True)

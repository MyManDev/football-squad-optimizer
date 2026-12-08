"""Synthetic checks for the witness and full-body gates. No capture is opened."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from experiments import replay_service_window_body_parity as m

RECORD = Path(__file__).resolve().parents[2] / "docs/research/service_window_body_parity.json"


def raw(timing, proof):
    return json.dumps(
        {"payload": {"points": 48, "native_window": {"seconds": timing}, "proof": proof}}
    ).encode()


def example(key):
    a = raw(1.0, True)
    return m.receipt(key, (a, [[]]), (a, [[]]))


def test_grid():
    keys = m.expected_cases()
    assert len(keys) == 180
    assert all(len([k for k in keys.values() if k[0] == w]) == 30 for w in m.WEEKS)
    assert set(m.positions(12)) == {1, 2, 3, 4, 5}
    assert set(m.positions(13)) == {6, 7, 8, 9, 10}


@pytest.mark.parametrize("second", [raw(2.0, True), raw(1.0, False), raw(1.0, True) + b" "])
def test_full_bytes(second):
    first = raw(1.0, True)
    row = m.receipt("gw12-m1-w5-s17", (first, [[]]), (second, [[]]))
    assert row["bytes_equal"] is False
    assert m.verify_receipt(row, row["key"])["off"]["sha256"] != row["sha256"][1]


@pytest.mark.parametrize(
    "which", ["bytes_equal", "size", "key", "switch", "revision", "witness", "sha"]
)
def test_broken_receipt(which):
    key = "gw12-m1-w5-s17"
    r = example(key)
    if which == "bytes_equal":
        r["bytes_equal"] = False
    if which == "size":
        r["sizes"][1] = 0
    if which == "sha":
        r["sha256"][0] = "x" * 64
    if which == "key":
        r["key"] = "other"
    if which == "switch":
        r["switch"] = "another"
    if which == "revision":
        r["revision"] = "e" * 40
    if which == "witness":
        r["witness_differences"] = None, None
    with pytest.raises(ValueError):
        m.verify_receipt(r, key)


def test_whole_manifest(tmp_path):
    input_dir = tmp_path / "receipts"
    params = SimpleNamespace(registered=RECORD, receipts=input_dir, out=tmp_path / "manifest.json")
    reg = m.read_registered(params.registered)
    for key in m.expected_cases():
        r = example(key)
        r["private_member_field"] = "never-publish-this"
        m.write_document(input_dir / f"{key}.json", r)
    assert m.assemble(params) == 0
    body = params.out.read_bytes()
    assert b"never-publish-this" not in body
    output = json.loads(body)
    assert (
        output["matched_complete_bodies"] == 180
        and output["matched_registered_witness_pairs"] == 180
    )
    assert m.read_registered(params.out)["cases"] == reg["cases"]
    full = m.read_document(params.out)
    key = next(iter(full["cases"]))
    full["cases"][key]["witness_sha256"]["off"] = "e" * 64
    m.write_document(params.out, full)
    with pytest.raises(ValueError):
        m.read_registered(params.out)
    path = input_dir / f"{key}.json"
    orig = m.read_document(path)
    orig["witness_differences"] = [[], [[]]]
    m.write_document(path, orig)
    assert m.assemble(params) == 1
    assert m.read_document(params.out)["matched_registered_witness_pairs"] == 179
    path.unlink()
    with pytest.raises(ValueError, match="180"):
        m.assemble(params)


def test_worker_arm_preserves_serializer_bytes_and_the_target_seed(monkeypatch):
    # Synthetic callback checks the adapter only. The 180-case run uses the real callback.
    from squadopt.application import advice
    from squadopt.platform import advice_worker
    from squadopt.platform.advice_read import AdviceRequestContext

    ctx = AdviceRequestContext(
        "synthetic-contract", "synthetic-capture", "2026-27", 12, "f" * 64, m.REVISION, "c" * 64
    )
    held = SimpleNamespace(
        context=ctx, inputs=SimpleNamespace(captured_at_utc="2026-11-27T12:00:00Z")
    )
    expected_identity = {
        "weeks": [{"xi": [1, 2]}],
        "tie_rank_sums": [3, 4],
        "objective": 48.123,
        "status": "OPTIMAL",
    }
    target = m.arm_witness(expected_identity)
    expected = {"witness_sha256": {"off": target, "on": target}, "reduction_applied": True}
    synthetic_instrument = SimpleNamespace(identity=lambda *_: expected_identity)

    def solve(*args, **kwargs):
        assert advice.OptimizationConfig().deterministic_seed == 17
        return SimpleNamespace(
            diagnostics={"pool_reduction_applied": advice.SERVICE_WINDOW_POOL_REDUCTION_ENABLED}
        )

    def factory(read, specs):
        def run(job):
            spec = specs.get(job.cache_key)
            assert spec.entry_id == 123 and spec.window == 3 and read.capture(spec.context) is held
            advice.solve_window_plan(None, None, None, None, window=3)
            return (
                b' { "payload": {"points": 48,"timing":3.11,"proof":true}}\n'
                if advice.SERVICE_WINDOW_POOL_REDUCTION_ENABLED
                else b' { "payload": {"points": 48,"timing":3.12,"proof":true}}\n'
            )

        return run

    monkeypatch.setattr(advice, "solve_window_plan", solve)
    monkeypatch.setattr(advice_worker, "build_advice_compute", factory)
    left, right = (
        m.worker_arm(synthetic_instrument, held, 123, 3, 17, enabled, expected)
        for enabled in (False, True)
    )
    assert left[0].endswith(b'3.12,"proof":true}}\n') and right[0].endswith(
        b'3.11,"proof":true}}\n'
    )
    assert left[1] == right[1] == [[]]
    assert m.receipt("gw12-m1-w3-s17", left, right)["bytes_equal"] is False
    assert advice.SERVICE_WINDOW_POOL_REDUCTION_ENABLED is False

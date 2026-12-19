"""The worker: a claimed job becomes a real answer, or a stated refusal.

The end-to-end test here runs the actual ``advise_entry`` against a real capture and a real
projection handoff, through the real queue and the real cache. It is not a measurement and
it fits no scientific claim; it is the check that the parts compose into the thing a member
presses a button for.
"""

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import tests.unit.test_backend_runtime as deployment_module
import tests.unit.test_live_transfers as world_module
import tests.unit.test_source_fpl_live as payload_module
import tests.unit.test_top100_weight as top100_tests
from fastapi.testclient import TestClient
from tests.fixtures.backend_app import app_for_capture, confirmed_request
from tests.unit.test_projection_horizon_builder import _calendar

import squadopt.application.top100_weight as switches_module_top100
import squadopt.platform.advice_switches as switches_module
import squadopt.platform.advice_worker as worker_module
from squadopt.application.advice import (
    COMPUTED_MODE,
    COMPUTED_WINDOW,
    WINDOW_TRANSFER_CAP_LIMIT,
    AdviseEntryRequest,
    EntryError,
    advise_entry,
    advise_with_top100,
)
from squadopt.application.advice_menu import ManagersWordNotSolved, MenuRequest
from squadopt.application.manager_words import MANAGERS_WORD_RULE_VERSION
from squadopt.application.player_names import GameName
from squadopt.application.weekly_plan import rotation_artifact
from squadopt.contracts.preferences import DecisionPreferences
from squadopt.data.snapshots import write_snapshot
from squadopt.platform.advice_cache import FileAdviceCache
from squadopt.platform.advice_job_spec import (
    AdviceJobSpec,
    AdviceJobSpecConflictError,
    FileAdviceJobSpecStore,
)
from squadopt.platform.advice_observability import (
    WORKER_COUNTER_FAMILIES,
    AdviceLog,
    AdviceMetrics,
)
from squadopt.platform.advice_queue import (
    AdviceComputeRefused,
    FileJobQueue,
    run_advice_worker_once,
)
from squadopt.platform.advice_read import AdviceRequestContext, advice_context_identity
from squadopt.platform.advice_worker import build_advice_compute, run_advice_worker
from squadopt.platform.backend_runtime import BackendConfig, build_backend
from squadopt.platform.jobs_contract import AdviceJob
from squadopt.platform.queue_contracts import AdviceLeaseLostError, QueueLockTimeout

SEASON = deployment_module.SEASON
LEAGUE_ID = deployment_module.LEAGUE_ID
ENTRY_ID = deployment_module.ENTRY_ID
RIVAL_ID = ENTRY_ID + 1
BOOTSTRAP_PAYLOAD = world_module.BOOTSTRAP_PAYLOAD
FIXTURES_PAYLOAD = world_module.FIXTURES_PAYLOAD

# A legal fifteen out of the world's roster: 2/5/5/3, at most three per club, inside the
# budget. Element ids are code - 1000, which is the translation the capture provider owns.
STARTING_ELEVEN = (1001, 1004, 1006, 1008, 1009, 1013, 1014, 1016, 1017, 1020, 1023)
BENCH = (1003, 1011, 1019, 1024)  # in the substitution order the platform walks
SQUAD_CODES = STARTING_ELEVEN + BENCH


def _entry_payloads(entry_id: int, gameweek: int) -> dict[str, bytes]:
    elements = [code - 1000 for code in SQUAD_CODES]
    return {
        f"entry-{entry_id}-picks-gw{gameweek:02d}.json": payload_module._picks_payload(
            squad=elements
        ),
        f"entry-{entry_id}-history.json": payload_module._history_payload(),
    }


def _capture_with_entries(
    snapshot_root: Path,
    entries: tuple[int, ...] = (ENTRY_ID,),
    *,
    last_gameweek: int = 3,
    blank_decision_week: int | None = None,
) -> str:
    gw1_finished = [dict(world_module.EVENTS[0], finished=True), *world_module.EVENTS[1:]]
    for gameweek in range(4, last_gameweek + 1):
        deadline = datetime(2026, 9, 19, 14, tzinfo=UTC) + timedelta(weeks=gameweek - 4)
        gw1_finished.append(
            dict(world_module.EVENTS[-1], id=gameweek, deadline_time=deadline.isoformat())
        )
    written = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=world_module.GW2_CAPTURED_AT,
        payloads={
            BOOTSTRAP_PAYLOAD: world_module._bootstrap(
                events=gw1_finished, elements=world_module._elements(event_points=2)
            ),
            FIXTURES_PAYLOAD: _calendar(
                gameweeks=tuple(
                    event["id"] for event in gw1_finished if event["id"] != blank_decision_week
                )
            ),
            **{name: raw for entry in entries for name, raw in _entry_payloads(entry, 1).items()},
        },
    )
    return written.snapshot_id


@pytest.fixture(name="running")
def _running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A deployment whose capture actually holds the member's squad."""

    return _deployment(tmp_path, monkeypatch)


@pytest.fixture
def confirmed_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return _deployment(tmp_path, monkeypatch, llmopt_vnext=True)


def _deployment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entries: tuple[int, ...] = (ENTRY_ID,),
    *,
    last_gameweek: int = 3,
    blank_decision_week: int | None = None,
    **configured: Any,
) -> dict[str, Any]:
    monkeypatch.setenv("SQUADOPT_REPOSITORY_COMMIT", "c" * 40)
    snapshot_root = tmp_path / "snapshots"
    handoff_root = tmp_path / "handoffs"
    site_root = tmp_path / "site"
    snapshot_id = _capture_with_entries(
        snapshot_root,
        entries,
        last_gameweek=last_gameweek,
        blank_decision_week=blank_decision_week,
    )
    deployment_module._handoff(handoff_root, snapshot_id)
    deployment_module._publish_members(site_root, RIVAL_ID)
    store_root = tmp_path / "store"
    store_root.mkdir()
    backend = build_backend(
        BackendConfig(
            store_root=store_root,
            site_data_root=site_root,
            snapshot_root=snapshot_root,
            handoff_root=handoff_root,
            **configured,
        )
    )
    return {
        "backend": backend,
        "snapshot_id": snapshot_id,
        "snapshot_root": snapshot_root,
        "handoff_root": handoff_root,
    }


def _context(snapshot_id: str = "fpl-live-20260826T083133Z-d45f1bea8b68") -> AdviceRequestContext:
    return AdviceRequestContext(
        advice_contract_version="provisional_league_ui_v1",
        capture_snapshot_id=snapshot_id,
        season=SEASON,
        gameweek=2,
        projection_handoff_fingerprint="f" * 64,
        repository_commit="a" * 40,
        configuration_fingerprint="d" * 64,
    )


def _spec(**overrides: Any) -> AdviceJobSpec:
    fields: dict[str, Any] = {
        "league_id": LEAGUE_ID,
        "entry_id": ENTRY_ID,
        "strategy": COMPUTED_MODE,
        "window": COMPUTED_WINDOW,
        "context": _context(),
    }
    fields.update(overrides)
    return AdviceJobSpec(**fields)


def _now_stamp() -> str:
    """The contract's timestamp shape at the current instant.

    A fixed literal would sit before the job the api just created, and the record
    refuses a transition that moves time backwards.
    """

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _job(cache_key: str, *, attempt: int = 1) -> AdviceJob:
    return AdviceJob(
        job_id="advice-0123456789abcdef-1",
        status="running",
        request_fingerprint="1" * 64,
        cache_key=cache_key,
        created_at_utc="2026-09-01T10:00:00Z",
        updated_at_utc="2026-09-01T10:00:00Z",
        attempt=attempt,
    )


def _stop_after(rounds: int) -> Callable[[], bool]:
    """A stop predicate that always terminates.

    A predicate that never stops, paired with ``max_jobs``, looks equivalent and is not: if a
    claim ever comes back empty the loop waits and asks again forever, which turns a flake
    into a hung CI job rather than a failing one.
    """

    remaining = [rounds]

    def stop() -> bool:
        remaining[0] -= 1
        return remaining[0] < 0

    return stop


@pytest.mark.parametrize("fails", [False, True])
def test_workers_warm_before_claiming_and_again_when_the_identity_changes(
    running: dict[str, Any], monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    backend = running["backend"]
    loaded: list[str] = []
    events: list[tuple[str, dict[str, object]]] = []
    capture = backend.contexts.capture
    claim = backend.queue.claim
    rounds = 0

    def warm(context):
        loaded.append(context.projection_handoff_fingerprint)
        if fails:
            raise OSError("synthetic unreadable capture")
        return capture(context)

    def checked_claim(**kwargs):
        nonlocal rounds
        assert len(loaded) == (1 if rounds < 2 else 2)
        rounds += 1
        if rounds == 2:
            deployment_module._handoff(
                running["handoff_root"], running["snapshot_id"], expected_points=4.0
            )
        return claim(**kwargs)

    monkeypatch.setattr(backend.contexts, "capture", warm)
    monkeypatch.setattr(backend.queue, "claim", checked_claim)
    monkeypatch.setattr(
        backend.log, "event", lambda event, **fields: events.append((event, fields))
    )
    assert (
        run_advice_worker(
            backend.queue,
            backend.cache,
            lambda job: b"unused",
            contexts=backend.contexts,
            log=backend.log,
            should_stop=_stop_after(3),
            idle_seconds=0,
        )
        == 0
    )
    assert rounds == 3 and len(set(loaded)) == 2
    reported = [
        fields
        for event, fields in events
        if event == ("advice_worker_warm_failed" if fails else "advice_worker_warmed")
    ]
    assert len(reported) == 2
    assert all(fields["snapshot_id"] == running["snapshot_id"] for fields in reported)
    if not fails:
        assert all(
            isinstance(fields["seconds"], float) and fields["seconds"] >= 0 for fields in reported
        )
        assert all(fields["seconds"] == round(fields["seconds"], 3) for fields in reported)


def test_a_locked_capture_directory_does_not_stop_worker_claims(running, monkeypatch):
    backend = running["backend"]
    claims, events = [], []

    def unavailable():
        raise PermissionError("synthetic locked capture directory")

    monkeypatch.setattr(backend.contexts, "current", unavailable)
    monkeypatch.setattr(backend.queue, "claim", lambda **kwargs: claims.append(True))
    monkeypatch.setattr(
        backend.log, "event", lambda event, **fields: events.append((event, fields))
    )
    assert (
        run_advice_worker(
            backend.queue,
            backend.cache,
            lambda job: b"unused",
            contexts=backend.contexts,
            log=backend.log,
            should_stop=_stop_after(1),
            idle_seconds=0,
        )
        == 0
    )
    assert claims == [True]
    assert events == [
        (
            "advice_worker_warm_failed",
            {
                "reason": "synthetic locked capture directory",
                "snapshot_id": None,
            },
        )
    ]


@pytest.mark.parametrize(
    "error_code", [None, "ADVICE_FAILED", "CONTEXT_UNAVAILABLE", "DETERMINISM_DEFECT"]
)
def test_terminal_timestamp_is_read_after_computation(
    tmp_path: Path, error_code: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    cache = FileAdviceCache(tmp_path / "cache")
    queued = replace(_job("a" * 64), status="queued")
    queue.submit(queued)
    original = b'{"answer":"original"}'
    answer = b'{"answer":"computed"}'
    if error_code == "DETERMINISM_DEFECT":
        cache.put(queued.cache_key, original)
    claimed_at = datetime(2026, 9, 1, 10, 1, tzinfo=UTC)
    finished_at = datetime(2026, 9, 1, 10, 2, tzinfo=UTC)
    clock = [claimed_at]
    claims: list[AdviceJob] = []
    fields: dict[str, object] = {}

    def compute(job: AdviceJob) -> bytes:
        fields.update(window=3, strategy="saf-puan")
        claims.append(job)
        clock[0] = finished_at
        if error_code == "ADVICE_FAILED":
            raise RuntimeError("Computation failed.")
        if error_code == "CONTEXT_UNAVAILABLE":
            raise AdviceComputeRefused(error_code, "The context is no longer available.")
        return answer

    caplog.set_level(logging.INFO, logger="advice.worker")
    processed = run_advice_worker(
        queue,
        cache,
        compute,
        should_stop=_stop_after(1),
        now=lambda: clock[0],
        max_jobs=1,
        heartbeat_seconds=None,
        log=AdviceLog("worker"),
        job_log_fields=fields,
    )

    assert processed == 1
    events = [
        json.loads(record.message) for record in caplog.records if record.name == "advice.worker"
    ]
    terminal_event = events[-1]
    assert terminal_event["window"] == 3 and terminal_event["strategy"] == "saf-puan"
    assert len(claims) == 1 and claims[0].status == "running"
    assert claims[0].updated_at_utc == "2026-09-01T10:01:00Z"
    terminal = queue.load(queued.job_id)
    assert terminal is not None
    assert terminal.created_at_utc == queued.created_at_utc
    assert terminal.updated_at_utc == "2026-09-01T10:02:00Z"
    if error_code is None:
        assert terminal.status == "completed" and terminal.error is None
        assert terminal.result_ref == queued.cache_key
        assert cache.get(queued.cache_key) == answer
    else:
        assert terminal.status == "failed" and terminal.result_ref is None
        assert terminal.error is not None and terminal.error.code == error_code
        expected = original if error_code == "DETERMINISM_DEFECT" else None
        assert cache.get(queued.cache_key) == expected


def test_claim_clears_previous_coordinates_before_an_early_callback_failure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(replace(_job("a" * 64), status="queued"))
    fields: dict[str, object] = {"window": 5, "strategy": "fark-yarat"}

    def compute(job: AdviceJob) -> bytes:
        raise RuntimeError("Failed before reading a specification.")

    caplog.set_level(logging.INFO, logger="advice.worker")
    result = run_advice_worker_once(
        queue,
        FileAdviceCache(tmp_path / "cache"),
        compute,
        at_utc="2026-09-01T10:01:00Z",
        log=AdviceLog("worker"),
        job_log_fields=fields,
    )
    assert result is not None and result.status == "failed"
    events = [
        json.loads(record.message) for record in caplog.records if record.name == "advice.worker"
    ]
    assert events[-1]["event"] == "advice_job_failed"
    assert "window" not in events[-1] and "strategy" not in events[-1]


def test_a_spec_survives_the_round_trip_with_its_context(tmp_path: Path) -> None:
    store = FileAdviceJobSpecStore(tmp_path / "specs")
    key = "a" * 64
    store.put(key, _spec(rival_entry_id=777, strategy="fark-yarat"))
    read = store.get(key)
    assert read == _spec(rival_entry_id=777, strategy="fark-yarat")
    assert read is not None
    assert read.context.capture_snapshot_id == _context().capture_snapshot_id


def test_one_address_may_only_ever_mean_one_question(tmp_path: Path) -> None:
    """Many requests share a key by design; they must therefore agree about it."""

    store = FileAdviceJobSpecStore(tmp_path / "specs")
    key = "b" * 64
    store.put(key, _spec())
    store.put(key, _spec())  # the same meaning again is a no-op
    with pytest.raises(AdviceJobSpecConflictError):
        store.put(key, _spec(entry_id=ENTRY_ID + 1))


def test_a_spec_is_fsynced_whole_before_it_is_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, int]] = []
    fsync, link = os.fsync, os.link

    def spy_fsync(descriptor: int) -> None:
        calls.append(("fsync", os.fstat(descriptor).st_size))
        fsync(descriptor)

    def spy_link(source: str, destination: str) -> None:
        calls.append(("link", Path(source).stat().st_size))
        link(source, destination)

    monkeypatch.setattr(os, "fsync", spy_fsync)
    monkeypatch.setattr(os, "link", spy_link)
    store = FileAdviceJobSpecStore(tmp_path / "specs")
    store.put("e" * 64, _spec())
    size = len(json.dumps(_spec().as_payload(), sort_keys=True, separators=(",", ":")))
    assert calls == [("fsync", size), ("link", size)]


def test_a_torn_spec_is_moved_aside_and_the_address_written_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        AdviceLog, "event", lambda _self, name, **fields: events.append((name, fields))
    )
    store = FileAdviceJobSpecStore(tmp_path / "specs")
    key = "d" * 64
    path = tmp_path / "specs" / key[:2] / f"{key}.json"
    path.parent.mkdir(parents=True)
    torn = b'{"contract_version":"advice_job_'  # what a crash can leave of a spec
    path.write_bytes(torn)

    store.put(key, _spec())  # used to raise AdviceJobSpecConflictError, for good
    assert store.get(key) == _spec()
    [aside] = [p for p in path.parent.iterdir() if p != path]
    assert aside.name.startswith(f"{path.name}.damaged-")
    assert aside.read_bytes() == torn
    assert [(name, fields["source"]) for name, fields in events] == [
        ("advice_damaged_entry_quarantined", path.name)
    ]


def test_a_spec_that_parses_but_differs_is_still_a_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        AdviceLog, "event", lambda _self, name, **fields: events.append((name, fields))
    )
    store = FileAdviceJobSpecStore(tmp_path / "specs")
    key = "f" * 64
    path = tmp_path / "specs" / key[:2] / f"{key}.json"
    path.parent.mkdir(parents=True)
    other = b'{"contract_version":"advice_job_spec_v1","league_id":1}'
    path.write_bytes(other)

    with pytest.raises(AdviceJobSpecConflictError):
        store.put(key, _spec())
    assert path.read_bytes() == other
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    assert events == []


def test_a_spec_moved_aside_for_a_moment_is_linked_over_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileAdviceJobSpecStore(tmp_path / "specs")
    key = "c" * 64
    path = tmp_path / "specs" / key[:2] / f"{key}.json"
    payload = json.dumps(_spec().as_payload(), sort_keys=True, separators=(",", ":")).encode()
    read = FileAdviceJobSpecStore._read
    calls: list[Path] = []

    def racing_read(inner: Path) -> bytes | None:
        calls.append(inner)
        if len(calls) == 1:  # this request's miss; another request files the spec right after
            missed = read(inner)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            return missed
        if len(calls) == 2:  # a request that read damage earlier moves the spec aside
            os.replace(path, path.with_name(f"{path.name}.damaged-other"))
        return read(inner)

    monkeypatch.setattr(store, "_read", racing_read)
    store.put(key, _spec())  # used to raise "exists but cannot be read back"
    assert path.read_bytes() == payload
    assert len(calls) == 2


def test_a_missing_spec_is_a_named_refusal_not_a_crash(tmp_path: Path) -> None:
    store_root = tmp_path / "store"
    store_root.mkdir()
    backend = build_backend(
        BackendConfig(
            store_root=store_root,
            site_data_root=tmp_path / "site",
            snapshot_root=tmp_path / "snapshots",
            handoff_root=tmp_path / "handoffs",
        )
    )
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    with pytest.raises(AdviceComputeRefused) as refusal:
        compute(_job("c" * 64))
    assert refusal.value.code == "REQUEST_UNREADABLE"


def test_a_job_retried_past_the_limit_is_failed_rather_than_repeated(tmp_path: Path) -> None:
    store_root = tmp_path / "store"
    store_root.mkdir()
    backend = build_backend(
        BackendConfig(
            store_root=store_root,
            site_data_root=tmp_path / "site",
            snapshot_root=tmp_path / "snapshots",
            handoff_root=tmp_path / "handoffs",
        )
    )
    compute = build_advice_compute(
        backend.contexts, backend.job_specs, runs=backend.runs, max_attempts=2
    )
    with pytest.raises(AdviceComputeRefused) as refusal:
        compute(_job("d" * 64, attempt=3))
    assert refusal.value.code == "TOO_MANY_ATTEMPTS"


def test_a_job_from_a_replaced_capture_is_refused_and_writes_nothing(
    running: dict[str, Any],
) -> None:
    """The silent-corruption case: never today's inputs under yesterday's key."""

    backend = running["backend"]
    key = "e" * 64
    backend.job_specs.put(key, _spec(context=_context("fpl-live-20250101T000000Z-deadbeef1234")))
    fields: dict[str, object] = {}
    compute = build_advice_compute(
        backend.contexts, backend.job_specs, runs=backend.runs, job_log_fields=fields
    )

    with pytest.raises(AdviceComputeRefused) as refusal:
        compute(_job(key))
    assert refusal.value.code == "CONTEXT_UNAVAILABLE"
    assert fields == {"window": COMPUTED_WINDOW, "strategy": COMPUTED_MODE}
    # A following job with no readable spec must not inherit the previous coordinates.
    with pytest.raises(AdviceComputeRefused) as unreadable:
        compute(_job("d" * 64))
    assert unreadable.value.code == "REQUEST_UNREADABLE"
    assert fields == {}
    assert backend.cache.get(key) is None

    job = run_advice_worker_once(
        backend.queue, backend.cache, compute, at_utc="2026-09-01T10:01:00Z"
    )
    assert job is None  # nothing was queued; the refusal above is the whole story


@pytest.mark.parametrize("chip", [None, "bboost", "wildcard"])
def test_a_member_presses_the_button_and_gets_a_computed_answer(
    running: dict[str, Any],
    chip: str | None,
) -> None:
    """POST, worker, GET — the actual request this backend exists to serve."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    if chip is not None:
        body["chip"] = chip
        capabilities = client.get(f"/api/v1/leagues/{LEAGUE_ID}/capabilities").json()
        assert chip in capabilities["chips"]["held_by_entry"][str(ENTRY_ID)]

    accepted = client.post(route, json=body)
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["job_id"]
    assert client.get(f"/api/v1/advice-jobs/{job_id}").json()["status"] == "queued"

    fields: dict[str, object] = {}
    processed = run_advice_worker(
        backend.queue,
        backend.cache,
        build_advice_compute(
            backend.contexts, backend.job_specs, runs=backend.runs, job_log_fields=fields
        ),
        should_stop=_stop_after(3),
        max_jobs=1,
        metrics=backend.metrics,
        log=backend.log,
        job_log_fields=fields,
    )
    assert processed == 1
    assert fields == {"window": COMPUTED_WINDOW, "strategy": COMPUTED_MODE}
    finished = client.get(f"/api/v1/advice-jobs/{job_id}").json()
    assert finished["status"] == "completed", json.dumps(finished)

    served = client.get(route, params=body)
    assert served.status_code == 200, served.text
    document = served.json()
    assert document["contract_version"] == "provisional_league_ui_v1"
    payload = document["payload"]
    assert payload["entry_id"] == ENTRY_ID
    assert payload["league_id"] == LEAGUE_ID
    assert payload["season"] == SEASON
    assert payload["gameweek"] == 2
    assert payload["mode"] == COMPUTED_MODE
    assert payload["window"] == COMPUTED_WINDOW
    assert isinstance(payload["moves"], list)
    assert payload["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    if chip is not None:
        assert payload["chip_choice"]["chip"] == chip
        assert payload["chip"] == chip
        assert payload["bank_after_tenths"] >= 0
        assert payload["free_transfers_after"] >= 1

    # A second ask is answered from the cache and starts no second solve.
    again = client.post(route, json=body)
    assert again.status_code == 200
    assert again.content == served.content
    assert backend.queue_depth() == 0
    assert len([job for job in backend.queue.jobs()]) == 1


def test_an_answer_names_each_player_as_the_game_does(
    running: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan the service computes names its players as the published pages do: the
    game's own name (Ezri Konsa Ngoyo is "Konsa"), not the last word of the full name."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    accepted = client.post(route, json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW})
    assert accepted.status_code == 202
    current = backend.contexts.current()
    assert current is not None
    capture = backend.contexts.capture(current)
    assert capture is not None
    # The fixture's bootstrap carries no web_name, so its capture holds no names of its own.
    assert dict(capture.short_names) == {}
    players = capture.inputs.players
    names = {
        int(code): GameName(str(name), f"Game {int(code)}")
        for code, name in zip(players["player_id"], players["name"], strict=True)
    }
    named = replace(capture, short_names=names)
    monkeypatch.setattr(backend.contexts, "capture", lambda context: named)
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    payload = json.loads(compute(backend.queue.jobs()[0]))["payload"]
    rows = [*payload["starting_xi"], *payload["bench"]]
    assert rows
    assert {row["short_name"] for row in rows} == {f"Game {row['player_id']}" for row in rows}
    for move in payload["moves"]:
        for side in ("player_in", "player_out"):
            if move.get(side):
                assert move[side]["short_name"] == f"Game {move[side]['player_id']}"


def test_recomputing_one_job_produces_the_same_bytes(running: dict[str, Any]) -> None:
    """Byte-stability is what makes the cache's conflict check mean something.

    A wall-clock ``generated_at_utc`` would make an honest recomputation — after a
    recovered claim, say — indistinguishable from a determinism defect, so the document is
    stamped with the capture's instant instead.
    """

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    accepted = client.post(route, json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW})
    assert accepted.status_code == 202

    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    job = backend.queue.jobs()[0]
    first = compute(job)
    second = compute(job)
    assert first == second

    # Equal bytes alone would not prove this: two computes a moment apart share a
    # whole-second clock reading, so the field is pinned to its *source* instead.
    current = backend.contexts.current()
    assert current is not None
    capture = backend.contexts.capture(current)
    assert capture is not None
    assert json.loads(first)["generated_at_utc"] == capture.inputs.captured_at_utc
    assert capture.inputs.captured_at_utc != _now_stamp()


def test_a_failing_computation_ends_the_job_without_leaking_the_inside(
    running: dict[str, Any],
) -> None:
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    accepted = client.post(route, json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW})
    job_id = accepted.json()["job_id"]

    def explode(_job: AdviceJob) -> bytes:
        raise EntryError(f"secret path {backend.config.store_root} and a token abc123")

    run_advice_worker(
        backend.queue,
        backend.cache,
        explode,
        should_stop=_stop_after(3),
        max_jobs=1,
    )
    view = client.get(f"/api/v1/advice-jobs/{job_id}").json()
    assert view["status"] == "failed"
    assert view["error_code"] == "ADVICE_FAILED"
    assert "abc123" not in json.dumps(view)
    assert str(backend.config.store_root) not in json.dumps(view)

    served = client.get(route, params={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW})
    assert served.status_code == 204, served.text
    assert served.content == b""


def test_the_loop_stops_when_asked_and_finishes_the_job_in_hand(
    running: dict[str, Any],
) -> None:
    """A container stop must cost nobody their solve, and must not need a second signal."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW},
    )
    stopped: list[bool] = []
    computed: list[str] = []

    def compute(job: AdviceJob) -> bytes:
        stopped.append(True)  # the signal lands mid-job
        computed.append(job.job_id)
        return b'{"contract_version":"x"}'

    give_up = _stop_after(4)

    def should_stop() -> bool:
        # Bounded as well as intentional: if the POST above ever fails to queue anything,
        # "stop once a job has been computed" never becomes true and this hangs the suite
        # instead of failing it.
        return bool(stopped) or give_up()

    processed = run_advice_worker(
        backend.queue,
        backend.cache,
        compute,
        should_stop=should_stop,
        idle_seconds=0.0,
    )
    assert processed == 1
    assert len(computed) == 1
    assert backend.queue.jobs()[0].is_terminal


def test_an_empty_queue_waits_instead_of_spinning(running: dict[str, Any]) -> None:
    slept: list[float] = []
    calls: list[int] = []

    def should_stop() -> bool:
        calls.append(1)
        return len(calls) > 3

    run_advice_worker(
        running["backend"].queue,
        running["backend"].cache,
        lambda job: b"{}",
        should_stop=should_stop,
        sleep=slept.append,
        idle_seconds=1.0,
        poll_seconds=0.25,
    )
    assert slept  # it waited rather than claiming in a tight loop
    assert sum(slept) <= 4.0


def test_an_abandoned_job_is_walked_back_rather_than_lost(running: dict[str, Any]) -> None:
    """A worker that died mid-solve must not leave a member waiting forever."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW},
    )
    claimed = backend.queue.claim(at_utc=_now_stamp())
    assert claimed is not None and claimed.status == "running"

    computed: list[str] = []

    def compute(job: AdviceJob) -> bytes:
        computed.append(job.job_id)
        return b'{"contract_version":"x"}'

    processed = run_advice_worker(
        backend.queue,
        backend.cache,
        compute,
        should_stop=lambda: bool(computed),
        lease_seconds=0.0,  # the previous claim's lease has plainly expired
        idle_seconds=0.0,
        max_jobs=1,
    )
    assert processed == 1
    assert computed == [claimed.job_id]
    assert backend.queue.jobs()[0].attempt == 2  # the retry is visible, not hidden


def test_a_rival_free_request_refuses_a_rival_without_changing_the_spec(
    running: dict[str, Any],
) -> None:
    """Reader and worker agree; an unsupported rival cannot create another job/spec."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"

    plain = client.post(route, json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW})
    with_rival = client.post(
        route,
        json={
            "strategy": COMPUTED_MODE,
            "window": COMPUTED_WINDOW,
            "rival_entry_id": RIVAL_ID,
        },
    )
    assert plain.status_code == 202, plain.text
    assert with_rival.status_code == 422, with_rival.text
    assert with_rival.json()["error"]["code"] == "UNSUPPORTED_ADVICE_REQUEST"

    jobs = backend.queue.jobs()
    assert len(jobs) == 1
    assert len({job.cache_key for job in jobs}) == 1
    spec = backend.job_specs.get(jobs[0].cache_key)
    assert spec is not None
    assert spec.rival_entry_id is None

    processed = run_advice_worker(
        backend.queue,
        backend.cache,
        build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs),
        should_stop=_stop_after(2 * len(jobs) + 2),
        idle_seconds=0.0,
        max_jobs=len(jobs),
    )
    assert processed == len(jobs)
    assert all(job.status == "completed" for job in backend.queue.jobs())


def test_a_changed_commit_under_the_same_capture_is_refused(running: dict[str, Any]) -> None:
    """A cache key is seven fields, not one.

    The capture is untouched; the deployment redeployed. Computing here would file an
    answer produced by new code under the old code's address — the same silent corruption
    a replaced capture would cause, reached through a different field.
    """

    backend = running["backend"]
    current = backend.contexts.current()
    assert current is not None
    stale = replace(current, repository_commit="9" * 40)
    key = "1" * 64
    backend.job_specs.put(key, _spec(context=stale))

    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    with pytest.raises(AdviceComputeRefused) as refusal:
        compute(_job(key))
    assert refusal.value.code == "CONTEXT_UNAVAILABLE"
    assert backend.cache.get(key) is None


def test_a_changed_configuration_under_the_same_capture_is_refused(
    running: dict[str, Any],
) -> None:
    backend = running["backend"]
    current = backend.contexts.current()
    assert current is not None
    stale = replace(current, configuration_fingerprint="2" * 64)
    key = "3" * 64
    backend.job_specs.put(key, _spec(context=stale))

    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    with pytest.raises(AdviceComputeRefused) as refusal:
        compute(_job(key))
    assert refusal.value.code == "CONTEXT_UNAVAILABLE"
    assert backend.cache.get(key) is None


def test_a_republished_handoff_replaces_the_context_without_a_new_capture(
    running: dict[str, Any],
) -> None:
    """Ops corrects a projection for the capture already loaded. The process must notice.

    Caching the context on the capture id alone made a corrected handoff invisible for the
    life of the process: every later answer would still be filed — and computed — under a
    projection that had been withdrawn.
    """

    backend = running["backend"]
    first = backend.contexts.current()
    assert first is not None

    deployment_module._handoff(running["handoff_root"], running["snapshot_id"], expected_points=7.5)
    second = backend.contexts.current()
    assert second is not None
    assert second.capture_snapshot_id == first.capture_snapshot_id
    assert second.projection_handoff_fingerprint != first.projection_handoff_fingerprint

    # And the withdrawn projection is no longer answerable.
    assert backend.contexts.capture(first) is None
    assert backend.contexts.capture(second) is not None


def test_a_request_in_a_new_context_does_not_join_the_old_contexts_open_job(
    running: dict[str, Any],
) -> None:
    """Dedup must be per answer, not per fingerprint.

    The request fingerprint omits the handoff, the commit and the configuration, so keying
    the open-job index on it handed the second caller a job whose result lands at an
    address that caller never reads: a completed job, then a "not computed" reply.
    """

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}

    first = client.post(route, json=body)
    assert first.status_code == 202, first.text
    first_key = backend.queue.jobs()[0].cache_key

    deployment_module._handoff(
        running["handoff_root"], running["snapshot_id"], expected_points=8.25
    )
    second = client.post(route, json=body)
    assert second.status_code == 202, second.text

    assert second.json()["job_id"] != first.json()["job_id"]
    keys = {job.cache_key for job in backend.queue.jobs()}
    assert len(keys) == 2
    assert first_key in keys


class _HeartbeatWitness:
    """The real queue, with a signal for the first heartbeat that starts after ``arm``.

    A heartbeat already in flight when the test arms the witness may have touched the claim
    before the test backdated it, so only a call that begins after ``arm`` counts: its touch
    lands after the backdate by construction.
    """

    def __init__(self, inner: FileJobQueue) -> None:
        self._inner = inner
        self._armed = threading.Event()
        self.refreshed = threading.Event()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def arm(self) -> None:
        self._armed.set()

    def heartbeat(self, job_id: str, *, attempt: int) -> None:
        counts = self._armed.is_set()
        self._inner.heartbeat(job_id, attempt=attempt)
        if counts:
            self.refreshed.set()


@pytest.mark.parametrize("beating", [True, False], ids=["heartbeat", "no-heartbeat"])
def test_the_claim_stays_alive_while_a_long_computation_runs(
    running: dict[str, Any], beating: bool
) -> None:
    """A live worker's claim must not look abandoned to a second worker.

    The computation stands still and the claim is made to look an hour old, which is what
    a solve longer than the lease looks like to a recovery sweep. Nothing depends on how
    fast a thread is scheduled: the sweep runs only after a heartbeat that started after the
    backdate has finished, and it uses the production lease (300 s against an hour). Without
    a heartbeat the same sweep walks the claim back, and the worker notices the lost lease
    and publishes nothing.
    """

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW},
    )
    queue = _HeartbeatWitness(backend.queue)
    stolen: list[str] = []
    refreshed: list[bool] = []

    def long_solve(job: AdviceJob) -> bytes:
        claim = backend.config.queue_root / f"{job.job_id}.claim"
        an_hour_ago = time.time() - 3600.0
        os.utime(claim, (an_hour_ago, an_hour_ago))
        queue.arm()
        if beating:
            # A generous bound: it is reached only when no heartbeat runs at all.
            refreshed.append(queue.refreshed.wait(timeout=30.0))
        # While this "solve" runs, a second worker's recovery sweep looks at the queue.
        recovered = backend.queue.recover(at_utc=_now_stamp())
        stolen.extend(one.job_id for one in recovered)
        return b'{"contract_version":"x"}'

    processed = run_advice_worker_once(
        queue,
        backend.cache,
        long_solve,
        at_utc=_now_stamp(),
        heartbeat_seconds=0.01 if beating else None,
    )
    if beating:
        assert refreshed == [True], "no heartbeat refreshed the claim during the computation"
        assert stolen == [], "a heartbeat-refreshed claim was recovered from under its owner"
        assert processed is not None and processed.status == "completed"
    else:
        assert len(stolen) == 1, "a claim an hour old was not recovered"
        assert processed is None, "an attempt that lost its lease still recorded an outcome"
        (job,) = backend.queue.jobs()
        assert job.status == "queued"
        assert backend.cache.get(job.cache_key) is None


def test_an_idempotency_key_replayed_in_a_new_context_is_a_conflict(
    running: dict[str, Any],
) -> None:
    """The key names a retry of one request, and the answer moved out from under it.

    The fingerprint cannot see a republished handoff, so the replay matched the older job
    and was handed it with a 202. The caller would poll that job to completion and then be
    told its own answer had never been computed.
    """

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    header = {"Idempotency-Key": "client:advise:merge-review"}

    first = client.post(route, json=body, headers=header)
    assert first.status_code == 202, first.text

    # The same key, replayed under the same context, still means "this again".
    replay = client.post(route, json=body, headers=header)
    assert replay.status_code == 202, replay.text
    assert replay.json()["job_id"] == first.json()["job_id"]

    deployment_module._handoff(
        running["handoff_root"], running["snapshot_id"], expected_points=6.75
    )
    moved = client.post(route, json=body, headers=header)
    assert moved.status_code == 409, moved.text
    assert moved.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    # And no job was created for the new context under the old job's name.
    assert len(backend.queue.jobs()) == 1


def test_two_concurrent_contexts_get_two_job_ids_rather_than_a_collision(
    running: dict[str, Any],
) -> None:
    """A redeploy sharing a mount: same store, same capture, same request, two commits.

    It has to be concurrent to bite. Run in sequence, the second submission counts the
    first and picks the next ordinal, so the names differ by accident. Run together — both
    reading the queue before either writes, which is what two api replicas do — naming the
    job after the request fingerprint gives them one name, and a create-once name means one
    caller gets 202 and the other a 500.

    The barrier sits inside the queue read, so the interleaving is pinned rather than hoped
    for, and it has a timeout so a regression fails rather than hangs.
    """

    config = running["backend"].config
    older = build_backend(config)
    with pytest.MonkeyPatch.context() as redeployed:
        redeployed.setenv("SQUADOPT_REPOSITORY_COMMIT", "d" * 40)
        newer = build_backend(config)

    assert older.contexts.current() != newer.contexts.current()
    # Warm both gates here, in one thread. The race under test is the queue read; letting
    # two threads probe the same store at once would add noise this test is not about.
    assert older.probe.passed() and newer.probe.passed()

    barrier = threading.Barrier(2)

    class _Together:
        """The real queue, with both submitters made to read history at the same moment."""

        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        def history(self, **kwargs: Any) -> Any:
            history = self._inner.history(**kwargs)
            barrier.wait(timeout=10.0)
            return history

    outcomes: dict[str, Any] = {}

    def submit(name: str, backend: Any) -> None:
        try:
            outcomes[name] = backend.submit.submit(
                league_id=LEAGUE_ID,
                entry_id=ENTRY_ID,
                strategy=COMPUTED_MODE,
                window=COMPUTED_WINDOW,
                rival_entry_id=None,
                idempotency_key=None,
                client_bucket="test",
                at_utc=world_module.GW2_CAPTURED_AT,
            )
        except Exception as error:  # recorded, so the assertion names it
            outcomes[name] = error

    threads = [
        threading.Thread(target=submit, args=("older", older), daemon=True),
        threading.Thread(target=submit, args=("newer", newer), daemon=True),
    ]
    for backend in (older, newer):
        object.__setattr__(backend.submit, "_queue", _Together(backend.queue))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30.0)
        assert not thread.is_alive()

    for name, outcome in outcomes.items():
        assert not isinstance(outcome, Exception), f"{name}: {outcome!r}"
        assert outcome.job is not None

    jobs = older.queue.jobs()
    assert len({job.job_id for job in jobs}) == 2, jobs
    assert len({job.cache_key for job in jobs}) == 2, jobs


def test_a_store_that_breaks_later_stops_the_worker_taking_new_work(
    running: dict[str, Any],
) -> None:
    """Healthy at startup is not healthy for ever, and the gate is asked every round."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW},
    )
    claims: list[str] = []
    recoveries: list[str] = []

    class _Watched:
        """The real queue, with the two calls that take work made observable."""

        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        def claim(self, *, at_utc=None, clock=None) -> Any:
            result = self._inner.claim(at_utc=at_utc, clock=clock)
            claims.append(result.updated_at_utc if result else "empty")
            return result

        def recover(self, *, at_utc=None, clock=None, lease_seconds: float = 300.0) -> Any:
            result = self._inner.recover(at_utc=at_utc, clock=clock, lease_seconds=lease_seconds)
            recoveries.append(result[0].updated_at_utc if result else "empty")
            return result

    healthy = [True]
    processed = run_advice_worker(
        _Watched(backend.queue),
        backend.cache,
        lambda job: b'{"contract_version":"x"}',
        should_stop=_stop_after(4),
        store_ready=lambda: healthy[0],
        idle_seconds=0.0,
        heartbeat_seconds=None,
    )
    assert processed == 1
    assert claims and recoveries

    healthy[0] = False
    before_claims, before_recoveries = len(claims), len(recoveries)
    run_advice_worker(
        _Watched(backend.queue),
        backend.cache,
        lambda job: b'{"contract_version":"x"}',
        should_stop=_stop_after(5),
        store_ready=lambda: healthy[0],
        idle_seconds=0.0,
        heartbeat_seconds=None,
    )
    assert len(claims) == before_claims, "a broken store was still claimed against"
    assert len(recoveries) == before_recoveries, "a broken store was still recovered from"


# --- the worker survives a busy queue and names what it cannot read ----------------------


class _BusyThenFine:
    """A queue whose lock is held by someone else for its first two transactions."""

    def __init__(self, queue: FileJobQueue) -> None:
        self._queue = queue
        self.refused: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._queue, name)

    def recover(self, **kwargs: Any) -> Any:
        if "recover" not in self.refused:
            self.refused.append("recover")
            raise QueueLockTimeout("Queue metadata transaction is busy.")
        return self._queue.recover(**kwargs)

    def claim(self, **kwargs: Any) -> Any:
        if "claim" not in self.refused:
            self.refused.append("claim")
            raise QueueLockTimeout("Queue metadata transaction is busy.")
        return self._queue.claim(**kwargs)


def test_a_busy_queue_lock_does_not_end_the_worker(running: dict[str, Any]) -> None:
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    assert client.post(route, json={"strategy": COMPUTED_MODE, "window": 1}).status_code == 202
    queue = _BusyThenFine(backend.queue)
    waits: list[float] = []

    processed = run_advice_worker(
        queue,
        backend.cache,
        lambda _job: b'{"computed":true}',
        should_stop=_stop_after(40),
        sleep=waits.append,
        idle_seconds=0.5,
        poll_seconds=0.5,
        max_jobs=1,
        metrics=backend.metrics,
    )

    # Both refusals were waited out, a recovery that could not run was tried again on the
    # next round, and the job was still computed by the same process.
    assert queue.refused == ["recover", "claim"]
    assert processed == 1
    assert len(waits) >= 2
    assert "advice_worker_queue_busy_total 2" in backend.metrics.render(queue_depth=0)


# --- the worker survives an unexpected error in a round ----------------------------------


class _Flaky:
    """A queue whose named operation raises the queued errors first; ``None`` lets one through."""

    def __init__(self, queue: FileJobQueue, operation: str, errors: list[Exception | None]) -> None:
        self._queue = queue
        self._operation = operation
        self._errors = errors
        self.raised: list[str] = []

    def __getattr__(self, name: str) -> Any:
        real = getattr(self._queue, name)
        if name != self._operation:
            return real

        def flaky(*args: Any, **kwargs: Any) -> Any:
            error = self._errors.pop(0) if self._errors else None
            if error is not None:
                self.raised.append(type(error).__name__)
                raise error
            return real(*args, **kwargs)

        return flaky


def _queued(
    job_id: str = "advice-0123456789abcdef-1", at: str = "2026-09-01T10:00:00Z"
) -> AdviceJob:
    return replace(
        _job("a" * 64), job_id=job_id, status="queued", created_at_utc=at, updated_at_utc=at
    )


def test_an_error_from_claim_does_not_end_the_worker(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(_queued())
    flaky = _Flaky(queue, "claim", [PermissionError(13, "Access is denied")])
    metrics = AdviceMetrics(zero_counters=WORKER_COUNTER_FAMILIES)
    waits: list[float] = []
    caplog.set_level(logging.INFO, logger="advice.worker")

    processed = run_advice_worker(
        flaky,
        FileAdviceCache(tmp_path / "cache"),
        lambda _job: b'{"computed":true}',
        should_stop=_stop_after(20),
        sleep=waits.append,
        idle_seconds=0.5,
        poll_seconds=0.5,
        max_jobs=1,
        heartbeat_seconds=None,
        metrics=metrics,
        log=AdviceLog("worker"),
    )

    # The claim that raised was logged and waited out, and the same process then took the
    # next job and finished it.
    assert flaky.raised == ["PermissionError"]
    assert processed == 1
    done = queue.load(_queued().job_id)
    assert done is not None and done.status == "completed"
    assert waits == [0.5]
    events = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "advice.worker"
    ]
    failed = [event for event in events if event["event"] == "advice_worker_round_failed"]
    assert len(failed) == 1
    assert failed[0]["error_type"] == "PermissionError"
    assert failed[0]["consecutive"] == 1 and failed[0]["backoff_seconds"] == 0.5
    assert "Traceback" in failed[0]["trace"]
    assert "advice_worker_round_failed_total 1" in metrics.render()


def test_rounds_that_keep_failing_back_off_up_to_a_cap_and_a_good_round_resets_it(
    tmp_path: Path,
) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(_queued("advice-0123456789abcdef-1", "2026-09-01T10:00:00Z"))
    queue.submit(_queued("advice-0123456789abcdef-2", "2026-09-01T10:00:01Z"))
    errors: list[Exception | None] = [OSError("store gone") for _ in range(3)]
    flaky = _Flaky(queue, "claim", [*errors, None, OSError("store gone"), None])
    waits: list[float] = []

    processed = run_advice_worker(
        flaky,
        FileAdviceCache(tmp_path / "cache"),
        lambda _job: b'{"computed":true}',
        should_stop=_stop_after(40),
        sleep=waits.append,
        idle_seconds=0.5,
        poll_seconds=10.0,
        max_backoff_seconds=1.5,
        max_jobs=2,
        heartbeat_seconds=None,
    )

    assert processed == 2
    # Doubling from one idle, held at the cap, and back to one idle after a good round.
    assert waits == [0.5, 1.0, 1.5, 0.5]


def test_a_failure_record_that_cannot_be_written_leaves_the_job_to_recovery(
    tmp_path: Path,
) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(_queued())
    flaky = _Flaky(queue, "store", [PermissionError(13, "Access is denied")])
    attempts: list[int] = []

    def compute(job: AdviceJob) -> bytes:
        attempts.append(job.attempt)
        if job.attempt == 1:
            raise RuntimeError("the first attempt fails")
        return b'{"computed":true}'

    processed = run_advice_worker(
        flaky,
        FileAdviceCache(tmp_path / "cache"),
        compute,
        should_stop=_stop_after(20),
        sleep=lambda _seconds: None,
        idle_seconds=0.5,
        poll_seconds=0.5,
        recover_every_seconds=0.0,
        lease_seconds=0.0,
        max_jobs=1,
        heartbeat_seconds=None,
    )

    assert flaky.raised == ["PermissionError"]
    assert processed == 1 and attempts == [1, 2]
    done = queue.load(_queued().job_id)
    assert done is not None and done.status == "completed" and done.attempt == 2


def test_a_clock_behind_a_jobs_stamp_is_waited_out_rather_than_fatal(tmp_path: Path) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(_queued(at="2026-09-01T10:05:00Z"))
    clock = [datetime(2026, 9, 1, 10, 0, tzinfo=UTC)]  # five minutes behind the job
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        clock[0] = datetime(2026, 9, 1, 10, 6, tzinfo=UTC)  # the clock catches up

    processed = run_advice_worker(
        queue,
        FileAdviceCache(tmp_path / "cache"),
        lambda _job: b'{"computed":true}',
        should_stop=_stop_after(20),
        now=lambda: clock[0],
        sleep=sleep,
        idle_seconds=0.5,
        poll_seconds=0.5,
        max_jobs=1,
        heartbeat_seconds=None,
    )

    assert processed == 1 and waits == [0.5]
    done = queue.load(_queued().job_id)
    assert done is not None and done.status == "completed"


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_an_interrupt_still_ends_the_worker(tmp_path: Path, stop: type[BaseException]) -> None:
    queue = FileJobQueue(tmp_path / "jobs")
    queue.submit(_queued())

    class _Interrupted:
        def __getattr__(self, name: str) -> Any:
            return getattr(queue, name)

        def claim(self, **_kwargs: Any) -> Any:
            raise stop()

    with pytest.raises(stop):
        run_advice_worker(
            _Interrupted(),
            FileAdviceCache(tmp_path / "cache"),
            lambda _job: b'{"computed":true}',
            should_stop=_stop_after(20),
            sleep=lambda _seconds: None,
            idle_seconds=0.5,
            heartbeat_seconds=None,
        )


def test_an_unreadable_spec_is_a_request_unreadable_refusal(running: dict[str, Any]) -> None:
    backend = running["backend"]
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    store = running["backend"].config.spec_root
    for key, stored in (
        ("a" * 64, b"not json at all"),
        ("b" * 64, b'{"contract_version":"advice_job_spec_v1","league_id":1}'),
        ("c" * 64, json.dumps({**_spec().as_payload(), "switches": {"top100": {}}}).encode()),
    ):
        path = store / key[:2] / f"{key}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(stored)
        with pytest.raises(AdviceComputeRefused) as refusal:
            compute(_job(key))
        assert refusal.value.code == "REQUEST_UNREADABLE", stored


@pytest.mark.parametrize("strategy", ["ortak-koru", "fark-yarat"])
def test_an_old_rival_job_is_readable_but_refused_before_loading_inputs(running, strategy):
    backend = running["backend"]
    key = "a" * 64
    spec = _spec(context=backend.contexts.current(), strategy=strategy, rival_entry_id=RIVAL_ID)
    backend.job_specs.put(key, spec)
    assert backend.job_specs.get(key) == spec

    def unexpected_capture(_context):
        pytest.fail("A retired job must not load planning inputs.")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(backend.contexts, "capture", unexpected_capture)
        compute = build_advice_compute(backend.contexts, backend.job_specs, cache=backend.cache)
        with pytest.raises(AdviceComputeRefused) as refusal:
            compute(_job(key))
    assert refusal.value.code == "REQUEST_UNREADABLE"
    assert backend.cache.get(key) is None


def test_a_member_the_capture_does_not_hold_is_named_not_a_generic_failure(
    running: dict[str, Any],
) -> None:
    """The member directory lists the rival; the capture holds only the member's squad."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    accepted = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{RIVAL_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1},
    )
    assert accepted.status_code == 202, accepted.text
    job = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert job is not None and job.status == "failed"
    assert job.error is not None and job.error.code == "ENTRY_NOT_IN_CAPTURE"
    view = client.get(f"/api/v1/advice-jobs/{job.job_id}").json()
    assert view["error_code"] == "ENTRY_NOT_IN_CAPTURE"


def test_a_word_not_solved_for_one_member_is_named_not_a_generic_failure(
    running: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The menu says the word could not be applied; the job carries that, not a fault."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))

    def not_solved(*_args: Any, **_kwargs: Any) -> dict[str, object]:
        raise ManagersWordNotSolved("The manager's word could not be applied to this plan.")

    monkeypatch.setattr(worker_module, "advise_menu_entry", not_solved)
    accepted = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1},
    )
    assert accepted.status_code == 202, accepted.text
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    job = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert job is not None and job.status == "failed"
    assert job.error is not None and job.error.code == "MANAGERS_WORD_NOT_SOLVED"
    assert job.error.message == "The manager's word could not be applied to this plan."
    view = client.get(f"/api/v1/advice-jobs/{job.job_id}").json()
    assert (view["status"], view["error_code"]) == ("failed", "MANAGERS_WORD_NOT_SOLVED")
    # Any other refusal from the menu is still the unexpected failure it was.
    monkeypatch.setattr(
        worker_module,
        "advise_menu_entry",
        lambda *_a, **_k: (_ for _ in ()).throw(EntryError("something else")),
    )
    again = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1},
    )
    assert again.status_code == 202, again.text
    other = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert other is not None and other.error is not None
    assert other.error.code == "ADVICE_FAILED"


# --- the member menu's switches, through the real solver ---------------------------------


def test_disabled_central_injuries_cannot_reach_advice_or_cache(running, monkeypatch):
    from tests.unit.test_official_injuries import report

    backend = running["backend"]
    identity = backend.contexts.identity()
    held = backend.contexts.capture(identity.context)
    assert held is not None
    held = replace(held, switches=replace(held.switches, official_injuries=report()))
    monkeypatch.setattr(backend.contexts, "capture", lambda _: held)
    monkeypatch.setattr(
        worker_module,
        "advise_menu_entry",
        lambda *_a, **_k: pytest.fail("Disabled input must refuse before planning"),
    )
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    request = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    accepted = client.post(route, json=request)
    assert accepted.status_code == 202, accepted.text
    compute = build_advice_compute(
        backend.contexts, backend.job_specs, runs=backend.runs, cache=backend.cache
    )
    queued = backend.queue.load(accepted.json()["job_id"])
    assert queued is not None
    with pytest.raises(ValueError, match="central official injury source is disabled"):
        compute(queued)
    failed = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert failed is not None and failed.status == "failed"
    assert failed.error is not None and failed.error.code == "ADVICE_FAILED"
    assert client.get(route, params=request).status_code == 204


def _served_bytes(backend: Any, advice: dict[str, Any], captured_at_utc: str) -> bytes:
    document = {
        "contract_version": "provisional_league_ui_v1",
        "generated_at_utc": captured_at_utc,
        "source_kind": "live",
        "payload": advice,
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


@pytest.mark.parametrize("outcome_kind", ["legacy", "empty", "mixed"])
def test_worker_publishes_official_facts_for_decisions_and_statement_outcomes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome_kind: str,
) -> None:
    """Exercise real capture, job, worker validation and cache without another planner solve.

    The selected legal roles are a frozen producer result. Publication must include
    a named source outcome even when that player was left out of those roles.
    """
    from tests.unit.test_advice_read import _valid_advice_document
    from tests.unit.test_live_football_model import _forecast

    from squadopt.live.football_artifact import football_artifact_path, read_football_forecast
    from squadopt.platform.advice_switches import AdviceSwitchInputs

    original_elements = world_module._elements

    def elements(*args, **kwargs):
        rows = original_elements(*args, **kwargs)
        changes = {
            1001: ("d", 75, "Private synthetic editorial", "2026-08-26T10:00:00Z"),
            1002: ("i", 0, "Private synthetic absence", "2026-08-26T11:00:00Z"),
            1005: ("a", None, "", "2026-08-26T12:00:00Z"),
        }
        for row in rows:
            if row["code"] in changes:
                status, chance, news, added = changes[row["code"]]
                row.update(
                    status=status, chance_of_playing_next_round=chance, news=news, news_added=added
                )
        return rows

    monkeypatch.setattr(world_module, "_elements", elements)
    artifacts = tmp_path / "artifacts"
    world = _deployment(tmp_path, monkeypatch, artifact_root=artifacts)
    backend = world["backend"]
    identity = backend.contexts.identity()
    assert identity.inputs.official_information is not None
    path = football_artifact_path(artifacts, world["snapshot_id"])
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_forecast(identity.inputs)), encoding="utf-8")
    football = read_football_forecast(path, identity.inputs)
    outcomes = [
        {
            "player_id": 1002,
            "disposition": "stated_expected_absent",
            "applied": True,
            "reason": "explicit_absence",
            "source_url": "https://club.example/absence",
            "source_published_at": "2026-08-26T11:00:00Z",
        },
        {
            "player_id": 1005,
            "disposition": "stated_minutes_limited",
            "applied": False,
            "reason": "categorical_statement_has_no_probability",
            "source_url": "https://club.example/minutes",
            "source_published_at": "2026-08-26T12:00:00Z",
        },
    ]
    audit = {
        "as_of": identity.inputs.captured_at_utc,
        "gameweek": 2,
        "captured_percentages": [{"player_id": 1001, "evidence": [{}]}],
        "manager_statements": [],
        "unapplied_statements": [],
        "source_fingerprint": "private-audit-identity",
    }
    if outcome_kind != "legacy":
        audit["statement_outcomes"] = outcomes if outcome_kind == "mixed" else []
    football = replace(
        football,
        projection=replace(
            football.projection,
            diagnostics={**football.projection.diagnostics, "participation_evidence": audit},
        ),
    )
    capture = backend.contexts.capture(identity.context)
    capture = replace(
        capture,
        switches=AdviceSwitchInputs(
            football=football,
            official_information=identity.inputs.official_information,
        ),
    )
    monkeypatch.setattr(
        backend.contexts,
        "capture",
        lambda context: capture if context == identity.context else None,
    )
    frame = football.projection.table.set_index("player_id")

    def player(code):
        row = frame.loc[code]
        return {
            "player_id": code,
            "name": str(row["name"]),
            "short_name": str(row["name"]),
            "position": str(row["position"]),
            "team": "Synthetic club",
            "expected_points": float(row["expected_points"]),
        }

    produced = json.loads(_valid_advice_document(ENTRY_ID))["payload"]
    produced.update(
        gameweek=2,
        league_id=LEAGUE_ID,
        source_snapshot_id=world["snapshot_id"],
        starting_xi=[player(code) for code in STARTING_ELEVEN],
        bench=[player(code) for code in BENCH],
        captain=player(1004),
        vice_captain=player(1006),
        expected_own_points=37.25,
    )
    calls = []

    def producer(request, **kwargs):
        calls.append(request)
        assert kwargs["projection"] is football.projection
        return json.loads(json.dumps(produced))

    monkeypatch.setattr(worker_module, "advise_menu_entry", producer)
    checked = []
    validator = worker_module.validate_advice_document

    def validate(raw):
        validator(raw)
        checked.append(json.loads(raw))

    monkeypatch.setattr(worker_module, "validate_advice_document", validate)
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    request = {"strategy": "saf-puan", "window": 1, "model": "football"}
    accepted = client.post(route, json=request)
    assert accepted.status_code == 202, accepted.text
    job = run_advice_worker_once(
        backend.queue,
        backend.cache,
        build_advice_compute(
            backend.contexts, backend.job_specs, runs=backend.runs, cache=backend.cache
        ),
        at_utc="2026-09-01T10:01:00Z",
    )
    assert job is not None and job.status == "completed", None if job is None else job.error
    served = client.get(route, params=request)
    assert served.status_code == 200, served.text
    assert len(calls) == len(checked) == 1
    assert checked[0] == served.json()
    result = served.json()["payload"]
    public = result["official_information"]
    selected = {row["player_id"] for row in public["players"]}
    assert selected == set(SQUAD_CODES) | ({1002, 1005} if outcome_kind == "mixed" else set())
    facts = {row["player_id"]: row for row in public["players"]}
    assert facts[1001]["source_chance_percent"] == 75
    assert public["source_snapshot_id"] == world["snapshot_id"]
    assert public["observed_at"] == identity.inputs.captured_at_utc
    assert public["player_count"] == len(identity.inputs.players)
    summary = result["participation_evidence"]
    assert summary["captured_percentage_count"] == 1
    if outcome_kind == "mixed":
        assert facts[1002]["source_chance_percent"] == 0
        assert facts[1005]["source_chance_percent"] is None
        assert facts[1005]["news_state"] == "cleared"
        assert summary["statement_outcomes"] == outcomes
        assert (
            summary["applied_player_count"],
            summary["unapplied_statement_count"],
            summary["manager_statement_count"],
        ) == (1, 1, 2)
    elif outcome_kind == "empty":
        assert summary["statement_outcomes"] == []
    else:
        assert "statement_outcomes" not in summary
    assert result["expected_own_points"] == produced["expected_own_points"]
    assert result["starting_xi"] == produced["starting_xi"]
    assert "Private synthetic" not in served.text
    assert "private-audit-identity" not in served.text


def test_a_plain_request_is_cached_as_advise_entrys_own_bytes(running: dict[str, Any]) -> None:
    """The worker preserves the producer decision and adds resources and official facts."""

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    job_id = client.post(route, json=body).json()["job_id"]
    compute = build_advice_compute(
        backend.contexts, backend.job_specs, runs=backend.runs, cache=backend.cache
    )
    done = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert done is not None and done.status == "completed", done

    job = backend.queue.load(job_id)
    spec = backend.job_specs.get(job.cache_key)
    assert spec.switches == {} and "switches" not in spec.as_payload()
    capture = backend.contexts.capture(spec.context)
    expected = advise_entry(
        AdviseEntryRequest(season=SEASON, gameweek=2, league_id=LEAGUE_ID, entry_id=ENTRY_ID),
        provider=capture.provider,
        inputs=capture.inputs,
        projection=capture.projection,
        rules=capture.rules,
        horizon_builder=capture.horizon_builder,
        include_resource_state=True,
    )
    assert isinstance(expected["bank_after_tenths"], int)
    assert isinstance(expected["free_transfers_after"], int)
    assert capture.inputs.official_information is not None
    expected["official_information"] = capture.inputs.official_information.public_record(
        worker_module._advice_player_ids(expected)
    )
    assert backend.cache.get(job.cache_key) == _served_bytes(
        backend, expected, capture.inputs.captured_at_utc
    )


def test_package_switches_preserve_ordinary_worker_bytes_unless_the_master_and_packages_are_on(
    tmp_path, monkeypatch
):
    original = _deployment(tmp_path, monkeypatch, last_gameweek=5, public_entries=True)["backend"]
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    capability_routes = (
        f"/api/v1/leagues/{LEAGUE_ID}/capabilities",
        f"/api/v1/public/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/capabilities",
    )
    question = {"strategy": COMPUTED_MODE, "window": 3}
    ordinary_key, ordinary_spec, ordinary_answer = None, None, None
    active_keys = {}
    for master, three_week, search, gate, paths in (
        (False, False, False, False, False),
        (False, True, True, True, True),
        (True, False, False, False, False),
        (True, False, True, True, True),
        (True, True, False, False, False),
        (True, True, False, False, True),
        (True, True, True, False, False),
        (True, True, True, False, True),
        (True, True, True, True, False),
        (True, True, True, True, True),
    ):
        store = (
            tmp_path / f"store-{int(master)}{int(three_week)}{int(search)}{int(gate)}{int(paths)}"
        )
        store.mkdir()
        config = replace(
            original.config,
            store_root=store,
            llmopt_vnext=master,
            llmopt_vnext_three_week=three_week,
            transfer_packages=search,
            package_gate=gate,
            three_week_paths=paths,
        )
        backend = build_backend(config)
        client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
        enabled = master and three_week and search
        for capability_route in capability_routes:
            response = client.get(capability_route)
            assert response.status_code == 200, response.text
            assert ("transfer_packages" in response.json()) is (master and search)
            assert ("llmopt_vnext_three_week" in response.json()) is (master and three_week)
            assert ("three_week_paths" in response.json()) is (master and three_week and paths)
            assert ("plan_data_id" in response.json()) is master
        queued = client.post(route, json=question)
        assert queued.status_code == 202, queued.text
        job = backend.queue.load(queued.json()["job_id"])
        assert job.contract_version == "backend_jobs_v1"
        spec = backend.job_specs.get(job.cache_key)
        capture = backend.contexts.capture(spec.context)
        assert capture.transfer_packages is enabled
        assert capture.package_gate is (enabled and gate)
        if enabled:
            assert job.cache_key != ordinary_key
            if gate in active_keys:
                assert job.cache_key == active_keys[gate]
            else:
                assert job.cache_key not in active_keys.values()
                active_keys[gate] = job.cache_key
            continue
        assert _work(backend) == 1
        read = client.get(route, params=question)
        assert read.status_code == 200 and len(read.json()["payload"]["plan_weeks"]) == 3
        assert client.post(route, json=question).content == read.content
        assert len(backend.queue.jobs()) == 1
        canonical = FileAdviceCache(config.cache_root).get(job.cache_key)
        assert canonical is not None
        if master and three_week:
            versioned = read.json()
            assert versioned["payload"].pop("plan_data_id") == advice_context_identity(spec.context)
            assert versioned == json.loads(canonical)
        else:
            assert read.content == canonical
            assert not (config.cache_root / "plan-provenance").exists()
        if ordinary_key is None:
            ordinary_key, ordinary_spec, ordinary_answer = job.cache_key, spec, canonical
        else:
            assert (job.cache_key, spec, canonical) == (
                ordinary_key,
                ordinary_spec,
                ordinary_answer,
            )


@pytest.mark.parametrize("producer_enabled", [False, True])
def test_provenance_follows_the_worker_and_current_grant_across_restarts(
    tmp_path, monkeypatch, producer_enabled
) -> None:
    backend = _deployment(tmp_path, monkeypatch, llmopt_vnext=producer_enabled)["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    response = client.post(route, json=body)
    assert response.status_code == 202
    assert _work(backend) == 1
    job = backend.queue.load(response.json()["job_id"])
    spec = backend.job_specs.get(job.cache_key)
    canonical = FileAdviceCache(backend.config.cache_root).get(job.cache_key)
    assert canonical is not None and "plan_data_id" not in json.loads(canonical)["payload"]
    receipt_dir = backend.config.cache_root / "plan-provenance"
    assert receipt_dir.exists() is producer_enabled
    for enabled in (not producer_enabled, producer_enabled):
        reopened = build_backend(replace(backend.config, llmopt_vnext=enabled))
        with TestClient(app_for_capture(reopened, world_module.GW2_CAPTURED_AT)) as client:
            key, _ = reopened.reader.resolve_key(league_id=LEAGUE_ID, entry_id=ENTRY_ID, **body)
            assert key == job.cache_key
            get = client.get(route, params=body)
            post = client.post(route, json=body)
            assert get.status_code == post.status_code == 200
            assert get.content == post.content
            if enabled and producer_enabled:
                versioned = get.json()
                assert versioned["payload"].pop("plan_data_id") == advice_context_identity(
                    spec.context
                )
                assert versioned == json.loads(canonical)
            else:
                assert get.content == canonical
            assert len(reopened.queue.jobs()) == 1
            assert FileAdviceCache(backend.config.cache_root).get(key) == canonical


def _work(backend: Any, jobs: int = 1) -> int:
    return run_advice_worker(
        backend.queue,
        backend.cache,
        build_advice_compute(
            backend.contexts,
            backend.job_specs,
            runs=backend.runs,
            cache=backend.cache,
            llmopt_vnext=backend.config.llmopt_vnext,
            llmopt_vnext_three_week=backend.config.llmopt_vnext_three_week,
        ),
        should_stop=_stop_after(3 * jobs + 3),
        max_jobs=jobs,
        idle_seconds=0.0,
        metrics=backend.metrics,
    )


@pytest.mark.parametrize("chip", [None, "wildcard"])
@pytest.mark.parametrize("window", [3, 5])
def test_calendar_limits_member_windows_before_queueing(running, chip, window):
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    league = f"/api/v1/leagues/{LEAGUE_ID}"
    route = f"{league}/entries/{ENTRY_ID}/advice"
    capabilities = client.get(f"{league}/capabilities").json()
    assert capabilities["strategies"]["saf-puan"]["windows"] == [1]
    assert capabilities["chips"]["strategy"]["windows"] == [1]

    selection = {"strategy": "saf-puan", "window": window}
    if chip is not None:
        selection["chip"] = chip
    for response in (client.get(route, params=selection), client.post(route, json=selection)):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "UNSUPPORTED_ADVICE_REQUEST"
        assert f"{window} consecutive gameweeks" in response.json()["error"]["message"]
    assert not backend.queue.jobs()


def test_three_week_plan_can_buy_a_player_back_and_include_a_captured_blank(tmp_path, monkeypatch):
    backend = _deployment(
        tmp_path,
        monkeypatch,
        llmopt_vnext=True,
        llmopt_vnext_three_week=True,
        last_gameweek=4,
        blank_decision_week=4,
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    league = f"/api/v1/leagues/{LEAGUE_ID}"
    route = f"{league}/entries/{ENTRY_ID}/advice"
    capabilities = client.get(f"{league}/capabilities").json()
    assert capabilities["strategies"]["saf-puan"]["windows"] == [1, 3]
    assert capabilities["chips"]["strategy"]["windows"] == [1, 3]

    owned = STARTING_ELEVEN[0]
    preferences = {
        "week_rules": [
            {"week": 1, "rules": {"avoid_players": [owned]}},
            {"week": 2, "rules": {"buy_players": [owned]}},
        ]
    }
    selection = {"strategy": "saf-puan", "window": 3}
    accepted = client.post(route, json=confirmed_request({**selection, "preferences": preferences}))
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    result = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert result.status_code == 200, result.text
    first, second, blank = result.json()["payload"]["plan_weeks"]
    assert owned in {player["player_id"] for player in first["transfers_out"]}
    assert owned in {player["player_id"] for player in second["transfers_in"]}
    assert blank["gameweek"] == 4
    assert blank["expected_points"] == 0


def test_an_opening_buy_of_an_owned_player_is_refused_before_queueing(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 1}
    preferences = {"week_rules": [{"week": 1, "rules": {"buy_players": [STARTING_ELEVEN[0]]}}]}
    for response in (
        client.get(route, params={**selection, "preferences": json.dumps(preferences)}),
        client.post(route, json=confirmed_request({**selection, "preferences": preferences})),
    ):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "UNSUPPORTED_ADVICE_REQUEST"
        assert "already in the member's squad" in response.json()["error"]["message"]
    assert not backend.queue.jobs()


def test_llmopt_replans_after_a_frozen_wildcard_and_keeps_the_following_lineup(
    tmp_path, monkeypatch
):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 3, "chip": "wildcard"}
    preferences = {"week_rules": [{"week": 1, "rules": {"buy_players": [1007]}}]}

    def solve(rules):
        accepted = client.post(route, json=confirmed_request({**selection, "preferences": rules}))
        assert accepted.status_code == 202, accepted.text
        assert _work(backend) == 1
        served = client.get(route, params={**selection, "preferences": json.dumps(rules)})
        assert served.status_code == 200, served.text
        return served.json()["payload"]["plan_weeks"]

    original = solve(preferences)

    def decision(offset, row):
        return {
            "week": offset,
            "transfers_in": sorted(p["player_id"] for p in row["transfers_in"]),
            "transfers_out": sorted(p["player_id"] for p in row["transfers_out"]),
            "chip": row["chip"],
            "starting_xi": sorted(p["player_id"] for p in row["lineup"]["starting_xi"]),
            "captain": row["lineup"]["captain"]["player_id"],
        }

    frozen = [decision(offset, row) for offset, row in enumerate(original[:2], 1)]
    assert frozen[0]["chip"] == "wildcard" and 1007 in frozen[0]["transfers_in"]
    floor = max(1, original[-1]["bank_after_tenths"])
    alternative = solve({"frozen_weeks": frozen, "min_bank": {"tenths": floor, "week": 3}})
    assert [decision(offset, row) for offset, row in enumerate(alternative[:2], 1)] == frozen
    assert alternative[2]["bank_after_tenths"] >= floor
    assert all(len(row["lineup"]["starting_xi"]) == 11 for row in alternative)


def test_frozen_paid_moves_can_exceed_the_default_advice_cap_only_in_that_week(
    tmp_path, monkeypatch
):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    preferences = {
        "frozen_weeks": [
            {"week": 1, "transfers_in": [1002, 1007], "transfers_out": [1001, 1011], "chip": None}
        ]
    }
    selection = {"strategy": "saf-puan", "window": 3}
    accepted = client.post(route, json=confirmed_request({**selection, "preferences": preferences}))
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    served = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    first, *later = payload["plan_weeks"]
    assert {player["player_id"] for player in first["transfers_in"]} == {1002, 1007}
    assert {player["player_id"] for player in first["transfers_out"]} == {1001, 1011}
    assert first["free_transfers_before"] == 1
    assert first["transfer_hit_points"] == 4
    assert all(len(week["transfers_in"]) <= 1 for week in later)
    assert WINDOW_TRANSFER_CAP_LIMIT not in payload["stated_limits"]


def test_price_scenario_refuses_the_unfunded_old_transfer_and_can_reoptimize(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 1}
    fixed = {
        "frozen_weeks": [{"week": 1, "transfers_in": [1007], "transfers_out": [1011], "chip": None}]
    }

    def run(preferences):
        accepted = client.post(
            route, json=confirmed_request({**selection, "preferences": preferences})
        )
        assert accepted.status_code == 202, accepted.text
        assert _work(backend) == 1
        job = client.get(f"/api/v1/advice-jobs/{accepted.json()['job_id']}").json()
        result = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
        return job, result

    job, baseline = run(fixed)
    assert job["status"] == "completed" and baseline.status_code == 200, job
    original = baseline.json()["payload"]["plan_weeks"][0]
    assert {p["player_id"] for p in original["transfers_in"]} == {1007}
    scenario = {
        "kind": "price_increase",
        "player_id": 1007,
        "tenths": original["bank_after_tenths"] + 1,
    }
    job, replay = run({**fixed, "scenario": scenario})
    assert job["status"] == "failed" and job["error_code"] == "PLAN_NOT_FOUND", job
    assert replay.status_code == 204

    job, reoptimized = run({"scenario": scenario})
    assert job["status"] == "completed" and reoptimized.status_code == 200, job
    payload = reoptimized.json()["payload"]
    assert payload["preferences"]["scenario"] == scenario
    changed = payload["plan_weeks"][0]
    assert (
        {p["player_id"] for p in changed["transfers_in"]},
        {p["player_id"] for p in changed["transfers_out"]},
    ) != ({1007}, {1011})
    assert changed["bank_after_tenths"] >= 0
    assert (
        "Prices are held at the captured values; no price change is modelled."
        not in payload["stated_limits"]
    )
    assert (
        client.get(route, params={**selection, "preferences": json.dumps(fixed)}).content
        == baseline.content
    )


def test_preferences_round_trip_through_http_worker_cache(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    preferences = {
        "keep_players": [1001, 1004],
        "avoid_players": [],
        "no_hits": True,
        "save_chips": True,
    }
    body = {"strategy": "saf-puan", "window": 1, "preferences": preferences}
    response = client.post(
        route, json=confirmed_request(body), headers={"Idempotency-Key": "preferences:one"}
    )
    assert response.status_code == 202, response.text
    assert _work(backend) == 1
    result = client.get(
        route, params={"strategy": "saf-puan", "window": 1, "preferences": json.dumps(preferences)}
    )
    assert result.status_code == 200, result.text
    payload = result.json()["payload"]
    assert payload["preferences"] == preferences
    assert payload["transfer_hit_points"] == 0
    assert {1001, 1004} <= {p["player_id"] for p in payload["starting_xi"] + payload["bench"]}
    assert client.get(route, params={"strategy": "saf-puan", "window": 1}).status_code == 204
    conflict = client.post(
        route,
        json=confirmed_request({**body, "preferences": {"no_hits": False}}),
        headers={"Idempotency-Key": "preferences:one"},
    )
    assert conflict.status_code == 409
    invalid = client.post(
        route,
        json=confirmed_request(
            {**body, "preferences": {"keep_players": [1], "avoid_players": [1]}}
        ),
    )
    assert invalid.status_code == 422
    # Ids the capture does not have for this member are refused before a job exists:
    # 1002 is on the roster but not in the fifteen, 1025 is not on the roster at all.
    jobs_before = backend.queue.jobs()
    for unknown in (
        {"keep_players": [1002]},
        {"avoid_players": [1025]},
        {"include_players": [1025]},
        {"club_counts": [{"club": "Unknown Club", "count": 2}]},
    ):
        refused = client.post(route, json=confirmed_request({**body, "preferences": unknown}))
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "UNSUPPORTED_ADVICE_REQUEST"
    assert backend.queue.jobs() == jobs_before
    for malformed in (None, "", []):
        invalid = client.post(route, json=confirmed_request({**body, "preferences": malformed}))
        assert invalid.status_code == 422
        invalid_read = client.get(
            route,
            params={"strategy": "saf-puan", "window": 1, "preferences": json.dumps(malformed)},
        )
        assert invalid_read.status_code == 422
    assert (
        client.get(
            route, params={"strategy": "saf-puan", "window": 1, "preferences": ""}
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("new_preferences", "target"),
    [
        ({"hold_transfers": True}, None),
        ({"include_players": [1007]}, 1007),
    ],
)
def test_llmopt_constraints_round_trip_through_the_advice_worker(
    confirmed_running, new_preferences, target
):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    preferences = {"no_hits": True, "save_chips": True, **new_preferences}
    selection = {"strategy": "saf-puan", "window": 1}
    submitted = client.post(
        route, json=confirmed_request({**selection, "preferences": preferences})
    )
    assert submitted.status_code == 202, submitted.text
    assert _work(backend) == 1
    served = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["preferences"] == {"keep_players": [], "avoid_players": [], **preferences}
    assert isinstance(payload["bank_after_tenths"], int) and payload["bank_after_tenths"] >= 0
    assert payload["free_transfers_after"] == payload["plan_weeks"][0]["free_transfers_after"]
    assert payload["transfer_hit_points"] == 0
    if target is not None:
        assert [player["player_id"] for player in payload["plan_weeks"][0]["transfers_in"]] == [
            target
        ]
    else:
        assert payload["moves"] == []
        assert payload["free_transfers_after"] == 2


def test_weekly_rules_reach_the_solver_and_cached_three_week_plan(tmp_path, monkeypatch):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    preferences = {
        "week_rules": [
            {"week": 1, "rules": {"hold_transfers": True}},
            {"week": 2, "rules": {"buy_players": [1002]}},
        ],
        "max_hit_points": 4,
    }
    too_short = client.post(
        route,
        json=confirmed_request({"strategy": "saf-puan", "window": 1, "preferences": preferences}),
    )
    assert too_short.status_code == 422
    assert not backend.queue.jobs()

    selection = {"strategy": "saf-puan", "window": 3}
    submitted = client.post(
        route, json=confirmed_request({**selection, "preferences": preferences})
    )
    assert submitted.status_code == 202, submitted.text
    assert _work(backend) == 1
    served = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["preferences_scope"] == "selected_weeks"
    assert payload["preferences"] == DecisionPreferences.parse(preferences).payload()
    assert payload["window"] == 3 and payload["moves"] == []
    first, second, third = payload["plan_weeks"]
    assert [first["gameweek"], second["gameweek"], third["gameweek"]] == [2, 3, 4]
    assert first["transfers_in"] == first["transfers_out"] == []
    assert first["free_transfers_after"] == 2
    assert 1002 in {player["player_id"] for player in second["transfers_in"]}
    assert len(second["transfers_in"]) >= 2  # Club 2 was already at its squad limit.
    assert sum(row["transfer_hit_points"] for row in payload["plan_weeks"]) <= 4


def test_llmopt_resource_variants_return_distinct_legal_first_actions(tmp_path, monkeypatch):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 3}
    required = {"keep_players": [1001], "no_hits": True}

    def ask(preferences):
        queued = client.post(
            route, json=confirmed_request({**selection, "preferences": preferences})
        )
        assert queued.status_code == 202, queued.text
        assert _work(backend) == 1
        response = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
        assert response.status_code == 200, response.text
        return queued.json()["job_id"], response.json()["payload"]

    base_id, base = ask(required)
    assert base["plan_weeks"][0]["transfers_in"]
    roll_id, roll = ask({**required, "hold_opening_transfers": True})
    floor = base["bank_after_tenths"] + 1
    cash_id, cash = ask({**required, "min_opening_bank_tenths": floor})
    assert len({base_id, roll_id, cash_id}) == 3
    assert roll["plan_weeks"][0]["transfers_in"] == roll["plan_weeks"][0]["transfers_out"] == []
    assert roll["free_transfers_after"] > base["free_transfers_after"]
    assert cash["bank_after_tenths"] >= floor
    actions = {
        tuple(sorted(player["player_id"] for player in row["plan_weeks"][0]["transfers_in"]))
        for row in (base, roll, cash)
    }
    assert len(actions) == 3
    for candidate in (base, roll, cash):
        assert candidate["source_snapshot_id"] == base["source_snapshot_id"]
        assert candidate["preferences"]["keep_players"] == [1001]
        assert candidate["preferences"]["no_hits"] is True
        assert [row["gameweek"] for row in candidate["plan_weeks"]] == [2, 3, 4]
        assert all(row["transfer_hit_points"] == 0 for row in candidate["plan_weeks"])
        assert all(len(row["transfers_in"]) <= 1 for row in candidate["plan_weeks"])
        assert 1001 in {
            player["player_id"] for player in candidate["starting_xi"] + candidate["bench"]
        }


def test_llmopt_prices_a_preference_on_the_same_three_week_net_points_basis(tmp_path, monkeypatch):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 3}
    first_week = {"week": 1, "rules": {"hold_transfers": True}}
    hard = {"net_points_priority": True, "no_hits": True, "week_rules": [first_week]}

    def solve(preferences):
        queued = client.post(
            route, json=confirmed_request({**selection, "preferences": preferences})
        )
        assert queued.status_code == 202, queued.text
        assert _work(backend) == 1
        response = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
        assert response.status_code == 200, response.text
        return queued.json()["job_id"], response.json()["payload"]

    base_id, base = solve(hard)
    soft_week = {"week": 2, "rules": {"buy_players": [1002]}}
    preference_id, preference = solve({**hard, "week_rules": [first_week, soft_week]})
    assert base_id != preference_id
    totals = []
    for payload in (base, preference):
        assert payload["solver_status"] == "OPTIMAL"
        assert payload["preferences"]["net_points_priority"] is True
        assert payload["preferences"]["no_hits"] is True
        assert payload["source_snapshot_id"] == base["source_snapshot_id"]
        assert [row["gameweek"] for row in payload["plan_weeks"]] == [2, 3, 4]
        assert payload["plan_weeks"][0]["transfers_in"] == []
        totals.append(
            sum(
                row["expected_points"] - row["transfer_hit_points"] for row in payload["plan_weeks"]
            )
        )
    assert totals[0] >= totals[1] - 1e-9
    assert 1002 in {player["player_id"] for player in preference["plan_weeks"][1]["transfers_in"]}


def test_llmopt_wildcard_rebuilds_the_squad_under_player_preferences(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 1, "chip": "wildcard"}
    preferences = {"include_players": [1007], "no_hits": True}
    submitted = client.post(
        route, json=confirmed_request({**selection, "preferences": preferences})
    )
    assert submitted.status_code == 202, submitted.text
    assert _work(backend) == 1
    served = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["chip"] == "wildcard"
    assert payload["chip_strategy"]["selected_chip"] == "wildcard"
    assert payload["plan_weeks"][0]["chip"] == "wildcard"
    chosen = {row["player_id"] for row in payload["starting_xi"] + payload["bench"]}
    assert len(chosen) == 15
    assert 1007 in chosen and 1007 not in SQUAD_CODES
    assert payload["transfer_hit_points"] == 0
    assert payload["bank_after_tenths"] >= 0


def test_llmopt_wildcard_chooses_club_signings_without_player_ids(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 1, "chip": "wildcard"}
    preferences = {
        "club_counts": [
            {"club": "Club 2", "count": 2, "scope": "transfers_in"},
            {"club": "Club 1", "count": 2},
        ],
        "no_hits": True,
    }
    submitted = client.post(
        route, json=confirmed_request({**selection, "preferences": preferences})
    )
    assert submitted.status_code == 202, submitted.text
    assert _work(backend) == 1
    served = client.get(route, params={**selection, "preferences": json.dumps(preferences)})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["chip"] == "wildcard"
    assert payload["preferences"]["club_counts"] == preferences["club_counts"][::-1]
    chosen = {player["player_id"] for player in payload["starting_xi"] + payload["bench"]}
    signings = {player["player_id"] for player in payload["plan_weeks"][0]["transfers_in"]}
    assert len(chosen) == 15
    assert signings == chosen - set(SQUAD_CODES)
    assert len(signings & {1002, 1005, 1021}) == 2  # The three available Club 2 players.
    assert len(chosen & {1001, 1004, 1010, 1012, 1018, 1020}) == 2  # Club 1 roster.
    assert payload["transfer_hit_points"] == 0
    assert payload["bank_after_tenths"] >= 0


@pytest.mark.parametrize("dated_purchase", [False, True])
def test_impossible_llmopt_plan_returns_the_public_no_plan_code(confirmed_running, dated_purchase):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    # Club 2 is already full. Buying its goalkeeper and making room for him by
    # selling an outfield player from that club exceeds this squad's one free move.
    requirement = (
        {"week_rules": [{"week": 1, "rules": {"buy_players": [1002]}}]}
        if dated_purchase
        else {"include_players": [1002]}
    )
    submitted = client.post(
        route,
        json=confirmed_request(
            {
                "strategy": "saf-puan",
                "window": 1,
                "preferences": {**requirement, "no_hits": True},
            }
        ),
    )
    assert submitted.status_code == 202, submitted.text
    assert _work(backend) == 1
    job = client.get(f"/api/v1/advice-jobs/{submitted.json()['job_id']}")
    assert job.json()["status"] == "failed"
    assert job.json()["error_code"] == "PLAN_NOT_FOUND"
    assert job.json()["infeasibility"]["repairs"] == (
        [{"kind": "release_purchase", "player_id": 1002, "week": 1}] if dated_purchase else []
    )
    assert "INFEASIBLE" not in job.text


def test_llmopt_proves_bank_shortfall_and_the_lower_floor_can_be_solved(confirmed_running):
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 1}
    common = {"hold_transfers": True, "no_hits": True}

    def submit(preferences):
        accepted = client.post(
            route, json=confirmed_request({**selection, "preferences": preferences})
        )
        assert accepted.status_code == 202, accepted.text
        assert _work(backend) == 1
        return client.get(f"/api/v1/advice-jobs/{accepted.json()['job_id']}").json()

    assert submit(common)["status"] == "completed"
    baseline = client.get(route, params={**selection, "preferences": json.dumps(common)})
    reachable = baseline.json()["payload"]["plan_weeks"][0]["bank_after_tenths"]
    impossible = {**common, "min_bank": {"tenths": reachable + 5}}
    failure = submit(impossible)
    assert failure["error_code"] == "PLAN_NOT_FOUND"
    assert failure["infeasibility"] == {
        "bank": {"required": reachable + 5, "reachable": reachable, "exact": True},
        "repairs": [{"kind": "lower_bank_floor", "tenths": reachable}],
    }
    if reachable:
        assert submit({**common, "min_bank": {"tenths": reachable}})["status"] == "completed"
    else:
        assert baseline.status_code == 200


def test_llmopt_only_offers_a_deferral_witness_with_other_rules_preserved(tmp_path, monkeypatch):
    backend = _deployment(
        tmp_path, monkeypatch, llmopt_vnext=True, llmopt_vnext_three_week=True, last_gameweek=4
    )["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    selection = {"strategy": "saf-puan", "window": 3}
    common = {"no_hits": True, "keep_players": [1003]}
    original = {**common, "week_rules": [{"week": 1, "rules": {"buy_players": [1002, 1007]}}]}
    accepted = client.post(route, json=confirmed_request({**selection, "preferences": original}))
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    failed = client.get(f"/api/v1/advice-jobs/{accepted.json()['job_id']}").json()
    assert failed["error_code"] == "PLAN_NOT_FOUND"
    assert failed["infeasibility"] == {
        "repairs": [{"kind": "defer_purchase", "player_id": 1002, "from_week": 1, "to_week": 2}]
    }

    repaired = {
        **common,
        "week_rules": [
            {"week": 1, "rules": {"buy_players": [1007]}},
            {"week": 2, "rules": {"buy_players": [1002]}},
        ],
    }
    accepted = client.post(route, json=confirmed_request({**selection, "preferences": repaired}))
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    solved = client.get(route, params={**selection, "preferences": json.dumps(repaired)})
    assert solved.status_code == 200, solved.text
    first, second, last = solved.json()["payload"]["plan_weeks"]
    assert [p["player_id"] for p in first["transfers_in"]] == [1007]
    assert 1002 in {p["player_id"] for p in second["transfers_in"]}
    for week in (first, second, last):
        lineup = week["lineup"]
        assert week["transfer_hit_points"] == 0
        assert 1003 in {p["player_id"] for p in lineup["starting_xi"] + lineup["bench"]}


@pytest.mark.parametrize("error_kind", ["unknown", "wall_clock"])
def test_unfinished_llmopt_search_has_no_preference_diagnosis(
    confirmed_running, monkeypatch, error_kind
):
    from squadopt.live.transfers import HorizonNoSolutionError
    from squadopt.optimization import SolverExecutionError, SolverStatus

    def unfinished(*args, **kwargs):
        if error_kind == "unknown":
            raise HorizonNoSolutionError("private solver state", status=SolverStatus.UNKNOWN)
        raise SolverExecutionError("private wall-clock details")

    monkeypatch.setattr(worker_module, "advise_menu_entry", unfinished)
    backend = confirmed_running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    accepted = client.post(
        route,
        json=confirmed_request(
            {"strategy": "saf-puan", "window": 1, "preferences": {"min_bank": {"tenths": 90}}}
        ),
    )
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    failed = client.get(f"/api/v1/advice-jobs/{accepted.json()['job_id']}")
    assert failed.json()["error_code"] == "ADVICE_FAILED"
    assert "infeasibility" not in failed.json()
    assert "private" not in failed.text


def _export_top100(
    running: dict[str, Any], artifact_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = running["backend"]
    context = backend.contexts.current()
    assert context is not None
    capture = backend.contexts.capture(context)
    directory = artifact_root / "phase_b"
    directory.mkdir(parents=True, exist_ok=True)
    top100_tests._artifact(
        directory,
        monkeypatch,
        capture.inputs,
        capture.projection,
        top100_tests._favoured(capture.projection, list(SQUAD_CODES)),
    )


def _menu_address(**fields: Any) -> MenuRequest:
    return MenuRequest(season=SEASON, gameweek=2, league_id=LEAGUE_ID, entry_id=ENTRY_ID, **fields)


def test_the_count_starts_at_zero_and_counts_each_document_once() -> None:
    """Only the documents it was started with, each once; a lost write never stops the job."""

    plain = _menu_address(window=3)
    asked = replace(plain, top100_weight=20)
    written: list[tuple[int, int]] = []
    refusals: dict[int, Exception] = {
        0: QueueLockTimeout("busy"),
        1: AdviceLeaseLostError("gone"),
    }

    def record(job: AdviceJob, *, done: int, total: int) -> None:
        assert job.job_id == "advice-0123456789abcdef-1"
        if done in refusals:
            raise refusals.pop(done)
        written.append((done, total))

    count = worker_module._DocumentCount(_job("e" * 64), (plain, asked), record)
    count.solved(_menu_address())  # not one it has to solve
    count.solved(plain)
    count.solved(plain)  # solved again by a nested call: still one document
    count.solved(asked)
    assert refusals == {}  # both lost writes were tried, and neither stopped the count
    assert written == [(2, 2)]


def test_a_job_counts_the_documents_it_solves_and_the_view_serves_the_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A weighted window first needs its setting-zero plan, unless it is cached."""

    artifact_root = tmp_path / "artifacts"
    running = _deployment(tmp_path, monkeypatch, last_gameweek=4, artifact_root=artifact_root)
    _export_top100(running, artifact_root, monkeypatch)
    backend = running["backend"]
    # Each assertion reads the current queue, including after the last job completed.
    monkeypatch.setattr(backend.liveness, "_recheck", 0.0)
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    plain = {"strategy": COMPUTED_MODE, "window": 3}

    def ask_and_work(body: dict[str, Any]) -> list[tuple[str, object, object]]:
        accepted = client.post(route, json=body)
        assert accepted.status_code == 202, accepted.text
        view_route = f"/api/v1/advice-jobs/{accepted.json()['job_id']}"
        queued = client.get(view_route).json()
        assert (queued["status"], queued["queue_position"], queued["progress"]) == (
            "queued",
            0,
            None,
        )
        seen: list[tuple[str, object, object]] = []

        def record(job: AdviceJob, *, done: int, total: int) -> None:
            backend.queue.record_progress(job, done=done, total=total)
            view = client.get(view_route).json()
            seen.append((view["status"], view["progress"], view["queue_position"]))

        compute = build_advice_compute(
            backend.contexts,
            backend.job_specs,
            runs=backend.runs,
            cache=backend.cache,
            progress=record,
        )
        done = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
        assert done is not None and done.status == "completed", done
        finished = client.get(view_route).json()
        assert (finished["status"], finished["progress"], finished["queue_position"]) == (
            "completed",
            None,
            None,
        )
        assert not (backend.config.queue_root / f"{done.job_id}.progress").exists()
        return seen

    # Nothing held: the plain window first, then the asked one.
    assert ask_and_work({**plain, "top100_weight": 20}) == [
        ("running", {"done": 0, "total": 2}, None),
        ("running", {"done": 1, "total": 2}, None),
        ("running", {"done": 2, "total": 2}, None),
    ]
    # The plain window is asked for and cached; a second setting now has one to solve.
    assert ask_and_work(plain) == [
        ("running", {"done": 0, "total": 1}, None),
        ("running", {"done": 1, "total": 1}, None),
    ]
    assert ask_and_work({**plain, "top100_weight": 50}) == [
        ("running", {"done": 0, "total": 1}, None),
        ("running", {"done": 1, "total": 1}, None),
    ]


def test_a_member_asks_for_a_top100_setting_and_gets_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """POST with a setting, worker, GET with the same query: the switched-on button."""

    artifact_root = tmp_path / "artifacts"
    running = _deployment(tmp_path, monkeypatch, artifact_root=artifact_root)
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW, "top100_weight": 20}
    capabilities = f"/api/v1/leagues/{LEAGUE_ID}/capabilities"

    # Configured, but the week's export has not landed: refused by name, nothing queued.
    early = client.post(route, json=body)
    assert early.status_code == 422
    assert early.json()["error"]["code"] == "TOP100_INPUTS_UNAVAILABLE"
    assert client.get(capabilities).json()["top100"] == {"available": False, "weights": [0]}
    assert backend.queue.jobs() == ()

    # The export lands and both processes notice without a restart.
    _export_top100(running, artifact_root, monkeypatch)
    assert client.get(capabilities).json()["top100"]["available"] is True

    accepted = client.post(route, json=body)
    assert accepted.status_code == 202, accepted.text
    assert _work(backend) == 1
    finished = client.get(f"/api/v1/advice-jobs/{accepted.json()['job_id']}").json()
    assert finished["status"] == "completed", finished

    served = client.get(route, params=body)
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["top100"]["weight"] == 20
    assert payload["top100"]["table_sha256"] == "c" * 64
    assert payload["mode"] == COMPUTED_MODE and payload["window"] == COMPUTED_WINDOW
    assert payload["expected_points_cost"] >= 0

    # The same ask again is a hit; the plain plan is a different address, still uncomputed.
    again = client.post(route, json=body)
    assert again.status_code == 200 and again.content == served.content
    plain = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW}
    assert client.get(route, params=plain).status_code == 204

    # It is the batch's document: the same producer, the same inputs, the same payload.
    context = backend.contexts.current()
    capture = backend.contexts.capture(context)
    assert capture.top100_counts is not None
    direct = advise_with_top100(
        AdviseEntryRequest(season=SEASON, gameweek=2, league_id=LEAGUE_ID, entry_id=ENTRY_ID),
        weight=20,
        counts=capture.top100_counts,
        provider=capture.provider,
        inputs=capture.inputs,
        projection=capture.projection,
        rules=capture.rules,
    ).payload
    assert capture.inputs.official_information is not None
    direct["official_information"] = capture.inputs.official_information.public_record(
        worker_module._advice_player_ids(direct)
    )
    assert payload == json.loads(json.dumps(direct))


def test_without_the_inputs_configured_a_setting_is_refused_by_name(
    running: dict[str, Any],
) -> None:
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    for body, code in (
        ({"top100_weight": 20}, "TOP100_INPUTS_UNAVAILABLE"),
        ({"managers_word": True}, "MANAGERS_WORD_UNAVAILABLE"),
    ):
        refused = client.post(route, json={"strategy": COMPUTED_MODE, "window": 1, **body})
        assert refused.status_code == 422
        assert refused.json()["error"]["code"] == code
        read = client.get(route, params={"strategy": COMPUTED_MODE, "window": 1, **body})
        assert read.status_code == 422 and read.json()["error"]["code"] == code
    assert backend.queue.jobs() == ()
    # Nothing was projected to find that out: the api stays the reader it was.
    assert backend.contexts._context is None


def test_a_job_accepted_against_one_export_is_not_computed_from_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    artifact_root = tmp_path / "artifacts"
    running = _deployment(tmp_path, monkeypatch, artifact_root=artifact_root)
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW, "top100_weight": 20}
    _export_top100(running, artifact_root, monkeypatch)
    first = client.post(route, json=body)
    assert first.status_code == 202

    # Ops replaces the week's export before the worker reaches the job.
    patched = switches_module_top100.read_player_evidence_artifact

    def replaced(*paths: Any) -> Any:
        evidence = patched(*paths).copy()
        evidence.attrs.update({**patched(*paths).attrs, "table_sha256": "9" * 64})
        return evidence

    monkeypatch.setattr(switches_module_top100, "read_player_evidence_artifact", replaced)
    table = next((artifact_root / "phase_b").glob("*.csv"))
    table.write_text("replaced", encoding="utf-8")

    assert _work(backend) == 1
    view = client.get(f"/api/v1/advice-jobs/{first.json()['job_id']}").json()
    assert (view["status"], view["error_code"]) == ("failed", "SWITCH_INPUTS_CHANGED")
    # Asking again is answered from the export that is there now, at its own address.
    second = client.post(route, json=body)
    assert second.status_code == 202 and second.json()["job_id"] != first.json()["job_id"]
    assert _work(backend) == 1
    assert client.get(route, params=body).json()["payload"]["top100"]["table_sha256"] == "9" * 64


def test_a_member_switches_the_managers_word_on_and_gets_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    artifact_root = tmp_path / "artifacts"
    fixture = tmp_path / "club_news.fixture.json"
    fixture.write_text("{}", encoding="utf-8")
    running = _deployment(
        tmp_path, monkeypatch, artifact_root=artifact_root, club_news_source=fixture
    )
    backend = running["backend"]
    table, manifest = rotation_artifact(
        artifact_root / "rotation", SEASON, 2, running["snapshot_id"]
    )
    table.parent.mkdir(parents=True)
    table.write_text("rows", encoding="utf-8")
    # This is the valid fixture-source branch: its only contributing capture is
    # the exact decision capture, and the resolved words name that configured file.
    manifest.write_text(
        json.dumps(
            {
                "table_sha256": "7" * 64,
                "season": SEASON,
                "target_gameweek": 2,
                "roster_snapshot_id": running["snapshot_id"],
                "source_snapshot_ids": [running["snapshot_id"]],
            }
        ),
        encoding="utf-8",
    )
    words = replace(
        top100_tests._words(STARTING_ELEVEN[-1]),
        source_label=fixture.name,
        evidence_table=table.name,
    )
    monkeypatch.setattr(switches_module, "load_manager_words", lambda *_a, **_k: words)

    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    route = f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice"
    body = {"strategy": COMPUTED_MODE, "window": COMPUTED_WINDOW, "managers_word": True}
    capabilities = client.get(f"/api/v1/leagues/{LEAGUE_ID}/capabilities").json()
    assert capabilities["managers_word"] == {"available": True}
    assert capabilities["top100"]["available"] is False

    accepted = client.post(route, json=body)
    assert accepted.status_code == 202, accepted.text
    job = backend.queue.load(accepted.json()["job_id"])
    assert backend.job_specs.get(job.cache_key).switches == {
        "managers_word": {
            "rule_version": MANAGERS_WORD_RULE_VERSION,
            "rotation_table_sha256": "7" * 64,
            "source_kind": words.source_kind,
            "source_label": words.source_label,
        }
    }
    assert _work(backend) == 1
    served = client.get(route, params={**body, "managers_word": "true"})
    assert served.status_code == 200, served.text
    payload = served.json()["payload"]
    assert payload["evidence"]["kind"] == "managers_word"
    assert STARTING_ELEVEN[-1] not in {p["player_id"] for p in payload["starting_xi"]}
    # With the word and a setting together there are no counts here: refused by name.
    both = client.post(route, json={**body, "top100_weight": 5})
    assert both.status_code == 422
    assert both.json()["error"]["code"] == "TOP100_INPUTS_UNAVAILABLE"


@pytest.mark.parametrize("chip", [None, "bboost"])
def test_a_selection_the_planner_cannot_solve_is_named_and_its_diagnostic_is_not_served(
    running: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    chip: str | None,
) -> None:
    """The jobs endpoint is public: it names the outcome and carries none of the solver's text."""

    from squadopt.application.advice_menu import PLAN_NOT_FOUND_ERRORS

    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    diagnostic = "deterministic time used was 12.0, relative gap was 0.31"

    def no_plan(*_args: Any, **_kwargs: Any) -> dict[str, object]:
        raise PLAN_NOT_FOUND_ERRORS[1](diagnostic)

    monkeypatch.setattr(worker_module, "advise_menu_entry", no_plan)
    accepted = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1, **({"chip": chip} if chip else {})},
    )
    assert accepted.status_code == 202, accepted.text
    compute = build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs)
    job = run_advice_worker_once(backend.queue, backend.cache, compute, at_utc=_now_stamp())
    assert job is not None and job.status == "failed"
    assert job.error is not None and job.error.code == "PLAN_NOT_FOUND"
    assert "deterministic" not in job.error.message and "gap" not in job.error.message
    served = client.get(f"/api/v1/advice-jobs/{job.job_id}")
    assert served.json()["error_code"] == "PLAN_NOT_FOUND"
    assert "deterministic" not in served.text


def test_chip_entry_error_is_private_through_the_real_menu_branch(
    running: dict[str, Any], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    import squadopt.application.advice_menu as menu
    from squadopt.platform.advice_observability import AdviceLog

    diagnostic = "Entry 987654 re-adds to 123.456 points but planner counted 234.567"

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise EntryError(diagnostic)

    monkeypatch.setattr(menu, "advise_with_chip", fail)
    backend = running["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    response = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1, "chip": "bboost"},
    )
    assert response.status_code == 202, response.text
    logger = logging.getLogger("test.chip-refusal")
    with caplog.at_level(logging.INFO, logger=logger.name):
        job = run_advice_worker_once(
            backend.queue,
            backend.cache,
            build_advice_compute(backend.contexts, backend.job_specs, runs=backend.runs),
            at_utc=_now_stamp(),
            log=AdviceLog("worker", logger=logger),
        )
    assert job is not None and job.status == "failed"
    served = client.get(f"/api/v1/advice-jobs/{job.job_id}")
    assert served.json()["error_code"] == "PLAN_NOT_FOUND"
    for detail in ("987654", "re-adds", "123.456", "234.567"):
        assert detail not in served.text
    assert diagnostic in caplog.text


def test_accepted_chip_with_artifacts_does_not_prepare_a_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _deployment(tmp_path, monkeypatch, artifact_root=tmp_path / "artifacts")
    backend = state["backend"]
    client = TestClient(app_for_capture(backend, world_module.GW2_CAPTURED_AT))
    response = client.post(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/{ENTRY_ID}/advice",
        json={"strategy": COMPUTED_MODE, "window": 1, "chip": "bboost"},
    )
    assert response.status_code == 202, response.text
    assert backend.contexts._context is None


def test_the_injury_facts_asked_for_are_the_members_own_players_first() -> None:
    """The source answers fifty identities at most; the squad is never the part left out."""

    own_ids = list(range(9001, 9016))
    advice = {
        "starting_xi": [{"player_id": i} for i in own_ids[:11]],
        "bench": [{"player_id": i} for i in own_ids[11:]],
        "captain": {"player_id": own_ids[0]},
        "vice_captain": {"player_id": own_ids[1]},
        "moves": [{"player_out": {"player_id": own_ids[2]}, "player_in": {"player_id": 9050}}],
        # A rival eleven and plan weeks naming sixty players with lower ids than the squad.
        "rival_lineup": [{"player_id": i} for i in range(1, 61)],
    }
    asked = worker_module._injury_fact_ids(advice)
    assert len(asked) == 50
    assert set(own_ids) <= set(asked) and 9050 in asked
    assert asked[: len(own_ids) + 1] == [*own_ids, 9050]
    assert asked[len(own_ids) + 1 :] == list(range(1, 50 - len(own_ids)))

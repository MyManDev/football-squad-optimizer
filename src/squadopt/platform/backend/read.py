"""Wire the capture identity, admission and queue used by both processes.

Only the worker needs a run work journal. Reading switched-on artifacts can explicitly
ask for a projection, once per capture, through the same computation the worker uses.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from squadopt.contracts.advice_options import MEMBER_WINDOWS
from squadopt.contracts.advice_selection import (
    COMPUTED_MODE,
    COMPUTED_WINDOW,
    STRATEGY_BANDS,
    advice_capabilities,
    menu_capabilities,
)
from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
from squadopt.data.member_inputs import (
    AdviseEntryRequest,
    CapturePicksProvider,
    SeasonRules,
    held_member_chips,
    held_member_squad,
    read_season_rules,
)
from squadopt.data.sources import FPL_LIVE_SOURCE
from squadopt.platform.advice_cache import FileAdviceCache
from squadopt.platform.advice_job_spec import AdviceJobSpecStore, FileAdviceJobSpecStore
from squadopt.platform.advice_observability import AdviceLog, AdviceMetrics, readiness_report
from squadopt.platform.advice_plan_cache import PlanAdviceCache
from squadopt.platform.advice_read import (
    AdviceBackendNotReadyError,
    AdviceReadStore,
    AdviceRequestContext,
    FileLeagueDirectory,
    PreferencePlayers,
)
from squadopt.platform.advice_submit import AdviceSubmitService, FixedWindowRateLimiter
from squadopt.platform.backend.capture_identity import (
    CaptureIdentity,
    handoff_fingerprint_for,
    latest_snapshot_id,
    load_capture_identity,
)
from squadopt.platform.backend.config import (
    DEFAULT_PROBE_RECHECK_SECONDS,
    BackendConfig,
    repository_commit,
)
from squadopt.platform.backend.run_admission import FileRunAdmissionStore
from squadopt.platform.backend.switch_identity import AdviceSwitchInputs
from squadopt.platform.file_advice_queue import FileJobQueue
from squadopt.platform.public_entry_advice import PublicEntryAdviceReader
from squadopt.platform.public_entry_inputs import PublicEntryInputs
from squadopt.platform.storage.store_probe import StoreProbeResult, probe_store
from squadopt.platform.worker_heartbeat import WorkerLiveness

if TYPE_CHECKING:
    from squadopt.platform.capture_context import AdviceCaptureContext


def computable_strategies() -> dict[str, bool]:
    """Every strategy this deployment computes, mapped to whether it needs a rival.

    Derived from the catalogue rather than listed, and derived with **the same condition
    ``advise_entry`` applies** — a band that reaches the solver. A read side that admitted
    a strategy the writer refuses would accept requests nobody can ever answer.
    """

    return {slug: value.requires_rival for slug, value in advice_capabilities().items()}


def configuration_fingerprint(
    *, transfer_packages: bool = False, package_gate: bool = False
) -> str:
    """SHA-256 of the settings that can change an answer.

    Paths are deliberately absent. Where the store is mounted is deployment placement, not
    computation: moving the mount must not invalidate a cache whose entries are still
    correct. What is here is what a different value of would make an old answer wrong —
    the served document's contract, the computed mode and window, and the catalogue's
    bands, which are the constraints the solver actually receives.

    The two switches' rule versions (``TOP100_PRICE_BASIS``, ``MANAGERS_WORD_RULE_VERSION``)
    are deliberately **not** here. This digest is in every plain key already written, so
    adding a field would orphan all of them to version something a plain answer never
    used. They are hashed into the switched-on part of a key instead
    (``advice_switches.switch_identity``), where they reach exactly the answers they can
    change.
    """

    document = {
        "contract_version": "backend_configuration_v1",
        "advice_document_contract": LEAGUE_VIEW_CONTRACT_VERSION,
        "computed_mode": COMPUTED_MODE,
        "computed_window": COMPUTED_WINDOW,
        "strategy_bands": {slug: list(band) for slug, band in STRATEGY_BANDS.items()},
    }
    if transfer_packages:
        document["transfer_packages"] = {
            "version": "transfer_packages_v1",
            "open_gate": package_gate,
        }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class CaptureContextProvider:
    """The current context, re-resolved cheaply and re-read only when it changes.

    ``current()`` runs inside a request, so it must be quick and it must never raise: a
    capture that cannot be read is a backend that is not ready, not a five-hundred on a
    member's page. The reason is kept for the operator, logged once per context rather
    than once per request.

    "Changed" means more than a new capture. A cache key is seven fields, and ops can
    republish a **corrected handoff for the capture already loaded** — same capture id,
    different projection. Keying the cache on the capture id alone made that correction
    invisible for the life of the process, so the handoff's fingerprint is re-read on
    every resolve. It is one small JSON; the expensive halves (the capture and its
    projection) stay cached behind it.

    Both processes use this class, which is what makes "the worker computes under the
    context the api validated" a property of the code rather than of a convention.
    """

    def __init__(
        self,
        config: BackendConfig,
        *,
        repository_commit: str,
        fingerprint: str,
        log: AdviceLog | None = None,
    ) -> None:
        self._config = config
        self._commit = repository_commit
        self._fingerprint = fingerprint
        self._plain = configuration_fingerprint()
        self._package_settings = {
            configuration_fingerprint(transfer_packages=True, package_gate=gate): (True, gate)
            for gate in (False, True)
        }
        self._recognized_fingerprints = {self._plain, *self._package_settings}
        self._log = log
        self._lock = threading.Lock()
        self._identity: CaptureIdentity | None = None
        self._context: AdviceCaptureContext | None = None
        self._switch_signature: tuple[object, ...] | None = None
        self._reported: dict[tuple[str, str], str] = {}
        self._directory = FileLeagueDirectory(config.site_data_root)
        self._chip_identity: CaptureIdentity | None = None
        self._chip_source: tuple[CapturePicksProvider, SeasonRules] | None = None
        self._chip_members: dict[tuple[int, int], tuple[str, ...] | None] = {}
        self._squad_identity: CaptureIdentity | None = None
        self._squad_source: tuple[CapturePicksProvider, frozenset[int], frozenset[str]] | None = (
            None
        )
        self._squad_members: dict[tuple[int, int], frozenset[int] | None] = {}

    def identity(self) -> CaptureIdentity | None:
        """The current capture's identity, reading it only when the capture changed."""

        published = self._directory.published_snapshot_id()
        published_id = None if published is None else published[0]
        latest_id = latest_snapshot_id(self._config.snapshot_root)
        if published is None:
            if self._directory.published_capture_unusable_reason is not None:
                self._report(
                    "advice_published_capture_unusable",
                    reason=self._directory.published_capture_unusable_reason,
                )
        else:
            self._reported.pop(("advice_published_capture_unusable", ""), None)
            held = self._identity
            if (
                held is None or held.context.capture_snapshot_id != published_id
            ) and handoff_fingerprint_for(
                self._config.handoff_root, published[1], published[2], published[0]
            ) is None:
                if published_id != latest_id:
                    self._report(
                        "advice_context_unreadable",
                        snapshot_id=published_id,
                        reason="The published capture has no unambiguous matching handoff.",
                    )
                published_id = None
        if published_id is None and latest_id is None:
            # Names the source, because the root is shared: it can hold cohort and
            # elite-picks captures and still hold nothing this adapter can serve advice
            # from. "No capture at all" would send an operator to look at the mount.
            self._report(
                "advice_context_absent",
                reason=f"no {FPL_LIVE_SOURCE} capture under the snapshot root",
            )
            return None
        for snapshot_id in dict.fromkeys((published_id, latest_id)):
            if snapshot_id is None:
                continue
            identity = self._identity_for(snapshot_id)
            if identity is not None:
                return identity
        return None

    def deadline_for(self, context: AdviceRequestContext) -> str:
        """The deadline of the exact capture and handoff resolved for this request."""

        identity = self._identity_for(context.capture_snapshot_id)
        if identity is None or not self.matches(identity, context):
            raise AdviceBackendNotReadyError("The resolved capture is no longer available.")
        return identity.inputs.deadline.deadline_utc

    def available_windows(self, context: AdviceRequestContext) -> tuple[int, ...]:
        """The supported windows whose consecutive deadlines are all in this capture."""

        with self._lock:
            identity = self._identity
        if identity is None or not self.matches(identity, context):
            identity = self._identity_for(context.capture_snapshot_id)
        if identity is None or not self.matches(identity, context):
            raise AdviceBackendNotReadyError("The resolved capture is no longer available.")
        gameweeks = identity.inputs.published_gameweeks
        return tuple(
            window
            for window in MEMBER_WINDOWS
            if gameweeks.issuperset(range(context.gameweek, context.gameweek + window))
        )

    def _identity_for(self, snapshot_id: str) -> CaptureIdentity | None:
        with self._lock:
            held = self._identity
            if held is not None and held.context.capture_snapshot_id == snapshot_id:
                published = handoff_fingerprint_for(
                    self._config.handoff_root,
                    held.context.season,
                    held.context.gameweek,
                    snapshot_id,
                )
                if published == held.context.projection_handoff_fingerprint:
                    return held
                # A handoff that cannot be confirmed counts as changed: falling through
                # rebuilds, and a rebuild that fails reports unready rather than serving
                # answers under a projection identity nobody can name any more.
                self._identity = None
                self._context = None
            try:
                identity = load_capture_identity(
                    snapshot_root=self._config.snapshot_root,
                    snapshot_id=snapshot_id,
                    handoff_root=self._config.handoff_root,
                    advice_contract_version=LEAGUE_VIEW_CONTRACT_VERSION,
                    repository_commit=self._commit,
                    configuration_fingerprint=self._fingerprint,
                    season=self._config.season,
                )
            except Exception as error:  # readiness, not a request failure
                self._report(
                    "advice_context_unreadable", snapshot_id=snapshot_id, reason=str(error)
                )
                return None
            self._identity = identity
            self._context = None  # the projection belongs to the capture that produced it
            self._reported.pop(("advice_context_unreadable", snapshot_id), None)
            if self._log is not None:
                self._log.event(
                    "advice_context_loaded",
                    snapshot_id=identity.context.capture_snapshot_id,
                    season=identity.context.season,
                    gameweek=identity.context.gameweek,
                )
            return identity

    def current(self) -> AdviceRequestContext | None:
        identity = self.identity()
        return None if identity is None else identity.context

    def window_context(self, context: AdviceRequestContext, window: int) -> AdviceRequestContext:
        if (
            context.configuration_fingerprint in self._package_settings
            and not self._config.workflow_enabled(window)
        ):
            return replace(context, configuration_fingerprint=self._plain)
        return context

    def matches(self, identity: CaptureIdentity, context: AdviceRequestContext) -> bool:
        """An admitted job pins its package calculation even if release permissions change."""
        if identity.context == context:
            return True
        fingerprint = context.configuration_fingerprint
        return (
            self._fingerprint in self._recognized_fingerprints
            and fingerprint in self._recognized_fingerprints
            and replace(context, configuration_fingerprint=self._fingerprint) == identity.context
        )

    def capture(self, context: AdviceRequestContext) -> AdviceCaptureContext | None:
        """The projected bundle for one **whole** context, or ``None`` if it is not current.

        The argument is the entire ``AdviceRequestContext`` rather than a capture id, and
        all seven fields enter the cache key. A recognized package fingerprint selects
        its recorded calculation on the same capture, handoff and commit. A match on capture
        alone could pair the key with a different deployment, configuration or handoff.
        """

        identity = self.identity()
        if identity is None or not self.matches(identity, context):
            return None
        with self._lock:
            held = self._context
            # The worker requests a projection for a job. A read process reaches this
            # boundary only if configured switch inputs need that same projection.
            from squadopt.platform.backend import projection

            if held is None or held.context != identity.context:
                held = replace(
                    projection.load_capture_context(identity),
                    transfer_packages=self._config.enabled_packages,
                    package_gate=self._config.enabled_package_gate,
                )
                self._context = held
                self._switch_signature = None
            refreshed, self._switch_signature = projection.refresh_switches(
                self._config, self._log, self._switch_signature, held
            )
            self._context = refreshed
            if refreshed.context == context:
                return refreshed
            packages, gate = self._package_settings.get(
                context.configuration_fingerprint, (False, False)
            )
            return replace(
                refreshed, context=context, transfer_packages=packages, package_gate=gate
            )

    def switch_inputs(self, context: AdviceRequestContext) -> AdviceSwitchInputs | None:
        """What ``context`` offers the switches, or ``None`` when it is not current.

        Runs inside a request, so it never raises. Without an artifact root it answers
        at once and projects nothing, which keeps the api process the reader it was; with
        one, the first question about a switch pays for the projection once per context,
        because the Top 100 gate is the handoff's own and needs the projected table.
        """

        if self._config.artifact_root is None:
            identity = self.identity()
            if identity is None or not self.matches(identity, context):
                return None
            return AdviceSwitchInputs()
        try:
            bundle = self.capture(context)
        except Exception as error:
            self._report(
                "advice_switch_inputs_unreadable",
                snapshot_id=context.capture_snapshot_id,
                reason=str(error),
            )
            return AdviceSwitchInputs()
        return None if bundle is None else bundle.switches

    def held_chips(
        self, context: AdviceRequestContext, league_id: int, entries: tuple[int, ...]
    ) -> Mapping[int, tuple[str, ...] | None]:
        """Read the requested members once per identity, without projecting the capture."""
        identity = self.identity()
        if identity is None or not self.matches(identity, context):
            raise AdviceBackendNotReadyError("The capture context is no longer current.")
        with self._lock:
            if self._chip_identity is not identity:
                self._chip_identity = identity
                self._chip_source = None
                self._chip_members = {}
                try:
                    self._chip_source = (
                        CapturePicksProvider(identity.snapshot, identity.inputs.snapshot_id),
                        read_season_rules(identity.snapshot, season=identity.inputs.season),
                    )
                except Exception as error:
                    self._report(
                        "advice_chip_history_unreadable",
                        snapshot_id=context.capture_snapshot_id,
                        reason=str(error),
                    )
            if self._chip_source is None:
                raise AdviceBackendNotReadyError("The capture's chip inputs are unreadable.")
            provider, rules = self._chip_source
            for entry in entries:
                key = (league_id, entry)
                if key in self._chip_members:
                    continue
                try:
                    self._chip_members[key] = held_member_chips(
                        AdviseEntryRequest(context.season, context.gameweek, league_id, entry),
                        provider=provider,
                        inputs=identity.inputs,
                        rules=rules,
                    )
                except Exception as error:
                    self._chip_members[key] = None
                    self._report(
                        "advice_chip_history_unreadable",
                        snapshot_id=context.capture_snapshot_id,
                        entry_id=entry,
                        reason=str(error),
                    )
            return {entry: self._chip_members[(league_id, entry)] for entry in entries}

    def preference_players(
        self, context: AdviceRequestContext, league_id: int, entry_id: int
    ) -> PreferencePlayers | None:
        """The member's captured fifteen and the capture's roster, without projecting.

        Read once per identity and member, like the chips. ``None`` means this member's
        squad cannot be read from the capture, which the worker would refuse as well.
        """
        identity = self.identity()
        if identity is None or not self.matches(identity, context):
            raise AdviceBackendNotReadyError("The capture context is no longer current.")
        with self._lock:
            if self._squad_identity is not identity:
                self._squad_identity = identity
                self._squad_source = None
                self._squad_members = {}
                try:
                    self._squad_source = (
                        CapturePicksProvider(identity.snapshot, identity.inputs.snapshot_id),
                        frozenset(int(code) for code in identity.inputs.players["player_id"]),
                        frozenset(map(str, identity.inputs.players["team_id"])),
                    )
                except Exception as error:
                    self._report(
                        "advice_member_squad_unreadable",
                        snapshot_id=context.capture_snapshot_id,
                        reason=str(error),
                    )
            if self._squad_source is None:
                return None
            provider, roster, clubs = self._squad_source
            key = (league_id, entry_id)
            if key not in self._squad_members:
                try:
                    self._squad_members[key] = frozenset(
                        held_member_squad(
                            AdviseEntryRequest(
                                context.season, context.gameweek, league_id, entry_id
                            ),
                            provider=provider,
                            inputs=identity.inputs,
                        )
                    )
                except Exception as error:
                    self._squad_members[key] = None
                    self._report(
                        "advice_member_squad_unreadable",
                        snapshot_id=context.capture_snapshot_id,
                        entry_id=entry_id,
                        reason=str(error),
                    )
            squad = self._squad_members[key]
            return (
                None
                if squad is None
                else PreferencePlayers(squad=squad, roster=roster, clubs=clubs)
            )

    def _report(self, event: str, **fields: object) -> None:
        key = event, str(fields.get("snapshot_id", ""))
        marker = str(fields.get("reason", ""))
        if marker == self._reported.get(key):
            return
        self._reported[key] = marker
        if self._log is not None:
            self._log.event(event, **fields)


class StoreProbeGate:
    """ADR 0006's capability probe, held for a short while rather than for ever.

    A pass is remembered so a proven mount is not re-exercised on every readiness poll,
    but only for ``recheck_seconds``: a store can stop working after it started, and a
    gate that cached its first success would keep reporting a mount that has since gone
    away. A failure is never cached, so a mount that arrives late brings the service up
    without a restart.

    There is deliberately no local-disk fallback. A failed probe keeps the service
    unready, which is a loud problem rather than a quiet correctness one.
    """

    def __init__(
        self,
        root: Path,
        *,
        recheck_seconds: float = DEFAULT_PROBE_RECHECK_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        log: AdviceLog | None = None,
    ) -> None:
        self._root = root
        self._recheck = recheck_seconds
        self._clock = clock
        self._log = log
        self._passed: StoreProbeResult | None = None
        self._passed_at = 0.0

    def result(self) -> StoreProbeResult:
        held = self._passed
        if held is not None and self._clock() - self._passed_at < self._recheck:
            return held
        outcome = probe_store(self._root)
        if outcome.ok:
            self._passed = outcome
            self._passed_at = self._clock()
            if self._log is not None and held is None:
                self._log.event("advice_store_probe_passed", root=str(self._root))
        else:
            self._passed = None
            if self._log is not None:
                self._log.event(
                    "advice_store_probe_failed",
                    root=str(self._root),
                    failed=",".join(outcome.failures()),
                )
        return outcome

    def passed(self) -> bool:
        return self.result().ok


@dataclass(frozen=True, slots=True)
class ReadBackend:
    """The wired backend: the objects both processes share, built once."""

    config: BackendConfig
    queue: FileJobQueue
    metrics: AdviceMetrics
    log: AdviceLog

    cache: PlanAdviceCache
    reader: AdviceReadStore
    submit: AdviceSubmitService
    contexts: CaptureContextProvider
    job_specs: AdviceJobSpecStore
    probe: StoreProbeGate
    liveness: WorkerLiveness
    public_inputs: PublicEntryInputs | None = None
    public_reader: PublicEntryAdviceReader | None = None
    public_submit: AdviceSubmitService | None = None
    runs: FileRunAdmissionStore | None = None

    def queue_depth(self) -> int:
        """Open work, not history: a terminal job is not something a member waits for."""

        return sum(1 for job in self.queue.jobs() if not job.is_terminal)

    def jobs_by_status(self) -> dict[str, int]:
        """One current store read inside the owning API, never in the status script."""
        counts = dict.fromkeys(("queued", "running", "completed", "failed", "cancelled"), 0)
        for job in self.queue.jobs():
            counts[job.status] += 1
        return counts

    def readiness(self) -> tuple[bool, Mapping[str, bool]]:
        """Ready means this process can actually answer, checked rather than assumed.

        Answering includes somebody computing what the api queues: without a live worker a
        POST still files a job, and the member waits for an answer that never comes.
        """

        context = self.contexts.current()
        directory = FileLeagueDirectory(self.config.site_data_root)
        worker_heartbeat, queue_wait = self.liveness.checks()
        return readiness_report(
            context_loaded=context is not None,
            league_tree_readable=directory.readable(),
            cache_writable=self.probe.passed(),
            # Season and gameweek are already in the context; nothing is projected for it.
            league_tree_matches_capture=directory.matches(context),
            worker_heartbeat=worker_heartbeat,
            queue_wait=queue_wait,
        )


_Backend = TypeVar("_Backend", bound=ReadBackend)


def bind_backend(
    config: BackendConfig,
    *,
    backend_type: type[_Backend],
    run_store_type: type[FileRunAdmissionStore],
    log: AdviceLog | None = None,
    metrics: AdviceMetrics | None = None,
    probe: StoreProbeGate | None = None,
) -> _Backend:
    commit = repository_commit()
    queue = FileJobQueue(config.queue_root)
    component_log = log if log is not None else AdviceLog("backend")
    metrics = metrics if metrics is not None else AdviceMetrics()
    cache = PlanAdviceCache(
        config.cache_root,
        llmopt_vnext=config.llmopt_vnext,
        llmopt_vnext_three_week=config.llmopt_vnext_three_week,
    )
    specs = FileAdviceJobSpecStore(config.spec_root)

    def stored_capture(key: str) -> str | None:
        spec = specs.get(key)
        return spec.context.capture_snapshot_id if spec is not None else None

    runs = run_store_type(config.store_root / "runs", capture_for_key=stored_capture)
    liveness = WorkerLiveness(config.worker_root, queue)
    gate = probe if probe is not None else StoreProbeGate(config.store_root, log=component_log)
    contexts = CaptureContextProvider(
        config,
        repository_commit=commit,
        fingerprint=configuration_fingerprint(
            transfer_packages=config.enabled_packages, package_gate=config.enabled_package_gate
        ),
        log=component_log,
    )
    reader = AdviceReadStore(
        FileLeagueDirectory(config.site_data_root),
        cache,
        contexts,
        computable_strategies(),
        capabilities=menu_capabilities(),
        switches=contexts,
        chip_availability=contexts.held_chips,
        preference_players=contexts.preference_players,
        available_windows=contexts.available_windows,
        transfer_packages=config.enabled_packages,
        three_week_paths=config.enabled_three_week_paths,
        preference_bundles=True,
        verified_repairs=config.llmopt_vnext,
        llmopt_vnext=config.llmopt_vnext,
        llmopt_vnext_three_week=config.llmopt_vnext_three_week,
        window_context=contexts.window_context,
    )
    limiter = FixedWindowRateLimiter(config.rate_limit, config.rate_window_seconds)
    submit = AdviceSubmitService(
        reader,
        queue,
        rate_limiter=limiter,
        max_open_jobs_per_client=config.max_open_jobs_per_client,
        deadline_for=contexts.deadline_for,
        specs=specs,
        # Accepting work the store cannot hold is a promise the deployment cannot keep:
        # the job write would fail, or succeed onto storage nobody will read again.
        store_ready=gate.passed,
        # The job view's place in line and worker counts come from the look /ready holds.
        job_look=liveness.look,
        job_progress=queue.progress,
        runs=runs,
    )
    public_inputs = None
    public_reader = None
    public_submit = None
    if config.public_entries:
        public_inputs = PublicEntryInputs(FileAdviceCache(config.store_root / "public-entries"))
        public_reader = PublicEntryAdviceReader(
            FileLeagueDirectory(config.site_data_root),
            cache,
            contexts,
            public_inputs,
            switches=contexts,
            available_windows=contexts.available_windows,
            transfer_packages=config.enabled_packages,
            three_week_paths=config.enabled_three_week_paths,
            preference_bundles=True,
            verified_repairs=config.llmopt_vnext,
            llmopt_vnext=config.llmopt_vnext,
            llmopt_vnext_three_week=config.llmopt_vnext_three_week,
            window_context=contexts.window_context,
        )
        public_submit = AdviceSubmitService(
            public_reader,
            queue,
            rate_limiter=limiter,
            specs=specs,
            store_ready=gate.passed,
            max_open_jobs_per_client=config.max_open_jobs_per_client,
            deadline_for=contexts.deadline_for,
            job_look=liveness.look,
            job_progress=queue.progress,
            prepare_inputs=public_inputs.prepare,
            max_open_jobs=config.public_queue_limit,
            runs=runs,
        )
    return backend_type(
        config=config,
        queue=queue,
        cache=cache,
        reader=reader,
        submit=submit,
        contexts=contexts,
        job_specs=specs,
        probe=gate,
        metrics=metrics,
        log=component_log,
        liveness=liveness,
        public_inputs=public_inputs,
        public_reader=public_reader,
        public_submit=public_submit,
        runs=runs,
    )


def read_backend_from_environment(*, metrics: AdviceMetrics) -> ReadBackend:
    return bind_backend(
        BackendConfig.from_environment(),
        backend_type=ReadBackend,
        run_store_type=FileRunAdmissionStore,
        metrics=metrics,
    )

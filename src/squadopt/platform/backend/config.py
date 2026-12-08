"""Deployment configuration shared by the API and worker."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from squadopt.contracts.llmopt_run import workflow_enabled
from squadopt.data.errors import SourceRevisionError
from squadopt.data.source_revision import require_source_revision
from squadopt.platform.worker_heartbeat import WORKER_DIRECTORY

CANONICAL_SITE_ORIGIN = "https://squadopt.mymandev.com"
"""The address members open, and therefore the ``Origin`` a real browser sends.

The Pages project answers on two hostnames. This is the one that is reachable: from the
owner's network `squadopt.pages.dev` accepts the TCP connection and is then reset before any
TLS record, while the same request to the same Cloudflare address under another hostname
answers 200 (`docs/architecture/decisions/0004-cloudflare-pages-deployment.md`).
"""

PAGES_ALIAS_ORIGIN = "https://squadopt.pages.dev"
"""The project alias. Still served, still deployed to, and still allowed — it is what CI and
anyone outside the filtered networks uses — but it is not the address given to members."""

SITE_ORIGINS: tuple[str, ...] = (CANONICAL_SITE_ORIGIN, PAGES_ALIAS_ORIGIN)
"""Every hostname the site is published on, canonical first. The CORS allowlist the
deployment sets is this tuple; it is a named fact here so the runbook cannot drift from it.

This is deliberately *not* the ``BackendConfig.allowed_origins`` default. An unset
``SQUADOPT_BACKEND_ALLOWED_ORIGINS`` must keep meaning no cross-origin access at all, so a
deployment that forgets the variable fails closed rather than inheriting an allowlist.
"""

DEFAULT_RATE_LIMIT = 30
DEFAULT_RATE_WINDOW_SECONDS = 60.0
# Long enough that a readiness poll is not a syscall storm, short enough that a store
# which stops working is noticed in the same minute it does.
DEFAULT_PROBE_RECHECK_SECONDS = 30.0


class BackendConfigError(ValueError):
    """The deployment's configuration cannot describe a runnable backend."""


def repository_commit() -> str:
    """The commit this deployment runs, resolved by the one resolver that answers that.

    An **identity** use, so it refuses rather than publishing absence: this value is hashed
    into ``advice_cache_key`` and stored on the job spec, and a key assembled without one of
    its ingredients is a key that collides across builds. A deployment that cannot name its
    own code may not fill a cache.

    It deliberately does not ask whether the checkout matched. A container image carries no
    checkout to compare against -- that is why the build stamps
    ``SQUADOPT_REPOSITORY_COMMIT`` in -- and a developer running two processes out of a tree
    they are editing still needs a cache key, which the commit alone gives them.
    """

    try:
        return require_source_revision().commit
    except SourceRevisionError as error:
        raise BackendConfigError(
            "Could not resolve a 40-character repository commit; set "
            "SQUADOPT_REPOSITORY_COMMIT. It is part of every answer's identity, so a "
            "deployment that cannot name its own code may not fill a cache."
        ) from error


@dataclass(frozen=True, slots=True)
class BackendConfig:
    """Everything the deployment tells the backend, and nowhere else it may look."""

    store_root: Path
    """The one shared ReadWrite mount. The queue and the cache are derived from it, so
    the api and the worker cannot be pointed at two different stores."""
    site_data_root: Path
    """What ops publishes: the league tree the read side answers ``connected`` from."""
    snapshot_root: Path
    handoff_root: Path
    allowed_origins: tuple[str, ...] = ()
    season: str | None = None
    rate_limit: int = DEFAULT_RATE_LIMIT
    rate_window_seconds: float = DEFAULT_RATE_WINDOW_SECONDS
    max_open_jobs_per_client: int = 4
    transfer_packages: bool = False
    package_gate: bool = False
    public_entries: bool = False
    public_queue_limit: int = 32
    artifact_root: Path | None = None
    """The repository's ``artifacts/`` directory, where the weekly run leaves the Top 100
    evidence export (``phase_b/``) and the rotation table (``rotation/``). Optional: unset,
    neither switch is offered and the backend answers exactly what it did before them."""
    club_news_source: Path | None = None
    """The club-news fixture file, or a club-news capture directory under the snapshot
    root, that the rotation table was coded from. The manager's word needs both this and
    ``artifact_root``."""

    llmopt_vnext: bool = False
    three_week_paths: bool = False
    llmopt_vnext_three_week: bool = False

    def __post_init__(self) -> None:
        if type(self.llmopt_vnext) is not bool or type(self.llmopt_vnext_three_week) is not bool:
            raise BackendConfigError("The LLMOPT release control must be boolean.")
        if type(self.three_week_paths) is not bool:
            raise BackendConfigError("The three-week path control must be boolean.")
        if type(self.transfer_packages) is not bool or type(self.package_gate) is not bool:
            raise BackendConfigError("Package controls must be boolean.")
        if self.package_gate and not self.transfer_packages:
            raise BackendConfigError("The package gate requires packages.")

    @property
    def enabled_packages(self) -> bool:
        return self.llmopt_vnext and self.transfer_packages

    @property
    def enabled_package_gate(self) -> bool:
        return self.enabled_packages and self.package_gate

    @property
    def enabled_three_week_paths(self) -> bool:
        return self.workflow_enabled(3) and self.three_week_paths

    def workflow_enabled(self, window: int) -> bool:
        return workflow_enabled(
            window, master=self.llmopt_vnext, three_week=self.llmopt_vnext_three_week
        )

    @property
    def queue_root(self) -> Path:
        return self.store_root / "jobs"

    @property
    def cache_root(self) -> Path:
        return self.store_root / "cache"

    @property
    def spec_root(self) -> Path:
        return self.store_root / "specs"

    @property
    def worker_root(self) -> Path:
        """Where each advice worker's heartbeat lives: beside the queue, never inside it."""

        return self.store_root / WORKER_DIRECTORY

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> BackendConfig:
        """Read the configuration, naming every variable that is missing at once."""

        source = os.environ if environ is None else environ
        required = {
            "store_root": "SQUADOPT_BACKEND_STORE_ROOT",
            "site_data_root": "SQUADOPT_BACKEND_SITE_DATA_ROOT",
            "snapshot_root": "SQUADOPT_BACKEND_SNAPSHOT_ROOT",
            "handoff_root": "SQUADOPT_BACKEND_HANDOFF_ROOT",
        }
        values: dict[str, Path] = {}
        missing: list[str] = []
        for field_name, variable in required.items():
            raw = source.get(variable, "").strip()
            if not raw:
                missing.append(variable)
                continue
            values[field_name] = Path(raw)
        if missing:
            raise BackendConfigError(f"Unset backend configuration: {', '.join(sorted(missing))}.")
        origins = tuple(
            origin.strip()
            for origin in source.get("SQUADOPT_BACKEND_ALLOWED_ORIGINS", "").split(",")
            if origin.strip()
        )
        if "*" in origins:
            raise BackendConfigError(
                "SQUADOPT_BACKEND_ALLOWED_ORIGINS may not contain a wildcard; the "
                "allowlist is the Pages domains (ADR 0006)."
            )
        season = source.get("SQUADOPT_BACKEND_SEASON", "").strip() or None
        artifact_root = source.get("SQUADOPT_BACKEND_ARTIFACT_ROOT", "").strip()
        club_news_source = source.get("SQUADOPT_BACKEND_CLUB_NEWS_SOURCE", "").strip()
        public_entries = source.get("SQUADOPT_BACKEND_PUBLIC_ENTRIES", "0").strip()
        if public_entries not in {"0", "1"}:
            raise BackendConfigError("SQUADOPT_BACKEND_PUBLIC_ENTRIES must be 0 or 1.")
        return cls(
            store_root=values["store_root"],
            site_data_root=values["site_data_root"],
            snapshot_root=values["snapshot_root"],
            handoff_root=values["handoff_root"],
            allowed_origins=origins,
            public_entries=public_entries == "1",
            transfer_packages=_flag(source, "SQUADOPT_BACKEND_TRANSFER_PACKAGES"),
            three_week_paths=_flag(source, "SQUADOPT_BACKEND_THREE_WEEK_PATHS"),
            llmopt_vnext=_flag(source, "SQUADOPT_BACKEND_LLMOPT_VNEXT"),
            llmopt_vnext_three_week=_flag(source, "SQUADOPT_BACKEND_LLMOPT_VNEXT_THREE_WEEK"),
            package_gate=_flag(source, "SQUADOPT_BACKEND_PACKAGE_GATE"),
            public_queue_limit=_positive_int(source, "SQUADOPT_BACKEND_PUBLIC_QUEUE_LIMIT", 32),
            season=season,
            rate_limit=_positive_int(source, "SQUADOPT_BACKEND_RATE_LIMIT", DEFAULT_RATE_LIMIT),
            max_open_jobs_per_client=_positive_int(
                source, "SQUADOPT_BACKEND_MAX_OPEN_JOBS_PER_CLIENT", 4
            ),
            rate_window_seconds=_positive_float(
                source, "SQUADOPT_BACKEND_RATE_WINDOW_SECONDS", DEFAULT_RATE_WINDOW_SECONDS
            ),
            artifact_root=Path(artifact_root) if artifact_root else None,
            club_news_source=Path(club_news_source) if club_news_source else None,
        )


def _flag(source: Mapping[str, str], variable: str) -> bool:
    value = source.get(variable, "0").strip()
    if value not in {"0", "1"}:
        raise BackendConfigError(f"{variable} must be 0 or 1.")
    return value == "1"


def _positive_int(source: Mapping[str, str], variable: str, default: int) -> int:
    raw = source.get(variable, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise BackendConfigError(f"{variable} must be an integer, got {raw!r}.") from error
    if value < 1:
        raise BackendConfigError(f"{variable} must be at least 1, got {value}.")
    return value


def _positive_float(source: Mapping[str, str], variable: str, default: float) -> float:
    raw = source.get(variable, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise BackendConfigError(f"{variable} must be a number, got {raw!r}.") from error
    if value <= 0.0:
        raise BackendConfigError(f"{variable} must be positive, got {value}.")
    return value

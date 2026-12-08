"""Assemble the worker's capture services, solver and execution journal."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from squadopt.platform.advice_observability import AdviceLog, AdviceMetrics
from squadopt.platform.advice_runs import FileRunStore
from squadopt.platform.backend.config import (
    CANONICAL_SITE_ORIGIN as CANONICAL_SITE_ORIGIN,
)
from squadopt.platform.backend.config import (
    DEFAULT_PROBE_RECHECK_SECONDS as DEFAULT_PROBE_RECHECK_SECONDS,
)
from squadopt.platform.backend.config import (
    DEFAULT_RATE_LIMIT as DEFAULT_RATE_LIMIT,
)
from squadopt.platform.backend.config import (
    DEFAULT_RATE_WINDOW_SECONDS as DEFAULT_RATE_WINDOW_SECONDS,
)
from squadopt.platform.backend.config import (
    PAGES_ALIAS_ORIGIN as PAGES_ALIAS_ORIGIN,
)
from squadopt.platform.backend.config import (
    SITE_ORIGINS as SITE_ORIGINS,
)
from squadopt.platform.backend.config import (
    BackendConfig as BackendConfig,
)
from squadopt.platform.backend.config import (
    BackendConfigError as BackendConfigError,
)
from squadopt.platform.backend.config import repository_commit
from squadopt.platform.backend.read import CaptureContextProvider as CaptureContextProvider
from squadopt.platform.backend.read import ReadBackend, bind_backend
from squadopt.platform.backend.read import StoreProbeGate as StoreProbeGate
from squadopt.platform.backend.read import computable_strategies as computable_strategies
from squadopt.platform.backend.read import configuration_fingerprint as configuration_fingerprint

_repository_commit = repository_commit


@dataclass(frozen=True, slots=True)
class AdviceBackend(ReadBackend):
    """The worker shares the API's addresses and can debit admitted solver work."""

    runs: FileRunStore | None = None


def build_backend(
    config: BackendConfig,
    *,
    log: AdviceLog | None = None,
    probe: StoreProbeGate | None = None,
    metrics: AdviceMetrics | None = None,
) -> AdviceBackend:
    return bind_backend(
        config,
        backend_type=AdviceBackend,
        run_store_type=FileRunStore,
        log=log,
        metrics=metrics,
        probe=probe,
    )


def backend_from_environment(
    environ: Mapping[str, str] | None = None, *, metrics: AdviceMetrics | None = None
) -> AdviceBackend:
    return build_backend(BackendConfig.from_environment(environ), metrics=metrics)

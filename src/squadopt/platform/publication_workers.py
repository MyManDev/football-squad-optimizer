"""Process scheduling for the installed member-publication service."""

import functools
import multiprocessing
import pickle
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import Executor, ProcessPoolExecutor
from contextlib import AbstractContextManager, contextmanager, nullcontext
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import Any

from squadopt.application.advice import MemberControl, member_horizon_builder
from squadopt.application.capture_entries import CapturePicksProvider
from squadopt.application.chip_forecast_publication import forecast_source
from squadopt.application.league_publication import (
    LeaguePublicationRequest,
    load_publication_top100,
)
from squadopt.application.league_views import (
    MemberMapper,
    MemberRender,
    MemberRenderTask,
    render_member,
)
from squadopt.application.manager_words import load_manager_words
from squadopt.application.publication_history import explicit_archive_seasons
from squadopt.data.snapshots import read_snapshot
from squadopt.data.sources.vaastav import build_panel
from squadopt.live import (
    infer_season,
    project,
    read_inputs,
    read_projection_handoff,
    read_season_rules,
)
from squadopt.planning.native_highs import native_window_executor
from squadopt.platform.native_windows import execute_native_window
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER

_WORKER_CONTEXT: dict[str, Any] = {}
#: Whether this process's renders bind the native window executor. Kept apart from
#: ``_WORKER_CONTEXT``, which is passed to ``render_member`` as its keyword arguments.
_WORKER_OPTIONS: dict[str, bool] = {"native_windows": True}


def _worker_init(
    snapshot_root: str,
    snapshot_id: str,
    season: str,
    handoff: str | None,
    archive_root: str,
    gameweek: int | None = None,
    rotation_evidence: str | None = None,
    club_news_source: str | None = None,
    request: LeaguePublicationRequest | None = None,
    native_windows: bool = True,
) -> None:
    _WORKER_OPTIONS["native_windows"] = native_windows
    snapshot = read_snapshot(Path(snapshot_root), snapshot_id)
    season = season or infer_season(snapshot)
    inputs = read_inputs(snapshot, season=season, gameweek=gameweek)
    panel = (
        build_panel(
            Path(archive_root),
            seasons=explicit_archive_seasons(request.training_seasons, current_season=season),
        )
        if request is not None and request.training_seasons is not None
        else build_panel(Path(archive_root))
    )
    in_season = read_projection_handoff(Path(handoff)) if handoff else None
    projection = project(inputs, panel, in_season=in_season)
    # The same gate the parent ran, on the same capture and handoff: a table the parent
    # refused is refused here too, so no worker solves a menu the index calls absent.
    top100_counts = (
        load_publication_top100(request, inputs, projection)[0] if request is not None else None
    )
    _WORKER_CONTEXT.update(
        provider=CapturePicksProvider(snapshot, snapshot_id),
        inputs=inputs,
        projection=projection,
        rules=read_season_rules(snapshot, season=season),
        # The multi-week horizon is built once per window in each worker and shared by
        # every member the worker renders; it is the same bytes in every process.
        horizon_builder=member_horizon_builder(
            snapshot, season=season, panel=panel, in_season=in_season
        ),
        manager_words=(
            load_manager_words(
                Path(rotation_evidence),
                club_news_source=Path(club_news_source),
                snapshot_root=Path(snapshot_root),
                capture_reader=FILE_CAPTURE_READER,
            )
            if rotation_evidence and club_news_source
            else None
        ),
        top100_counts=top100_counts,
        chip_forecast_source=forecast_source(snapshot),
    )


def _frozen_mapping(values: dict[Any, Any]) -> Mapping[Any, Any]:
    return MappingProxyType(values)


class _ControlPickler(pickle.Pickler):
    """Transport internal controls without changing Python's global pickle registry."""

    def reducer_override(self, value: Any) -> Any:
        if isinstance(value, MappingProxyType):
            return _frozen_mapping, (dict(value),)
        return NotImplemented


def _control_bytes(control: MemberControl | None) -> bytes | None:
    if control is None:
        return None
    stream = BytesIO()
    _ControlPickler(stream).dump(control)
    return stream.getvalue()


def _render_in_worker(task: MemberRenderTask, encoded: bytes | None = None) -> MemberRender:
    # Only the parent process creates these bytes; files and external input never do.
    control = None if encoded is None else pickle.loads(encoded)
    if control is not None and not isinstance(control, MemberControl):
        raise ValueError("The worker received an invalid member control.")
    controls = None if control is None else {task.entry_id: control}
    with _window_executor(_WORKER_OPTIONS["native_windows"]):
        return render_member(task, **_WORKER_CONTEXT, controls=controls)


def _window_executor(native_windows: bool) -> AbstractContextManager[None]:
    """The native process port for three- and five-week searches, or no binding at all.

    Unbound, every window search runs on CP-SAT alone, exactly as before the native
    solver: what a comparison build publishes, and what a fallback reproduces.
    """

    return native_window_executor(execute_native_window) if native_windows else nullcontext()


def pool_mapper(
    executor: Executor,
) -> Callable[
    [Callable[[MemberRenderTask], MemberRender], Iterable[MemberRenderTask]],
    Iterable[MemberRender],
]:
    """A ``build_league_views`` mapper over a pool whose workers hold their own context.

    The function the batch hands over is ``render_member`` bound to the batch's own
    context; the pool cannot carry that context, so it runs the same ``render_member``
    against the worker's — and refuses anything else, so a different function can never
    be silently replaced by this one.
    """

    def mapper(
        function: Callable[[MemberRenderTask], MemberRender],
        tasks: Iterable[MemberRenderTask],
    ) -> Iterable[MemberRender]:
        if not (isinstance(function, functools.partial) and function.func is render_member):
            raise ValueError("The pool mapper runs render_member only.")
        listed = list(tasks)
        controls = function.keywords.get("controls")
        if controls is None:
            return executor.map(_render_in_worker, listed)
        return executor.map(
            _render_in_worker,
            listed,
            [_control_bytes(controls.get(task.entry_id)) for task in listed],
        )

    return mapper


@contextmanager
def league_mapper(
    request: LeaguePublicationRequest, workers: int = 1, *, native_windows: bool = True
) -> Iterator[MemberMapper]:
    """Yield the ordinary mapper or workers pinned to the same capture and handoff.

    Either way each render binds the native window executor, unless ``native_windows`` is
    false: then no executor is bound and every window search runs on CP-SAT alone.
    """

    if workers < 1:
        raise ValueError("--workers must be at least 1")
    if workers == 1 or request.menu == "device":
        with _window_executor(native_windows):
            yield map
        return
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_worker_init,
        initargs=(
            str(request.snapshot_root),
            request.snapshot_id,
            request.season or "",
            str(request.handoff_path) if request.handoff_path else None,
            str(request.archive_root),
            request.gameweek,
            str(request.rotation_evidence) if request.rotation_evidence else None,
            str(request.club_news_source) if request.club_news_source else None,
            request,
            native_windows,
        ),
    ) as executor:
        yield pool_mapper(executor)

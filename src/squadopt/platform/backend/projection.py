"""Projection and optional artifacts shared with the worker for a capture."""

from dataclasses import replace

from squadopt.platform.advice_observability import AdviceLog
from squadopt.platform.advice_switches import discovery_signature, load_switch_inputs
from squadopt.platform.backend.config import BackendConfig
from squadopt.platform.backend.switch_identity import AdviceSwitchInputs
from squadopt.platform.capture_context import AdviceCaptureContext
from squadopt.platform.capture_context import load_capture_context as load_capture_context


def refresh_switches(
    config: BackendConfig,
    log: AdviceLog | None,
    previous: tuple[object, ...] | None,
    held: AdviceCaptureContext,
) -> tuple[AdviceCaptureContext, tuple[object, ...] | None]:
    """``held`` with the switch inputs as they are on disk now; called under the lock.

    The projection is kept for the life of the context; the switch inputs are read
    again whenever what they would be read from has changed. The api and the worker
    are two processes, and an export that lands after one of them looked must not
    leave them disagreeing about an address until the next capture.
    """

    if config.artifact_root is None:
        return held, previous
    signature = discovery_signature(
        snapshot_root=config.snapshot_root,
        artifact_root=config.artifact_root,
        club_news_source=config.club_news_source,
        season=held.context.season,
        gameweek=held.context.gameweek,
        capture_snapshot_id=held.context.capture_snapshot_id,
    )
    if signature == previous:
        return held, previous
    try:
        switches = load_switch_inputs(
            artifact_root=config.artifact_root,
            club_news_source=config.club_news_source,
            snapshot_root=config.snapshot_root,
            inputs=held.inputs,
            projection=held.projection,
        )
    except Exception as error:  # an unreadable input turns a switch off, nothing more
        switches = AdviceSwitchInputs(notes=(f"switch inputs unreadable: {error}",))
    refreshed = replace(held, switches=switches)
    if log is not None:
        log.event(
            "advice_switch_inputs_loaded",
            snapshot_id=held.context.capture_snapshot_id,
            top100=switches.top100_counts is not None,
            managers_word=switches.manager_words is not None,
            notes=" | ".join(switches.notes),
        )
    return refreshed, signature

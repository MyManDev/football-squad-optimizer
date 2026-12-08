"""Read and validate a capture and its handoff without projecting them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from squadopt.data.capture_inputs import (
    InSeasonProjection,
    RecommendationInputs,
    handoff_path_for,
    infer_season,
    projection_handoff_from_text,
    read_inputs,
)
from squadopt.data.errors import DataError
from squadopt.data.snapshots import CapturedSnapshot, list_snapshot_ids, read_snapshot
from squadopt.data.sources import FPL_LIVE_SOURCE
from squadopt.platform.advice_read import AdviceRequestContext


@dataclass(frozen=True, slots=True)
class CaptureIdentity:
    """What a capture is, without projecting it.

    The api process needs exactly this much: the identity every answer from this capture
    is filed under. Projecting is the expensive half and belongs to the worker, so the
    read side is not made to pay for it — but both sides derive the identity from this one
    function, so the key the api validates against cannot drift from the key the worker
    writes to.
    """

    context: AdviceRequestContext
    snapshot: CapturedSnapshot
    inputs: RecommendationInputs
    handoff: InSeasonProjection


def latest_snapshot_id(snapshot_root: Path | str) -> str | None:
    """The most recent live capture held, or ``None`` when the root holds none.

    ``None`` rather than a raise: an operator who has not yet published a capture is not
    a failure the API should log per request, it is a deployment that is not ready.

    Live captures only. Several collectors share this root and an identifier begins with
    its source, so a lexical listing orders by collector before capture time: a
    ``fpl-top100`` capture sorts after every ``fpl-live`` one however old it is. This is
    the whole of what the HTTP adapter serves advice from — there is no ``--snapshot-id``
    on a request to override it — and advice needs the game state only a live capture
    carries, so a root holding cohort captures alone reads as not ready rather than as
    ready with the wrong capture.
    """

    identifiers = list_snapshot_ids(snapshot_root, source=FPL_LIVE_SOURCE)
    return identifiers[-1] if identifiers else None


def _capture_handoff(
    handoff_root: Path | str, season: str, gameweek: int, snapshot_id: str
) -> InSeasonProjection:
    alias = handoff_path_for(Path(handoff_root), season, gameweek)
    retained = Path(handoff_root) / "by-capture" / snapshot_id
    matches = {}
    for path in (alias, *sorted(retained.glob("*.json"))):
        try:
            handoff = projection_handoff_from_text(path, path.read_text(encoding="utf-8"))
        except (OSError, ValueError, DataError):
            continue
        if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
            snapshot_id,
            season,
            gameweek,
        ):
            continue
        if path == alias:
            return handoff
        matches[handoff.fingerprint] = handoff
    if len(matches) == 1:
        return next(iter(matches.values()))
    raise DataError(
        f"No unambiguous projection handoff for capture {snapshot_id!r}: "
        f"gameweek handoff {alias} is absent, unreadable or mismatched; "
        f"retained matching fingerprints: {len(matches)}."
    )


def handoff_fingerprint_for(
    handoff_root: Path | str, season: str, gameweek: int, snapshot_id: str
) -> str | None:
    """The fingerprint of the handoff a capture would be projected with, or ``None``.

    Read the gameweek handoff and, if needed, retained handoffs for this capture, without
    reading the capture or computing its projection. Return ``None`` if no matching
    handoff is readable or the retained fingerprints disagree. The caller treats
    "cannot be confirmed" as "changed" rather than serving an unidentified projection.
    """

    try:
        return _capture_handoff(handoff_root, season, gameweek, snapshot_id).fingerprint
    except Exception:
        return None


def load_capture_identity(
    *,
    snapshot_root: Path | str,
    snapshot_id: str,
    handoff_root: Path | str,
    advice_contract_version: str,
    repository_commit: str,
    configuration_fingerprint: str,
    season: str | None = None,
) -> CaptureIdentity:
    """Read one capture and its handoff far enough to name what it can answer.

    The handoff is addressed by the capture's *own* season and gameweek rather than
    configured as a path, so an operator who publishes a new capture and its handoff does
    not redeploy the backend to answer for the new week — and no client can name the file
    that gets read.
    """

    snapshot = read_snapshot(snapshot_root, snapshot_id)
    resolved_season = season or infer_season(snapshot)
    inputs = read_inputs(snapshot, season=resolved_season, gameweek=None)
    gameweek = int(inputs.deadline.gameweek)
    handoff = _capture_handoff(handoff_root, resolved_season, gameweek, inputs.snapshot_id)
    context = AdviceRequestContext(
        advice_contract_version=advice_contract_version,
        capture_snapshot_id=inputs.snapshot_id,
        season=resolved_season,
        gameweek=gameweek,
        projection_handoff_fingerprint=handoff.fingerprint,
        repository_commit=repository_commit,
        configuration_fingerprint=configuration_fingerprint,
    )
    return CaptureIdentity(context=context, snapshot=snapshot, inputs=inputs, handoff=handoff)

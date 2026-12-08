"""The per-capture inputs behind a request's switches, and how they enter an address.

A plain request is answered from the capture and its handoff. A switched-on request also
reads something ops produced beside them: a Top 100 setting reads the week's elite-picks
evidence export, the manager's word reads the rotation table coded from club news. Neither
is named by a client. They are found under the deployment's artifact root by the names the
weekly run writes them under, gated exactly as the batch gates them, and their identity is
hashed into the cache key of every answer that used them, so an answer computed from one
export can never be served as the answer from another.

**Absent is an answer.** No artifact root, no export for the week, an export the gate
refuses, no rotation table for the capture: each leaves its input ``None``, and a request
that needs it is refused by name rather than answered without it.

**Adding a switch.** One more optional field on ``AdviceSwitchInputs``, one more entry in
``switch_identity`` under its own name, and one more line in ``discovery_signature``. The
cache key and the job spec carry the identity mapping whole, so neither changes.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from squadopt.application.advice_chips import CHIP_CHOICE_BASIS
from squadopt.application.football_participation import (
    FOOTBALL_PARTICIPATION_VERSION,
    bind_football_participation,
)
from squadopt.application.manager_words import (
    MANAGERS_WORD_RULE_VERSION,
    SOURCE_CLUB_NEWS_CAPTURE,
    ManagerWords,
    club_news_capture_id,
    load_manager_words,
)
from squadopt.application.top100_weight import (
    TOP100_PRICE_BASIS,
    Top100Counts,
    Top100InputsRefused,
    load_top100_counts,
    top100_manifest_path,
)
from squadopt.application.weekly_plan import (
    evidence_artifact,
    rotation_artifact,
    rotation_source_capture,
)
from squadopt.contracts.preferences import NO_PREFERENCES, DecisionPreferences
from squadopt.data._long_paths import addressable
from squadopt.data.errors import DataError
from squadopt.data.snapshots import METADATA_FILENAME, PAYLOAD_DIRECTORY, read_snapshot
from squadopt.data.sources.fpl_information import FplInformation
from squadopt.data.sources.premier_league_injuries import OfficialInjuryReport
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp
from squadopt.live import Projection, RecommendationInputs
from squadopt.live.football_artifact import (
    FootballForecast,
    football_artifact_path,
    read_football_forecast,
)
from squadopt.planning.chip_strategy import CHIP_STRATEGY_VERSION
from squadopt.planning.observed import OBSERVED_WINDOW_VERSION
from squadopt.platform.football_bundle import (
    football_bundle_path,
    football_bundle_stage_paths,
    read_football_bundle,
)
from squadopt.platform.football_minute_basis import (
    football_components_path,
    load_football_minute_basis,
)
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.prediction.football_capabilities import (
    COMPOSITE_REPROJECTION_VERSION,
    football_capabilities,
)

__all__ = [
    "CHIP_SWITCH",
    "EVIDENCE_DIRECTORY",
    "MANAGERS_WORD_SWITCH",
    "ROTATION_DIRECTORY",
    "TOP100_SWITCH",
    "AdviceSwitchInputs",
    "SwitchIdentity",
    "SwitchInputUnavailable",
    "discovery_signature",
    "load_switch_inputs",
    "switch_identity",
]

CHIP_SWITCH: Final = "chip"
MODEL_SWITCH: Final = "model"
TOP100_SWITCH: Final = "top100"
MANAGERS_WORD_SWITCH: Final = "managers_word"
#: Where the weekly run writes the two artifacts, under the repository's ``artifacts/``.
EVIDENCE_DIRECTORY: Final = "phase_b"
ROTATION_DIRECTORY: Final = "rotation"

#: One switch's identity: JSON scalars only, because it is hashed and stored as written.
SwitchIdentity = dict[str, dict[str, str | int | bool | None]]


class SwitchInputUnavailable(ValueError):
    """A switch was asked for and this capture has no input for it; ``switch`` names it."""

    def __init__(self, switch: str, detail: str) -> None:
        super().__init__(detail)
        self.switch = switch


def _composite_identity(football: FootballForecast) -> dict[str, str]:
    if not football_capabilities(football.horizon.model_version).requires_reprojection:
        return {}
    fingerprint = football.projection.diagnostics.get("composite_reprojection_fingerprint")
    if not isinstance(fingerprint, str) or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None:
        raise SwitchInputUnavailable(MODEL_SWITCH, "Composite reprojection is unbound.")
    return {
        "reprojection_version": COMPOSITE_REPROJECTION_VERSION,
        "reprojection_fingerprint": fingerprint,
    }


@dataclass(frozen=True, slots=True)
class AdviceSwitchInputs:
    """What one capture offers the switches; every field may be absent."""

    top100_counts: Top100Counts | None = None
    manager_words: ManagerWords | None = None
    #: The rotation table's digest from its verified manifest: the word's identity.
    rotation_table_sha256: str | None = None
    #: Why an input is absent, for the operator's log and never for a response.
    notes: tuple[str, ...] = ()
    football: FootballForecast | None = None
    football_components_sha256: str | None = None
    official_information: FplInformation | None = None
    football_components_bound: bool = False
    football_bundle_sha256: str | None = None
    official_injuries: OfficialInjuryReport | None = None

    def decision_information(self, snapshot_id: str) -> dict[str, object] | None:
        if self.football is None:
            return None
        identity = {
            "snapshot_id": snapshot_id,
            "forecast": self.football.fingerprint,
            "components": self.football_components_sha256,
            "components_bound": self.football_components_bound,
            "news": self.rotation_table_sha256,
            "participation": FOOTBALL_PARTICIPATION_VERSION,
            "ready_bundle": self.football_bundle_sha256,
        }
        identity.update(_composite_identity(self.football))
        if self.rotation_table_sha256 is not None:
            # The same news read under a different rule is different information: a plan
            # shown under the old rule must be told it is stale. Only where news is bound,
            # so a revision with no news does not move.
            identity["news_rule"] = MANAGERS_WORD_RULE_VERSION
        revision = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return {
            "version": "football_decision_information_v1",
            "revision": revision,
            "source_snapshot_id": snapshot_id,
            "observed_at": self.official_information.observed_at
            if self.official_information
            else None,
            "coach_news_bound": self.rotation_table_sha256 is not None,
            "minute_components_bound": self.football_components_bound,
        }


def switch_identity(
    inputs: AdviceSwitchInputs,
    *,
    top100_weight: int = 0,
    managers_word: bool = False,
    chip: str | None = None,
    model: str = "current",
    preferences: DecisionPreferences = NO_PREFERENCES,
) -> SwitchIdentity:
    """What the switched-on part of a request adds to its address; empty when all are off.

    Each switch contributes its value **and** the identity of the input it will be
    computed from, together with the version of the rule that applies it. The rule
    versions live here rather than in the configuration fingerprint because that
    fingerprint is in every plain key already written; here they reach only the keys
    they can change.
    """

    identity: SwitchIdentity = {}
    if preferences.active:
        identity["preferences"] = {
            "version": "decision_preferences_v1",
            "value": preferences.canonical(),
        }
    if model != "current":
        if model != "football" or inputs.football is None:
            raise SwitchInputUnavailable(
                MODEL_SWITCH, "This capture has no usable football forecast."
            )
        identity[MODEL_SWITCH] = {
            "name": model,
            "fingerprint": inputs.football.fingerprint,
            "components_sha256": inputs.football_components_sha256,
            "planner_version": OBSERVED_WINDOW_VERSION,
            "participation_version": FOOTBALL_PARTICIPATION_VERSION,
            "rotation_table_sha256": inputs.rotation_table_sha256,
            "ready_bundle_sha256": inputs.football_bundle_sha256,
        }
        identity[MODEL_SWITCH].update(_composite_identity(inputs.football))
        if inputs.rotation_table_sha256 is not None:
            # Which statements bind is the reader's rule, and the same table read under a
            # different rule is a different input. Named only where news is bound, so a
            # football answer with no news keeps the key it was written under.
            identity[MODEL_SWITCH]["news_rule_version"] = MANAGERS_WORD_RULE_VERSION
    if chip is not None:
        identity[CHIP_SWITCH] = {
            "chip": chip,
            "basis": CHIP_CHOICE_BASIS,
            "strategy_version": CHIP_STRATEGY_VERSION,
        }
    if top100_weight:
        counts = inputs.top100_counts
        if counts is None:
            raise SwitchInputUnavailable(
                TOP100_SWITCH,
                "This capture has no usable Top 100 counts, so no setting is offered.",
            )
        identity[TOP100_SWITCH] = {
            "weight": int(top100_weight),
            "price_basis": TOP100_PRICE_BASIS,
            "table_sha256": counts.table_sha256,
            "cohort_snapshot_id": counts.cohort_snapshot_id,
            "picks_snapshot_id": counts.picks_snapshot_id,
            "picks_gameweek": counts.picks_gameweek,
        }
    if managers_word:
        words = inputs.manager_words
        if words is None or inputs.rotation_table_sha256 is None:
            raise SwitchInputUnavailable(
                MANAGERS_WORD_SWITCH,
                "This capture has no coded club news, so the manager's word is not offered.",
            )
        identity[MANAGERS_WORD_SWITCH] = {
            "rule_version": MANAGERS_WORD_RULE_VERSION,
            "rotation_table_sha256": inputs.rotation_table_sha256,
            "source_kind": words.source_kind,
            "source_label": words.source_label,
        }
    return identity


def _evidence_candidates(artifact_root: Path, season: str, gameweek: int) -> list[Path]:
    # The naming function with a wildcard where the picks capture's hash goes, so the
    # pattern cannot drift from the name the weekly run writes.
    pattern = evidence_artifact(Path(EVIDENCE_DIRECTORY), season, gameweek, "*")[0].name
    return sorted((artifact_root / EVIDENCE_DIRECTORY).glob(pattern))


def _generated_at(table: Path) -> str:
    try:
        document = json.loads(top100_manifest_path(table).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = document.get("generated_at_utc") if isinstance(document, dict) else None
    return value if isinstance(value, str) else ""


def _stat(path: Path) -> tuple[str, int, int]:
    try:
        status = Path(addressable(path)).stat()
    except OSError:
        return (path.name, -1, -1)
    return (path.name, status.st_size, status.st_mtime_ns)


def _rotation_candidates(
    root: Path,
    season: str,
    gameweek: int,
    source_id: str,
    *,
    decision_snapshot_id: str | None = None,
) -> tuple[tuple[Path, Path], ...]:
    """Prefer the current writer, then supported V3/V2; never mask an invalid new table."""
    current = rotation_artifact(
        root, season, gameweek, source_id, decision_snapshot_id=decision_snapshot_id
    )
    legacy = [rotation_artifact(root, season, gameweek, source_id)]
    for version in (3, 2):
        stem = f"rotation_evidence_v{version}_{season}_gw{gameweek:02d}_{source_id[-12:]}"
        legacy.append((root / f"{stem}.csv", root / f"{stem}.manifest.json"))
    return tuple(dict.fromkeys((current, *legacy)))


def _rotation_manifest_binding(
    document: object,
    inputs: RecommendationInputs,
    news_capture_id: str | None,
    *,
    news_captured_at_utc: str | None = None,
) -> str:
    """An artifact's contributing sources must be this exact decision and configured news."""
    if not isinstance(document, dict):
        raise ValueError("The rotation manifest is not an object.")
    if document.get("roster_snapshot_id") != inputs.snapshot_id:
        raise ValueError("The rotation roster snapshot differs from this decision capture.")
    if (document.get("season"), document.get("target_gameweek")) != (
        str(inputs.season),
        int(inputs.deadline.gameweek),
    ):
        raise ValueError("The rotation manifest season or gameweek differs from this decision.")
    sources = document.get("source_snapshot_ids")
    expected = {inputs.snapshot_id}
    binding_fields = ("club_news_snapshot_id", "club_news_captured_at_utc")
    explicitly_bound = any(key in document for key in binding_fields)
    if (
        news_capture_id is not None
        and document.get("contract_version") == "rotation_evidence_v4"
        and not explicitly_bound
    ):
        raise ValueError("V4 evidence must bind the configured news capture time.")
    if explicitly_bound:
        recorded_time = document.get("club_news_captured_at_utc")
        if (
            news_capture_id is None
            or document.get("club_news_snapshot_id") != news_capture_id
            or not isinstance(recorded_time, str)
            or news_captured_at_utc is None
        ):
            raise ValueError(
                "The rotation manifest does not bind the configured news capture time."
            )
        completed = as_instant(
            normalize_utc_timestamp(recorded_time, label="club_news_captured_at_utc")
        )
        if completed != as_instant(news_captured_at_utc) or completed >= as_instant(
            inputs.captured_at_utc
        ):
            raise ValueError(
                "The rotation manifest does not bind the configured news capture time."
            )
    quiet = (
        explicitly_bound
        and type(document.get("claims_coded")) is int
        and document["claims_coded"] == 0
    )
    if news_capture_id is not None and not quiet:
        expected.add(news_capture_id)
    if (
        not isinstance(sources, list)
        or any(not isinstance(value, str) for value in sources)
        or len(set(sources)) != len(sources)
        or set(sources) != expected
    ):
        raise ValueError("The rotation manifest does not bind the exact configured news source.")
    recorded = document.get("table_sha256")
    if (
        not isinstance(recorded, str)
        or len(recorded) != 64
        or any(char not in "0123456789abcdef" for char in recorded)
    ):
        raise ValueError("The rotation manifest records no valid table_sha256.")
    return recorded


def discovery_signature(
    *,
    artifact_root: Path | None,
    club_news_source: Path | None,
    season: str,
    gameweek: int,
    capture_snapshot_id: str,
    snapshot_root: Path | None = None,
) -> tuple[object, ...]:
    """A cheap reading of what ``load_switch_inputs`` would look at, to notice a change.

    The api and the worker each hold their inputs for the life of a context. An export
    that lands after one of them looked would otherwise leave the two disagreeing about
    an address for as long as the capture lasts; comparing this signature per request
    (a directory listing and a few ``stat`` calls) lets both pick it up.
    """

    if artifact_root is None:
        return ()
    found: list[tuple[str, int, int]] = []
    found.append(_stat(football_artifact_path(artifact_root, capture_snapshot_id)))
    found.append(_stat(football_components_path(artifact_root, capture_snapshot_id)))
    marker = football_bundle_path(artifact_root, capture_snapshot_id)
    found.append(_stat(marker))
    found.extend(
        _stat(path) for path in football_bundle_stage_paths(artifact_root, capture_snapshot_id)
    )
    # A ready marker is written last. Sealed files are immutable, but stat their
    # small directory too so accidental corruption invalidates held contexts.
    sealed = marker.with_suffix("")
    reachable_sealed = Path(addressable(sealed))
    if reachable_sealed.is_dir():
        found.extend(
            _stat(sealed / path.relative_to(reachable_sealed))
            for path in sorted(reachable_sealed.rglob("*"))
            if path.is_file()
        )
    if snapshot_root is not None and Path(addressable(marker)).is_file():
        # Invalidation only; load_switch_inputs performs the authoritative digest,
        # clock and roster checks before using any bytes from these captures.
        try:
            if Path(addressable(marker)).stat().st_size > 2 * 1024 * 1024:
                raise ValueError("Ready marker exceeds the discovery size bound.")
            record = json.loads(Path(addressable(marker)).read_bytes())
            root = snapshot_root.resolve()
            for key in ("decision", "news", "official_injuries"):
                entry = record.get(key)
                name = entry.get("snapshot_id") if isinstance(entry, dict) else None
                if (
                    not isinstance(name, str)
                    or not name
                    or any(
                        ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
                        for ch in name
                    )
                ):
                    continue
                source = root / name
                if source.resolve() != source:
                    continue
                found.extend((_stat(source), _stat(source / METADATA_FILENAME)))
                payloads = source / PAYLOAD_DIRECTORY
                if payloads.is_dir() and payloads.resolve() == payloads:
                    found.extend(
                        _stat(path)
                        for path in sorted(payloads.iterdir())
                        if path.is_file() and not path.is_symlink()
                    )
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    for table in _evidence_candidates(artifact_root, season, gameweek):
        found.extend((_stat(table), _stat(top100_manifest_path(table))))
    if club_news_source is not None:
        source = Path(club_news_source)
        # This is only a cheap invalidation hint. Loading below verifies the full capture
        # and its metadata identity before accepting any artifact selected by this name.
        source_id = rotation_source_capture(
            capture_snapshot_id, source.name if source.is_dir() else None
        )
        for pair in _rotation_candidates(
            artifact_root / ROTATION_DIRECTORY,
            season,
            gameweek,
            source_id,
            decision_snapshot_id=capture_snapshot_id,
        ):
            found.extend(_stat(path) for path in pair)
        found.append(_stat(source))
        if source.is_dir():
            found.append(_stat(source / METADATA_FILENAME))
            payloads = source / PAYLOAD_DIRECTORY
            if payloads.is_dir():
                found.extend(_stat(path) for path in sorted(payloads.iterdir()) if path.is_file())
    return tuple(found)


def load_switch_inputs(
    *,
    artifact_root: Path | None,
    club_news_source: Path | None,
    snapshot_root: Path,
    inputs: RecommendationInputs,
    projection: Projection,
) -> AdviceSwitchInputs:
    """Find and gate this capture's switch inputs; never raises for an absent one.

    Top 100: among the week's exports, the newest generated one that passes
    ``load_top100_counts`` for this capture. A rehearsal's export and Friday's can both be
    on disk, and an export taken after this capture is refused by the gate, so "newest
    that passes" is the one the batch would have been handed. The word: the rotation
    table named after the verified news capture (or the decision capture for fixtures),
    read with its configured source.
    """

    if artifact_root is None:
        return AdviceSwitchInputs()
    season, gameweek = str(inputs.season), int(inputs.deadline.gameweek)
    notes: list[str] = []
    counts: Top100Counts | None = None
    candidates = _evidence_candidates(Path(artifact_root), season, gameweek)
    for table in sorted(
        candidates, key=lambda path: (_generated_at(path), path.name), reverse=True
    ):
        try:
            counts = load_top100_counts(table, inputs=inputs, projection=projection)
        except Top100InputsRefused as refusal:
            notes.append(f"top100 {table.name}: {refusal.reason}: {refusal}")
            continue
        break
    if not candidates:
        notes.append(f"top100: no export for {season} gameweek {gameweek}")
    bundle = None
    invalid_bundle = False
    marker = football_bundle_path(artifact_root, inputs.snapshot_id)
    if not Path(addressable(marker)).exists() and any(
        Path(addressable(path)).exists()
        for path in football_bundle_stage_paths(artifact_root, inputs.snapshot_id)
    ):
        invalid_bundle = True
        club_news_source = None
        notes.append("football bundle incomplete: publication started without a ready marker")
    if Path(addressable(marker)).exists():
        try:
            bundle = read_football_bundle(
                artifact_root=artifact_root,
                snapshot_root=snapshot_root,
                snapshot_id=inputs.snapshot_id,
            )
            if (
                projection.diagnostics.get("projection_handoff_fingerprint")
                != bundle.handoff_fingerprint
            ):
                raise ValueError("Ready bundle handoff differs from the served baseline handoff.")
            club_news_source = (
                snapshot_root / bundle.news_capture_id if bundle.news_capture_id else None
            )
        except (DataError, OSError, ValueError, KeyError, TypeError) as error:
            bundle = None
            invalid_bundle = True
            club_news_source = None
            notes.append(f"football bundle refused: {error}")
    words: ManagerWords | None = None
    digest: str | None = None
    if club_news_source is None:
        notes.append("managers_word: no club-news source configured")
    else:
        try:
            source = Path(club_news_source)
            news_id = club_news_capture_id(
                source, snapshot_root=snapshot_root, capture_reader=FILE_CAPTURE_READER
            )
            source_id = rotation_source_capture(inputs.snapshot_id, news_id)
            pairs = (
                ((bundle.files["rotation_table"], bundle.files["rotation_manifest"]),)
                if bundle is not None
                else _rotation_candidates(
                    Path(artifact_root) / ROTATION_DIRECTORY,
                    season,
                    gameweek,
                    source_id,
                    decision_snapshot_id=inputs.snapshot_id,
                )
            )
            # V2 is used only when the current pair is absent. A present but invalid
            # current artifact must not silently fall back to an older interpretation.
            selected = next(
                (pair for pair in pairs if any(Path(addressable(path)).exists() for path in pair)),
                None,
            )
            if selected is None:
                notes.append(f"managers_word: no rotation table {pairs[0][0].name}")
            else:
                table, manifest = selected
                document = json.loads(Path(addressable(manifest)).read_text(encoding="utf-8"))
                news_completed = None
                if (
                    isinstance(document, dict)
                    and news_id is not None
                    and any(
                        key in document
                        for key in ("club_news_snapshot_id", "club_news_captured_at_utc")
                    )
                ):
                    news_completed = read_snapshot(source.parent, news_id).metadata.captured_at_utc
                recorded = _rotation_manifest_binding(
                    document, inputs, news_id, news_captured_at_utc=news_completed
                )
                words = load_manager_words(
                    table,
                    club_news_source=source,
                    snapshot_root=snapshot_root,
                    capture_reader=FILE_CAPTURE_READER,
                )
                if (words.season, words.gameweek) != (season, gameweek):
                    raise ValueError(f"the table is for {words.season} gameweek {words.gameweek}")
                if news_id is not None:
                    if (
                        words.source_kind != SOURCE_CLUB_NEWS_CAPTURE
                        or words.source_label != news_id
                    ):
                        raise ValueError(
                            "Resolved words do not belong to the configured news capture."
                        )
                elif (
                    words.source_kind == SOURCE_CLUB_NEWS_CAPTURE
                    or words.source_label != source.name
                ):
                    raise ValueError(
                        "Resolved words do not belong to the configured fixture source."
                    )
                digest = recorded
        except (DataError, OSError, ValueError, KeyError) as error:
            # An unreadable table turns the switch off; it does not stop plain planning.
            notes.append(f"managers_word: {error}")
            words, digest = None, None
    football = None
    components_sha256 = None
    components_bound = False
    try:
        if bundle is not None and bundle.news_capture_id is not None and words is None:
            raise ValueError(
                "The sealed news input cannot be resolved; refusing the football bundle."
            )
        if invalid_bundle:
            raise ValueError("The ready bundle is invalid; no partial football inputs are served.")
        football = read_football_forecast(
            football_artifact_path(artifact_root, inputs.snapshot_id), inputs
        )
        if (
            football_capabilities(football.horizon.model_version).requires_ready_bundle
            and bundle is None
        ):
            raise ValueError("The joint-role model requires a complete ready bundle.")
        minute_input = load_football_minute_basis(
            artifact_root=artifact_root,
            snapshot_root=snapshot_root,
            inputs=inputs,
            football=football,
        )
        components_sha256 = minute_input.components_sha256
        components_bound = minute_input.basis is not None
        if bundle is not None and not components_bound:
            raise ValueError(
                "The sealed component basis is unavailable; no partial bundle is served."
            )
        football = bind_football_participation(
            football,
            inputs,
            manager_words=words,
            rotation_table_sha256=digest,
            minute_basis=minute_input.basis,
            minute_basis_reason=minute_input.reason,
        )
    except (DataError, OSError, ValueError, KeyError, TypeError) as error:
        notes.append(f"football: {error}")
        football = None
        components_sha256 = None
        components_bound = False
    return AdviceSwitchInputs(
        top100_counts=counts,
        manager_words=words,
        rotation_table_sha256=digest,
        notes=tuple(notes),
        football=football,
        football_components_sha256=components_sha256,
        football_components_bound=components_bound,
        football_bundle_sha256=bundle.fingerprint if bundle is not None else None,
        official_injuries=bundle.official_injuries if bundle is not None else None,
        official_information=inputs.official_information,
    )

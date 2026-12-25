"""Deadline inputs and projection handoffs read by both API and worker."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

import pandas as pd

from squadopt.contracts.handoff_versions import (
    COMPONENT_DEFCON_MODEL_VERSIONS,
    COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
    COMPONENT_ELITE_MODEL_VERSION,
    COMPONENT_FEATURE_CONTRACT_VERSION,
    COMPONENT_MODEL_VERSION,
    DEFCON_SERVED_VERSIONS,
    ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
    IN_SEASON_MODEL_VERSION,
    PROJECTION_HANDOFF_CONTRACT_VERSION,
)
from squadopt.data.capture import CapturedSnapshot
from squadopt.data.errors import DataSourceError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    GameweekDeadline,
    availability_snapshot,
    gameweek_deadlines,
    next_open_deadline,
    player_snapshot,
)
from squadopt.data.sources.fpl_information import FplInformation, captured_fpl_information
from squadopt.data.timestamps import as_instant


@dataclass(frozen=True, slots=True)
class InSeasonProjection:
    """A mid-season projection handed to the live path by the model that produced it.

    Rows map the persistent player code to expected points for one deadline; identity,
    club, position, and price come from the capture, which is the deadline-known source
    for them. The producer states its model identity and the capture it projected from,
    and the live path refuses a handoff for a different season, gameweek, or capture.
    Which model versions may decide a live squad is the promotion decision, checked at
    decision time, not here.
    """

    season: str
    gameweek: int
    source_snapshot_id: str
    model_name: str
    model_version: str
    feature_contract_version: str
    expected_points: Mapping[int, float]
    appearance_probability: Mapping[int, float] | None = None
    """The chance each player appears at all, where the producer estimated one.

    Optional twice over, and the two absences mean different things. ``None`` is a
    producer that does not estimate appearance, which is every route but the component
    one; a player missing from a mapping that is present is a player that producer did
    not model, which the direct-control route leaves by contract. Neither is a zero, and
    a consumer meeting either applies whatever rule it applies without this number.

    It travels beside ``expected_points`` rather than inside it because the two answer
    different questions: the points are what the player is worth this week, and this is
    how much of that is the chance of being there at all. The bench rule needs them
    apart (#531)."""
    evidence_fingerprint: str | None = None
    diagnostics: Mapping[str, object] = field(default_factory=dict)
    contract_version: str = PROJECTION_HANDOFF_CONTRACT_VERSION
    augmentation_fingerprint: str | None = None
    """Optional binding of an additive component's base, declaration and capture inputs.

    Absent on existing producers, so their serialized bytes and fingerprints stay exact.
    This identity does not promote a model or replace its original evidence identity.
    """
    next_match_expected_points: Mapping[int, float] | None = None
    """What one match is worth to a player whose club has no match in this gameweek.

    Such a player's ``expected_points`` are zero, because his club does not play, and a
    later gameweek cannot be read from a zero. So the producer states, from the same
    information state, his points in one match at the venue of his club's next fixture.
    Only the fixture changes: his recent minutes, points and price are the ones this week's
    number was made from.

    ``None`` is a producer that states none: a week in which every club plays, a route that
    does not estimate it, or a file from before the field. A player missing from a mapping
    that is present has no number of this kind, because his club plays this week or has no
    fixture left. Never a zero for "not stated". A player in it is worth exactly nothing
    this week; any other is refused."""
    next_match_appearance_probability: Mapping[int, float] | None = None
    """The chance of appearing in that one match, where the producer modelled one.

    It is to the next-match points what ``appearance_probability`` is to this week's: the
    availability rule and the club appearance return read the two together."""

    def __post_init__(self) -> None:
        if self.contract_version != PROJECTION_HANDOFF_CONTRACT_VERSION:
            raise DataSourceError("Unsupported projection handoff contract_version.")
        for name in ("season", "source_snapshot_id", "model_name", "model_version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise DataSourceError(f"Projection handoff {name} must be non-empty text.")
        if not isinstance(self.feature_contract_version, str):
            raise DataSourceError("Projection handoff feature_contract_version must be text.")
        if (
            isinstance(self.gameweek, bool)
            or not isinstance(self.gameweek, int)
            or self.gameweek < 1
        ):
            raise DataSourceError("Projection handoff gameweek must be a positive integer.")
        points: dict[int, float] = {}
        for player, value in dict(self.expected_points).items():
            if isinstance(player, bool) or not isinstance(player, int):
                raise DataSourceError("Projection handoff player ids must be integers.")
            number = float(value)
            if not math.isfinite(number):
                raise DataSourceError(f"Projection handoff has a non-finite value for {player}.")
            points[int(player)] = number
        if not points:
            raise DataSourceError("Projection handoff carries no rows.")
        if self.evidence_fingerprint is not None and (
            len(self.evidence_fingerprint) != 64
            or any(character not in "0123456789abcdef" for character in self.evidence_fingerprint)
        ):
            raise DataSourceError(
                "Projection handoff evidence_fingerprint must be a lowercase SHA-256 digest."
            )
        if self.augmentation_fingerprint is not None and (
            not isinstance(self.augmentation_fingerprint, str)
            or len(self.augmentation_fingerprint) != 64
            or any(
                character not in "0123456789abcdef" for character in self.augmentation_fingerprint
            )
        ):
            raise DataSourceError(
                "Projection handoff augmentation_fingerprint must be a lowercase SHA-256 digest."
            )
        if self.model_version == ELITE_EVIDENCE_MODEL_VERSION and (
            self.evidence_fingerprint is None
            or self.feature_contract_version != ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION
        ):
            raise DataSourceError(
                "The operational elite model requires its evidence fingerprint and exact "
                f"feature contract {ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION!r}."
            )
        if self.model_version == COMPONENT_ELITE_MODEL_VERSION and (
            self.evidence_fingerprint is None
            or self.feature_contract_version != COMPONENT_ELITE_FEATURE_CONTRACT_VERSION
        ):
            raise DataSourceError(
                "The component elite model requires its evidence fingerprint and exact "
                f"feature contract {COMPONENT_ELITE_FEATURE_CONTRACT_VERSION!r}."
            )
        if self.model_version == IN_SEASON_MODEL_VERSION and self.evidence_fingerprint is not None:
            raise DataSourceError(
                "The legacy in-season control cannot claim an elite evidence fingerprint."
            )
        if self.model_version == COMPONENT_MODEL_VERSION and (
            self.evidence_fingerprint is not None
            or self.feature_contract_version != COMPONENT_FEATURE_CONTRACT_VERSION
        ):
            raise DataSourceError(
                "The Phase C component model requires no external evidence fingerprint and "
                f"the exact feature contract {COMPONENT_FEATURE_CONTRACT_VERSION!r}."
            )
        if self.model_version in COMPONENT_DEFCON_MODEL_VERSIONS:
            base = next(
                name
                for name, version in DEFCON_SERVED_VERSIONS.items()
                if version == self.model_version
            )
            on_elite = base == COMPONENT_ELITE_MODEL_VERSION
            contract = (
                COMPONENT_ELITE_FEATURE_CONTRACT_VERSION
                if on_elite
                else COMPONENT_FEATURE_CONTRACT_VERSION
            )
            if (
                self.augmentation_fingerprint is None
                or self.feature_contract_version != contract
                or (self.evidence_fingerprint is not None) != on_elite
            ):
                raise DataSourceError(
                    "A component model with the defensive contribution term requires its "
                    f"augmentation fingerprint, the base's feature contract {contract!r} "
                    "and the base's evidence identity."
                )
        object.__setattr__(self, "expected_points", MappingProxyType(points))
        object.__setattr__(self, "diagnostics", MappingProxyType(dict(self.diagnostics)))
        object.__setattr__(self, "appearance_probability", self._appearance())
        object.__setattr__(self, "next_match_expected_points", self._next_match_points())
        object.__setattr__(self, "next_match_appearance_probability", self._next_match_appearance())

    def _next_match_points(self) -> Mapping[int, float] | None:
        """Validate the optional next-match points, or leave them absent.

        An empty mapping is read as no mapping: it states nothing, and keeping it apart from
        ``None`` would give two handoffs that say the same thing two fingerprints. Points of
        one match are finite and never negative; every number this handoff composes is.
        """

        if self.next_match_expected_points is None:
            return None
        values: dict[int, float] = {}
        for player, value in dict(self.next_match_expected_points).items():
            if isinstance(player, bool) or not isinstance(player, int):
                raise DataSourceError("Projection handoff player ids must be integers.")
            number = float(value)
            if not math.isfinite(number) or number < 0.0:
                raise DataSourceError(
                    f"Projection handoff next-match points for {player} are {number!r}; the "
                    "points of one match are a finite number that is not negative."
                )
            if int(player) not in self.expected_points:
                raise DataSourceError(
                    f"Projection handoff states next-match points for {player}, which it "
                    "gives no expected points for. The two describe the same roster."
                )
            if self.expected_points[int(player)] != 0.0:
                raise DataSourceError(
                    f"Projection handoff states next-match points for {player}, who is worth "
                    f"{self.expected_points[int(player)]!r} this week. Only a player whose "
                    "club has no match, and so is worth nothing this week, has a next match "
                    "to be read from."
                )
            values[int(player)] = number
        return MappingProxyType(values) if values else None

    def _next_match_appearance(self) -> Mapping[int, float] | None:
        """Validate the optional next-match appearance chances, or leave them absent."""

        if self.next_match_appearance_probability is None:
            return None
        chances: dict[int, float] = {}
        stated = self.next_match_expected_points or {}
        for player, value in dict(self.next_match_appearance_probability).items():
            if isinstance(player, bool) or not isinstance(player, int):
                raise DataSourceError("Projection handoff player ids must be integers.")
            number = float(value)
            if not math.isfinite(number) or not 0.0 <= number <= 1.0:
                raise DataSourceError(
                    f"Projection handoff next-match appearance_probability for {player} is "
                    f"{number!r}; a chance lies in [0, 1]."
                )
            if int(player) not in stated:
                raise DataSourceError(
                    f"Projection handoff states a next-match appearance chance for {player}, "
                    "which it gives no next-match points for."
                )
            chances[int(player)] = number
        return MappingProxyType(chances) if chances else None

    def _appearance(self) -> Mapping[int, float] | None:
        """Validate the optional appearance mapping, or leave it absent.

        A probability outside ``[0, 1]`` is refused rather than clipped. The bench rule
        divides by this number, so a value above one would quietly reorder a bench and a
        negative one would flip it, and neither is a thing a clip can repair into a fact.
        A player the producer did not model is absent from the mapping, never zero: zero
        is the claim that the player will certainly not appear, which is what a blank
        gameweek says and not what an unmodelled player says.
        """

        if self.appearance_probability is None:
            return None
        chances: dict[int, float] = {}
        for player, value in dict(self.appearance_probability).items():
            if isinstance(player, bool) or not isinstance(player, int):
                raise DataSourceError("Projection handoff player ids must be integers.")
            number = float(value)
            if not math.isfinite(number) or not 0.0 <= number <= 1.0:
                raise DataSourceError(
                    f"Projection handoff appearance_probability for {player} is {number!r}; "
                    "a chance lies in [0, 1]."
                )
            if int(player) not in self.expected_points:
                raise DataSourceError(
                    f"Projection handoff states an appearance chance for {player}, which it "
                    "gives no expected points for. The two describe the same projection."
                )
            chances[int(player)] = number
        return MappingProxyType(chances)

    @property
    def fingerprint(self) -> str:
        payload = {
            "season": self.season,
            "gameweek": self.gameweek,
            "source_snapshot_id": self.source_snapshot_id,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "feature_contract_version": self.feature_contract_version,
            "expected_points": {
                str(player): f"{value:.9f}"
                for player, value in sorted(self.expected_points.items())
            },
        }
        if self.evidence_fingerprint is not None:
            payload["evidence_fingerprint"] = self.evidence_fingerprint
        if self.augmentation_fingerprint is not None:
            payload["augmentation_fingerprint"] = self.augmentation_fingerprint
        # Added only when present, so a handoff that states no appearance chance keeps
        # exactly the fingerprint it has today and an old file still verifies. Two
        # handoffs agreeing on every point and differing here are different projections:
        # they order a bench differently, so the identity has to tell them apart.
        if self.appearance_probability is not None:
            payload["appearance_probability"] = {
                str(player): f"{value:.9f}"
                for player, value in sorted(self.appearance_probability.items())
            }
        # The same rule again: present only in a week some club does not play, so every
        # other week's handoff keeps its fingerprint, and two handoffs that value a blank
        # club's next match differently are two projections of its later weeks.
        for name, mapping in (
            ("next_match_expected_points", self.next_match_expected_points),
            ("next_match_appearance_probability", self.next_match_appearance_probability),
        ):
            if mapping is not None:
                payload[name] = {
                    str(player): f"{value:.9f}" for player, value in sorted(mapping.items())
                }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


def _read_appearance(document: Mapping[str, object]) -> Mapping[int, float] | None:
    """The optional appearance mapping of a handoff document, or nothing.

    A file written before this key existed has no key, which is the same fact as a
    producer that does not estimate appearance, and both read as ``None``. A key that is
    present and not an object is a malformed document rather than an absence.
    """

    rows = document.get("appearance_probability")
    if rows is None:
        return None
    if not isinstance(rows, dict):
        raise DataSourceError(
            "Projection handoff appearance_probability must map player codes to chances."
        )
    return {int(player): float(value) for player, value in rows.items()}


def _read_next_match(document: Mapping[str, object], key: str) -> Mapping[int, float] | None:
    """One of a handoff document's optional next-match mappings, or nothing.

    Read as ``appearance_probability`` is: no key is a producer that states none, which is
    also every file written before the key existed, and a key that is not an object is a
    malformed document.
    """

    rows = document.get(key)
    if rows is None:
        return None
    if not isinstance(rows, dict):
        raise DataSourceError(f"Projection handoff {key} must map player codes to numbers.")
    return {int(player): float(value) for player, value in rows.items()}


def projection_handoff_from_text(path: Path, text: str) -> InSeasonProjection:
    """Decode and verify a handoff, retaining its location for diagnostic messages."""
    document = json.loads(text)
    if not isinstance(document, dict):
        raise DataSourceError("Projection handoff must be a JSON object.")
    rows = document.get("expected_points")
    if not isinstance(rows, dict):
        raise DataSourceError("Projection handoff must map player codes to expected points.")
    try:
        projection = InSeasonProjection(
            season=str(document.get("season", "")),
            gameweek=int(document.get("gameweek", 0)),
            source_snapshot_id=str(document.get("source_snapshot_id", "")),
            model_name=str(document.get("model_name", "")),
            model_version=str(document.get("model_version", "")),
            feature_contract_version=str(document.get("feature_contract_version", "")),
            expected_points={int(player): float(value) for player, value in rows.items()},
            appearance_probability=_read_appearance(document),
            evidence_fingerprint=(
                str(document["evidence_fingerprint"])
                if document.get("evidence_fingerprint") is not None
                else None
            ),
            diagnostics=dict(document.get("diagnostics") or {}),
            contract_version=str(document.get("contract_version", "")),
            augmentation_fingerprint=document.get("augmentation_fingerprint"),
            next_match_expected_points=_read_next_match(document, "next_match_expected_points"),
            next_match_appearance_probability=_read_next_match(
                document, "next_match_appearance_probability"
            ),
        )
    except (TypeError, ValueError) as error:
        raise DataSourceError(f"Projection handoff at {path} is malformed: {error}") from error
    recorded = document.get("fingerprint")
    if recorded is not None and recorded != projection.fingerprint:
        raise DataSourceError(
            f"Projection handoff at {path} does not match its recorded fingerprint; "
            "the file was edited after it was written."
        )
    return projection


def season_from_bootstrap(bootstrap: bytes) -> str:
    """Name the season a bootstrap payload describes, from its own published deadlines.

    A season is named for the calendar year it starts in, and its first deadline falls in
    that year, so the earliest published deadline settles it. Taking bytes rather than a
    whole capture is what lets a caller that already holds one collector's bootstrap — a
    Top-100 cohort capture, say — name its season without a second home for the rule.
    """

    deadlines = gameweek_deadlines(bootstrap)
    earliest = min(deadlines, key=lambda entry: entry.gameweek)
    start = as_instant(earliest.deadline_utc).year
    return f"{start}-{(start + 1) % 100:02d}"


def infer_season(snapshot: CapturedSnapshot) -> str:
    """Name the season a capture describes, from its own published deadlines.

    Deriving it beats asking the caller: a season passed by hand can be wrong, and a
    capture filed under the wrong season would join the wrong history.
    """

    bootstrap = snapshot.payloads.get(BOOTSTRAP_PAYLOAD)
    if bootstrap is None:
        raise DataSourceError(
            f"Snapshot {snapshot.metadata.snapshot_id!r} carries no {BOOTSTRAP_PAYLOAD!r} "
            "payload, so its season cannot be determined."
        )
    return season_from_bootstrap(bootstrap)


@dataclass(frozen=True, slots=True)
class RecommendationInputs:
    """Everything read out of a capture, before any projection is made."""

    snapshot_id: str
    captured_at_utc: str
    season: str
    deadline: GameweekDeadline
    players: pd.DataFrame
    availability: pd.DataFrame
    official_information: FplInformation | None = None
    published_gameweeks: frozenset[int] = frozenset()


def read_inputs(
    snapshot: CapturedSnapshot,
    *,
    season: str,
    gameweek: int | None = None,
) -> RecommendationInputs:
    """Read the roster, the availability and the target deadline out of one capture.

    ``gameweek`` names a target explicitly, which is what replay does. Left out, the
    target is the earliest deadline that had not closed when the capture was taken —
    resolved from the capture's own instant rather than from the clock now, so replaying
    an old capture asks the question that capture was taken to answer.
    """

    bootstrap = snapshot.payloads.get(BOOTSTRAP_PAYLOAD)
    if bootstrap is None:
        raise DataSourceError(
            f"Snapshot {snapshot.metadata.snapshot_id!r} carries no {BOOTSTRAP_PAYLOAD!r} "
            "payload, so it cannot describe a roster."
        )

    deadlines = gameweek_deadlines(bootstrap)
    if gameweek is None:
        deadline = next_open_deadline(deadlines, as_of_utc=snapshot.metadata.captured_at_utc)
    else:
        matched = [entry for entry in deadlines if entry.gameweek == gameweek]
        if not matched:
            published = sorted(entry.gameweek for entry in deadlines)
            raise DataSourceError(
                f"Snapshot {snapshot.metadata.snapshot_id!r} publishes no gameweek "
                f"{gameweek}; it carries {published[:5]!r} through {published[-1:]!r}."
            )
        deadline = matched[0]

    return RecommendationInputs(
        snapshot_id=snapshot.metadata.snapshot_id,
        captured_at_utc=snapshot.metadata.captured_at_utc,
        season=season,
        deadline=deadline,
        players=player_snapshot(bootstrap),
        availability=availability_snapshot(bootstrap),
        official_information=captured_fpl_information(
            bootstrap,
            season=season,
            gameweek=deadline.gameweek,
            snapshot_id=snapshot.metadata.snapshot_id,
            observed_at=snapshot.metadata.captured_at_utc,
        ),
        published_gameweeks=frozenset(entry.gameweek for entry in deadlines),
    )


def handoff_path_for(root: Path, season: str, gameweek: int) -> Path:
    """Where the producer's projection handoff for a deadline is expected."""

    return Path(root) / f"{season}-gw{gameweek:02d}.json"

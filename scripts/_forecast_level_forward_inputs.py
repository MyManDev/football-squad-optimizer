"""Bind public forecast columns to the captured inputs that decided their player-level terms."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from squadopt.application.defcon_component import identity, served_handoff
from squadopt.application.forecast_record import FORECAST_POINTS_SCALE
from squadopt.data._long_paths import addressable
from squadopt.data.snapshots import (
    CapturedSnapshot,
    SnapshotMetadata,
    payload_checksum,
    snapshot_id_second,
)
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    live_payload,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import (
    InSeasonProjection,
    RecommendationInputs,
    project,
    read_inputs,
)
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.prediction.availability import apply_availability
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS

PRIOR_WEEKS = 3


def _document(snapshot: CapturedSnapshot, name: str) -> Any:
    return json.loads(snapshot.payloads[name])


def _codes(snapshot: CapturedSnapshot) -> dict[int, int]:
    return {
        int(element["id"]): int(element["code"])
        for element in _document(snapshot, BOOTSTRAP_PAYLOAD)["elements"]
    }


def week_outcomes(snapshot: CapturedSnapshot, week: int) -> dict[int, dict[str, int]]:
    """Total points, minutes and awarded defensive contribution points by player code."""

    codes = _codes(snapshot)
    result: dict[int, dict[str, int]] = {}
    for element in _document(snapshot, live_payload(week))["elements"]:
        code = codes.get(int(element["id"]))
        if code is None:
            continue
        award = sum(
            int(stat["points"])
            for fixture in element["explain"]
            for stat in fixture["stats"]
            if stat["identifier"] == "defensive_contribution"
        )
        result[code] = {
            "points": int(element["stats"]["total_points"]),
            "minutes": int(element["stats"]["minutes"]),
            "defensive_contribution": award,
        }
    return result


def prior_minutes(snapshot: CapturedSnapshot, week: int) -> dict[int, float]:
    """Mean minutes over the gameweeks just before ``week``, from the decision capture."""

    totals: dict[int, float] = {}
    weeks = [value for value in range(week - PRIOR_WEEKS, week) if value >= 1]
    for prior in weeks:
        for code, outcome in week_outcomes(snapshot, prior).items():
            totals[code] = totals.get(code, 0.0) + outcome["minutes"]
    return {code: total / len(weeks) for code, total in totals.items()}


SEASON = "2026-27"
REPAIRED_VERSION = DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]


@dataclass(frozen=True)
class PlayerDetail:
    position: str
    mean_prior_minutes: float
    defcon_forecast: float
    defcon_scored: int
    appeared: bool
    appearance_probability: float | None
    left_alone: bool


@dataclass(frozen=True)
class WeekDetails:
    status: Literal["valid", "unavailable", "void"]
    reason: str | None = None
    model_version: str | None = None
    component_status: str | None = None
    handoff_fingerprint: str | None = None
    players: dict[int, PlayerDetail] = field(default_factory=dict)


def _with_payloads(
    root: Path, snapshot: CapturedSnapshot, names: Sequence[str]
) -> CapturedSnapshot:
    metadata = snapshot.metadata
    directory = root / metadata.snapshot_id / "payloads"
    contents = dict(snapshot.payloads)
    for name in names:
        content = (directory / name).read_bytes()
        if payload_checksum(content) != metadata.checksums.get(name):
            raise ValueError("The captured game document differs from its manifest.")
        contents[name] = content
    return CapturedSnapshot(metadata, contents)


def _capture(root: Path, capture: str) -> CapturedSnapshot:
    if not re.fullmatch(r"fpl-live-\d{8}T\d{6}Z-[a-f0-9]{12}", capture) or not (
        as_instant("2026-07-01T00:00:00Z")
        <= snapshot_id_second(capture)
        < as_instant("2027-07-01T00:00:00Z")
    ):
        raise ValueError("Expected a 2026-27 FPL game capture.")
    directory = root / capture
    metadata = SnapshotMetadata(**json.loads((directory / "metadata.json").read_bytes()))
    if metadata.snapshot_id != capture or metadata.source != "fpl-live":
        raise ValueError("The retained capture and public snapshot identity differ.")
    snapshot = _with_payloads(root, CapturedSnapshot(metadata, {}), [BOOTSTRAP_PAYLOAD])
    # Check the source, immutable manifest, ID, roster and season before reading any event.
    identity(snapshot)
    return snapshot


def _issued(
    root: Path, inputs: RecommendationInputs, published: Mapping[int, int], scale: int
) -> tuple[InSeasonProjection, pd.DataFrame]:
    gw = inputs.deadline.gameweek
    current = handoff_path_for(root, SEASON, gw)
    candidates = [current] if current.exists() else []
    archive = root / "by-capture" / inputs.snapshot_id
    candidates.extend(sorted(archive.glob("*.json")))
    matches: dict[str, tuple[InSeasonProjection, pd.DataFrame]] = {}
    same_capture = False
    for path in candidates:
        if path.parent == archive and hashlib.sha256(path.read_bytes()).hexdigest() != path.stem:
            raise ValueError(f"GW{gw}: the archived handoff fails its content address.")
        handoff = read_projection_handoff(path)
        if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
            inputs.snapshot_id,
            SEASON,
            gw,
        ):
            continue
        if handoff.fingerprint in matches:
            previous, _ = matches[handoff.fingerprint]
            for key in ("defcon_component_status", "defcon_component"):
                if previous.diagnostics.get(key) != handoff.diagnostics.get(key):
                    raise ValueError(
                        f"GW{gw}: matching handoffs disagree on the DEFCON diagnostics."
                    )
            continue
        same_capture = True
        table = project(inputs, in_season=handoff).table.set_index("player_id", drop=False)
        replayed = {
            int(code): scale_expected_points(xp, scale)
            for code, xp in table[["player_id", "expected_points"]].itertuples(
                index=False, name=None
            )
        }
        if replayed == published:
            matches[handoff.fingerprint] = (handoff, table)
    if not same_capture:
        raise FileNotFoundError(
            f"GW{gw}: the issued forecast handoff for the public capture is unavailable."
        )
    if len(matches) != 1:
        raise ValueError(
            f"GW{gw}: expected one distinct captured handoff matching every public forecast."
        )
    return next(iter(matches.values()))


def _decided_terms(
    decision: CapturedSnapshot, inputs: RecommendationInputs, handoff: InSeasonProjection
) -> dict[int, float]:
    if handoff.model_version == COMPONENT_MODEL_VERSION:
        return dict.fromkeys(handoff.expected_points, 0.0)
    archived = handoff.diagnostics.get("defcon_component")
    if (
        not isinstance(archived, Mapping)
        or archived.get("base_model_version") != COMPONENT_MODEL_VERSION
    ):
        raise ValueError("The repaired handoff lacks its original component binding.")
    # The weekly producer adds a term to each input point value. A zero vector exposes
    # those same terms: their only inputs are the original appearance chances and capture.
    zero = replace(
        handoff,
        expected_points=dict.fromkeys(handoff.expected_points, 0.0),
        model_version=COMPONENT_MODEL_VERSION,
        augmentation_fingerprint=None,
        diagnostics={},
    )
    isolated = served_handoff(decision, zero)
    computed = isolated.diagnostics.get("defcon_component")
    if (
        isolated.model_version != handoff.model_version
        or not isinstance(computed, Mapping)
        or {k: v for k, v in computed.items() if k not in ("base_fingerprint", "term_total")}
        != {k: v for k, v in archived.items() if k not in ("base_fingerprint", "term_total")}
    ):
        raise ValueError(
            "Replaying the DEFCON term disagrees with the issued component diagnostics."
        )
    if not math.isclose(
        float(computed["term_total"]), float(archived["term_total"]), abs_tol=1e-10, rel_tol=1e-12
    ):
        raise ValueError("The reconstructed DEFCON total differs from the issued total.")
    # The aggregate diagnostics are not part of the projection fingerprint. Verify their
    # original component binding as well, including the issued base fingerprint.
    binding = {
        k: archived[k]
        for k in (
            "contract_version",
            "base_fingerprint",
            "declaration_sha256",
            "candidate_version",
            "input_hashes",
        )
    }
    digest = hashlib.sha256(
        json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if digest != handoff.augmentation_fingerprint:
        raise ValueError("The archived DEFCON input binding differs from the issued fingerprint.")
    term_table = project(inputs, in_season=isolated).table
    return dict(zip(term_table.player_id, term_table.expected_points, strict=True))


def forward_week_details(
    *,
    snapshot_root: Path,
    handoff_root: Path,
    week: Mapping[str, Any],
    players: Sequence[Mapping[str, Any]],
    scale: int,
) -> WeekDetails:
    """Bind a checked week to its issued model and enrich the paired players."""
    # Retained handoffs have a 69-character filename below the capture directory.
    snapshot_root = Path(addressable(snapshot_root))
    handoff_root = Path(addressable(handoff_root))
    gw = week["gameweek"]
    if gw not in range(6, 19) or scale != FORECAST_POINTS_SCALE:
        raise ValueError("Expected a registered 2026-27 gameweek at the public forecast scale.")
    if not week["actual_checked"] or not isinstance(week["actual"], list):
        raise ValueError(f"GW{gw}: the public outcome is not checked.")
    published = {
        p["id"]: x for p, x in zip(players, week["expected_scaled"], strict=True) if x is not None
    }
    actual = {p["id"]: x for p, x in zip(players, week["actual"], strict=True) if x is not None}
    try:
        decision = _capture(snapshot_root, week["forecast_snapshot_id"])
        inputs = read_inputs(decision, season=SEASON, gameweek=gw)
        deadline = as_instant(inputs.deadline.deadline_utc)
        if (
            deadline != as_instant(week["deadline_utc"])
            or not as_instant(decision.metadata.captured_at_utc)
            <= as_instant(week["forecast_generated_at_utc"])
            < deadline
        ):
            raise ValueError(
                f"GW{gw}: decision capture and pre-deadline publication times disagree."
            )
        handoff, table = _issued(handoff_root, inputs, published, scale)
    except FileNotFoundError:
        return WeekDetails(
            "unavailable", "The issued handoff or its decision capture is unavailable."
        )

    version = handoff.model_version
    component = handoff.diagnostics.get("defcon_component_status")
    status = str(component) if component is not None else None
    details = WeekDetails("valid", None, version, status, handoff.fingerprint)
    if (gw >= 15 and (version != REPAIRED_VERSION or status != "added")) or (
        gw <= 14 and version != COMPONENT_MODEL_VERSION
    ):
        return replace(
            details,
            status="void",
            reason="The issued model or DEFCON status differs from the registered version.",
        )

    prior_weeks = range(gw - PRIOR_WEEKS, gw)
    documents = [live_payload(p) for p in prior_weeks]
    if version == REPAIRED_VERSION:
        archived = handoff.diagnostics.get("defcon_component")
        if not isinstance(archived, Mapping):
            raise ValueError("The repaired handoff has no component diagnostics.")
        fitted = archived.get("fitted_gameweeks")
        if not isinstance(fitted, list) or any(
            type(p) is not int or p not in range(1, gw) for p in fitted
        ):
            raise ValueError("The archived component admits only earlier gameweeks.")
        documents = [
            FIXTURES_PAYLOAD,
            *(live_payload(p) for p in sorted(set(fitted) | set(prior_weeks))),
        ]
    try:
        decision = _with_payloads(snapshot_root, decision, documents)
        outcome = _capture(snapshot_root, week["actual_snapshot_id"])
        outcome = _with_payloads(snapshot_root, outcome, [live_payload(gw)])
    except FileNotFoundError:
        return replace(
            details, status="unavailable", reason="A captured game document is unavailable."
        )
    if (
        as_instant(outcome.metadata.captured_at_utc) != as_instant(week["actual_captured_at_utc"])
        or as_instant(outcome.metadata.captured_at_utc) <= deadline
        or gw not in scored_gameweeks(outcome.payloads[BOOTSTRAP_PAYLOAD])
    ):
        raise ValueError(f"GW{gw}: the public outcome does not bind to a settled capture.")
    outcomes = week_outcomes(outcome, gw)
    # The public record can include new players absent at decision time. Check every
    # published actual, including its nulls, before selecting the paired population.
    if any(actual.get(p["id"]) != outcomes.get(p["id"], {}).get("points") for p in players):
        raise ValueError(f"GW{gw}: the captured game points differ from the public actual column.")
    prior = prior_minutes(decision, gw)
    terms = _decided_terms(decision, inputs, handoff)
    raw = inputs.players[["player_id"]].assign(expected_points=1.0)
    adjustment = apply_availability(raw, inputs.availability)
    multipliers = dict(zip(raw.player_id, adjustment.multiplier, strict=True))
    rows = {}
    for code in published.keys() & actual.keys():
        chance = (
            table.at[code, "appearance_probability"] if "appearance_probability" in table else None
        )
        rows[code] = PlayerDetail(
            position=str(table.at[code, "position"]),
            mean_prior_minutes=prior.get(code, 0.0),
            defcon_forecast=terms[code],
            defcon_scored=outcomes[code]["defensive_contribution"],
            appeared=outcomes[code]["minutes"] > 0,
            appearance_probability=None if pd.isna(chance) else float(str(chance)),
            left_alone=multipliers[code] == 1,
        )
    return replace(details, players=rows)

"""Turn a captured deadline snapshot into a squad recommendation.

Two modes, and the difference between them is the whole point. **Live** resolves the next
deadline that has not closed and recommends for it. **Replay** rebuilds a past
recommendation from a stored snapshot and must return exactly what it returned then —
which is only possible because the capture is immutable and every input is either in it or
pinned.

The projection comes from the **operational control**, the deterministic baseline, and not
from the production candidate. The candidate was measured against the pre-registered gates
and did not clear them, so it is not what decides a real squad. That is not a formality:
recommending from an unpromoted model would make the gates decorative.

Availability is applied after the projection as an explicit multiplier, never as a model
input, because a live capture can prove it preceded the deadline and the archive cannot.
Every adjustment it makes is reported.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import pandas as pd

from squadopt.contracts.handoff_versions import (
    COMPONENT_DEFCON_MODEL_VERSIONS as COMPONENT_DEFCON_MODEL_VERSIONS,
)
from squadopt.contracts.handoff_versions import (
    PROJECTION_HANDOFF_CONTRACT_VERSION as PROJECTION_HANDOFF_CONTRACT_VERSION,
)
from squadopt.data.capture_inputs import InSeasonProjection as InSeasonProjection
from squadopt.data.capture_inputs import RecommendationInputs as RecommendationInputs
from squadopt.data.capture_inputs import infer_season as infer_season
from squadopt.data.capture_inputs import projection_handoff_from_text
from squadopt.data.capture_inputs import read_inputs as read_inputs
from squadopt.data.capture_inputs import season_from_bootstrap as season_from_bootstrap
from squadopt.data.errors import DataSourceError
from squadopt.features.cross_season import CrossSeasonConfig
from squadopt.prediction.appearance_return import return_removed_appearances
from squadopt.prediction.availability import (
    AvailabilityRuleConfig,
    apply_availability,
)
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.config import BaselineProjectionConfig
from squadopt.prediction.elite_evidence import (
    COMPONENT_ELITE_MODEL_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
)
from squadopt.prediction.in_season import IN_SEASON_MODEL_VERSION
from squadopt.prediction.opening import build_opening_projection_from_snapshot

# Named so a report cannot describe itself as coming from a model that was never promoted.
CONTROL_MODEL_NAME: Final = "squadopt-deterministic-baseline"
CONTROL_MODEL_VERSION: Final = "opening-carry-over-v1"
OPENING_FEATURE_CONTRACT_VERSION: Final = "opening-carry-over-features-v1"

# What the projection can answer on its own. The opening path carries a completed season
# into a season with no played gameweeks; a later gameweek needs the current season's own
# history, which no live source in this project captures, so a mid-season projection is
# handed in by its producer under the contract below and the live path records whose it was.
SUPPORTED_TARGET_GAMEWEEK: Final = 1
# Model versions promoted to decide a live mid-season squad through a handoff. Empty
# until an in-season control clears its gates: pinning a version here is the promotion
# decision, made in a reviewed change, and until then a mid-season decision is refused at
# verification rather than made from an unpromoted model.
# The component versions that carry the defensive contribution term, each beside the base
# it is built on. They are what the weekly builder publishes for 2026-27; the bases stay
# promoted because a capture whose history cannot give the term travels as its base.
IN_SEASON_CONTROL_MODEL_VERSIONS: Final[tuple[str, ...]] = (
    COMPONENT_MODEL_VERSION,
    IN_SEASON_MODEL_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
    COMPONENT_ELITE_MODEL_VERSION,
    *COMPONENT_DEFCON_MODEL_VERSIONS,
)
# The versions whose decision returns a club's removed appearances to its fit players
# (``prediction.appearance_return``). It is tied to the version and not applied to every
# handoff, so a week decided before this rule existed is still decided the same way when
# its handoff is read again: a rebuilt baseline or a replay of an old week keeps its
# numbers.
APPEARANCE_RETURN_MODEL_VERSIONS: Final[tuple[str, ...]] = COMPONENT_DEFCON_MODEL_VERSIONS


def write_projection_handoff(path: Path, projection: InSeasonProjection) -> Path:
    """Write a handoff file a producer hands to the live path."""

    document = {
        "contract_version": projection.contract_version,
        "season": projection.season,
        "gameweek": projection.gameweek,
        "source_snapshot_id": projection.source_snapshot_id,
        "model_name": projection.model_name,
        "model_version": projection.model_version,
        "feature_contract_version": projection.feature_contract_version,
        "expected_points": {
            str(player): value for player, value in sorted(projection.expected_points.items())
        },
        "diagnostics": dict(projection.diagnostics),
        "fingerprint": projection.fingerprint,
    }
    if projection.evidence_fingerprint is not None:
        document["evidence_fingerprint"] = projection.evidence_fingerprint
    if projection.augmentation_fingerprint is not None:
        document["augmentation_fingerprint"] = projection.augmentation_fingerprint
    if projection.appearance_probability is not None:
        document["appearance_probability"] = {
            str(player): value
            for player, value in sorted(projection.appearance_probability.items())
        }
    for name, mapping in (
        ("next_match_expected_points", projection.next_match_expected_points),
        ("next_match_appearance_probability", projection.next_match_appearance_probability),
    ):
        if mapping is not None:
            document[name] = {str(player): value for player, value in sorted(mapping.items())}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_projection_handoff(path: Path) -> InSeasonProjection:
    """Read a producer's handoff file, refusing one whose fingerprint does not match."""
    if not Path(path).is_file():
        raise DataSourceError(f"No projection handoff at {path}.")
    return projection_handoff_from_text(path, Path(path).read_text(encoding="utf-8"))


def _training_identity(panel: pd.DataFrame) -> tuple[str, str]:
    """Fingerprint the completed history supplied to the opening control."""

    columns = [
        column
        for column in (
            "season",
            "gameweek",
            "player_id",
            "team_id",
            "position",
            "price_tenths",
            "minutes",
            "total_points",
        )
        if column in panel.columns
    ]
    ordered = panel.loc[:, columns].sort_values(["season", "gameweek", "player_id"], kind="stable")
    fingerprint = hashlib.sha256(
        ordered.to_csv(index=False, lineterminator="\n").encode("utf-8")
    ).hexdigest()
    last = ordered.iloc[-1]
    cutoff = f"{last['season']}:GW{int(last['gameweek']):02d}"
    return cutoff, fingerprint


@dataclass(frozen=True, slots=True)
class Projection:
    """A projection with the route it took and what availability did to it."""

    table: pd.DataFrame
    unavailable_players: tuple[int, ...]
    diagnostics: Mapping[str, object]
    unprojected_players: tuple[int, ...] = ()
    """Roster players the projection had no number for and carries at zero; a decision
    that selects one of them is refused at verification."""
    next_match_expected_points: Mapping[int, float] | None = None
    """For a player whose club has no match in the decided gameweek, what one match of its
    next gameweek is worth, after the same availability steps as the table's points.

    ``None`` where the handoff states none. The decided week's table is not touched by it:
    such a player is worth nothing this week, and a later week of a longer plan reads this
    number instead of his zero."""


def project(
    inputs: RecommendationInputs,
    panel: pd.DataFrame | None = None,
    *,
    projection_config: BaselineProjectionConfig | None = None,
    cross_season: CrossSeasonConfig | None = None,
    availability_config: AvailabilityRuleConfig | None = None,
    in_season: InSeasonProjection | None = None,
) -> Projection:
    """Project the captured roster, then apply availability.

    An opening gameweek is projected here with the operational control's carry-over
    path. A later gameweek needs the current season's played history, which the archive
    publishes only after it has been played and no captured source provides, so it must
    arrive as an ``in_season`` handoff from the model that produced it; the live path
    joins it to the capture's roster, applies availability, and records whose it was.
    Refusing without one is the honest answer: projecting from carry-over alone in
    gameweek twenty would silently ignore everything that had happened that season.
    """

    if inputs.deadline.gameweek != SUPPORTED_TARGET_GAMEWEEK:
        if in_season is None:
            raise DataSourceError(
                f"Gameweek {inputs.deadline.gameweek} needs the current season's played "
                "history, which no captured source provides. Hand in a projection under "
                f"{PROJECTION_HANDOFF_CONTRACT_VERSION!r} for this capture and gameweek; "
                "only the opening gameweek can be projected from a capture plus completed "
                "seasons."
            )
        return _project_in_season(inputs, in_season, availability_config=availability_config)
    if in_season is not None:
        raise DataSourceError(
            "The opening gameweek is projected by the operational control from the "
            "capture; an in-season handoff is not read for it."
        )
    if panel is None:
        raise DataSourceError(
            "The opening gameweek is projected from the completed seasons' panel; none was "
            "supplied."
        )

    table = build_opening_projection_from_snapshot(
        panel,
        inputs.players,
        season=inputs.season,
        config=projection_config,
        cross_season=cross_season,
    )
    adjusted = apply_availability(table, inputs.availability, config=availability_config)
    training_cutoff, training_fingerprint = _training_identity(panel)

    projected = adjusted.table
    carried = int(projected["has_prior_record"].sum())
    return Projection(
        table=projected,
        unavailable_players=adjusted.unavailable_players,
        diagnostics={
            **dict(adjusted.diagnostics),
            "players": len(projected),
            "players_with_prior_record": carried,
            "players_priced_from_prior": len(projected) - carried,
            "model_name": CONTROL_MODEL_NAME,
            "model_version": CONTROL_MODEL_VERSION,
            "feature_contract_version": OPENING_FEATURE_CONTRACT_VERSION,
            "training_cutoff": training_cutoff,
            "training_data_fingerprint": training_fingerprint,
            "projection_source": "operational_control",
        },
    )


def _project_in_season(
    inputs: RecommendationInputs,
    handoff: InSeasonProjection,
    *,
    availability_config: AvailabilityRuleConfig | None,
) -> Projection:
    for name, expected, actual in (
        ("season", inputs.season, handoff.season),
        ("gameweek", inputs.deadline.gameweek, handoff.gameweek),
        ("capture", inputs.snapshot_id, handoff.source_snapshot_id),
    ):
        if expected != actual:
            raise DataSourceError(
                f"Projection handoff is for {name} {actual!r}; this decision is for "
                f"{expected!r}. A projection made from another capture or for another "
                "deadline does not describe this roster."
            )
    players = inputs.players
    codes = [int(value) for value in players["player_id"].tolist()]
    missing = tuple(sorted(code for code in codes if code not in handoff.expected_points))
    if missing:
        # A roster player without a number would be carried at 0.0 and therefore never
        # selected — a silent quality loss no downstream check can see, because the
        # selected-player verification only inspects players that were picked. The
        # producer reads the same capture, so full coverage is always achievable and a
        # gap is a producer defect, surfaced here where it first becomes wrong.
        shown = ", ".join(str(code) for code in missing[:5])
        raise DataSourceError(
            f"Projection handoff omits {len(missing)} roster player(s) (first: {shown}). "
            "Every player in this capture's roster needs a number; a missing one would "
            "silently price the player at zero and exclude them from selection."
        )
    unknown = sorted(set(handoff.expected_points) - set(codes))
    table = players.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].copy(
        deep=True
    )
    table["expected_points"] = [float(handoff.expected_points[code]) for code in codes]
    if handoff.appearance_probability is not None:
        # Absent where the producer did not model the player, which is the direct-control
        # route's contract, and absent rather than zero because zero is the claim that the
        # player will certainly not appear. The column is added only when the producer
        # states something, so a handoff without one leaves this pool exactly as it is.
        chances = handoff.appearance_probability
        table["appearance_probability"] = pd.Series(
            [chances.get(code) for code in codes], index=table.index, dtype="float64"
        )
    adjusted = apply_availability(table, inputs.availability, config=availability_config)
    decided = adjusted.table
    returned: Mapping[str, object] = {}
    if (
        handoff.model_version in APPEARANCE_RETURN_MODEL_VERSIONS
        and handoff.appearance_probability is not None
    ):
        # The rule above removed the flagged players' appearances and nothing gave them to
        # anyone. The matches are still played by a full side, so each club's fit players
        # take what its flagged players lost.
        back = return_removed_appearances(table, decided, adjusted.multiplier)
        decided = back.table
        returned = back.diagnostics
    return Projection(
        next_match_expected_points=_decided_next_match(
            inputs, handoff, availability_config=availability_config
        ),
        table=decided,
        unavailable_players=adjusted.unavailable_players,
        diagnostics={
            **dict(adjusted.diagnostics),
            **dict(returned),
            "players": len(adjusted.table),
            "players_without_projection": 0,
            "handoff_players_not_on_roster": len(unknown),
            "model_name": handoff.model_name,
            "model_version": handoff.model_version,
            "feature_contract_version": handoff.feature_contract_version,
            "projection_handoff_contract_version": handoff.contract_version,
            "projection_handoff_fingerprint": handoff.fingerprint,
            "projection_evidence_fingerprint": handoff.evidence_fingerprint,
            "projection_source": "in_season_handoff",
            **{f"handoff_{key}": value for key, value in handoff.diagnostics.items()},
        },
    )


def _decided_next_match(
    inputs: RecommendationInputs,
    handoff: InSeasonProjection,
    *,
    availability_config: AvailabilityRuleConfig | None,
) -> Mapping[int, float] | None:
    """The next-match points of the players whose club does not play, decided as this week's are.

    The handoff states them before the availability rule, like its other numbers, so they
    pass the same two steps here: the rule, with the capture's statuses, and the return of
    what flagged players lose to their club's fit players where this version returns it. A
    player ruled out now is ruled out of his next match too, as a later week of a club that
    plays reads him at the zero this week's table gives him.

    The return is taken within these players alone. A club that does not play has every one
    of its players here, so each group it forms is whole.
    """

    stated = handoff.next_match_expected_points
    if stated is None:
        return None
    players = inputs.players
    codes_column = players["player_id"].astype("int64")
    rows = players.loc[
        codes_column.isin(list(stated)),
        ["player_id", "name", "team_id", "position", "price_tenths"],
    ].copy(deep=True)
    if rows.empty:
        return None
    codes = [int(value) for value in rows["player_id"].tolist()]
    rows["expected_points"] = [float(stated[code]) for code in codes]
    chances = handoff.next_match_appearance_probability
    if chances is not None:
        rows["appearance_probability"] = pd.Series(
            [chances.get(code) for code in codes], index=rows.index, dtype="float64"
        )
    adjusted = apply_availability(rows, inputs.availability, config=availability_config)
    decided = adjusted.table
    if handoff.model_version in APPEARANCE_RETURN_MODEL_VERSIONS and chances is not None:
        decided = return_removed_appearances(rows, decided, adjusted.multiplier).table
    return MappingProxyType(
        {
            int(code): float(points)
            for code, points in zip(
                decided["player_id"].astype("int64").tolist(),
                decided["expected_points"].astype("float64").tolist(),
                strict=True,
            )
        }
    )

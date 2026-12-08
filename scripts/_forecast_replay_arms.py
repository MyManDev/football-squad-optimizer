"""The arithmetic that builds the replay's forecasts, in memory only.

Every arm starts from the bare component base of the week's decision capture. A candidate
may replace the appearance chance, the points if the player appears, or the decided
expected points; the defensive contribution term is then recomputed with the arm's own
chance (the declared arithmetic of ``served_handoff``), and the availability rule and the
club appearance return are applied exactly as ``live.recommendation`` applies them. The
pre-repair reference and the hindsight arms are assembled from the same pieces as their
descriptions in the prepare stage say. Nothing is written to any handoff store and no
version map is touched: an arm exists only inside the replay.

Component refits mirror ``projection_handoff._component_table``: the declared training
seasons 2021-22 to 2024-25 (the archive's 2025-26 is never read), the v1 feature contract,
and the capture's own five settled weeks as scoring history. The linear refit must give
back the served base's numbers, which the runner checks every week before an arm is built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from squadopt.application.defcon_component import served_handoff
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    build_live_player_history,
    fixture_snapshot,
    live_payload,
    team_codes,
    team_names,
)
from squadopt.data.sources.vaastav import build_fixture_panel, build_panel, load_team_codes
from squadopt.live.recommendation import (
    InSeasonProjection,
    Projection,
    RecommendationInputs,
)
from squadopt.prediction.appearance_return import return_removed_appearances
from squadopt.prediction.availability import apply_availability
from squadopt.prediction.component_dataset import (
    COMPONENT_FEATURE_CONFIG,
    COMPONENT_HISTORY_WINDOW,
    COMPONENT_TRAINING_SEASONS,
    build_component_modelling_frame,
    build_component_scoring_frame,
    component_feature_columns,
)
from squadopt.prediction.component_models import (
    COMPONENT_MODEL_VERSION,
    GRADIENT_BOOSTING_ESTIMATOR,
    GRADIENT_BOOSTING_POINTS_ESTIMATOR,
    LINEAR_ESTIMATOR,
    ComponentModelConfig,
    FittedComponentModels,
    fit_component_models,
    predict_components,
)
from squadopt.prediction.components import COMPONENT_MODEL_ROUTE

REPLAY_VERSION = "forecast_candidate_replay_shadow_v1"
"""The label a replayed arm's decided projection carries. It is in no served version set."""


@dataclass(frozen=True)
class Numbers:
    """One arm's base before the term: unconditional points and appearance chances."""

    expected_points: Mapping[int, float]
    appearance_probability: Mapping[int, float]


def training_frame(archive_root: Path) -> pd.DataFrame:
    """The declared Phase C training rows, read from the four declared seasons only."""

    seasons = COMPONENT_TRAINING_SEASONS
    panel = build_panel(archive_root, seasons=seasons)
    if set(panel["season"].astype("string").unique()) != set(seasons):
        raise ValueError("The training panel must hold exactly the four declared seasons.")
    fixtures = build_fixture_panel(archive_root, seasons=seasons)
    teams = pd.concat(
        [load_team_codes(archive_root, s).assign(season=s) for s in seasons], ignore_index=True
    )
    return build_component_modelling_frame(
        panel, fixtures, teams, seasons=seasons, config=COMPONENT_FEATURE_CONFIG
    )


def fit(training: pd.DataFrame, estimator: str) -> FittedComponentModels:
    if estimator not in (
        LINEAR_ESTIMATOR,
        GRADIENT_BOOSTING_ESTIMATOR,
        GRADIENT_BOOSTING_POINTS_ESTIMATOR,
    ):
        raise ValueError(f"Unsupported replay estimator {estimator!r}.")
    models = fit_component_models(
        training,
        feature_columns=component_feature_columns(),
        config=ComponentModelConfig(estimator=estimator),
    )
    if models is None:
        raise ValueError("The declared training population is too thin to fit.")
    return models


def _team_bridge(bootstrap: bytes, season: str) -> pd.DataFrame:
    names = team_names(bootstrap)
    codes = team_codes(bootstrap)
    return pd.DataFrame(
        {
            "season": season,
            "name": [names[i] for i in sorted(names)],
            "code": [codes[i] for i in sorted(names)],
        }
    )


def scoring_frame(snapshot: CapturedSnapshot, season: str, gameweek: int) -> pd.DataFrame:
    """The capture's component scoring rows, as the weekly builder makes them."""

    bootstrap = snapshot.payloads[BOOTSTRAP_PAYLOAD]
    fixtures = snapshot.payloads[FIXTURES_PAYLOAD]
    weeks = tuple(range(max(1, gameweek - COMPONENT_HISTORY_WINDOW), gameweek))
    panel, _ = build_live_player_history(
        bootstrap,
        fixtures,
        {week: snapshot.payloads[live_payload(week)] for week in weeks},
        season=season,
        target_gameweek=gameweek,
        source_snapshot_id=snapshot.metadata.snapshot_id,
    )
    live_fixtures = fixture_snapshot(
        fixtures,
        bootstrap,
        season=season,
        snapshot_id=snapshot.metadata.snapshot_id,
        captured_at_utc=snapshot.metadata.captured_at_utc,
    )
    return build_component_scoring_frame(
        panel,
        live_fixtures,
        _team_bridge(bootstrap, season),
        season=season,
        gameweek=gameweek,
        config=COMPONENT_FEATURE_CONFIG,
    )


def components(models: FittedComponentModels, scoring: pd.DataFrame) -> pd.DataFrame:
    """Appearance chance and points if the player appears, for the modelled rows."""

    predicted = predict_components(models, scoring, feature_columns=component_feature_columns())
    frame = pd.DataFrame(
        {
            "player_id": scoring["player_id"].astype("int64").to_numpy(),
            "route": predicted["composition_route"].astype("string").to_numpy(),
            "appearance": pd.to_numeric(predicted["appearance_probability"]).to_numpy(
                dtype="float64", na_value=np.nan
            ),
            "conditional": pd.to_numeric(predicted["expected_points_if_appearance"]).to_numpy(
                dtype="float64", na_value=np.nan
            ),
        }
    )
    return frame.loc[frame.route.eq(COMPONENT_MODEL_ROUTE)].set_index("player_id")


def compose(
    base: InSeasonProjection, appearance: Mapping[int, float], conditional: Mapping[int, float]
) -> Numbers:
    """A component base from a chance and a conditional mean per modelled player.

    Players the served base left on the direct-control route keep the served number and
    state no chance, exactly as the base does; every modelled player is ``p * points``.
    """

    stated = dict(base.appearance_probability or {})
    if set(stated) != set(appearance) or set(stated) != set(conditional):
        raise ValueError("An arm must model exactly the players the served base modelled.")
    expected = dict(base.expected_points)
    chances: dict[int, float] = {}
    for code in stated:
        chance = float(appearance[code])
        if not 0.0 <= chance <= 1.0:
            raise ValueError("An appearance chance lies in [0, 1].")
        chances[code] = chance
        expected[code] = chance * max(0.0, float(conditional[code]))
    return Numbers(expected, chances)


def served_numbers(base: InSeasonProjection) -> Numbers:
    return Numbers(dict(base.expected_points), dict(base.appearance_probability or {}))


def conditional_points(base: InSeasonProjection) -> dict[int, float]:
    """The served base's points if the player appears, recovered as ``expected / chance``.

    Exact for the component route, where the base is ``chance * max(0, conditional)``. A
    player with a zero chance has no recoverable conditional mean, and zero is returned for
    him, so an arm that gives him a positive chance with these points composes zero for him
    all the same. Nothing refuses that case; the check stage counts the modelled players
    with a zero chance in every week, and the report states the count.
    """

    result: dict[int, float] = {}
    for code, chance in (base.appearance_probability or {}).items():
        result[code] = float(base.expected_points[code]) / chance if chance > 0.0 else 0.0
    return result


def with_term(
    snapshot: CapturedSnapshot, base: InSeasonProjection, numbers: Numbers
) -> InSeasonProjection:
    """The arm's numbers with the declared defensive contribution term, in memory only."""

    candidate = replace(
        base,
        expected_points=dict(numbers.expected_points),
        appearance_probability=dict(numbers.appearance_probability),
        diagnostics={},
    )
    termed = served_handoff(snapshot, candidate)
    if termed.diagnostics.get("defcon_component_status") != "added":
        raise ValueError("The declared term could not be added to the arm.")
    return termed


def decide(
    inputs: RecommendationInputs,
    expected_points: Mapping[int, float],
    appearance_probability: Mapping[int, float],
    *,
    label: str,
) -> Projection:
    """Decide one arm through the live rules: availability, then the club return.

    The same three steps as ``live.recommendation._project_in_season`` for a served
    version that carries the club return, written out so that no version string decides
    whether a step applies.
    """

    players = inputs.players
    codes = [int(value) for value in players["player_id"].tolist()]
    missing = [code for code in codes if code not in expected_points]
    if missing:
        raise ValueError(f"The arm omits {len(missing)} roster players.")
    table = players.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].copy(
        deep=True
    )
    table["expected_points"] = [float(expected_points[code]) for code in codes]
    table["appearance_probability"] = pd.Series(
        [appearance_probability.get(code) for code in codes], index=table.index, dtype="float64"
    )
    adjusted = apply_availability(table, inputs.availability)
    back = return_removed_appearances(table, adjusted.table, adjusted.multiplier)
    return Projection(
        table=back.table,
        unavailable_players=adjusted.unavailable_players,
        diagnostics={
            **dict(adjusted.diagnostics),
            **dict(back.diagnostics),
            "model_version": REPLAY_VERSION,
            "replay_arm": label,
        },
    )


def scaled(projection: Projection, factors: Mapping[str, float], label: str) -> Projection:
    """A decided projection with each position's expected points multiplied by a factor."""

    table = projection.table.copy(deep=True)
    multiplier = table["position"].map(lambda p: float(factors.get(str(p), 1.0)))
    table["expected_points"] = table["expected_points"].astype("float64") * multiplier
    return Projection(
        table=table,
        unavailable_players=projection.unavailable_players,
        diagnostics={**dict(projection.diagnostics), "replay_arm": label},
    )


def assert_component_version(base: InSeasonProjection) -> None:
    if base.model_version != COMPONENT_MODEL_VERSION:
        raise ValueError("Arms are built on the bare component base only.")


def restore_chances(
    models: FittedComponentModels, season: str
) -> Callable[[CapturedSnapshot, InSeasonProjection], dict[int, float]]:
    """Restore a legacy base's appearance chances from the declared linear refit.

    The refit must give back every served number on the rows it models, to within float
    rounding, or the base is refused: a chance is restored only where the composition it
    belongs to is reproduced.
    """

    def chances(snapshot: CapturedSnapshot, base: InSeasonProjection) -> dict[int, float]:
        assert_component_version(base)
        frame = components(models, scoring_frame(snapshot, season, base.gameweek))
        restored: dict[int, float] = {}
        for code, appearance, conditional in zip(
            frame.index.tolist(), frame.appearance.tolist(), frame.conditional.tolist(), strict=True
        ):
            served = float(base.expected_points[int(code)])
            composed = float(appearance) * max(0.0, float(conditional))
            if abs(composed - served) > RESTORE_TOLERANCE:
                raise ValueError(f"The refit does not reproduce the served base for {code}.")
            restored[int(code)] = float(appearance)
        return restored

    return chances


RESTORE_TOLERANCE = 1e-9

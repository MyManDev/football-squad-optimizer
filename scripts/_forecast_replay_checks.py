"""Write down what prepare checks but does not keep, for a prepared work directory.

prepare refuses a week whose linear refit misses the served base, whose restored chances
miss a served number, or whose sharper term at the declared weight misses the served
term, and keeps none of those differences. This stage reads the same weeks again with the
work directory's own fitted models and records, for each week: the differences
themselves, the branch the week's base took (chances stated by the retained handoff or
restored), how far the boosted pair's points model lies from the boosted points model,
which are fitted to the same rows with the same declared settings, and the decision each
published suggestion made. It writes no week file and solves nothing.

The digests of the files it read from the work directory travel with what it writes, so
the report can refuse checks made on other week files or other models.
"""

from __future__ import annotations

import hashlib
import pickle
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from scripts._forecast_replay_arms import components, restore_chances, scoring_frame
from scripts._forecast_replay_defcon import sharp_term
from scripts._forecast_replay_weeks import SEASON, load_week, published_rows

from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.prediction.component_models import (
    GRADIENT_BOOSTING_ESTIMATOR,
    GRADIENT_BOOSTING_POINTS_ESTIMATOR,
    LINEAR_ESTIMATOR,
    FittedComponentModels,
)

ESTIMATORS = (LINEAR_ESTIMATOR, GRADIENT_BOOSTING_ESTIMATOR, GRADIENT_BOOSTING_POINTS_ESTIMATOR)


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_digests(work: Path) -> dict[str, str]:
    """The training frame and the three fitted models prepare left in the work directory."""

    names = ["training.pkl", *(f"models-{estimator}.pkl" for estimator in ESTIMATORS)]
    return {name: file_digest(work / name) for name in names}


def week_digests(work: Path, weeks: tuple[int, ...]) -> dict[str, str]:
    return {str(gameweek): file_digest(work / f"week-{gameweek:02d}.pkl") for gameweek in weeks}


def models_of(work: Path) -> dict[str, FittedComponentModels]:
    return {
        estimator: pickle.loads((work / f"models-{estimator}.pkl").read_bytes())
        for estimator in ESTIMATORS
    }


def _largest(values: list[float]) -> float:
    return float(max(values, default=0.0))


def week_checks(
    data: Path, tree: Path, gameweek: int, models: Mapping[str, FittedComponentModels]
) -> dict[str, Any]:
    """The differences prepare refused above a tolerance, measured for one week."""

    retained = read_projection_handoff(handoff_path_for(data / "handoffs", SEASON, gameweek))
    week = load_week(
        data, tree, gameweek, legacy_chances=restore_chances(models[LINEAR_ESTIMATOR], SEASON)
    )
    scoring = scoring_frame(week.snapshot, SEASON, gameweek)
    linear = components(models[LINEAR_ESTIMATOR], scoring)
    stated = dict(week.base.appearance_probability or {})
    if set(linear.index) != set(stated):
        raise ValueError(f"GW{gameweek}: the linear refit models other players than the base.")
    pair = components(models[GRADIENT_BOOSTING_ESTIMATOR], scoring)
    points = components(models[GRADIENT_BOOSTING_POINTS_ESTIMATOR], scoring)
    if set(pair.index) != set(stated) or set(points.index) != set(stated):
        raise ValueError(f"GW{gameweek}: a boosted model models other players than the base.")
    sharp = sharp_term(week.snapshot, week.base, week.served)
    return {
        "chances_restored": retained.appearance_probability is None,
        "modelled_players": len(stated),
        "zero_chance_players": sum(1 for chance in stated.values() if chance == 0.0),
        "largest_refit_chance_difference": _largest(
            [abs(float(linear.appearance[code]) - stated[code]) for code in stated]
        ),
        "largest_refit_points_difference": _largest(
            [
                abs(
                    float(linear.appearance[code]) * max(0.0, float(linear.conditional[code]))
                    - float(week.base.expected_points[code])
                )
                for code in stated
            ]
        ),
        "largest_sharp_term_served_difference": sharp.largest_served_difference,
        "largest_boosted_points_model_difference": _largest(
            [
                abs(float(pair.conditional[code]) - float(points.conditional[code]))
                for code in stated
            ]
        ),
    }


def published_decisions(tree: Path, gameweek: int) -> dict[str, dict[str, Any]]:
    """Each published suggestion's fifteen, captain and chip, by member ordinal."""

    decisions = {}
    for ordinal, _, row in published_rows(tree, gameweek):
        if row["status"] != "available":
            continue
        players = row.get("players") or []
        captains = [int(p["player_id"]) for p in players if p.get("captain")]
        decisions[str(ordinal)] = {
            "squad": sorted(int(p["player_id"]) for p in players),
            "captain": captains[0] if len(captains) == 1 else None,
            "chip": (row.get("suggested") or {}).get("chip"),
        }
    return decisions


def check(data: Path, tree: Path, work: Path, weeks: tuple[int, ...]) -> dict[str, Any]:
    models = models_of(work)
    checks: dict[str, Any] = {}
    published: dict[str, Any] = {}
    for gameweek in weeks:
        checks[str(gameweek)] = week_checks(data, tree, gameweek, models)
        published[str(gameweek)] = published_decisions(tree, gameweek)
        print(f"GW{gameweek}: checked", flush=True)
    return {
        "week_files": week_digests(work, weeks),
        "inputs": input_digests(work),
        "weeks": checks,
        "published": published,
    }

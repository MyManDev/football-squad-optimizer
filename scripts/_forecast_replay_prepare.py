"""Build every arm's decided market for each replayed week, once, before any solve.

The output of this stage is one file per week in the work directory: each arm's decided
table (the live path's columns after availability and the club return), the official
outcomes, and the members' recorded starting states. Solving reads only these files and
the decision capture, so an arm cannot see an outcome its rule was not given.

Walk-forward arms read only weeks strictly before the one they decide. The oracle arms
read the week's own outcomes by construction; they bound what perfect information of one
kind would be worth to this planner and are never candidates.
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scripts._forecast_replay_arms import (
    Numbers,
    components,
    compose,
    conditional_points,
    decide,
    fit,
    restore_chances,
    scaled,
    scoring_frame,
    training_frame,
    with_term,
)
from scripts._forecast_replay_defcon import sharp_term
from scripts._forecast_replay_weeks import SEASON, ReplayWeek, load_week

from squadopt.live.recommendation import Projection, project
from squadopt.prediction.component_models import (
    GRADIENT_BOOSTING_ESTIMATOR,
    GRADIENT_BOOSTING_POINTS_ESTIMATOR,
    LINEAR_ESTIMATOR,
    FittedComponentModels,
)

POSITIONS = ("GK", "DEF", "MID", "FWD")
POSITION_LEVEL_PRIOR_POINTS = 100.0
"""The walk-forward level's prior mass: each position starts at a ratio of one carried by
this many forecast points, so a week or two of settled history moves it only part way."""

CANDIDATES: dict[str, str] = {
    "control": "Today's recipe: served base, declared defensive contribution term, availability "
    "rule and club appearance return.",
    "pre_repair": "The bare base as it was decided before the repair: availability only, no term "
    "and no club return. Reference, not a candidate.",
    "position_level": "Control times a walk-forward level per position: (realized + 100) / "
    "(forecast + 100) over the settled replay weeks before the decision.",
    "defcon_sharp": "Control with the defensive contribution term's prior weight estimated "
    "each week from the season's spread of player award rates (beta-binomial moments per "
    "position, bounded 1 to 20 appearances) instead of the declared 20. Added after the "
    "diagnosis and the defensive contribution oracle were seen.",
    "boosted_points": "Served appearance chance times the declared boosted conditional points "
    "(phase_c_control_components_gbm_points_v1 constants), then today's recipe.",
    "boosted_appearance": "Declared boosted appearance chance (phase_c_control_components_gbm_v1 "
    "classifier) times the served linear conditional points; the term uses the boosted chance. "
    "A reopening of the line the owner closed with #1130.",
    "boosted_pair": "Both boosted (phase_c_control_components_gbm_v1). The closed pin of #1130, "
    "shown for reference.",
}
ORACLES: dict[str, str] = {
    "oracle_points": "Hindsight: every player's forecast is his realized points, floored at zero "
    "because the planner takes no negative number.",
    "oracle_appearance": "Hindsight on who plays: chance 1 for a player who appeared, 0 otherwise, "
    "times the served conditional points, with the term at that chance and no availability rule.",
    "oracle_position_level": "Hindsight on each position's level in the week: control times "
    "realized over forecast for the position.",
    "oracle_defcon": "Hindsight on defensive contribution: the served base without the term plus "
    "the points each player was awarded for it.",
    "oracle_conditional": "Hindsight on points when playing: the served chance times the realized "
    "points of every modelled player who appeared; everyone else keeps the served number.",
}
ARMS = (*CANDIDATES, *ORACLES)


@dataclass(frozen=True)
class MemberRow:
    member: int
    entry: int
    picks: dict[str, Any]
    published_net_points: int | None


def _table(projection: Projection) -> pd.DataFrame:
    columns = [
        "player_id",
        "name",
        "team_id",
        "position",
        "price_tenths",
        "expected_points",
        "appearance_probability",
    ]
    table = projection.table.copy()
    if "appearance_probability" not in table:
        table["appearance_probability"] = np.nan
    return table.loc[:, columns].reset_index(drop=True)


def _position_factors(history: list[pd.DataFrame]) -> dict[str, float]:
    if not history:
        return {position: 1.0 for position in POSITIONS}
    rows = pd.concat(history, ignore_index=True)
    factors = {}
    for position in POSITIONS:
        group = rows.loc[rows.position.eq(position)]
        factors[position] = float(
            (group.total_points.sum() + POSITION_LEVEL_PRIOR_POINTS)
            / (group.expected_points.sum() + POSITION_LEVEL_PRIOR_POINTS)
        )
    return factors


def _week_frame(table: pd.DataFrame, outcomes: pd.DataFrame) -> pd.DataFrame:
    joined = table.merge(outcomes, on="player_id", how="left", validate="one_to_one")
    for column in ("total_points", "minutes", "defensive_contribution"):
        joined[column] = joined[column].fillna(0).astype("int64")
    joined["card_participation"] = joined["card_participation"].fillna(False).astype(bool)
    return joined


def _oracles(
    week: ReplayWeek, control: Projection, outcomes: pd.DataFrame
) -> dict[str, Projection]:
    realized = outcomes.set_index("player_id")
    appeared = {
        int(c): float(realized.minutes.get(c, 0) > 0)
        for c in week.base.appearance_probability or {}
    }
    awarded = {
        int(c): float(realized.defensive_contribution.get(c, 0)) for c in week.base.expected_points
    }
    oracle: dict[str, Projection] = {}
    table = control.table.copy()
    # The planner takes no negative number, so a player who lost points is known as a zero.
    realized_points = table.player_id.map(realized.total_points).fillna(0).clip(lower=0)
    table["expected_points"] = realized_points.astype(float)
    oracle["oracle_points"] = Projection(table, (), {"replay_arm": "oracle_points"})
    cond = conditional_points(week.base)
    numbers = compose(week.base, appeared, cond)
    termed = with_term(week.snapshot, week.base, numbers)
    table = control.table.copy()
    table["expected_points"] = table.player_id.map(dict(termed.expected_points)).fillna(0.0)
    table["appearance_probability"] = table.player_id.map(appeared).fillna(0.0)
    oracle["oracle_appearance"] = Projection(table, (), {"replay_arm": "oracle_appearance"})
    joined = _week_frame(_table(control), outcomes)
    factors = {
        position: float(
            joined.loc[joined.position.eq(position), "total_points"].sum()
            / joined.loc[joined.position.eq(position), "expected_points"].sum()
        )
        for position in POSITIONS
    }
    oracle["oracle_position_level"] = scaled(control, factors, "oracle_position_level")
    base = {int(c): float(v) + awarded[int(c)] for c, v in week.base.expected_points.items()}
    oracle["oracle_defcon"] = decide(
        week.inputs, base, dict(week.base.appearance_probability or {}), label="oracle_defcon"
    )
    stated = dict(week.served.appearance_probability or {})
    scored = dict(week.served.expected_points)
    for code, chance in stated.items():
        if realized.minutes.get(code, 0) > 0:
            scored[code] = chance * max(0.0, float(realized.total_points.get(code, 0)))
    oracle["oracle_conditional"] = decide(week.inputs, scored, stated, label="oracle_conditional")
    return oracle


def _players(week: ReplayWeek, scoring: pd.DataFrame) -> pd.DataFrame:
    """Per-player diagnostics for the week: route, recent history and the declared term."""

    stated = dict(week.base.appearance_probability or {})
    base = dict(week.base.expected_points)
    served = dict(week.served.expected_points)
    history = scoring.set_index("player_id")
    codes = sorted(base)
    return pd.DataFrame(
        {
            "player_id": codes,
            "route": ["component_model" if code in stated else "direct_control" for code in codes],
            "base_expected": [float(base[code]) for code in codes],
            "defcon_term": [float(served[code]) - float(base[code]) for code in codes],
            "minutes_last_5": [float(history.minutes_last_5.get(code, np.nan)) for code in codes],
            "points_last_5": [float(history.points_last_5.get(code, np.nan)) for code in codes],
        }
    )


def _arm_numbers(
    week: ReplayWeek,
    scoring: pd.DataFrame,
    models: Mapping[str, FittedComponentModels],
) -> dict[str, Numbers]:
    served_p = dict(week.base.appearance_probability or {})
    served_c = conditional_points(week.base)
    pair = components(models[GRADIENT_BOOSTING_ESTIMATOR], scoring)
    points = components(models[GRADIENT_BOOSTING_POINTS_ESTIMATOR], scoring)
    boosted_p = {int(c): float(pair.appearance[c]) for c in served_p}
    boosted_c = {int(c): float(pair.conditional[c]) for c in served_p}
    boosted_points_c = {int(c): float(points.conditional[c]) for c in served_p}
    if any(abs(float(points.appearance[c]) - served_p[c]) > 1e-9 for c in served_p):
        raise ValueError("The boosted-points arm must keep the served appearance chance.")
    return {
        "boosted_points": compose(week.base, served_p, boosted_points_c),
        "boosted_appearance": compose(week.base, boosted_p, served_c),
        "boosted_pair": compose(week.base, boosted_p, boosted_c),
    }


def prepare(data: Path, tree: Path, archive: Path, work: Path, weeks: tuple[int, ...]) -> None:
    work.mkdir(parents=True, exist_ok=True)
    cache = work / "training.pkl"
    if cache.exists():
        training = pickle.loads(cache.read_bytes())
    else:
        training = training_frame(archive)
        cache.write_bytes(pickle.dumps(training))
    models: dict[str, FittedComponentModels] = {}
    for estimator in (
        LINEAR_ESTIMATOR,
        GRADIENT_BOOSTING_ESTIMATOR,
        GRADIENT_BOOSTING_POINTS_ESTIMATOR,
    ):
        path = work / f"models-{estimator}.pkl"
        if path.exists():
            models[estimator] = pickle.loads(path.read_bytes())
        else:
            models[estimator] = fit(training, estimator)
            path.write_bytes(pickle.dumps(models[estimator]))
    history: list[pd.DataFrame] = []
    restore = restore_chances(models[LINEAR_ESTIMATOR], SEASON)
    for gameweek in weeks:
        week = load_week(data, tree, gameweek, legacy_chances=restore)
        control = project(week.inputs, in_season=week.served)
        check = decide(
            week.inputs,
            week.served.expected_points,
            dict(week.served.appearance_probability or {}),
            label="control",
        )
        if not np.array_equal(
            control.table.expected_points.to_numpy(), check.table.expected_points.to_numpy()
        ):
            raise ValueError(f"GW{gameweek}: the replay's decision path differs from project().")
        projections: dict[str, Projection] = {"control": control}
        # The bare base's version carries no club return, so its decided points are what
        # was served; a restored chance (GW4, GW5) changes no point on this path.
        projections["pre_repair"] = project(week.inputs, in_season=week.base)
        projections["position_level"] = scaled(
            control, _position_factors(history), "position_level"
        )
        sharp = sharp_term(week.snapshot, week.base, week.served)
        projections["defcon_sharp"] = decide(
            week.inputs,
            sharp.expected_points,
            dict(week.base.appearance_probability or {}),
            label="defcon_sharp",
        )
        scoring = scoring_frame(week.snapshot, SEASON, gameweek)
        linear = components(models[LINEAR_ESTIMATOR], scoring)
        stated = dict(week.base.appearance_probability or {})
        if set(linear.index) != set(stated) or any(
            abs(float(linear.appearance[c]) - stated[c]) > 1e-9 for c in stated
        ):
            raise ValueError(f"GW{gameweek}: the linear refit does not reproduce the base.")
        for arm, numbers in _arm_numbers(week, scoring, models).items():
            termed = with_term(week.snapshot, week.base, numbers)
            projections[arm] = decide(
                week.inputs,
                termed.expected_points,
                dict(termed.appearance_probability or {}),
                label=arm,
            )
        projections.update(_oracles(week, control, week.outcomes))
        tables = {arm: _table(projection) for arm, projection in projections.items()}
        for arm, table in tables.items():
            if not np.isfinite(table.expected_points.to_numpy(dtype="float64")).all():
                raise ValueError(f"GW{gameweek}: arm {arm} has a missing expected point.")
            if not table.player_id.equals(tables["control"].player_id):
                raise ValueError(f"GW{gameweek}: arm {arm} decides another market.")
        members = [
            asdict(
                MemberRow(
                    member=m.member,
                    entry=m.entry,
                    picks={
                        key: (dict(value) if isinstance(value, Mapping) else value)
                        for key, value in asdict(m.picks).items()
                    },
                    published_net_points=m.published_net_points,
                )
            )
            for m in week.members
        ]
        document = {
            "gameweek": gameweek,
            "capture": week.capture,
            "outcome_capture": week.outcome_capture,
            "deadline_utc": week.deadline_utc,
            "base_fingerprint": week.base.fingerprint,
            "control_fingerprint": week.served.fingerprint,
            "chances_restored": gameweek < 6,
            "defcon": json.loads(json.dumps(week.served.diagnostics["defcon_component"])),
            "position_level_factors": _position_factors(history),
            "defcon_sharp_weights": sharp.weights,
            "tables": tables,
            "players": _players(week, scoring),
            "outcomes": week.outcomes,
            "members": members,
        }
        (work / f"week-{gameweek:02d}.pkl").write_bytes(pickle.dumps(document))
        history.append(_week_frame(tables["control"], week.outcomes))
        print(f"GW{gameweek}: {len(members)} members, {len(tables)} arms", flush=True)

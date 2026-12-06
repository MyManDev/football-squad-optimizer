"""Shared fixed-fifteen estimator and its pre-deadline development inputs."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd
from scripts._advice_eleven_development import development_decision, verify_development_plans
from scripts._advice_regret import Plan
from scripts._advice_regret_folds import SEASONS
from scripts._experiment_cli import measurement_optimization_config

from squadopt.application.advice import TRACKED_MEMBER_LINEARIZATION_LEVEL
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.data.sources.fpl_live import GameweekDeadline
from squadopt.data.sources.vaastav import load_season
from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision
from squadopt.experiments.component_banked_transfer_value import (
    SEASON_RULES,
    member_transfer_config,
)
from squadopt.live.recommendation import InSeasonProjection, RecommendationInputs, project
from squadopt.optimization import SolverStatus
from squadopt.planning import InitialSquadState, PlanningHorizon, optimize_transfer_plan
from squadopt.prediction.component_dataset import FEATURE_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION

SOLVER_SEEDS = (0, 17, 29)
BOOTSTRAP_SEED = 20261206
BOOTSTRAP_DRAWS = 10_000
# Digest of the four-season prepared tables, previously read by the position-level experiment.
FOLD_INPUTS_SHA256 = "3d0442fff00240d7306844bb625edf4afba80e9bba8eaba50975b745c3ad91ac"
ROSTER = ["player_id", "name", "team_id", "position", "price_tenths"]
OUTCOMES = ["player_id", "total_points", "minutes", "card_participation"]


@dataclass(frozen=True)
class DevelopmentFold:
    season: str
    gameweek: int
    held: tuple[int, ...]
    market: pd.DataFrame
    outcomes: pd.DataFrame


def development_folds(
    development_dir: Path, observed_record: Path, archive: Path
) -> Iterator[DevelopmentFold]:
    """Replay original fifteens, validate decision inputs and mark prices known before kickoff."""
    source = json.loads(observed_record.read_bytes())
    rows = sorted(
        (r for r in source["decisions"] if r["side"] == "development"),
        key=lambda row: (row["season"], row["gameweek"]),
    )
    digest = hashlib.sha256()
    plans = {}
    for row in rows:
        season, gw = row["season"], row["gameweek"]
        if season not in SEASONS or not 1 <= gw <= 38:
            raise ValueError("Outside the development population.")
        key = f"{season}-gw{gw:02d}"
        contents = (development_dir / f"{key}.csv").read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{key} {hashlib.sha256(contents).hexdigest()}\n".encode())
        observed = row["witnesses"]["observed"]
        plans[season, gw] = Plan(
            tuple(observed["starting_xi"]),
            tuple(observed["bench"]),
            observed["captain"],
            observed["vice_captain"],
        )
    verify_development_plans(plans)
    if digest.hexdigest() != FOLD_INPUTS_SHA256:
        raise ValueError("The prepared market differs from the frozen development inputs.")
    for season in SEASONS:
        raw = load_season(archive, season, shift_price=False).sort_values(["player_id", "gameweek"])
        raw["prior_price"] = raw.groupby("player_id", sort=False)["price_tenths"].shift()
        prices = raw.set_index(["gameweek", "player_id"])["prior_price"]
        for row in rows:
            if row["season"] != season:
                continue
            gw = row["gameweek"]
            fold = f"{season}-gw{gw:02d}"
            week, plan = development_decision(
                development_dir, None, season, gw, observed=row["witnesses"]["observed"]
            )
            frame = week.frame.reset_index(drop=True)
            roster = frame[ROSTER].copy()
            inputs = RecommendationInputs(
                fold,
                "",
                season,
                GameweekDeadline(gw, "", False),
                roster,
                pd.DataFrame(columns=["player_id", "status", "chance_of_playing"]),
            )
            handoff = InSeasonProjection(
                season,
                gw,
                fold,
                "phase_c_control_components",
                COMPONENT_MODEL_VERSION,
                FEATURE_CONTRACT_VERSION,
                {
                    int(player): float(xp)
                    for player, xp in frame[["player_id", "expected_points"]].itertuples(
                        index=False, name=None
                    )
                },
            )
            market = project(inputs, in_season=handoff).table.copy()
            prior = market.player_id.map(prices.loc[gw])
            market["price_known"] = prior.notna()
            if (prior.notna() & prior.ne(market.price_tenths)).any():
                raise ValueError(
                    f"Historical decision price differs from the previous observation in {fold}."
                )
            yield DevelopmentFold(season, gw, plan.squad, market, frame[OUTCOMES].copy())


def fixed_plan(
    table: pd.DataFrame, squad: tuple[int, ...], season: str, gameweek: int, seed: int
) -> Plan:
    """Choose only roles using the production component advice objective and publication rules."""
    if len(squad) != 15 or len(set(squad)) != 15:
        raise ValueError("A fixed squad must have fifteen distinct members.")
    held = table.loc[table.player_id.isin(squad), [*ROSTER, "expected_points"]].copy()
    if len(held) != 15 or set(held.player_id) != set(squad):
        raise ValueError("The fixed fifteen is absent or duplicated in the decision-time market.")
    held["expected_points"] = held.expected_points.astype("float64")
    held["gameweek"] = gameweek
    held["buy_price_tenths"] = held.price_tenths
    held["sell_price_tenths"] = held.price_tenths
    horizon = PlanningHorizon(held)
    state = InitialSquadState(squad_player_ids=squad, bank_tenths=0, free_transfers=1)
    settings = replace(measurement_optimization_config(), deterministic_seed=seed)
    result = optimize_transfer_plan(
        horizon,
        state,
        settings,
        member_transfer_config(season, SEASON_RULES, 0),
        fixed_week_squads={gameweek: squad},
        linearization_level=TRACKED_MEMBER_LINEARIZATION_LEVEL,
    )
    if result.solver_status is not SolverStatus.OPTIMAL or not result.diagnostics.get(
        "tiebreak_completed"
    ):
        raise ValueError(f"No primary and tie-break proof for {season} GW{gameweek}, seed {seed}.")
    decision = result.weeks[0]
    if (
        decision.transfer_count
        or decision.transfer_hit_points
        or set(decision.selected_squad.player_id) != set(squad)
    ):
        raise ValueError("The fixed-squad solver changed the starting state.")
    fields = cast(dict[str, Any], lineup_decision_fields(decision))
    return Plan(
        tuple(p["player_id"] for p in fields["starting_xi"]),
        tuple(p["player_id"] for p in fields["bench"]),
        fields["captain"]["player_id"],
        fields["vice_captain"]["player_id"],
    )


def realized_score(table: pd.DataFrame, outcomes: pd.DataFrame, plan: Plan) -> int:
    squad = table.loc[table.player_id.isin(plan.squad)]
    decision = FrozenSquadDecision(squad, plan.xi, plan.bench, plan.captain, plan.vice)
    return int(score_frozen_squad_decision(decision, outcomes).total_points)


def paired_interval(
    rows: Sequence[tuple[str, int, float]],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """Pair within decisions, sample whole gameweeks within each season, then take a mean."""
    grouped: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for season, gw, difference in rows:
        grouped[season][gw].append(difference)
    if not grouped:
        raise ValueError("Paired gameweeks are required.")
    rng = np.random.default_rng(seed)
    totals, counts = np.zeros(draws), np.zeros(draws)
    for _, weeks in sorted(grouped.items()):
        observations = [values for _, values in sorted(weeks.items())]
        index = rng.integers(0, len(weeks), size=(draws, len(weeks)))
        totals += np.array([sum(values) for values in observations])[index].sum(axis=1)
        counts += np.array([len(values) for values in observations])[index].sum(axis=1)
    low, high = np.quantile(totals / counts, (0.05, 0.95))
    return float(low), float(high)

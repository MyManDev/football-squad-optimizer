"""Read the original opening-budget development elevens for the fixed-squad loss split."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
from scripts._advice_regret import Plan, Week
from scripts._advice_regret_folds import SEASONS
from scripts._experiment_cli import measurement_optimization_config

from squadopt.evaluation import complete_optimization_decision
from squadopt.optimization import optimize_squad

# Ordered picks and armbands of the 147 development decisions used for the regret record.
PLAN_SHA256 = "c51f4aa116ce7a878612541ba93cf435bfec6b8111683302a0dbdf5fa428ec44"


def development_decision(
    development_dir: Path,
    plan_dir: Path | None,
    season: str,
    gameweek: int,
    *,
    observed: Mapping[str, Any] | None = None,
) -> tuple[Week, Plan]:
    """Take the saved decision or reconstruct it under the original solver budget."""
    if season not in SEASONS or not 1 <= gameweek <= 38:
        raise ValueError("Outside the four development seasons and their gameweeks.")
    fold = f"{season}-gw{gameweek:02d}"
    frame = pd.read_csv(development_dir / f"{fold}.csv", float_precision="round_trip")
    cache = plan_dir / f"{fold}.json" if plan_dir else None
    if observed is None and cache is not None and cache.is_file():
        saved = json.loads(cache.read_bytes())
        if saved["fold"] != fold:
            raise ValueError(f"Cached decision belongs to another fold: {fold}")
        observed = saved
    if observed is not None:
        xi = observed["starting_xi"] if "starting_xi" in observed else observed["xi"]
        vice = observed["vice_captain"] if "vice_captain" in observed else observed["vice"]
        plan = Plan(
            tuple(xi),
            tuple(observed["bench"]),
            observed["captain"],
            vice,
        )
    else:
        players = frame[
            ["player_id", "name", "position", "team_id", "price_tenths", "expected_points"]
        ]
        decision = complete_optimization_decision(
            optimize_squad(players, measurement_optimization_config())
        )
        plan = Plan(
            tuple(int(str(p)) for p in decision.starting_xi),
            tuple(int(str(p)) for p in decision.bench),
            int(str(decision.captain_id)),
            int(str(decision.vice_captain_id)),
        )
    return Week(frame), plan


def verify_development_plans(plans: Mapping[tuple[str, int], Plan]) -> None:
    """Require every original lineup even if a tied or time-limited replay has the same net."""
    ordered = [
        [season, gameweek, plan.xi, plan.bench, plan.captain, plan.vice]
        for (season, gameweek), plan in sorted(plans.items())
    ]
    digest = hashlib.sha256(json.dumps(ordered, separators=(",", ":")).encode("ascii")).hexdigest()
    if len(plans) != 147 or digest != PLAN_SHA256:
        raise ValueError(
            f"Development lineups differ from the regret record: {len(plans)} decisions, {digest}"
        )

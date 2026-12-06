"""Score one prepared development fold on the frozen experiment's decision path."""

import argparse
import json
from pathlib import Path

import pandas as pd
from scripts._advice_regret import Budget, Plan, Week, measure
from scripts._advice_regret_folds import SEASONS
from scripts._experiment_cli import measurement_optimization_config

from squadopt.evaluation import complete_optimization_decision
from squadopt.optimization import optimize_squad


def run(directory: Path, season: str, output: Path) -> None:
    rows = []
    for path in sorted(directory.glob(f"{season}-gw??.csv")):
        frame = pd.read_csv(path, float_precision="round_trip")
        result = optimize_squad(
            frame[["player_id", "name", "position", "team_id", "price_tenths", "expected_points"]],
            measurement_optimization_config(),
        )
        pick = complete_optimization_decision(result)
        plan = Plan(
            tuple(int(str(p)) for p in pick.starting_xi),
            tuple(int(str(p)) for p in pick.bench),
            int(str(pick.captain_id)),
            int(str(pick.vice_captain_id)),
        )
        rows.append(
            {
                "season": season,
                "gameweek": int(path.stem[-2:]),
                "side": "development",
                "forecast_solver_status": result.solver_status.value,
                **measure(Week(frame), Budget(1000, {}, 0), plan),
            }
        )
    if not rows:
        raise ValueError("No prepared folds.")
    output.write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--season", choices=SEASONS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    run(options.directory, options.season, options.output)

"""Read the registered forward and goalkeeper level adjustment on exact squad decisions.

python -m scripts.measure_advice_position_levels --data /path/to/data \
    --handoff /path/to/frozen-handoff --work /path/to/scratch --workers 6

With --prepared, reuse the four-season fold CSVs produced by the regret decomposition.
The original handoff, roster and manifest remain digest checked. Each fold records its
input digest. The program writes the research report only after every required proof.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
from scripts import _advice_regret_folds as frozen
from scripts._provenance import REPOSITORY_ROOT, _git_revision, write_json, write_text

from squadopt.data.sources.fpl_live import GameweekDeadline
from squadopt.evaluation import (
    FrozenSquadDecision,
    complete_optimization_decision,
    score_frozen_squad_decision,
)
from squadopt.experiments.component_chain import HANDOFF_MANIFEST, HANDOFF_ROSTER, HANDOFF_TABLE
from squadopt.live.recommendation import InSeasonProjection, RecommendationInputs, project
from squadopt.optimization import OptimizationConfig, SolverStatus, optimize_squad
from squadopt.prediction.component_dataset import FEATURE_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION

PREREG = "4dc3c155c"
FOLD_INPUTS_SHA256 = "3d0442fff00240d7306844bb625edf4afba80e9bba8eaba50975b745c3ad91ac"
FACTORS = {"FWD": 1.091, "GK": 1.033}
POSITIONS = ("GK", "DEF", "MID", "FWD")


def check_prepared(directory: Path, keys: list[str]) -> None:
    """Require the registered fold inputs on both LF and CRLF checkouts."""
    digest = hashlib.sha256()
    for key in keys:
        data = (directory / (key + ".csv")).read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{key} {hashlib.sha256(data).hexdigest()}\n".encode())
    if digest.hexdigest() != FOLD_INPUTS_SHA256:
        raise ValueError("Fold inputs differ from the registered four-season decomposition.")


def frozen_chances(directory: Path) -> tuple[list[str], dict[str, dict[int, float]]]:
    source = json.loads((REPOSITORY_ROOT / "docs/phase_c_component_evaluation.json").read_bytes())[
        "source"
    ]
    for file, key in (
        (HANDOFF_MANIFEST, "manifest_sha256"),
        (HANDOFF_TABLE, "table_sha256"),
        (HANDOFF_ROSTER, "roster_sha256"),
    ):
        if hashlib.sha256((directory / file).read_bytes()).hexdigest() != source[key]:
            raise ValueError("The registered component handoff is required.")
    manifest = json.loads((directory / HANDOFF_MANIFEST).read_bytes())
    if manifest["development_seasons"] != list(frozen.SEASONS):
        raise ValueError("Wrong decision seasons.")
    data = pd.read_csv(
        directory / HANDOFF_TABLE,
        usecols=lambda name: name in ("fold_id", "player_id", "appearance_probability"),
        float_precision="round_trip",
    )
    chances = {
        str(key): {
            int(p): float(v)
            for p, v in rows[["player_id", "appearance_probability"]]
            .dropna()
            .itertuples(index=False, name=None)
        }
        for key, rows in data.groupby("fold_id")
    }
    return manifest["fold_ids"], chances


def handoffs(
    frame: pd.DataFrame, season: str, gw: int, chances: dict[int, float]
) -> dict[str, pd.DataFrame]:
    fold_id = f"{season}-gw{gw:02d}"
    roster = frame[["player_id", "name", "position", "team_id", "price_tenths"]].copy()
    # No capture timestamp or contemporaneous availability list exists on these folds.
    # Only the roster, target and identity are consumed by the in-season project path.
    availability = pd.DataFrame(columns=["player_id", "status", "chance_of_playing"])
    inputs = RecommendationInputs(
        fold_id, "", season, GameweekDeadline(gw, "", False), roster, availability
    )
    base = InSeasonProjection(
        season=season,
        gameweek=gw,
        source_snapshot_id=fold_id,
        model_name="phase_c_control_components",
        model_version=COMPONENT_MODEL_VERSION,
        feature_contract_version=FEATURE_CONTRACT_VERSION,
        expected_points={
            int(p): float(v)
            for p, v in frame[["player_id", "expected_points"]].itertuples(index=False, name=None)
        },
        appearance_probability=chances,
    )
    modified = {
        int(p): base.expected_points[int(p)] * FACTORS.get(str(pos), 1.0)
        for p, pos in roster[["player_id", "position"]].itertuples(index=False, name=None)
    }
    return {
        arm: project(inputs, in_season=h).table
        for arm, h in [
            ("control", base),
            (
                "candidate",
                replace(
                    base,
                    model_version="advice_position_levels_development_v1",
                    expected_points=modified,
                ),
            ),
        ]
    }


def exact_plan(table: pd.DataFrame) -> tuple[dict[str, Any], FrozenSquadDecision]:
    budget = 40.0
    while True:
        config = OptimizationConfig(
            solver_time_limit_seconds=max(600.0, 20 * budget),
            solver_deterministic_time_limit=budget,
            deterministic_seed=0,
        )
        result = optimize_squad(table, config, linearization_level=2)
        if (
            result.solver_status is SolverStatus.OPTIMAL
            and result.diagnostics.get("tiebreak_completed") is True
        ):
            break
        if (
            result.solver_status not in (SolverStatus.FEASIBLE, SolverStatus.OPTIMAL)
            or budget >= 2560
        ):
            raise RuntimeError("Exact primary and tie-break proofs are required for every arm.")
        budget *= 4
    decision = complete_optimization_decision(result)
    return {
        "budget": budget,
        "solver_status": result.solver_status.name,
        "tie_break_completed": result.diagnostics["tiebreak_completed"],
        "objective": result.objective_value,
        "squad": sorted(int(n) for n in decision.squad.player_id),
        "xi": [int(str(p)) for p in decision.starting_xi],
        "bench": [int(str(p)) for p in decision.bench],
        "captain": int(str(decision.captain_id)),
        "vice": int(str(decision.vice_captain_id)),
    }, decision


def fold_reading(path: Path, chances: dict[int, float]) -> dict[str, Any]:
    season, gameweek = path.stem.split("-gw")
    if season not in frozen.SEASONS:
        raise ValueError("Wrong development season.")
    gw = int(gameweek)
    frame = pd.read_csv(path, float_precision="round_trip")
    tables = handoffs(frame, season, gw, chances)
    out = frame[["player_id", "total_points", "minutes", "card_participation"]]
    arms = {}
    for arm, table in tables.items():
        row, decision = exact_plan(table)
        scored = score_frozen_squad_decision(decision, out)
        joined = table.merge(out, on="player_id", validate="one_to_one")
        row["score"] = int(scored.total_points)
        row["expected_sum"] = float(joined.expected_points.sum())
        row["mse"] = float((joined.expected_points - joined.total_points).pow(2).mean())
        rank = {}
        for position in POSITIONS:
            group = joined.loc[joined.position.eq(position)]
            defined = group.expected_points.nunique() > 1 and group.total_points.nunique() > 1
            r = group.expected_points.rank().corr(group.total_points.rank()) if defined else None
            rank[position] = {"n": len(group), "r": float(r) if r is not None else None}
        row["rank"] = rank
        arms[arm] = row
    return {
        "season": season,
        "gameweek": gw,
        "players": len(out),
        "points": int(out.total_points.sum()),
        "arms": arms,
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--prepared", type=Path)
    parser.add_argument("--assemble", action="store_true")
    args = parser.parse_args()
    paths = args.prepared or args.work / "development"
    if not args.prepared and not args.assemble:
        frozen.prepare(args.data / "raw/vaastav-fpl", args.handoff, paths)
    keys, chances = frozen_chances(args.handoff)
    check_prepared(paths, keys)
    results = args.work / "folds"
    results.mkdir(parents=True, exist_ok=True)
    if not args.assemble:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            jobs = {pool.submit(fold_reading, paths / (k + ".csv"), chances[k]): k for k in keys}
            for job in as_completed(jobs):
                key = jobs[job]
                write_json(results / (key + ".json"), job.result())
    rows = [json.loads((results / (k + ".json")).read_bytes()) for k in keys]
    for key, row in zip(keys, rows, strict=True):
        if row["input_sha256"] != hashlib.sha256((paths / (key + ".csv")).read_bytes()).hexdigest():
            raise ValueError("The staged decision and input digest differ.")
    from scripts._advice_position_report import markdown, summarize

    document = summarize(rows)
    document["repository_commit"], document["repository_dirty"] = _git_revision()
    document["preregistration_commit"] = PREREG
    document["normalized_fold_inputs_sha256"] = FOLD_INPUTS_SHA256
    document["source_table_sha256"] = json.loads((args.handoff / HANDOFF_MANIFEST).read_bytes())[
        "table_sha256"
    ]
    target = REPOSITORY_ROOT / "docs/research/advice_position_levels"
    write_json(target.with_suffix(".json"), document)
    write_text(target.with_suffix(".md"), markdown(document))


if __name__ == "__main__":
    main()

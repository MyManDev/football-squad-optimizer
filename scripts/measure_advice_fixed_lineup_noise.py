"""Measure paired solver-seed noise on the frozen fifteen before evaluating a candidate."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import TypedDict

from scripts._advice_eleven_development import PLAN_SHA256
from scripts._advice_fixed_lineup import (
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    FOLD_INPUTS_SHA256,
    SOLVER_SEEDS,
    development_folds,
    fixed_plan,
    paired_interval,
    realized_score,
)
from scripts._provenance import _git_revision, write_json


class ControlScores(TypedDict):
    season: str
    gameweek: int
    scores: dict[str, int]


class PairwiseNoise(TypedDict):
    seeds: list[int]
    mean: float
    interval_90: list[float]
    nonzero_decisions: int


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", required=True, type=Path)
    parser.add_argument("--observed", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    rows: list[ControlScores] = []
    for fold in development_folds(args.development, args.observed, args.archive):
        scores = {}
        for seed in SOLVER_SEEDS:
            plan = fixed_plan(fold.market, fold.held, fold.season, fold.gameweek, seed)
            scores[str(seed)] = realized_score(fold.market, fold.outcomes, plan)
        rows.append({"season": fold.season, "gameweek": fold.gameweek, "scores": scores})
    strata = Counter(r["season"] for r in rows)
    if sorted(strata.values()) != [36, 37, 37, 37]:
        raise ValueError("Expected the frozen four-season development population.")
    pairs: list[PairwiseNoise] = []
    for first, second in combinations(SOLVER_SEEDS, 2):
        differences = [
            (r["season"], r["gameweek"], r["scores"][str(second)] - r["scores"][str(first)])
            for r in rows
        ]
        mean = sum(d for _, _, d in differences) / len(differences)
        lo, hi = paired_interval(differences)
        pairs.append(
            {
                "seeds": [first, second],
                "mean": mean,
                "interval_90": [lo, hi],
                "nonzero_decisions": sum(d != 0 for _, _, d in differences),
            }
        )
    noise = max(abs(bound) for p in pairs for bound in p["interval_90"])
    minimum = max(0.10, math.ceil(noise * 100) / 100)
    document = {
        "contract": "advice_fixed_lineup_control_noise_v1",
        "seeds": list(SOLVER_SEEDS),
        "fold_counts": dict(strata),
        "proved_solves": len(rows) * len(SOLVER_SEEDS),
        "solver": {
            "deterministic_time": 5.0,
            "wall_seconds": 600.0,
            "linearization_level": 2,
            "worker_count": 1,
            "primary_and_tiebreak_proved": True,
        },
        "input_sha256": FOLD_INPUTS_SHA256,
        "original_fifteens_and_roles_sha256": PLAN_SHA256,
        "bootstrap": {
            "unit": "whole gameweek within season",
            "draws": BOOTSTRAP_DRAWS,
            "seed": BOOTSTRAP_SEED,
            "interval": 0.90,
        },
        "pairwise": pairs,
        "noise_envelope": noise,
        "minimum_mean": minimum,
        "folds": rows,
    }
    document["repository_commit"], document["repository_dirty"] = _git_revision()
    write_json(args.out, document)
    print(json.dumps({k: v for k, v in document.items() if k != "folds"}, ensure_ascii=True))


if __name__ == "__main__":
    main()

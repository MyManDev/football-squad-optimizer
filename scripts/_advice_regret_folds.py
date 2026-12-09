"""Prepare the frozen development decision inputs for the advice regret measurement."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from scripts._provenance import REPOSITORY_ROOT
from scripts.evaluate_phase_c_components import load_card_participation

from squadopt.backtest import build_walk_forward_folds, make_ridge_projection_builder
from squadopt.data.sources.vaastav import build_panel
from squadopt.evaluation import prepare_phase_c_component_folds
from squadopt.experiments.component_chain import HANDOFF_MANIFEST, HANDOFF_ROSTER, HANDOFF_TABLE
from squadopt.features import CrossSeasonConfig
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff

SEASONS = ("2021-22", "2022-23", "2023-24", "2024-25")


def prepare(archive: Path, directory: Path, output: Path) -> None:
    source = json.loads((REPOSITORY_ROOT / "docs/phase_c_component_evaluation.json").read_bytes())[
        "source"
    ]
    # Pin all three files before parsing any rows.
    for name, key in [
        (HANDOFF_MANIFEST, "manifest_sha256"),
        (HANDOFF_TABLE, "table_sha256"),
        (HANDOFF_ROSTER, "roster_sha256"),
    ]:
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != source[key]:
            raise ValueError(f"Unexpected frozen development input: {name}")
    handoff = read_phase_c_component_handoff(
        directory / HANDOFF_TABLE, directory / HANDOFF_ROSTER, directory / HANDOFF_MANIFEST
    )
    panel = build_panel(archive, seasons=SEASONS)
    controls = build_walk_forward_folds(
        panel,
        seasons=SEASONS,
        projection_builder=make_ridge_projection_builder(cross_season=CrossSeasonConfig()),
    )
    folds = prepare_phase_c_component_folds(handoff, controls)
    if len(folds) != 147:
        raise ValueError("Expected all 147 frozen folds.")
    cards = load_card_participation(archive, SEASONS)
    output.mkdir(parents=True, exist_ok=True)
    for fold in folds:
        week_cards = cards.loc[
            (cards.season == fold.metadata["season"])
            & (cards.gameweek == fold.metadata["gameweek"]),
            ["player_id", "card_participation"],
        ]
        rows = fold.projections.merge(fold.realized_points, on="player_id", validate="one_to_one")
        rows = rows.merge(week_cards, how="left", on="player_id", validate="one_to_one")
        rows["card_participation"] = rows["card_participation"].eq(True)
        rows.to_csv(output / f"{fold.fold_id}.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "directory", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    prepare(args.archive, args.directory, args.output)

"""The #1393 runner end to end on a tiny synthetic bundle built in a temporary folder.

The bundle has the layout the issue names: two instance files, two development forecast tables
with roster and manifest (read through `read_phase_c_component_handoff`), the surrogate's proven
decisions and the realized outcomes. The `--driver` folder holds stand-ins for `drv_model`,
`drv_ladder` and `drv_scorer`, written by this module to the interface the runner's `Driver`
assumes; the real driver modules never enter the repository, and nothing here imports them.

One season, gameweeks 1 to 10 in the forecast tables, and three decision weeks (8, 9 and 10):
week 8 has seven history folds, so it is the one burn-in week, and weeks 9 and 10 are solved.
Week 9 has a fallback player who plays, week 10 one with a blank week.

The stage runs share one baseline run per module, and the slow tests run stage 1 again under a
change (a second folder, no outcomes file, other target values) and compare bytes.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scripts import measure_autosub_objective as runner

from squadopt.evaluation import (
    DEVELOPMENT_OOF_CONTRACT_VERSION,
    OOF_ARTIFACT_COLUMNS,
    ROSTER_ARTIFACT_COLUMNS,
)
from squadopt.evaluation.promotion import PromotionPolicy
from squadopt.evaluation.scoring import score_frozen_squad_decision
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.scenarios.official_score import LineupDecision, to_frozen_decision

SEASON = "2021-22"
FOLDS = range(1, 11)
DECISION_WEEKS = (8, 9, 10)
BURN_IN = ("2021-22-gw08",)
PLAYERS = 24
FALLBACK_PLAYS = (9, 124)
FALLBACK_BLANK = (10, 123)
COMMIT = "c" * 40

# ---------------------------------------------------------------------------------------------
# The driver stand-ins
# ---------------------------------------------------------------------------------------------

DRV_MODEL = '''"""Stand-in for the bundle's drv_model, written by a unit test."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

QUOTA = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
MINIMUM = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
MAXIMUM = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}


def milli(text):
    return int((Decimal(str(text)) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def bench_coefficient(points):
    return (points + 5) // 10


@dataclass
class Instance:
    season: str
    gameweek: int
    player_ids: list
    points: list
    bench_coef: list
    position: dict
    team: dict
    price: dict


def instance_from_frame(frame, season, gameweek):
    order = sorted(range(len(frame)), key=lambda row: int(frame["solver_order"].iloc[row]))
    ids = [int(frame["player_id"].iloc[row]) for row in order]
    points = [milli(frame["expected_points"].iloc[row]) for row in order]
    return Instance(
        season=season,
        gameweek=gameweek,
        player_ids=ids,
        points=points,
        bench_coef=[bench_coefficient(value) for value in points],
        position={int(p): str(q) for p, q in zip(frame["player_id"], frame["position"])},
        team={int(p): str(t) for p, t in zip(frame["player_id"], frame["team_id"])},
        price={int(p): int(c) for p, c in zip(frame["player_id"], frame["price_tenths"])},
    )


def choose(instance, value):
    order = sorted(instance.player_ids, key=lambda p: (-value[p], p))
    squad, clubs, left, spent = [], {}, dict(QUOTA), 0
    cheapest = min(instance.price.values())
    for p in order:
        position = instance.position[p]
        remaining = sum(left.values()) - 1
        if left[position] == 0 or clubs.get(instance.team[p], 0) >= 3:
            continue
        if spent + instance.price[p] + cheapest * remaining > 1000:
            continue
        squad.append(p)
        left[position] -= 1
        clubs[instance.team[p]] = clubs.get(instance.team[p], 0) + 1
        spent += instance.price[p]
    assert len(squad) == 15, squad
    def rank(p):
        return (-value[p], p)

    keepers = sorted((p for p in squad if instance.position[p] == "GK"), key=rank)
    outfield = sorted((p for p in squad if instance.position[p] != "GK"), key=rank)
    starters, counts = [keepers[0]], {"DEF": 0, "MID": 0, "FWD": 0}
    for position in ("DEF", "MID", "FWD"):
        for p in [q for q in outfield if instance.position[q] == position][: MINIMUM[position]]:
            starters.append(p)
            counts[position] += 1
    for p in outfield:
        if len(starters) == 11:
            break
        position = instance.position[p]
        if p not in starters and counts[position] < MAXIMUM[position]:
            starters.append(p)
            counts[position] += 1
    captain = min((p for p in starters), key=lambda p: (-value[p], p))
    return sorted(squad), sorted(starters), captain


def bench_and_vice(
    instance, *, squad_ids, starter_ids, captain_id, yhat, appearance_probability=None
):
    bench = [p for p in squad_ids if p not in starter_ids]
    keeper = next(p for p in bench if instance.position[p] == "GK")
    outfield = sorted((p for p in bench if p != keeper), key=lambda p: (-yhat[p], p))
    vice = min((p for p in starter_ids if p != captain_id), key=lambda p: (-yhat[p], p))
    return keeper, outfield, vice


def check_decision(instance, squad_ids, starter_ids, captain_id):
    positions = [instance.position[p] for p in squad_ids]
    starters = [instance.position[p] for p in starter_ids]
    clubs = [instance.team[p] for p in squad_ids]
    return (
        all(positions.count(q) == n for q, n in QUOTA.items())
        and all(MINIMUM[q] <= starters.count(q) <= MAXIMUM[q] for q in QUOTA)
        and len(starter_ids) == 11
        and set(starter_ids) <= set(squad_ids)
        and captain_id in starter_ids
        and max(clubs.count(c) for c in clubs) <= 3
        and sum(instance.price[p] for p in squad_ids) <= 1000
    )
'''

DRV_LADDER = '''"""Stand-in for the bundle's drv_ladder, written by a unit test."""

from dataclasses import dataclass

import drv_model


@dataclass
class Result:
    squad_ids: list
    starter_ids: list
    captain_id: int
    status: str
    objective_int: int
    limit: str
    deterministic_work: float
    solver: str
    solver_version: str


def solve_week(instance):
    value = dict(zip(instance.player_ids, instance.points))
    squad, starters, captain = drv_model.choose(instance, value)
    objective = sum(value[p] for p in starters) + value[captain]
    return Result(squad, starters, captain, "OPTIMAL", objective, "greedy", 0.0, "greedy", "1")
'''

DRV_SCORER = '''"""Stand-in for the bundle's drv_scorer, written by a unit test from the rules."""

MINIMUM = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
MAXIMUM = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}


def score_decision(squad, starters, bench, captain, vice, positions, outcomes, card_rule):
    rows = {int(r.player_id): r for r in outcomes.itertuples(index=False)}
    def played(p):
        return rows[p].minutes > 0 or (card_rule and rows[p].card == 1)
    final = list(starters)
    keeper = next(p for p in starters if positions[p] == "GK")
    backup = bench[0]
    if not played(keeper) and played(backup):
        final[final.index(keeper)] = backup
    counts = {q: sum(positions[p] == q for p in starters) for q in MINIMUM}
    missing = [p for p in starters if positions[p] != "GK" and not played(p)]
    for sub in bench[1:]:
        if not played(sub):
            continue
        for out in list(missing):
            trial = dict(counts)
            trial[positions[out]] -= 1
            trial[positions[sub]] += 1
            if all(MINIMUM[q] <= trial[q] <= MAXIMUM[q] for q in MINIMUM):
                final[final.index(out)] = sub
                counts = trial
                missing.remove(out)
                break
    total = sum(rows[p].total_points for p in final if played(p))
    if rows[captain].minutes > 0:
        total += rows[captain].total_points
    elif vice in final and rows[vice].minutes > 0:
        total += rows[vice].total_points
    return float(total)
'''


def _driver_namespace() -> dict[str, Any]:
    """The stand-in model's functions, to build the bundle's surrogate decisions with."""

    namespace: dict[str, Any] = {"__name__": "stand_in_model"}
    exec(compile(DRV_MODEL, "drv_model_stand_in", "exec", dont_inherit=True), namespace)
    return namespace


# ---------------------------------------------------------------------------------------------
# The synthetic bundle
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Player:
    player_id: int
    position: str
    club: str
    price: int


def _players() -> list[Player]:
    rng = np.random.default_rng(1393)
    positions = ["GK"] * 3 + ["DEF"] * 7 + ["MID"] * 8 + ["FWD"] * 6
    order = rng.permutation(len(positions))
    return [
        Player(
            player_id=101 + index,
            position=positions[int(order[index])],
            club=f"T{index % 7 + 1}",
            price=int(rng.integers(40, 76)),
        )
        for index in range(PLAYERS)
    ]


def _fallback(gameweek: int, player_id: int) -> int | None:
    """The fallback player's fixture count, or None if the row is not a fallback row."""

    if (gameweek, player_id) == FALLBACK_PLAYS:
        return 1
    if (gameweek, player_id) == FALLBACK_BLANK:
        return 0
    return None


def _table(arm: str, players: list[Player]) -> pd.DataFrame:
    rng = np.random.default_rng(7 if arm == "linear" else 8)
    records = []
    for gameweek in FOLDS:
        for player in players:
            probability = float(rng.choice([0.05, 0.3, 0.6, 0.9, 0.97]))
            minutes = float(rng.uniform(20, 88))
            points = float(rng.uniform(1.0, 7.0))
            control = round(probability * points, 4)
            appeared = int(rng.random() < probability)
            fallback = _fallback(gameweek, player.player_id)
            records.append(
                {
                    "gameweek": gameweek,
                    "player_id": player.player_id,
                    "fixture_count": 1 if fallback is None else fallback,
                    "appearance_target": appeared,
                    "start_target": appeared,
                    "minutes_target": int(minutes) if appeared else 0,
                    "points_target": float(round(points + rng.normal(0, 2), 1))
                    if appeared
                    else 0.0,
                    "p": None if fallback is not None else probability,
                    "mu": None if fallback is not None else minutes,
                    "g": None if fallback is not None else points,
                    "control": control,
                    "route": "component_model" if fallback is None else "direct_control",
                }
            )
    raw = pd.DataFrame(records)
    count = len(raw)

    def text(value: str) -> pd.Series:
        return pd.Series([value] * count, dtype="string")

    return pd.DataFrame(
        {
            "contract_version": text(DEVELOPMENT_OOF_CONTRACT_VERSION),
            "model_version": text(f"synthetic_{arm}_v1"),
            "feature_contract_version": text("phase_c_component_form_window_v1"),
            "target_contract_version": text("phase_c_component_targets_v1"),
            "dataset_contract_version": text("phase_c_component_dataset_v1"),
            "season": text(SEASON),
            "target_gameweek": raw["gameweek"].astype("int64"),
            "decision_timestamp_utc": pd.Series([pd.NA] * count, dtype="string"),
            "fold_id": (SEASON + "-gw" + raw["gameweek"].map("{:02d}".format)).astype("string"),
            "player_id": raw["player_id"].astype("int64"),
            "fixture_count": raw["fixture_count"].astype("int64"),
            "appearance_target": raw["appearance_target"].astype("int64"),
            "start_target": raw["start_target"].astype("Int64"),
            "minutes_target": raw["minutes_target"].astype("Int64"),
            "points_target": raw["points_target"].astype("Float64"),
            "appearance_probability": raw["p"].astype("Float64"),
            "q_start_given_appearance": pd.Series([pd.NA] * count, dtype="Float64"),
            "start_probability": pd.Series([pd.NA] * count, dtype="Float64"),
            "expected_minutes_if_appearance": raw["mu"].astype("Float64"),
            "raw_expected_points_if_appearance": raw["g"].astype("Float64"),
            "expected_points_if_appearance": raw["g"].astype("Float64"),
            "control_expected_points": raw["control"].astype("Float64"),
            "composition_route": raw["route"].astype("string"),
            "evidence_status": text("not_requested"),
        }
    ).loc[:, list(OOF_ARTIFACT_COLUMNS)]


def _write_handoff(directory: Path, stem: str, table: pd.DataFrame, players: list[Player]) -> None:
    """Write one arm's table, roster and manifest as the v2 development export does."""

    directory.mkdir(parents=True, exist_ok=True)
    by_id = {player.player_id: player for player in players}
    roster = pd.DataFrame(
        {
            "contract_version": pd.Series(
                ["phase_c_decision_roster_v1"] * len(table), dtype="string"
            ),
            "season": table["season"],
            "target_gameweek": table["target_gameweek"],
            "fold_id": table["fold_id"],
            "player_id": table["player_id"],
            "name": ("P" + table["player_id"].astype(str)).astype("string"),
            "team_id": pd.Series([by_id[int(p)].club for p in table["player_id"]], dtype="string"),
            "position": pd.Series(
                [by_id[int(p)].position for p in table["player_id"]], dtype="string"
            ),
            "price_tenths": pd.Series(
                [by_id[int(p)].price for p in table["player_id"]], dtype="int64"
            ),
        }
    ).loc[:, list(ROSTER_ARTIFACT_COLUMNS)]
    table_path = directory / f"{stem}.csv"
    roster_path = directory / f"{stem}.roster.csv"
    table.to_csv(table_path, index=False, lineterminator="\n")
    roster.to_csv(roster_path, index=False, lineterminator="\n")
    model_version = str(table["model_version"].iloc[0])
    fold_ids = table["fold_id"].drop_duplicates().tolist()
    folds = []
    for index, fold_id in enumerate(fold_ids):
        training = fold_ids[:index]
        folds.append(
            {
                "fold_id": fold_id,
                "season": SEASON,
                "target_gameweek": int(fold_id[-2:]),
                "decision_timestamp_utc": None,
                "training_cutoff_utc": None,
                "training_cutoff_fold_id": training[-1] if training else None,
                "training_fold_ids": training,
                "training_key_digest": "a" * 64,
                "training_rows": 100,
                "scored_rows": int(table["fold_id"].eq(fold_id).sum()),
                "model_fitted": True,
                "model_version": model_version,
                "feature_contract_version": "phase_c_component_form_window_v1",
                "target_contract_version": "phase_c_component_targets_v1",
            }
        )
    manifest = {
        "contract_version": DEVELOPMENT_OOF_CONTRACT_VERSION,
        "model_version": model_version,
        "feature_contract_version": "phase_c_component_form_window_v1",
        "target_contract_version": "phase_c_component_targets_v1",
        "dataset_contract_version": "phase_c_component_dataset_v1",
        "roster_contract_version": "phase_c_decision_roster_v1",
        "development_seasons": [SEASON],
        "fold_ids": fold_ids,
        "fold_count": len(fold_ids),
        "scored_fold_count": len(fold_ids),
        "folds": folds,
        "repository_commit": COMMIT,
        "working_tree_dirty": False,
        "table_file": table_path.name,
        "table_sha256": hashlib.sha256(table_path.read_bytes()).hexdigest(),
        "table_columns": list(table.columns),
        "table_column_dtypes": {str(column): str(dtype) for column, dtype in table.dtypes.items()},
        "row_count": len(table),
        "roster_file": roster_path.name,
        "roster_sha256": hashlib.sha256(roster_path.read_bytes()).hexdigest(),
        "roster_columns": list(roster.columns),
        "roster_column_dtypes": {
            str(column): str(dtype) for column, dtype in roster.dtypes.items()
        },
        "roster_row_count": len(roster),
        "locked_holdout_read": False,
        "locked_holdout_season": "2025-26",
        "development_only": True,
        "weighting": {"label": "equal", "model_version": model_version},
    }
    (directory / f"{stem}.manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )


def _write_gzip_csv(path: Path, columns: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[name] for name in columns])
    # A fixed mtime keeps the bytes, and so the recorded digests, the same on every build.
    with gzip.GzipFile(path, "wb", mtime=0) as handle:
        handle.write(buffer.getvalue().encode("utf-8"))


def _instance_rows(table: pd.DataFrame, players: list[Player]) -> list[dict[str, object]]:
    by_id = {player.player_id: player for player in players}
    rows: list[dict[str, object]] = []
    model = _driver_namespace()
    for gameweek in DECISION_WEEKS:
        week = table.loc[table["target_gameweek"] == gameweek].sort_values("player_id")
        yhat = {
            int(p): scale_expected_points(float(c), 1000)
            for p, c in zip(week["player_id"], week["control_expected_points"], strict=True)
        }
        ranked = sorted(yhat, key=lambda p: (-yhat[p], p))
        for index, (player_id, control, route) in enumerate(
            zip(
                week["player_id"],
                week["control_expected_points"],
                week["composition_route"],
                strict=True,
            )
        ):
            player = by_id[int(player_id)]
            rows.append(
                {
                    "season": SEASON,
                    "gameweek": gameweek,
                    "player_code": int(player_id),
                    "club_code": f"C{player.club[1:]}",
                    "position": player.position,
                    "price_budget": player.price,
                    "yhat_milli": yhat[int(player_id)],
                    "bench_coef": model["bench_coefficient"](yhat[int(player_id)]),
                    "stable_rank": ranked.index(int(player_id)),
                    "solver_order": PLAYERS - 1 - index,
                    "is_fallback": int(route == "direct_control"),
                    "element_id": 5000 + int(player_id),
                    "club_name": player.club,
                    "expected_points": repr(float(control)),
                    "row_in_frame": index,
                }
            )
    return rows


def _outcomes(players: list[Player]) -> dict[tuple[int, int], tuple[int, int, int]]:
    rng = np.random.default_rng(99)
    outcomes = {}
    for gameweek in DECISION_WEEKS:
        for player in players:
            minutes = int(rng.choice([0, 0, 30, 90, 90]))
            card = int(rng.random() < 0.2)
            points = int(rng.integers(-2, 13)) if minutes else 0
            outcomes[(gameweek, player.player_id)] = (points, minutes, card)
    return outcomes


def _realized(
    decision: dict[str, Any],
    positions: dict[int, str],
    outcomes: dict[tuple[int, int], tuple[int, int, int]],
    gameweek: int,
    card: bool,
) -> float:
    squad = sorted(decision["squad"])
    frozen = to_frozen_decision(
        LineupDecision(
            squad=tuple(squad),
            starters=tuple(sorted(decision["starters"])),
            captain=decision["captain"],
            vice=decision["vice"],
            bench_gk=decision["bench_gk"],
            bench_outfield=tuple(decision["bench_outfield"]),
            positions=tuple(positions[p] for p in squad),
        )
    )
    frame = pd.DataFrame(
        {
            "player_id": squad,
            "total_points": [outcomes[(gameweek, p)][0] for p in squad],
            "minutes": [outcomes[(gameweek, p)][1] for p in squad],
        }
    )
    if card:
        frame["card_participation"] = pd.Series(
            [bool(outcomes[(gameweek, p)][2]) for p in squad], dtype=object
        )
    return score_frozen_squad_decision(frozen, frame).total_points


def build_bundle(root: Path) -> tuple[Path, Path]:
    """Write the synthetic bundle and the driver stand-ins; return their folders."""

    bundle, driver = root / "bundle", root / "driver"
    players = _players()
    positions = {player.player_id: player.position for player in players}
    outcomes = _outcomes(players)
    model = _driver_namespace()
    decisions: list[dict[str, object]] = []
    for arm in runner.ARMS:
        table = _table(arm, players)
        stem = Path(runner.TABLE_STEMS[arm])
        _write_handoff(bundle / stem.parent, stem.name, table, players)
        rows = _instance_rows(table, players)
        _write_gzip_csv(bundle / runner.INSTANCE_FILES[arm], list(runner.INSTANCE_COLUMNS), rows)
        for gameweek in DECISION_WEEKS:
            week = [row for row in rows if row["gameweek"] == gameweek]
            frame = pd.DataFrame(
                {
                    "player_id": [row["player_code"] for row in week],
                    "position": [row["position"] for row in week],
                    "team_id": [row["club_name"] for row in week],
                    "price_tenths": [row["price_budget"] for row in week],
                    "expected_points": [row["expected_points"] for row in week],
                    "solver_order": [str(row["solver_order"]) for row in week],
                }
            )
            instance = model["instance_from_frame"](frame, SEASON, gameweek)
            value = dict(zip(instance.player_ids, instance.points, strict=True))
            squad, starters, captain = model["choose"](instance, value)
            keeper, bench, vice = model["bench_and_vice"](
                instance, squad_ids=squad, starter_ids=starters, captain_id=captain, yhat=value
            )
            decision = {
                "squad": squad,
                "starters": starters,
                "captain": captain,
                "vice": vice,
                "bench_gk": keeper,
                "bench_outfield": bench,
            }
            for analysis in ("proven", "exploratory"):
                decisions.append(
                    {
                        "analysis": analysis,
                        "model": arm,
                        "season": SEASON,
                        "gameweek": gameweek,
                        "squad_ids": ";".join(map(str, squad)),
                        "starter_ids": ";".join(map(str, starters)),
                        "captain_id": captain,
                        "vice_id": vice,
                        "bench_gk_id": keeper,
                        "bench_outfield_ids": ";".join(map(str, bench)),
                        "status": "OPTIMAL",
                        "objective_int": sum(value[p] for p in starters) + value[captain],
                        "realized_points": repr(
                            _realized(decision, positions, outcomes, gameweek, False)
                        ),
                        "realized_points_card": repr(
                            _realized(decision, positions, outcomes, gameweek, True)
                        ),
                        "solver": "greedy",
                    }
                )
    path = bundle / runner.DECISIONS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = list(decisions[0])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(decisions)
    _write_gzip_csv(
        bundle / runner.OUTCOMES_FILE,
        ["season", "gameweek", "player_code", "total_points", "minutes", "card"],
        [
            {
                "season": SEASON,
                "gameweek": gameweek,
                "player_code": player_id,
                "total_points": value[0],
                "minutes": value[1],
                "card": value[2],
            }
            for (gameweek, player_id), value in sorted(outcomes.items())
        ],
    )
    driver.mkdir(parents=True, exist_ok=True)
    for name, text in (
        ("drv_model.py", DRV_MODEL),
        ("drv_ladder.py", DRV_LADDER),
        ("drv_scorer.py", DRV_SCORER),
    ):
        (driver / name).write_text(text, encoding="utf-8", newline="\n")
    return bundle, driver


SETTINGS = runner.Settings(
    scenarios=12,
    formulation="A",
    eval_scenarios=40,
    eval_check_scenarios=4,
    max_deterministic_time=60.0,
    max_time_in_seconds=900.0,
    relaxation_deterministic_time=30.0,
    expected_burn_in=BURN_IN,
    pilot_scenarios=(6, 12),
    pilot_reps=1,
    pilot_weeks_per_season=1,
    pilot_proven_min=1,
    policy=PromotionPolicy(
        confidence_level=0.90,
        bootstrap_resamples=500,
        moving_block_length=4,
        deterministic_seed=0,
    ),
)
COMMAND = ["scripts/measure_autosub_objective.py", "--bundle", "<bundle>", "--out", "<out>"]
STAGE1_FILES = (
    runner.STAGE1_DECISIONS_NAME,
    runner.STAGE1_VALIDATION_NAME,
    runner.STAGE1_MANIFEST_NAME,
)


@dataclass(frozen=True)
class Run:
    root: Path
    bundle: Path
    driver: Path
    out: Path


@pytest.fixture(scope="module")
def baseline(tmp_path_factory: pytest.TempPathFactory) -> Run:
    root = tmp_path_factory.mktemp("autosub")
    bundle, driver = build_bundle(root)
    out = root / "out1"
    runner.run_stage1(bundle, driver, out, SETTINGS, COMMAND)
    runner.run_stage2(bundle, driver, out, SETTINGS, COMMAND)
    return Run(root, bundle, driver, out)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as handle:
        return next(csv.reader(handle))


# ---------------------------------------------------------------------------------------------
# The baseline run
# ---------------------------------------------------------------------------------------------


#: The columns of section 5 of the issue, copied from its text so a drift in the runner shows.
def _names(text: str) -> list[str]:
    return text.split(", ")


ISSUE_DECISION_COLUMNS = _names(
    "arm, objective, season, gameweek, week_class, formulation, S, seed_label, squad_ids, "
    "starter_ids, captain_id, vice_id, bench_gk_id, bench_outfield_ids, solver, solver_version, "
    "limit, status, objective_int, objective_points, bound_int, bound_points, gap_points, "
    "deterministic_work, cap_reached, constraint_check, insample_points, "
    "insample_points_surrogate, eval_points, eval_points_surrogate, eval_S, realized_points, "
    "realized_points_card, captain_counted, autosub_out_ids, autosub_in_ids, "
    "n_fallback_starters, n_fallback_bench, fallback_captain, fallback_vice, "
    "differs_from_surrogate, flags"
)
ISSUE_COLUMNS = {
    runner.DECISIONS_NAME: ISSUE_DECISION_COLUMNS,
    runner.STAGE1_DECISIONS_NAME: ISSUE_DECISION_COLUMNS,
    runner.TIMINGS_NAME: ["arm", "objective", "season", "gameweek", "step", "seconds"],
    runner.PAIRED_NAME: _names(
        "identifier, comparison, series, rule, population, season, gameweek, value_a, value_b, "
        "difference"
    ),
    runner.INTERVALS_NAME: _names(
        "identifier, comparison, series, rule, population, primary, n_weeks, mean, lower, upper, "
        "level, resamples, block, reading"
    ),
    runner.CONVERGENCE_NAME: _names(
        "arm, season, gameweek, formulation, S, rep, status, objective_points, insample_points, "
        "eval_points, eval_minus_ref, deterministic_work"
    ),
    runner.VALIDATION_NAME: ["check", "cases", "passed", "failed", "detail"],
    runner.STAGE1_VALIDATION_NAME: ["check", "cases", "passed", "failed", "detail"],
}


@pytest.mark.slow
def test_every_output_has_the_columns_the_issue_lists(baseline: Run) -> None:
    for name, columns in ISSUE_COLUMNS.items():
        assert _header(baseline.out / name) == columns, name
    manifest = json.loads((baseline.out / runner.MANIFEST_NAME).read_text(encoding="utf-8"))
    for key in ("repository_commit", "design_note_merge_commit", "environment", "inputs", "labels"):
        assert key in manifest
    assert set(manifest["outputs"]) == {
        runner.STAGE1_DECISIONS_NAME,
        runner.STAGE1_VALIDATION_NAME,
        runner.STAGE1_MANIFEST_NAME,
        runner.DECISIONS_NAME,
        runner.PAIRED_NAME,
        runner.INTERVALS_NAME,
        runner.CONVERGENCE_NAME,
        runner.VALIDATION_NAME,
    }
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((baseline.out / name).read_bytes()).hexdigest() == digest


@pytest.mark.slow
def test_the_decisions_cover_every_arm_objective_and_week(baseline: Run) -> None:
    rows = _rows(baseline.out / runner.DECISIONS_NAME)
    assert len(rows) == len(runner.ARMS) * len(runner.OBJECTIVES) * len(DECISION_WEEKS)
    classes = {(row["gameweek"], row["week_class"]) for row in rows}
    assert classes == {("8", "burn_in"), ("9", "solved"), ("10", "solved")}
    for row in rows:
        assert row["realized_points"] != "" and row["realized_points_card"] != ""
        if row["week_class"] == "burn_in":
            assert row["insample_points"] == "" and row["eval_points"] == ""
            assert row["differs_from_surrogate"] == "none"
        else:
            assert row["S"] == str(SETTINGS.scenarios)
            assert row["eval_S"] == str(SETTINGS.eval_scenarios)
            assert row["seed_label"] == f"autosub|saa|{row['arm']}"
    autosub = [
        row for row in rows if row["objective"] == "autosub" and row["week_class"] == "solved"
    ]
    assert {row["status"] for row in autosub} <= {"OPTIMAL", "FEASIBLE", "NO_INCUMBENT"}
    fallback = {(row["arm"], row["gameweek"], row["objective"]): row for row in rows}
    assert all(
        fallback[(arm, "10", objective)]["fallback_captain"] in ("0", "1")
        for arm in runner.ARMS
        for objective in runner.OBJECTIVES
    )


@pytest.mark.slow
def test_the_autosub_decision_is_never_below_the_surrogate_in_sample(baseline: Run) -> None:
    rows = _rows(baseline.out / runner.DECISIONS_NAME)
    for row in rows:
        if row["week_class"] != "solved" or row["objective"] not in (
            "autosub",
            "surrogate_relineup",
        ):
            continue
        assert Decimal(row["insample_points"]) >= Decimal(row["insample_points_surrogate"])
        assert int(row["bound_int"]) >= int(row["objective_int"])


@pytest.mark.slow
def test_every_validation_check_passes(baseline: Run) -> None:
    rows = _rows(baseline.out / runner.VALIDATION_NAME)
    names = {row["check"] for row in rows}
    for expected in (
        "inputs_join|linear",
        "inputs_yhat|boosted",
        "fallback_route|linear",
        "driver_instance|boosted",
        "burn_in_list",
        "targets_dropped",
        "never_below_surrogate",
        "walk_equals_evaluator",
        "eval_scorer_sample",
        "decision_constraint_check",
        "outcomes_coverage",
        "surrogate_realized|linear|official",
        "surrogate_realized|boosted|card",
        "drv_scorer_agreement",
    ):
        assert expected in names, expected
    assert all(row["failed"] == "0" for row in rows), [row for row in rows if row["failed"] != "0"]


@pytest.mark.slow
def test_the_intervals_name_the_two_primary_readings(baseline: Run) -> None:
    rows = _rows(baseline.out / runner.INTERVALS_NAME)
    primary = {
        (row["identifier"], row["series"], row["rule"], row["population"])
        for row in rows
        if row["primary"] == "1"
    }
    assert primary == set(runner.PRIMARY)
    assert {row["reading"] for row in rows} <= {"above_0", "below_0", "neither"}
    eligible = [row for row in rows if row["population"] == "eligible"]
    assert eligible and all(row["n_weeks"] == "2" for row in eligible)
    paired = _rows(baseline.out / runner.PAIRED_NAME)
    burn = [
        row
        for row in paired
        if row["gameweek"] == "8"
        and row["series"] != "boosted_minus_linear_autosub"
        and row["series"] != "boosted_minus_linear_surrogate"
    ]
    assert burn and all(Decimal(row["difference"]) == 0 for row in burn)


@pytest.mark.slow
def test_no_output_holds_an_absolute_path(baseline: Run) -> None:
    for path in baseline.out.iterdir():
        if path.name == runner.TIMINGS_NAME:
            continue
        text = path.read_text(encoding="utf-8")
        assert str(baseline.root) not in text, path.name
        assert str(baseline.root).replace("\\", "/") not in text, path.name


# ---------------------------------------------------------------------------------------------
# Runs under a change, compared byte for byte
# ---------------------------------------------------------------------------------------------


def _same_files(first: Path, second: Path, names: tuple[str, ...]) -> None:
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


@pytest.mark.slow
def test_two_runs_are_byte_identical_apart_from_timings(baseline: Run) -> None:
    out = baseline.root / "out2"
    runner.run_stage1(baseline.bundle, baseline.driver, out, SETTINGS, COMMAND)
    runner.run_stage2(baseline.bundle, baseline.driver, out, SETTINGS, COMMAND)
    names = tuple(sorted(path.name for path in baseline.out.iterdir()))
    assert names == tuple(sorted(path.name for path in out.iterdir()))
    _same_files(baseline.out, out, tuple(name for name in names if name != runner.TIMINGS_NAME))


@pytest.mark.slow
def test_stage_1_never_opens_the_outcomes(baseline: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    bundle = baseline.root / "bundle_without_outcomes"
    shutil.copytree(baseline.bundle, bundle)
    (bundle / runner.OUTCOMES_FILE).unlink()
    opened: list[str] = []
    original_gzip, original_open = gzip.open, Path.open

    def spy_gzip(path: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(path))
        return original_gzip(path, *args, **kwargs)

    def spy_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(self))
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(gzip, "open", spy_gzip)
    monkeypatch.setattr(Path, "open", spy_open)
    out = baseline.root / "out_no_outcomes"
    runner.run_stage1(bundle, baseline.driver, out, SETTINGS, COMMAND)
    assert not [path for path in opened if Path(path).name == "outcomes.csv.gz"]
    assert any("instances" in path for path in opened)
    _same_files(baseline.out, out, (runner.STAGE1_DECISIONS_NAME, runner.STAGE1_VALIDATION_NAME))


def _change_targets(monkeypatch: pytest.MonkeyPatch, fold_from: str) -> None:
    """Let stage 1 read tables whose targets from ``fold_from`` on are scrambled.

    The change is made to the verified rows, after the digest check, so the table digests (and
    so the scenario seeds) stay the same and only the target values differ.
    """

    original = runner.read_handoff

    def scrambled(bundle: Path, arm: str) -> Any:
        handoff = original(bundle, arm)
        rows = handoff.rows.copy(deep=True)
        later = rows["fold_id"].astype(str) >= fold_from
        rows.loc[later, "appearance_target"] = 1 - rows.loc[later, "appearance_target"]
        rows.loc[later, "start_target"] = pd.NA
        rows.loc[later, "minutes_target"] = 90
        rows.loc[later, "points_target"] = 25.5
        return replace(handoff, rows=rows)

    monkeypatch.setattr(runner, "read_handoff", scrambled)


@pytest.mark.slow
def test_changing_the_last_weeks_targets_leaves_stage_1_byte_identical(
    baseline: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    _change_targets(monkeypatch, "2021-22-gw10")
    out = baseline.root / "out_targets"
    runner.run_stage1(baseline.bundle, baseline.driver, out, SETTINGS, COMMAND)
    _same_files(baseline.out, out, STAGE1_FILES)


@pytest.mark.slow
def test_changing_a_weeks_targets_leaves_that_week_and_earlier_unchanged(
    baseline: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    _change_targets(monkeypatch, "2021-22-gw09")
    out = baseline.root / "out_targets_gw09"
    runner.run_stage1(baseline.bundle, baseline.driver, out, SETTINGS, COMMAND)
    before = [
        row
        for row in _rows(baseline.out / runner.STAGE1_DECISIONS_NAME)
        if row["gameweek"] in ("8", "9")
    ]
    after = [
        row for row in _rows(out / runner.STAGE1_DECISIONS_NAME) if row["gameweek"] in ("8", "9")
    ]
    assert before == after


@pytest.mark.slow
def test_the_pilot_writes_its_rows_and_choice_without_outcomes(baseline: Run) -> None:
    bundle = baseline.root / "bundle_pilot"
    shutil.copytree(baseline.bundle, bundle)
    (bundle / runner.OUTCOMES_FILE).unlink()
    out = baseline.root / "pilot"
    runner.run_pilot(bundle, baseline.driver, out, SETTINGS, COMMAND)
    assert _header(out / runner.CONVERGENCE_NAME) == ISSUE_COLUMNS[runner.CONVERGENCE_NAME]
    rows = _rows(out / runner.CONVERGENCE_NAME)
    assert len(rows) == len(runner.ARMS) * 2 * len(SETTINGS.pilot_scenarios)
    reference = [row for row in rows if row["S"] == "12"]
    assert all(Decimal(row["eval_minus_ref"]) == 0 for row in reference)
    summary = json.loads((out / runner.PILOT_NAME).read_text(encoding="utf-8"))
    assert summary["chosen"]["formulation"] in ("A", "B")
    assert summary["chosen"]["S"] in SETTINGS.pilot_scenarios
    assert len(summary["pilot_weeks"]) == 1
    validation = _rows(out / runner.VALIDATION_NAME)
    assert {"fixed_decision_rounded", "fixed_decision_objective"} <= {
        row["check"] for row in validation
    }
    assert all(row["failed"] == "0" for row in validation)


# ---------------------------------------------------------------------------------------------
# Small parts
# ---------------------------------------------------------------------------------------------


def test_the_burn_in_list_is_the_calibration_scripts() -> None:
    from scripts.run_component_squad_calibration import HISTORY_BURN_IN_FOLDS

    assert runner.HISTORY_BURN_IN_FOLDS == HISTORY_BURN_IN_FOLDS


def test_a_label_seed_is_the_first_sixteen_hex_digits_of_its_digest() -> None:
    label = "autosub|saa|linear"
    assert runner.label_seed(label) == int(hashlib.sha256(label.encode()).hexdigest()[:16], 16)


def test_an_instance_row_of_a_later_season_is_refused(tmp_path: Path) -> None:
    row = {name: "0" for name in runner.INSTANCE_COLUMNS}
    row.update(season="2025-26", gameweek="1", player_code="1", position="GK", expected_points="1")
    path = tmp_path / "instance.csv.gz"
    _write_gzip_csv(path, list(runner.INSTANCE_COLUMNS), [row])
    with pytest.raises(runner.AutosubRefusal, match="2025-26"):
        runner.read_instance(path)


def test_the_target_week_and_later_lose_their_targets() -> None:
    rows = pd.DataFrame(
        {
            "fold_id": ["2021-22-gw01", "2021-22-gw02", "2021-22-gw03"],
            **{column: [1.0, 2.0, 3.0] for column in runner.TARGET_COLUMNS},
            "appearance_probability": [0.1, 0.2, 0.3],
        }
    )
    visible = runner.visible_rows(rows, "2021-22-gw02")
    for column in runner.TARGET_COLUMNS:
        assert visible[column].iloc[0] == 1.0
        assert visible[column].iloc[1:].isna().all()
    assert visible["appearance_probability"].tolist() == [0.1, 0.2, 0.3]
    assert rows["points_target"].tolist() == [1.0, 2.0, 3.0]


def test_the_recorded_command_names_folders_by_role() -> None:
    argv = ["--bundle", "/data/b", "--driver", "/data/d", "--out=/tmp/o", "--stage", "1"]
    command = runner.recorded_command(argv)
    assert command[1:] == [
        "--bundle",
        "<bundle>",
        "--driver",
        "<driver>",
        "--out=<out>",
        "--stage",
        "1",
    ]


def _decision_row(
    arm: str, objective: str, gameweek: int, week_class: str, points: float
) -> dict[str, str]:
    return {
        "arm": arm,
        "objective": objective,
        "season": SEASON if gameweek < 20 else "2022-23",
        "gameweek": str(gameweek % 20 or 20),
        "week_class": week_class,
        "realized_points": repr(points),
        "realized_points_card": repr(points + 1),
    }


def test_the_paired_series_and_their_readings() -> None:
    rows = []
    for gameweek in range(2, 12):
        week_class = "burn_in" if gameweek < 4 else "solved"
        for arm, shift in (("linear", 0.0), ("boosted", 1.0)):
            for objective, gain in (
                ("surrogate", 0.0),
                ("autosub", 3.0),
                ("scenario_mean", 1.0),
                ("surrogate_relineup", 2.0),
            ):
                bonus = gain if week_class == "solved" else 0.0
                rows.append(_decision_row(arm, objective, gameweek, week_class, 50 + shift + bonus))
    policy = PromotionPolicy(bootstrap_resamples=200)
    paired, intervals = runner.paired_and_intervals(rows, policy)
    by_key = {(row["identifier"], row["series"], row["rule"]): row for row in intervals}
    gain = by_key[
        ("autosub|boosted_autosub_vs_surrogate_eligible|b4", "autosub_minus_surrogate", "official")
    ]
    assert gain["mean"] == "3.0" and gain["reading"] == "above_0" and gain["n_weeks"] == 8
    third = by_key[("autosub|boosted_vs_linear|b4", "autosub_minus_surrogate", "official")]
    assert third["mean"] == "0.0" and third["reading"] == "neither" and third["primary"] == 1
    all_weeks = by_key[
        ("autosub|linear_autosub_vs_surrogate|b4", "autosub_minus_surrogate", "card")
    ]
    assert all_weeks["n_weeks"] == 10
    assert len(paired) == sum(int(row["n_weeks"]) for row in intervals)


def test_the_scenario_rule_takes_the_smallest_s_that_meets_both_conditions() -> None:
    settings = replace(SETTINGS, pilot_scenarios=(6, 12, 24), pilot_proven_min=2)

    def rows(statuses: dict[int, str], gaps: dict[int, float]) -> Iterator[dict[str, object]]:
        for count in settings.pilot_scenarios:
            for _week in (1, 2):
                for formulation in ("A", "B"):
                    yield {
                        "arm": "linear",
                        "rep": 0,
                        "formulation": formulation,
                        "S": count,
                        "status": statuses[count] if formulation == "A" else "SEARCH",
                        "eval_minus_ref": repr(gaps[count]),
                        "insample_points": "1.0",
                        "eval_points": "0.9",
                    }

    proven = {6: "OPTIMAL", 12: "OPTIMAL", 24: "OPTIMAL"}
    chosen = runner.choose_scenarios(list(rows(proven, {6: -0.05, 12: -0.01, 24: 0.0})), settings)
    assert chosen["chosen"] == {"formulation": "A", "S": 12}
    unproven = {6: "FEASIBLE", 12: "FEASIBLE", 24: "FEASIBLE"}
    fallback = runner.choose_scenarios(
        list(rows(unproven, {6: -0.01, 12: -0.01, 24: 0.0})), settings
    )
    assert fallback["chosen"] == {"formulation": "B", "S": 6}


def test_the_driver_is_loaded_from_the_folder_it_is_given(tmp_path: Path) -> None:
    folders: list[Path] = []
    for tag in ("one", "two"):
        folder = tmp_path / tag
        folder.mkdir()
        for name, text in (("drv_model.py", DRV_MODEL), ("drv_ladder.py", DRV_LADDER)):
            (folder / name).write_text(text + f"\nTAG = {tag!r}\n", encoding="utf-8")
        folders.append(folder)
    first = runner.Driver(folders[0])
    second = runner.Driver(folders[1])
    assert first.model.TAG == "one" and second.model.TAG == "two"
    assert second.ladder.drv_model is second.model
    assert second.scorer is None


Check = Callable[[], None]

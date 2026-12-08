"""Measure the two forecast level repairs on settled 2026-27 gameweeks.

    python -m scripts.measure_forecast_level_repair \
        --snapshot-root data/snapshots --handoff-root data/handoffs \
        --outcome-snapshot-id fpl-live-... --first-gameweek 6 --last-gameweek 13

For each gameweek it reads the published component handoff and the capture it was made
from, builds what the weekly builder now publishes (the base plus the defensive
contribution term), and decides both through the live path's own ``project``: the base as
it was served, and the repaired version with the club appearance return. Two more arms
isolate each repair. Outcomes are read from one later capture in which every scored week
is over.

The handoffs it reads are bare component bases: the ones published before the repair, or
ones built with ``build_projection_handoff --bare-component``. A handoff that already
carries the term is refused, because the base it was added to is no longer in it.

The record is descriptive. The weeks it scores were already inspected when the repairs
were designed, so it measures how far they close the gap that was found there and is not
a prospective test. The appearance return has no fitted constant; the term's constants are
those of ``docs/defcon_component_prereg.md``, frozen before these weeks were played.

Forward mode measures the issued forecast in a local copy of the public season record.
Use ``--forward replay`` with explicit JSON and Markdown outputs for gameweeks 6 to 13.
Use ``--forward final`` once gameweeks 15 to 18 and the separate GW14 are settled. Both
read the matching handoffs and captures via the same root options and take
``--forecast-record``. The final writes to the registered research record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from itertools import product
from pathlib import Path
from typing import Any, NamedTuple, SupportsFloat, SupportsInt, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scripts._forecast_level_forward_inputs import (
    PlayerDetail,
    forward_week_details,
    prior_minutes,
    week_outcomes,
)
from scripts._provenance import REPOSITORY_ROOT, _git_revision, write_json, write_text

from squadopt.application.defcon_component import served_handoff
from squadopt.application.forecast_record import check_forecast_record
from squadopt.data.atomic import write_bytes_once, write_document_once
from squadopt.data.snapshots import CapturedSnapshot, read_snapshot
from squadopt.data.timestamps import as_instant
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import project, read_inputs

CONTRACT_VERSION = "forecast_level_repair_v1"
SEASON = "2026-27"
DEFAULT_JSON_OUTPUT = REPOSITORY_ROOT / "docs" / "research" / "forecast_level_repair.json"
DEFAULT_MARKDOWN_OUTPUT = REPOSITORY_ROOT / "docs" / "research" / "forecast_level_repair.md"
ARMS = ("served", "term_only", "return_only", "repaired")
POSITIONS = ("GK", "DEF", "MID", "FWD")
MINUTES_CLASSES = ("60_and_above", "30_to_60", "under_30", "none")
BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 20261205
FORWARD_BAND = (0.968, 1.032)
REPLAY_WEEKS = tuple(range(6, 14))
FORWARD_WEEKS = (15, 16, 17, 18)
FINAL_JSON = DEFAULT_JSON_OUTPUT.with_name("forecast_level_forward.json")
FINAL_MARKDOWN = DEFAULT_MARKDOWN_OUTPUT.with_name("forecast_level_forward.md")


def _minutes_class(mean_minutes: float) -> str:
    if mean_minutes >= 60:
        return "60_and_above"
    if mean_minutes >= 30:
        return "30_to_60"
    return "under_30" if mean_minutes > 0 else "none"


def _number(value: object) -> float:
    """Read a numeric projection or diagnostic from its untyped container."""
    return float(cast(SupportsFloat, value))


def _week_rows(
    snapshot_root: Path, handoff_root: Path, outcome: CapturedSnapshot, week: int
) -> tuple[pd.DataFrame, dict[str, object]]:
    base = read_projection_handoff(handoff_path_for(handoff_root, SEASON, week))
    snapshot = read_snapshot(snapshot_root, base.source_snapshot_id)
    served = served_handoff(snapshot, base)
    if served.diagnostics.get("defcon_component_status") != "added":
        raise SystemExit(f"Gameweek {week}: the term was not added to {base.model_version}.")
    inputs = read_inputs(snapshot, season=SEASON, gameweek=week)
    before = project(inputs, in_season=base)
    after = project(inputs, in_season=served)
    old = before.table.set_index("player_id")
    new = after.table.set_index("player_id")
    stated = dict(base.appearance_probability or {})
    realized = week_outcomes(outcome, week)
    minutes = prior_minutes(snapshot, week)
    rows: list[dict[str, object]] = []
    for code in old.index.tolist():
        if code not in realized:
            continue
        chance = stated.get(code)
        decided = _number(old.at[code, "appearance_probability"]) if chance is not None else None
        if chance is None or chance <= 0.0:
            multiplier = 1.0
        else:
            assert decided is not None
            multiplier = decided / chance
        term = float(served.expected_points[code] - base.expected_points[code])
        served_points = _number(old.at[code, "expected_points"])
        lifted = None if chance is None else _number(new.at[code, "appearance_probability"])
        factor = 1.0 if not decided or lifted is None else lifted / decided
        rows.append(
            {
                "gameweek": week,
                "player_code": int(code),
                "position": str(old.at[code, "position"]),
                "stated_chance": chance,
                "multiplier": multiplier,
                "chance_served": decided,
                "chance_repaired": lifted,
                "served": served_points,
                "term_only": served_points + term * multiplier,
                "return_only": served_points * factor,
                "repaired": _number(new.at[code, "expected_points"]),
                "term_decided": term * multiplier * factor,
                "base_unconditional": float(base.expected_points[code]),
                "points": realized[code]["points"],
                "minutes": realized[code]["minutes"],
                "awarded": realized[code]["defensive_contribution"],
                "minutes_class": _minutes_class(minutes.get(int(code), 0.0)),
            }
        )
    component = served.diagnostics["defcon_component"]
    assert isinstance(component, Mapping)
    week_record: dict[str, object] = {
        "gameweek": week,
        "decision_snapshot_id": base.source_snapshot_id,
        "base_model_version": base.model_version,
        "base_fingerprint": base.fingerprint,
        "repaired_model_version": served.model_version,
        "repaired_fingerprint": served.fingerprint,
        "fitted_gameweeks": component["fitted_gameweeks"],
        "term_total_unconditional": round(float(component["term_total"]), 6),
        "appearances_removed": round(_number(after.diagnostics["appearance_return_removed"]), 6),
        "appearances_returned": round(_number(after.diagnostics["appearance_return_returned"]), 6),
        "players_raised": int(cast(SupportsInt, after.diagnostics["appearance_return_players"])),
        "paired_players": len(rows),
    }
    return pd.DataFrame(rows), week_record


def _spearman(frame: pd.DataFrame, arm: str) -> float | None:
    """Rank agreement within each gameweek, averaged by its paired player count."""

    total = 0.0
    count = 0
    for _, group in frame.groupby("gameweek"):
        if len(group) < 3 or group[arm].nunique() < 2 or group["points"].nunique() < 2:
            continue
        value = group[arm].rank(method="average").corr(group["points"].rank(method="average"))
        total += float(value) * len(group)
        count += len(group)
    return None if count == 0 else total / count


def _weekly_mse(frame: pd.DataFrame, arm: str) -> pd.Series:
    errors = (frame[arm] - frame["points"]) ** 2
    return errors.groupby(frame["gameweek"]).mean()


def _arm(frame: pd.DataFrame, arm: str) -> dict[str, object]:
    expected = float(frame[arm].sum())
    scored = int(frame["points"].sum())
    return {
        "expected_points": round(expected, 3),
        "scored_points": scored,
        "scored_per_expected": round(scored / expected, 6),
        "weekly_mean_squared_error": round(float(_weekly_mse(frame, arm).mean()), 6),
        "mean_absolute_error": round(float((frame[arm] - frame["points"]).abs().mean()), 6),
        "rank_agreement": {
            position: (
                None
                if (value := _spearman(frame.loc[frame["position"].eq(position)], arm)) is None
                else round(value, 6)
            )
            for position in POSITIONS
        },
    }


def _change(frame: pd.DataFrame, arm: str, against: str) -> dict[str, object]:
    """Weekly squared error of ``arm`` less that of ``against``, with a week bootstrap."""

    delta = _weekly_mse(frame, arm) - _weekly_mse(frame, against)
    values = delta.to_numpy(dtype="float64")
    generator = np.random.Generator(np.random.PCG64(BOOTSTRAP_SEED))
    draws = generator.integers(0, len(values), size=(BOOTSTRAP_DRAWS, len(values)))
    means = values[draws].mean(axis=1)
    return {
        "arm": arm,
        "against": against,
        "mean": round(float(values.mean()), 6),
        "interval_90": [
            round(float(np.quantile(means, 0.05, method="linear")), 6),
            round(float(np.quantile(means, 0.95, method="linear")), 6),
        ],
        "by_gameweek": {
            str(int(cast(SupportsInt, week))): round(float(value), 6)
            for week, value in delta.items()
        },
        "weeks_lower": int((values < 0).sum()),
    }


def _appearance(frame: pd.DataFrame, column: str) -> dict[str, object]:
    modelled = frame.loc[frame["stated_chance"].notna()]
    chance = modelled[column].astype("float64").clip(1e-6, 1.0 - 1e-6)
    played = modelled["minutes"].gt(0).astype("float64")
    log_loss: float = -(played * np.log(chance) + (1.0 - played) * np.log(1.0 - chance)).mean()
    return {
        "players": len(modelled),
        "appearances_stated": round(float(modelled[column].sum()), 3),
        "appearances_made": int(played.sum()),
        "log_loss": round(float(log_loss), 6),
        "brier_score": round(float(((modelled[column] - played) ** 2).mean()), 6),
    }


def _bins(frame: pd.DataFrame, chance: str, arm: str) -> list[dict[str, object]]:
    modelled = frame.loc[frame["stated_chance"].notna()].copy()
    modelled["bin"] = np.minimum((modelled[chance] * 10).astype("int64"), 9)
    result: list[dict[str, object]] = []
    for index, group in modelled.groupby("bin"):
        result.append(
            {
                "from": round(int(cast(SupportsInt, index)) / 10, 1),
                "players": len(group),
                "mean_chance": round(float(group[chance].mean()), 4),
                "share_that_played": round(float(group["minutes"].gt(0).mean()), 4),
                "mean_expected_points": round(float(group[arm].mean()), 4),
                "mean_scored_points": round(float(group["points"].mean()), 4),
            }
        )
    return result


def _left_alone(frame: pd.DataFrame) -> list[dict[str, object]]:
    """Players the availability rule did not touch, by their recent minutes."""

    rows = frame.loc[frame["stated_chance"].notna() & frame["multiplier"].ge(1.0)]
    result: list[dict[str, object]] = []
    for name in MINUTES_CLASSES:
        group = rows.loc[rows["minutes_class"].eq(name)]
        if group.empty:
            continue
        made = int(group["minutes"].gt(0).sum())
        result.append(
            {
                "prior_minutes": name,
                "players": len(group),
                "appearances_made": made,
                "appearances_stated_served": round(float(group["chance_served"].sum()), 3),
                "appearances_stated_repaired": round(float(group["chance_repaired"].sum()), 3),
                "points_gap_per_player_served": round(
                    float((group["points"] - group["served"]).mean()), 4
                ),
                "points_gap_per_player_repaired": round(
                    float((group["points"] - group["repaired"]).mean()), 4
                ),
            }
        )
    return result


def measure(
    snapshot_root: Path,
    handoff_root: Path,
    *,
    outcome_snapshot_id: str,
    first_gameweek: int,
    last_gameweek: int,
) -> dict[str, object]:
    outcome = read_snapshot(snapshot_root, outcome_snapshot_id)
    frames: list[pd.DataFrame] = []
    weeks: list[dict[str, object]] = []
    for week in range(first_gameweek, last_gameweek + 1):
        frame, record = _week_rows(snapshot_root, handoff_root, outcome, week)
        frames.append(frame)
        weeks.append(record)
    rows = pd.concat(frames, ignore_index=True)
    flagged = rows.loc[rows["multiplier"].lt(1.0)]
    alone = rows.loc[rows["multiplier"].ge(1.0)]
    revision, dirty = _git_revision()
    return {
        "contract_version": CONTRACT_VERSION,
        "repository_commit": revision,
        "working_tree_dirty": dirty,
        "season": SEASON,
        "gameweeks": [first_gameweek, last_gameweek],
        "outcome_snapshot_id": outcome_snapshot_id,
        "player_weeks": len(rows),
        "weeks": weeks,
        "gap": {
            "served_expected_points": round(float(rows["served"].sum()), 3),
            "scored_points": int(rows["points"].sum()),
            "defensive_contribution_points_scored": int(rows["awarded"].sum()),
            "base_before_the_rule": round(float(rows["base_unconditional"].sum()), 3),
            "flagged_players": {
                "player_weeks": len(flagged),
                "expected_before_the_rule": round(float(flagged["base_unconditional"].sum()), 3),
                "expected_served": round(float(flagged["served"].sum()), 3),
                "scored_points": int(flagged["points"].sum()),
            },
            "players_left_alone": {
                "player_weeks": len(alone),
                "expected_served": round(float(alone["served"].sum()), 3),
                "scored_points": int(alone["points"].sum()),
                "scored_without_defensive_contribution": int(
                    (alone["points"] - alone["awarded"]).sum()
                ),
            },
        },
        "arms": {arm: _arm(rows, arm) for arm in ARMS},
        "squared_error_change": {
            "draws": BOOTSTRAP_DRAWS,
            "seed": BOOTSTRAP_SEED,
            "comparisons": [
                _change(rows, "term_only", "served"),
                _change(rows, "return_only", "served"),
                _change(rows, "repaired", "served"),
                _change(rows, "repaired", "term_only"),
            ],
        },
        "appearance": {
            "served": _appearance(rows, "chance_served"),
            "repaired": _appearance(rows, "chance_repaired"),
        },
        "by_position": {
            position: {
                "player_weeks": int(rows["position"].eq(position).sum()),
                "scored_points": int(rows.loc[rows["position"].eq(position), "points"].sum()),
                "served": round(float(rows.loc[rows["position"].eq(position), "served"].sum()), 3),
                "repaired": round(
                    float(rows.loc[rows["position"].eq(position), "repaired"].sum()), 3
                ),
                "term_decided": round(
                    float(rows.loc[rows["position"].eq(position), "term_decided"].sum()), 3
                ),
                "awarded": int(rows.loc[rows["position"].eq(position), "awarded"].sum()),
            }
            for position in POSITIONS
        },
        "by_gameweek": {
            str(week): {
                "scored_points": int(group["points"].sum()),
                "served": round(float(group["served"].sum()), 3),
                "repaired": round(float(group["repaired"].sum()), 3),
            }
            for week, group in rows.groupby("gameweek")
        },
        "players_left_alone_by_prior_minutes": _left_alone(rows),
        "chance_bins": {
            "served": _bins(rows, "chance_served", "served"),
            "repaired": _bins(rows, "chance_repaired", "repaired"),
        },
    }


def _ratio(scored: object, expected: object) -> str:
    return f"{float(scored) / float(expected):.3f}"  # type: ignore[arg-type]


def _markdown(record: Mapping[str, Any]) -> str:
    first, last = record["gameweeks"]
    gap = record["gap"]
    arms = record["arms"]
    flagged = gap["flagged_players"]
    alone = gap["players_left_alone"]
    served, repaired = record["appearance"]["served"], record["appearance"]["repaired"]
    names = {
        "served": "Served base",
        "term_only": "Term only",
        "return_only": "Return only",
        "repaired": "Both (published from now on)",
    }
    lines = [
        "# Forecast level repair",
        "",
        f"Gameweeks {first} to {last} of {record['season']}, {record['player_weeks']:,} "
        "player-weeks: every player of each decision capture, decided through the live "
        f"path, against the points in `{record['outcome_snapshot_id']}`. Produced by "
        "`scripts/measure_forecast_level_repair.py` at commit "
        f"`{str(record['repository_commit'])[:12]}`; the numbers are in "
        "[forecast_level_repair.json](forecast_level_repair.json).",
        "",
        "These weeks were inspected when the repairs were designed, so this record measures "
        "how far they close the gap found there. It is not a prospective test. The term's "
        "constants are those of [the declaration](../defcon_component_prereg.md), frozen "
        "before these weeks; its single declared reading was never taken. The appearance "
        "return has no fitted constant.",
        "",
        "## The gap",
        "",
        f"The served forecast expected {gap['served_expected_points']:,.0f} points and the "
        f"players scored {gap['scored_points']:,}, "
        f"{_ratio(gap['scored_points'], gap['served_expected_points'])} scored for each one "
        "expected.",
        "",
        f"- The game awarded {gap['defensive_contribution_points_scored']:,} defensive "
        "contribution points. The component model is fitted on seasons that awarded none.",
        f"- Before the availability rule the base summed to {gap['base_before_the_rule']:,.0f}. "
        f"The rule changed {flagged['player_weeks']:,} player-weeks: "
        f"{flagged['expected_before_the_rule']:,.0f} expected before it, "
        f"{flagged['expected_served']:,.0f} after it, {flagged['scored_points']:,} scored. "
        "It is right about them.",
        f"- The {alone['player_weeks']:,} player-weeks it left alone were expected "
        f"{alone['expected_served']:,.0f} and scored {alone['scored_points']:,}, "
        f"{alone['scored_without_defensive_contribution']:,} of it without the new award.",
        f"- Over every player the model stated a chance for, {served['appearances_stated']:,.0f} "
        f"appearances were stated after the rule and {served['appearances_made']:,} were made.",
        "",
        "## The four arms",
        "",
        "| Arm | Expected | Scored per expected | Weekly squared error | Absolute error |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for arm in ARMS:
        row = arms[arm]
        lines.append(
            f"| {names[arm]} | {row['expected_points']:,.0f} | {row['scored_per_expected']:.3f} "
            f"| {row['weekly_mean_squared_error']:.4f} | {row['mean_absolute_error']:.4f} |"
        )
    lines += [
        "",
        "Absolute error rises as the level is repaired, as it must: most player-weeks score "
        "nothing, so a forecast that is too low everywhere sits nearer the median. The mean "
        "is what a plan adds up, and squared error is the measure of a mean.",
        "",
        "Weekly squared error, one arm less another, with a 90 percent interval from "
        f"{record['squared_error_change']['draws']:,} resamples of whole gameweeks:",
        "",
        "| Arm | Against | Change | Interval | Weeks lower |",
        "| --- | --- | ---: | --- | ---: |",
    ]
    weeks_scored = len(record["weeks"])
    for row in record["squared_error_change"]["comparisons"]:
        lines.append(
            f"| {names[row['arm']]} | {names[row['against']]} | {row['mean']:+.4f} "
            f"| {row['interval_90'][0]:+.4f} to {row['interval_90'][1]:+.4f} "
            f"| {row['weeks_lower']} of {weeks_scored} |"
        )
    lines += [
        "",
        "Rank agreement with the points scored, within gameweek and position:",
        "",
        "| Arm | GK | DEF | MID | FWD |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for arm in ARMS:
        ranks = arms[arm]["rank_agreement"]
        lines.append(
            f"| {names[arm]} | "
            # A position with one player a week has no order to agree with.
            + " | ".join("none" if ranks[p] is None else f"{ranks[p]:.4f}" for p in POSITIONS)
            + " |"
        )
    lines += [
        "",
        "## Appearances",
        "",
        "| | Stated | Made | Log loss | Brier score |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Served | {served['appearances_stated']:,.0f} | {served['appearances_made']:,} "
        f"| {served['log_loss']:.4f} | {served['brier_score']:.4f} |",
        f"| Repaired | {repaired['appearances_stated']:,.0f} | {repaired['appearances_made']:,} "
        f"| {repaired['log_loss']:.4f} | {repaired['brier_score']:.4f} |",
        "",
        "Players the availability rule left alone, by mean minutes over the three gameweeks "
        "before:",
        "",
        "| Prior minutes | Players | Made | Stated, served | Stated, repaired "
        "| Points gap a player, served | Repaired |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in record["players_left_alone_by_prior_minutes"]:
        lines.append(
            f"| {row['prior_minutes'].replace('_', ' ')} | {row['players']:,} "
            f"| {row['appearances_made']:,} | {row['appearances_stated_served']:,.0f} "
            f"| {row['appearances_stated_repaired']:,.0f} "
            f"| {row['points_gap_per_player_served']:+.3f} "
            f"| {row['points_gap_per_player_repaired']:+.3f} |"
        )
    lines += [
        "",
        "## By position and by gameweek",
        "",
        "| Position | Scored | Served | Repaired | Scored per expected, served | Repaired "
        "| Term, decided | Awarded |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for position in POSITIONS:
        row = record["by_position"][position]
        lines.append(
            f"| {position} | {row['scored_points']:,} | {row['served']:,.0f} "
            f"| {row['repaired']:,.0f} | {_ratio(row['scored_points'], row['served'])} "
            f"| {_ratio(row['scored_points'], row['repaired'])} "
            f"| {row['term_decided']:,.0f} | {row['awarded']:,} |"
        )
    lines += [
        "",
        "| Gameweek | Scored | Served | Repaired | Scored per expected, served | Repaired |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for week, row in record["by_gameweek"].items():
        lines.append(
            f"| {week} | {row['scored_points']:,} | {row['served']:,.0f} "
            f"| {row['repaired']:,.0f} | {_ratio(row['scored_points'], row['served'])} "
            f"| {_ratio(row['scored_points'], row['repaired'])} |"
        )
    lines += [
        "",
        "## What is not repaired",
        "",
        "- Players with partial minutes are still stated fewer appearances than they make, "
        "and players with none slightly more. The base model has that shape on its own "
        "training seasons.",
        "- Forwards and goalkeepers stay under after the repair; the base has no position input.",
        "- Rank agreement moves in the third decimal. The repairs change the level a plan "
        "adds up, the cost of a hit against it and the size of a captain's forecast, and "
        "they are not evidence of a better squad.",
        "",
    ]
    return "\n".join(lines)


def _public_weeks(document: Mapping[str, Any], weeks: tuple[int, ...]) -> dict[str, Any]:
    """Check every required week before examining its numerical columns or opening a handoff."""
    payload = document["payload"]
    if payload["season"] != SEASON:
        raise ValueError("A forward reading requires the 2026-27 public record.")
    selected = [row for row in payload["gameweeks"] if row["gameweek"] in weeks]
    if tuple(r["gameweek"] for r in selected) != weeks or any(
        r["actual_checked"] is not True or r["actual"] is None for r in selected
    ):
        raise ValueError("All named gameweeks must be present, settled and checked.")
    checked = check_forecast_record({**document, "payload": {**payload, "gameweeks": selected}})
    for row in selected:
        deadline = as_instant(row["deadline_utc"])
        if (
            as_instant(row["forecast_generated_at_utc"]) >= deadline
            or as_instant(row["actual_captured_at_utc"]) <= deadline
        ):
            raise ValueError("The public forecast or outcome is on the wrong side of the deadline.")
        if any(
            x is not None and y is None
            for x, y in zip(row["expected_scaled"], row["actual"], strict=True)
        ):
            raise ValueError("A forecasted player is missing a final public score.")
        if not any(x is not None for x in row["expected_scaled"]):
            raise ValueError("The public forecast contains no players for a required week.")
    return checked


class _PlayerWeek(NamedTuple):
    expected_scaled: int
    scored: int
    detail: PlayerDetail | None


def _points(rows: Sequence[_PlayerWeek], scale: int) -> dict[str, Any]:
    expected = sum(row.expected_scaled for row in rows)
    scored = sum(row.scored for row in rows)
    return {
        "player_weeks": len(rows),
        "expected_scaled": expected,
        "expected_points": expected / scale,
        "scored_points": scored,
        "ratio": scored * scale / expected if expected else None,
    }


def _level_details(rows: Sequence[_PlayerWeek], scale: int) -> dict[str, Any]:
    paired = [(row, row.detail) for row in rows if row.detail is not None]
    left_alone = [detail for _, detail in paired if detail.left_alone]
    stated = [
        (d.appeared, d.appearance_probability)
        for d in left_alone
        if d.appearance_probability is not None
    ]
    return {
        "player_weeks_verified": len(paired),
        "by_position": {
            p: _points([row for row, d in paired if d.position == p], scale) for p in POSITIONS
        },
        "by_prior_minutes": {
            c: _points(
                [row for row, d in paired if _minutes_class(d.mean_prior_minutes) == c], scale
            )
            for c in MINUTES_CLASSES
        },
        "defensive_contribution": {
            "forecast_points": sum(d.defcon_forecast for _, d in paired),
            "scored_points": sum(d.defcon_scored for _, d in paired),
        },
        "appearance_left_alone": {
            "eligible": len(left_alone),
            "stated": len(stated),
            "missing_probability": len(left_alone) - len(stated),
            "appearances_all": sum(d.appeared for d in left_alone),
            "appearances": sum(a for a, _ in stated),
            "expected_appearances": sum(p for _, p in stated),
        },
    }


def _resampled_ratios(weekly: Sequence[Mapping[str, Any]], sample_size: int) -> NDArray[np.float64]:
    """Enumerate ordered draws of whole gameweeks, preserving their numerator/denominator pairs."""
    actual = np.array([w["scored_points"] for w in weekly], dtype=float)
    expected = np.array([w["expected_points"] for w in weekly], dtype=float)
    if not len(expected) or np.any(expected <= 0):
        raise ValueError("Each whole week needs a positive forecast total for a ratio interval.")
    draws = np.array(list(product(range(len(weekly)), repeat=sample_size)), dtype=int)
    return np.asarray(actual[draws].sum(axis=1) / expected[draws].sum(axis=1), dtype=np.float64)


def measure_forward(
    document: Mapping[str, Any], mode: str, snapshot_root: Path, handoff_root: Path
) -> dict[str, Any]:
    if mode not in ("replay", "final"):
        raise ValueError("Use the historical replay or the complete registered final window.")
    replay = mode == "replay"
    weeks = REPLAY_WEEKS if replay else (14, *FORWARD_WEEKS)
    payload = _public_weeks(document, weeks)
    scale = payload["points_scale"]
    players = payload["players"]
    evidence = {
        w["gameweek"]: forward_week_details(
            snapshot_root=snapshot_root,
            handoff_root=handoff_root,
            week=w,
            players=players,
            scale=scale,
        )
        for w in payload["gameweeks"]
    }
    if not replay:
        for gw in weeks:
            if evidence[gw].status == "unavailable":
                raise ValueError(
                    f"GW{gw} is missing its capture or served handoff: {evidence[gw].reason}"
                )
    pooled_rows: list[_PlayerWeek] = []
    weekly: list[dict[str, Any]] = []
    context = None
    for week in payload["gameweeks"]:
        gw = week["gameweek"]
        details = evidence[gw]
        record: dict[str, Any] = {
            "gameweek": gw,
            "status": details.status,
            "reason": details.reason,
            "forecast_snapshot_id": week["forecast_snapshot_id"],
            "actual_snapshot_id": week["actual_snapshot_id"],
            "model_version": details.model_version,
            "defcon_component_status": details.component_status,
            "handoff_fingerprint": details.handoff_fingerprint,
        }
        if replay or details.status == "valid":
            pairs = {
                p["id"]: (x, y)
                for p, x, y in zip(players, week["expected_scaled"], week["actual"], strict=True)
                if x is not None
            }
            if details.status == "valid" and pairs.keys() != details.players.keys():
                raise ValueError(
                    f"GW{gw} enrichment and the public forecast have different players."
                )
            rows = [
                _PlayerWeek(x, y, details.players.get(code) if details.status == "valid" else None)
                for code, (x, y) in pairs.items()
            ]
            record["points"] = _points(rows, scale)
            if gw == 14:
                record["details"] = _level_details(rows, scale)
            else:
                pooled_rows.extend(rows)
        if gw == 14:
            context = record
            continue
        weekly.append(record)
    result: dict[str, Any] = {
        "contract_version": "forecast_level_forward_v1",
        "season": SEASON,
        "mode": mode,
        "points_scale": scale,
        "weeks": weekly,
        "gw14_old_version_comparison": context,
        "level_band": list(FORWARD_BAND),
        "details": _level_details(pooled_rows, scale),
        "verified_weeks": [w["gameweek"] for w in weekly if w["status"] == "valid"],
    }
    pooled = _points(pooled_rows, scale)
    if replay:
        ratios = _resampled_ratios([w["points"] for w in weekly], 4)
        q90 = float(np.quantile(np.abs(ratios - pooled["ratio"]), 0.90, method="linear"))
        width = math.ceil(q90 * 1000) / 1000
        result.update(
            headline=pooled,
            classification="historical_replay",
            historical_band={
                "groups": len(weekly),
                "ordered_draws_of_four": len(ratios),
                "absolute_deviation_q90": q90,
                "half_width_rounded_up": width,
                "derived_band": [1.0 - width, 1.0 + width],
            },
        )
    elif all(w["status"] == "valid" for w in weekly):
        ratios = _resampled_ratios([w["points"] for w in weekly], len(FORWARD_WEEKS))
        low, high = np.quantile(ratios, (0.05, 0.95), method="linear")
        result.update(
            headline={
                **pooled,
                "interval_90": [float(low), float(high)],
                "groups": 4,
                "ordered_draws": len(ratios),
            },
            classification="within_band"
            if FORWARD_BAND[0] <= pooled["ratio"] <= FORWARD_BAND[1]
            else "outside_band",
        )
    else:
        result.update(
            headline=None, classification="void_four_week_reading", valid_subset_descriptive=pooled
        )
    return result


def _forward_markdown(record: Mapping[str, Any]) -> str:
    def ratio(p: Mapping[str, Any]) -> str:
        return "unavailable" if p["ratio"] is None else f"{p['ratio']:.3f}"

    lines = ["# Forecast level forward check", ""]
    primary = record["headline"]
    if primary is None:
        lines.append("At least one served week was void. The four-week reading is unavailable.")
    else:
        lines.append(
            f"The public record contains {primary['player_weeks']:,} forecast player-weeks, "
            f"{primary['expected_points']:,.3f} expected points and {primary['scored_points']:,} "
            f"scored points. Scored divided by expected was **{ratio(primary)}**."
        )
        if "interval_90" in primary:
            low, high = primary["interval_90"]
            lines.append(
                f"The four gameweeks supply four resampling groups. The central 90% interval "
                f"was [{low:.3f}, {high:.3f}] over 256 ordered draws. The point estimate was "
                f"{'within' if record['classification'] == 'within_band' else 'outside'} "
                "the registered band [0.968, 1.032]."
            )
        else:
            lines.append(
                "The eight historical weeks supplied 4,096 ordered draws of four "
                "gameweeks for the registered level band [0.968, 1.032]."
            )
    lines.extend(
        [
            "",
            "| GW | Served version | Handoff replay | Player-weeks | Expected | Scored | Ratio |",
            "| ---: | --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for w in record["weeks"]:
        p = w.get("points")
        values = (
            f"{p['player_weeks']:,} | {p['expected_points']:,.3f} | "
            f"{p['scored_points']:,} | {ratio(p)}"
            if p
            else " | | | "
        )
        status = w["status"] if not w["reason"] else f"{w['status']} ({w['reason']})"
        lines.append(
            f"| {w['gameweek']} | {w['model_version'] or 'unknown'} | {status} | {values} |"
        )
    context = record["gw14_old_version_comparison"]
    if context and "points" in context:
        p = context["points"]
        lines.extend(
            [
                "",
                f"GW14 is reported separately. Its {p['expected_points']:,.3f} forecast points "
                f"and {p['scored_points']:,} scored points give a ratio of {ratio(p)}. "
                f"Handoff verification was {context['status']} "
                f"({context['model_version'] or 'unknown'}).",
            ]
        )
    elif context:
        lines.extend(
            [
                "",
                f"GW14 is separate. The old-version comparison is void. "
                f"The handoff named {context['model_version'] or 'an unknown version'} "
                f"({context['reason']}).",
            ]
        )
    details = record["details"]
    lines.extend(
        [
            "",
            f"Verified player-week detail covers {details['player_weeks_verified']:,} rows.",
            "",
            "| Group | Player-weeks | Expected | Scored | Ratio |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for label, p in {**details["by_position"], **details["by_prior_minutes"]}.items():
        lines.append(
            f"| {label.replace('_', ' ')} | {p['player_weeks']:,} | {p['expected_points']:,.3f} "
            f"| {p['scored_points']:,} | {ratio(p)} |"
        )
    dc = details["defensive_contribution"]
    a = details["appearance_left_alone"]
    lines.extend(
        [
            "",
            f"Defensive contribution accounted for {dc['scored_points']:,} scored points "
            f"and {dc['forecast_points']:,.3f} forecast points. The availability rule left "
            f"{a['eligible']:,} rows alone. Across {a['stated']:,} rows with a stated probability, "
            f"{a['appearances']:,} appeared and {a['expected_appearances']:,.3f} were expected. "
            f"{a['missing_probability']:,} rows had no stated probability.",
            "",
            "This reading measures the level of player forecasts.",
            "",
        ]
    )
    return "\n".join(lines)


def _parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--snapshot-root", type=Path, required=True)
    parser.add_argument("--handoff-root", type=Path, required=True)
    parser.add_argument("--forward", choices=("replay", "final"))
    parser.add_argument("--forecast-record", type=Path)
    parser.add_argument("--outcome-snapshot-id")
    parser.add_argument("--first-gameweek", type=int)
    parser.add_argument("--last-gameweek", type=int)
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--markdown-output", type=Path)
    args = parser.parse_args(argv)
    if args.forward:
        if not args.forecast_record:
            parser.error("--forward requires the local copy supplied by --forecast-record.")
        if args.forward == "final":
            args.json_output = args.json_output or FINAL_JSON
            args.markdown_output = args.markdown_output or FINAL_MARKDOWN
            if (args.json_output.resolve(), args.markdown_output.resolve()) != (
                FINAL_JSON.resolve(),
                FINAL_MARKDOWN.resolve(),
            ):
                parser.error("The final reading uses the registered JSON and Markdown paths.")
        elif not args.json_output or not args.markdown_output:
            parser.error("Historical replay requires --json-output and --markdown-output.")
        outputs = {args.json_output.resolve(), args.markdown_output.resolve()}
        protected = {
            DEFAULT_JSON_OUTPUT.resolve(),
            DEFAULT_MARKDOWN_OUTPUT.resolve(),
            args.forecast_record.resolve(),
        }
        if args.forward == "replay":
            protected.update((FINAL_JSON.resolve(), FINAL_MARKDOWN.resolve()))
        if len(outputs) != 2 or not outputs.isdisjoint(protected):
            parser.error(
                "The forward reading needs separate output paths outside the protected records."
            )
        if any(path.exists() for path in outputs):
            parser.error("A forward output already exists. The saved reading is preserved.")
        if any(
            x is not None
            for x in (args.outcome_snapshot_id, args.first_gameweek, args.last_gameweek)
        ):
            parser.error("Forward mode uses only its complete registered window.")
    else:
        if not args.outcome_snapshot_id or args.last_gameweek is None or args.forecast_record:
            parser.error(
                "The repair measurement requires --outcome-snapshot-id and --last-gameweek."
            )
        args.first_gameweek = 6 if args.first_gameweek is None else args.first_gameweek
        args.json_output = args.json_output or DEFAULT_JSON_OUTPUT
        args.markdown_output = args.markdown_output or DEFAULT_MARKDOWN_OUTPUT
    return args


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    if arguments.forward:
        raw = arguments.forecast_record.read_bytes()
        forward = measure_forward(
            json.loads(raw), arguments.forward, arguments.snapshot_root, arguments.handoff_root
        )
        forward["public_record_sha256"] = hashlib.sha256(raw).hexdigest()
        forward["repository_commit"], forward["repository_dirty"] = _git_revision()
        markdown = _forward_markdown(forward).encode("utf-8")
        if write_document_once(forward, arguments.json_output) != "written":
            raise FileExistsError("Another process already recorded this reading.")
        try:
            if write_bytes_once(markdown, arguments.markdown_output) != "written":
                raise FileExistsError("Another process already recorded this report.")
        except Exception:
            arguments.json_output.unlink()
            raise
        print(f"Wrote {arguments.json_output} and {arguments.markdown_output}.")
        return 0
    if not 2 <= arguments.first_gameweek <= arguments.last_gameweek:
        raise SystemExit("The gameweeks must be an in-season range.")
    record = measure(
        arguments.snapshot_root,
        arguments.handoff_root,
        outcome_snapshot_id=arguments.outcome_snapshot_id,
        first_gameweek=arguments.first_gameweek,
        last_gameweek=arguments.last_gameweek,
    )
    arms = record["arms"]
    assert isinstance(arms, Mapping)
    if not all(math.isfinite(float(arm["expected_points"])) for arm in arms.values()):
        raise SystemExit("An arm's total is not finite.")
    write_json(arguments.json_output, record)
    write_text(arguments.markdown_output, _markdown(record))
    print(f"Wrote {arguments.json_output} and {arguments.markdown_output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

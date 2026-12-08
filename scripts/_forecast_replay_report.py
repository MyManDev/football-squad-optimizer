"""Read the forecast candidate replay: every arm against the control, member-week by member-week.

The reading pairs each arm with the control decided at the same solver seed for the same
member and week, and redraws whole gameweeks (every pair of a drawn week together) for a
90% interval of the mean gain per decision. Arms named in ``CANDIDATES`` are read under
the three measurement seeds; the oracle arms, which read the week's own outcomes, are
read at the first seed and only say how much room one kind of perfect information leaves
this planner.

The qualification rule was fixed before any solve was read: a candidate earns a
pre-registered prospective reading only when, on the one-week plan with transfers, its
mean gain is at least 0.10 points per decision with a 90% lower endpoint above zero at
every seed, and its decisions do not depend on the seed.
"""

from __future__ import annotations

import json
import pickle
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scripts._forecast_replay_prepare import CANDIDATES, ORACLES, POSITIONS
from scripts._forecast_replay_solve import SOLVER_SEEDS
from scripts._forecast_replay_weeks import LEAGUE, REPLAY_WEEKS, SEASON
from scripts._provenance import _git_revision, write_json, write_text

KINDS = ("transfers", "fixed")
BOOTSTRAP_SEED = 20261208
BOOTSTRAP_DRAWS = 10_000
QUALIFYING_MEAN = 0.10
PROSPECTIVE_WEEKS = 10
Z_ONE_SIDED = {"alpha_0.05": 1.6448536269514722, "alpha_0.025": 1.959963984540054}
Z_POWER_80 = 0.8416212335729143
FORECAST_BANDS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, float("inf"))
MINUS = chr(0x2212)

Row = dict[str, Any]
Results = dict[tuple[int, str, int, str], dict[int, Row]]


def load(work: Path) -> tuple[dict[int, dict[str, Any]], Results]:
    weeks = {
        gameweek: pickle.loads((work / f"week-{gameweek:02d}.pkl").read_bytes())
        for gameweek in REPLAY_WEEKS
    }
    results: Results = {}
    for path in sorted((work / "results").glob("*.json")):
        document = json.loads(path.read_bytes())
        key = (document["gameweek"], document["arm"], document["seed"], document["kind"])
        results[key] = {int(row["member"]): row for row in document["rows"]}
    return weeks, results


def _decision(row: Row) -> tuple[object, ...]:
    return (
        tuple(sorted(row["xi"])),
        tuple(row["bench"]),
        row["captain"],
        row["vice"],
        tuple(row["bought"]),
        tuple(row["sold"]),
    )


def paired(results: Results, arm: str, seed: int, kind: str) -> list[Row]:
    rows = []
    for gameweek in REPLAY_WEEKS:
        candidate = results[(gameweek, arm, seed, kind)]
        control = results[(gameweek, "control", seed, kind)]
        if set(candidate) != set(control):
            raise ValueError(f"GW{gameweek}: {arm} and the control decided other members.")
        for member in sorted(control):
            a, b = candidate[member], control[member]
            rows.append(
                {
                    "gameweek": gameweek,
                    "member": member,
                    "candidate": int(a["points"]),
                    "control": int(b["points"]),
                    "squad_changed": (a["bought"], a["sold"]) != (b["bought"], b["sold"]),
                    "decision_changed": _decision(a) != _decision(b),
                    "captain_changed": a["captain"] != b["captain"],
                    "proved": bool(a["proved"] and b["proved"]),
                }
            )
    return rows


def reading(rows: Sequence[Row]) -> dict[str, Any]:
    """The paired mean gain per decision and its whole-gameweek 90% interval."""

    if len({(r["gameweek"], r["member"]) for r in rows}) != len(rows):
        raise ValueError("Duplicate member-week in a paired reading.")
    by_week: dict[int, list[int]] = defaultdict(list)
    for row in rows:
        by_week[row["gameweek"]].append(row["candidate"] - row["control"])
    weeks = [pairs for _, pairs in sorted(by_week.items())]
    totals = np.array([sum(pairs) for pairs in weeks], dtype="float64")
    counts = np.array([len(pairs) for pairs in weeks], dtype="float64")
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draw = rng.integers(0, len(weeks), size=(BOOTSTRAP_DRAWS, len(weeks)))
    means = totals[draw].sum(axis=1) / counts[draw].sum(axis=1)
    lo, hi = np.quantile(means, (0.05, 0.95))
    differences = np.array([r["candidate"] - r["control"] for r in rows])
    weekly = totals / counts
    spread = float(np.std(weekly, ddof=1)) if len(weekly) > 1 else 0.0
    error = spread / np.sqrt(PROSPECTIVE_WEEKS)
    return {
        "gameweeks": len(weeks),
        "decisions": len(rows),
        "control_points": int(sum(r["control"] for r in rows)),
        "candidate_points": int(sum(r["candidate"] for r in rows)),
        "difference": int(totals.sum()),
        "mean": float(totals.sum() / counts.sum()),
        "interval_90": [float(lo), float(hi)],
        "wins": int((differences > 0).sum()),
        "ties": int((differences == 0).sum()),
        "losses": int((differences < 0).sum()),
        "changed_squads": int(sum(r["squad_changed"] for r in rows)),
        "changed_decisions": int(sum(r["decision_changed"] for r in rows)),
        "changed_captains": int(sum(r["captain_changed"] for r in rows)),
        "unproved_pairs": int(sum(not r["proved"] for r in rows)),
        "weekly_difference": {
            str(gameweek): int(sum(pairs)) for gameweek, pairs in sorted(by_week.items())
        },
        "weekly_mean_spread": spread,
        "minimum_detectable_gain_10_weeks": {
            level: float((z + Z_POWER_80) * error) for level, z in Z_ONE_SIDED.items()
        },
    }


def seed_invariance(results: Results, arm: str, kind: str) -> dict[str, int]:
    """Member-weeks whose decision or official points differ between the seeds."""

    decisions = points = 0
    for gameweek in REPLAY_WEEKS:
        rows = [results[(gameweek, arm, seed, kind)] for seed in SOLVER_SEEDS]
        for member in rows[0]:
            decisions += len({_decision(r[member]) for r in rows}) > 1
            points += len({r[member]["points"] for r in rows}) > 1
    return {"decisions_differing": decisions, "points_differing": points}


def _qualifies(readings: Mapping[str, Mapping[str, Any]], invariance: Mapping[str, int]) -> bool:
    return invariance["decisions_differing"] == 0 and all(
        reading["mean"] >= QUALIFYING_MEAN and reading["interval_90"][0] > 0.0
        for reading in readings.values()
    )


def _frame(weeks: Mapping[int, Mapping[str, Any]], arm: str = "control") -> pd.DataFrame:
    """Every market row of every week under one arm, joined to its official outcome."""

    frames = []
    for gameweek, week in sorted(weeks.items()):
        table = week["tables"][arm].merge(
            week["outcomes"], on="player_id", how="left", validate="one_to_one"
        )
        for column in ("total_points", "minutes", "defensive_contribution"):
            table[column] = table[column].fillna(0).astype("int64")
        table = table.merge(week["players"], on="player_id", how="left", validate="one_to_one")
        table["route"] = table["route"].fillna("unprojected")
        table["gameweek"] = gameweek
        frames.append(table)
    return pd.concat(frames, ignore_index=True)


def _calibration(group: pd.DataFrame) -> dict[str, float | int]:
    forecast = float(group.expected_points.sum())
    realized = float(group.total_points.sum())
    return {
        "player_weeks": len(group),
        "forecast": round(forecast, 1),
        "realized": int(realized),
        "realized_per_forecast": round(realized / forecast, 3) if forecast else float("nan"),
    }


def diagnosis(weeks: Mapping[int, Mapping[str, Any]], results: Results) -> dict[str, Any]:
    """Where the control forecast missed on the market and on the players it chose."""

    market = _frame(weeks)
    relevant = market.loc[market.expected_points.ge(2.0)]
    by_position = {
        position: {
            "all_rows": _calibration(market.loc[market.position.eq(position)]),
            "forecast_at_least_2": _calibration(relevant.loc[relevant.position.eq(position)]),
        }
        for position in POSITIONS
    }
    bands = {}
    for lo, hi in pairwise(FORECAST_BANDS):
        group = market.loc[market.expected_points.ge(lo) & market.expected_points.lt(hi)]
        label = f"{lo:g}+" if np.isinf(hi) else f"{lo:g}-{hi:g}"
        bands[label] = _calibration(group)
    thin = market.minutes_last_5.fillna(0).eq(0)
    classes = {
        "unprojected": market.route.eq("unprojected"),
        "direct_control": market.route.eq("direct_control"),
        "component_no_recent_minutes": market.route.eq("component_model") & thin,
        "component_recent_minutes": market.route.eq("component_model") & ~thin,
    }
    history = {}
    for name, mask in classes.items():
        group = market.loc[mask]
        history[name] = {
            **_calibration(group),
            "hauls_of_10_or_more": int(group.total_points.ge(10).sum()),
        }
    removed = market.route.eq("component_model") & market.base_expected.gt(0.5)
    removed &= market.expected_points.eq(0.0)
    availability = {
        "removed_rows": int(removed.sum()),
        "removed_rows_that_played": int((removed & market.minutes.gt(0)).sum()),
        "points_of_removed_rows": int(market.loc[removed, "total_points"].sum()),
    }
    modelled = market.loc[market.route.eq("component_model")]
    defcon = {
        position: {
            "declared_term": round(float(group.defcon_term.sum()), 1),
            "awarded": int(group.defensive_contribution.sum()),
        }
        for position, group in modelled.groupby("position")
    }
    return {
        "calibration_by_position": by_position,
        "calibration_by_forecast_band": bands,
        "calibration_by_history": history,
        "availability_rule": availability,
        "defensive_contribution_by_position": defcon,
        "selection": selection(weeks, results),
    }


def selection(weeks: Mapping[int, Mapping[str, Any]], results: Results) -> dict[str, Any]:
    """Forecast against outcome for the players the control's own plans chose."""

    market = _frame(weeks).set_index(["gameweek", "player_id"])
    roles: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for gameweek in REPLAY_WEEKS:
        for row in results[(gameweek, "control", SOLVER_SEEDS[0], "transfers")].values():
            roles["bought"] += [(gameweek, p) for p in row["bought"]]
            roles["sold"] += [(gameweek, p) for p in row["sold"]]
            roles["eleven"] += [(gameweek, p) for p in row["xi"]]
            roles["captain"].append((gameweek, row["captain"]))
    summary = {}
    for role, keys in roles.items():
        group = market.loc[keys]
        summary[role] = {
            "players": len(group),
            "mean_forecast": round(float(group.expected_points.mean()), 3),
            "mean_realized": round(float(group.total_points.mean()), 3),
            "played_share": round(float(group.minutes.gt(0).mean()), 3),
        }
    return summary


def _published_check(weeks: Mapping[int, Mapping[str, Any]], results: Results) -> dict[str, int]:
    """How often the bare base, decided by today's planner, gives the published points."""

    same = compared = 0
    for gameweek, week in weeks.items():
        replayed = results[(gameweek, "pre_repair", SOLVER_SEEDS[0], "transfers")]
        for member in week["members"]:
            published = member["published_net_points"]
            if published is None:
                continue
            compared += 1
            same += replayed[member["member"]]["points"] == published
    return {"compared": compared, "equal_points": same}


def _points_table(results: Results, arms: Iterable[str]) -> dict[str, Any]:
    """Every scored decision's official points, by arm, kind and seed, members in order."""

    table: dict[str, Any] = {}
    for arm in arms:
        seeds = SOLVER_SEEDS if arm in CANDIDATES else SOLVER_SEEDS[:1]
        table[arm] = {
            kind: {
                str(seed): {
                    str(gameweek): [
                        int(row["points"])
                        for _, row in sorted(results[(gameweek, arm, seed, kind)].items())
                    ]
                    for gameweek in REPLAY_WEEKS
                }
                for seed in seeds
            }
            for kind in KINDS
        }
    return table


def build(work: Path) -> dict[str, Any]:
    weeks, results = load(work)
    arms = [*CANDIDATES, *ORACLES]
    expected = {
        (gameweek, arm, seed, kind)
        for gameweek in REPLAY_WEEKS
        for arm in arms
        for seed in (SOLVER_SEEDS if arm in CANDIDATES else SOLVER_SEEDS[:1])
        for kind in KINDS
    }
    missing = sorted(expected - set(results))
    if missing:
        raise ValueError(f"{len(missing)} solve results are missing, first {missing[0]!r}.")
    unproved = sum(not row["proved"] for rows in results.values() for row in rows.values())
    candidates: dict[str, Any] = {}
    for arm in CANDIDATES:
        if arm == "control":
            continue
        entry: dict[str, Any] = {"description": CANDIDATES[arm]}
        for kind in KINDS:
            readings = {
                str(seed): reading(paired(results, arm, seed, kind)) for seed in SOLVER_SEEDS
            }
            invariance = seed_invariance(results, arm, kind)
            entry[kind] = {
                "by_seed": readings,
                "seed_invariance": invariance,
                "qualifies": _qualifies(readings, invariance) if kind == "transfers" else None,
            }
        candidates[arm] = entry
    oracles = {
        arm: {
            "description": ORACLES[arm],
            **{kind: reading(paired(results, arm, SOLVER_SEEDS[0], kind)) for kind in KINDS},
        }
        for arm in ORACLES
    }
    control = {
        kind: {
            "points": int(
                sum(
                    row["points"]
                    for gameweek in REPLAY_WEEKS
                    for row in results[(gameweek, "control", SOLVER_SEEDS[0], kind)].values()
                )
            ),
            "seed_invariance": seed_invariance(results, "control", kind),
        }
        for kind in KINDS
    }
    revision, dirty = _git_revision()
    solved = sorted(
        json.loads(path.read_bytes())["repository_commit"] for path in work.glob("solved-at-*.json")
    )
    first = weeks[REPLAY_WEEKS[0]]
    return {
        "measurement": "forecast_candidate_replay",
        "season": SEASON,
        "league_id": LEAGUE,
        "gameweeks": list(REPLAY_WEEKS),
        "decisions_per_arm": sum(len(week["members"]) for week in weeks.values()),
        "repository_commit": revision,
        "repository_dirty": dirty,
        "solving_commits": solved,
        "solver_seeds": list(SOLVER_SEEDS),
        "bootstrap": {"draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED, "unit": "gameweek"},
        "qualification_rule": {
            "decision": "transfers",
            "minimum_mean_gain": QUALIFYING_MEAN,
            "lower_endpoint_above": 0.0,
            "every_seed": True,
            "seed_invariant_decisions": True,
        },
        "captures": {
            str(gameweek): {
                "decision": week["capture"],
                "outcome": week["outcome_capture"],
                "deadline_utc": week["deadline_utc"],
                "base_fingerprint": week["base_fingerprint"],
                "control_fingerprint": week["control_fingerprint"],
                "chances_restored": week["chances_restored"],
            }
            for gameweek, week in sorted(weeks.items())
        },
        "position_level_factors": {
            str(gameweek): week["position_level_factors"]
            for gameweek, week in sorted(weeks.items())
        },
        "unproved_solves": unproved,
        "control": control,
        "candidates": candidates,
        "oracles": oracles,
        "published_reproduction": _published_check(weeks, results),
        "diagnosis": diagnosis(weeks, results),
        "points": _points_table(results, arms),
        "first_week_defcon_component": first["defcon"],
    }


def _signed(value: float, digits: int = 3) -> str:
    return f"{value:+.{digits}f}".replace("-", MINUS)


def _interval(values: Sequence[float]) -> str:
    return f"[{_signed(values[0])}, {_signed(values[1])}]"


def markdown(record: Mapping[str, Any]) -> str:
    lines = [
        "# Forecast candidates on the settled league weeks",
        "",
        f"League {record['league_id']}, {record['season']}, GW{record['gameweeks'][0]} to "
        f"GW{record['gameweeks'][-1]}: {record['decisions_per_arm']} member-weeks per arm. "
        f"Commit `{str(record['repository_commit'])[:12]}`; the numbers are in "
        "[the JSON record](forecast_candidate_replay.json).",
        "",
        "Every arm is decided under today's recipe from the bare base retained for the week's "
        "published decision capture, for every member from the recorded starting state. The "
        "one-week plan with transfers is the decision the live card makes; the fixed fifteen "
        "keeps the recorded squad and chooses only the eleven, bench order and captains. Both "
        "are scored with the official scorer on the settled week. These weeks were already "
        "read by the regret decomposition, the eleven-loss study, the price replay and the "
        "level repair, so this record is descriptive: a ranking here is a reason to register "
        "a candidate on unplayed weeks, never evidence of its own.",
        "",
        "## Candidates against the control, one-week plan with transfers",
        "",
        "Mean gain per decision with the whole-gameweek 90% interval, by solver seed.",
        "",
        "| Arm | Seed 0 | Seed 17 | Seed 29 | Changed squads | Wins / ties / losses | Qualifies |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for arm, entry in record["candidates"].items():
        cells = [
            f"{_signed(r['mean'])} {_interval(r['interval_90'])}"
            for r in entry["transfers"]["by_seed"].values()
        ]
        first = entry["transfers"]["by_seed"][str(record["solver_seeds"][0])]
        lines.append(
            f"| {arm} | {' | '.join(cells)} | {first['changed_squads']} | "
            f"{first['wins']} / {first['ties']} / {first['losses']} | "
            f"{'yes' if entry['transfers']['qualifies'] else 'no'} |"
        )
    lines += [
        "",
        "## Candidates against the control, fixed fifteen",
        "",
        "| Arm | Seed 0 | Seed 17 | Seed 29 | Changed decisions |",
        "| --- | --- | --- | --- | --- |",
    ]
    for arm, entry in record["candidates"].items():
        cells = [
            f"{_signed(r['mean'])} {_interval(r['interval_90'])}"
            for r in entry["fixed"]["by_seed"].values()
        ]
        first = entry["fixed"]["by_seed"][str(record["solver_seeds"][0])]
        lines.append(f"| {arm} | {' | '.join(cells)} | {first['changed_decisions']} |")
    lines += [
        "",
        "## Room left by one kind of perfect information (seed 0)",
        "",
        "| Oracle | Transfers | Fixed fifteen |",
        "| --- | --- | --- |",
    ]
    for arm, entry in record["oracles"].items():
        lines.append(
            f"| {arm} | {_signed(entry['transfers']['mean'])} "
            f"{_interval(entry['transfers']['interval_90'])} | "
            f"{_signed(entry['fixed']['mean'])} {_interval(entry['fixed']['interval_90'])} |"
        )
    lines += ["", "## Arms", ""]
    for arm, entry in {**record["candidates"], **record["oracles"]}.items():
        lines.append(f"- `{arm}`: {entry['description']}")
    return "\n".join(lines) + "\n"


def report(work: Path, json_output: Path, markdown_output: Path) -> None:
    record = build(work)
    write_json(json_output, record)
    write_text(markdown_output, markdown(record))

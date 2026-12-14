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

Beside each reading the record keeps a t interval on the weekly means and a conservative
power figure. With eleven weekly clusters the percentile interval is narrower than a t
interval on the same weeks, and a spread of eleven weekly means can fall below what the
member differences inside a week allow. Neither enters the rule, which stays as fixed.
"""

from __future__ import annotations

import json
import math
import pickle
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from scripts._experiment_cli import (
    MEASUREMENT_DETERMINISTIC_TIME_LIMIT,
    MEASUREMENT_WALL_TIME_LIMIT_SECONDS,
)
from scripts._forecast_replay_markdown import markdown
from scripts._forecast_replay_prepare import CANDIDATES, ORACLES, POSITIONS
from scripts._forecast_replay_provenance import search_workers, work_provenance
from scripts._forecast_replay_solve import KINDS, SOLVER_SEEDS
from scripts._forecast_replay_weeks import LEAGUE, REPLAY_WEEKS, SEASON
from scripts._provenance import _git_revision, write_text

BOOTSTRAP_SEED = 20261208
BOOTSTRAP_DRAWS = 10_000
QUALIFYING_MEAN = 0.10
PROSPECTIVE_WEEKS = 10
Z_ONE_SIDED = {"alpha_0.05": 1.6448536269514722, "alpha_0.025": 1.959963984540054}
Z_POWER_80 = 0.8416212335729143
ALPHAS = {"alpha_0.05": 0.05, "alpha_0.025": 0.025}
POWER = 0.80
LEVEL = 0.90
FORECAST_BANDS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, float("inf"))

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
    """Each member-week's points under one arm beside the control's, at one seed.

    Both sides must hold the same members, decided at the seed asked for; a row that
    names the seed its solver ran with must name this one.
    """

    rows = []
    for gameweek in REPLAY_WEEKS:
        sides = []
        for name in (arm, "control"):
            if (gameweek, name, seed, kind) not in results:
                raise ValueError(f"GW{gameweek}: {name} has no {kind} decisions at seed {seed}.")
            sides.append(results[(gameweek, name, seed, kind)])
        candidate, control = sides
        if set(candidate) != set(control):
            raise ValueError(f"GW{gameweek}: {arm} and the control decided other members.")
        for member in sorted(control):
            a, b = candidate[member], control[member]
            if any(side.get("seed") not in (None, seed) for side in (a, b)):
                raise ValueError(f"GW{gameweek}: a {kind} decision of seed {seed} ran at another.")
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


def reading(paired_rows: Sequence[Row]) -> dict[str, Any]:
    """The paired mean gain per decision and its whole-gameweek 90% interval.

    Only pairs whose two solves both proved the objective and the tie-break are read; a
    pair with an unproved side is set aside and counted, never scored as if proved.
    """

    if len({(r["gameweek"], r["member"]) for r in paired_rows}) != len(paired_rows):
        raise ValueError("Duplicate member-week in a paired reading.")
    rows = [row for row in paired_rows if row["proved"]]
    if not rows:
        raise ValueError("A reading needs at least one proved pair.")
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
    floor = (
        float(np.std(differences, ddof=1)) / math.sqrt(len(rows) / len(weeks))
        if len(rows) > 1
        else 0.0
    )
    conservative = max(spread, floor) / math.sqrt(PROSPECTIVE_WEEKS)
    degrees = PROSPECTIVE_WEEKS - 1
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
        "unproved_pairs_set_aside": len(paired_rows) - len(rows),
        "weekly_difference": {
            str(gameweek): int(sum(pairs)) for gameweek, pairs in sorted(by_week.items())
        },
        "weekly_mean_spread": spread,
        "minimum_detectable_gain_10_weeks": {
            level: float((z + Z_POWER_80) * error) for level, z in Z_ONE_SIDED.items()
        },
        "t_interval_90": t_interval(weekly),
        "independence_floor": floor,
        "minimum_detectable_gain_10_weeks_conservative": {
            level: (t_quantile(1.0 - alpha, degrees) + t_quantile(POWER, degrees)) * conservative
            for level, alpha in ALPHAS.items()
        },
    }


def t_quantile(probability: float, degrees: int) -> float:
    """Student's t quantile; SciPy is untyped, so its calls are kept to these two helpers."""

    return float(stats.t.ppf(probability, degrees))


def t_cdf(value: float, degrees: int) -> float:
    return float(stats.t.cdf(value, degrees))


def t_interval(weekly: Sequence[float] | np.ndarray) -> list[float] | None:
    """The two-sided 90% t interval on the weekly means, or None below two weeks."""

    values = np.asarray(weekly, dtype="float64")
    if len(values) < 2:
        return None
    centre = float(values.mean())
    half = t_quantile(0.5 + LEVEL / 2, len(values) - 1) * float(np.std(values, ddof=1))
    half /= math.sqrt(len(values))
    return [centre - half, centre + half]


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
    combined: pd.DataFrame = pd.concat(frames, ignore_index=True)
    return combined


def _calibration(group: pd.DataFrame) -> dict[str, float | int | None]:
    forecast = float(group.expected_points.sum())
    realized = float(group.total_points.sum())
    return {
        "player_weeks": len(group),
        "forecast": round(forecast, 1),
        "realized": int(realized),
        "realized_per_forecast": round(realized / forecast, 3) if forecast else None,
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
    starters = modelled.loc[
        modelled.position.isin(["DEF", "MID"]) & modelled.appearance_probability.gt(0.8)
    ]
    bands_of_term = {}
    for position, group in starters.groupby("position"):
        fifth = pd.qcut(group.defcon_term.rank(method="first"), 5, labels=False)
        bands_of_term[str(position)] = [
            {
                "fifth": int(band) + 1,
                "rows": len(rows),
                "mean_declared_term": round(float(rows.defcon_term.mean()), 3),
                "mean_awarded": round(float(rows.defensive_contribution.mean()), 3),
            }
            for band, rows in group.groupby(fifth)
        ]
    return {
        "calibration_by_position": by_position,
        "calibration_by_forecast_band": bands,
        "calibration_by_history": history,
        "availability_rule": availability,
        "defensive_contribution_by_position": defcon,
        "defensive_contribution_by_term_fifth": bands_of_term,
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


PUBLISHED_COUNTS = ("compared", "equal_points", "equal_squad", "equal_captain", "published_chip")


def _published_check(
    weeks: Mapping[int, Mapping[str, Any]],
    results: Results,
    published: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> dict[str, Any]:
    """How often the bare base, decided by today's planner, gives the published suggestion.

    The pre-repair arm's plan with transfers at the first seed is set beside each published
    suggestion: its points, its fifteen and its captain. Equal points can come from other
    decisions and the counts say where the two decisions part, not why.
    """

    by_week: dict[str, dict[str, int]] = {}
    parted = dict.fromkeys(("other_squad", "same_squad_other_captain", "same_squad_and_captain"), 0)
    for gameweek, week in sorted(weeks.items()):
        replayed = results[(gameweek, "pre_repair", SOLVER_SEEDS[0], "transfers")]
        counts = dict.fromkeys(PUBLISHED_COUNTS, 0)
        for member in week["members"]:
            net = member["published_net_points"]
            if net is None:
                continue
            row = replayed[member["member"]]
            suggestion = published[str(gameweek)][str(member["member"])]
            squad = sorted(row["xi"] + row["bench"]) == suggestion["squad"]
            captain = row["captain"] == suggestion["captain"]
            counts["compared"] += 1
            counts["equal_points"] += row["points"] == net
            counts["equal_squad"] += squad
            counts["equal_captain"] += captain
            counts["published_chip"] += suggestion["chip"] is not None
            if row["points"] != net:
                if not squad:
                    parted["other_squad"] += 1
                elif not captain:
                    parted["same_squad_other_captain"] += 1
                else:
                    parted["same_squad_and_captain"] += 1
        by_week[str(gameweek)] = counts
    totals = {key: sum(counts[key] for counts in by_week.values()) for key in PUBLISHED_COUNTS}
    return {**totals, "other_points": parted, "by_gameweek": by_week}


def _capture_priced_states(results: Results) -> dict[str, int]:
    """Member-weeks planned on the capture's prices, by gameweek.

    Such a state records neither purchase prices nor a squad selling value. The label is
    read from every plan with transfers, so a state planned on two budgets is refused.
    """

    labels: dict[tuple[int, int], str] = {}
    for (gameweek, _, _, kind), rows in results.items():
        if kind != "transfers":
            continue
        for member, row in rows.items():
            if labels.setdefault((gameweek, member), row["budget"]) != row["budget"]:
                raise ValueError(f"GW{gameweek}: one member state was planned on two budgets.")
    return {
        str(gameweek): sum(
            1 for (week, _), label in labels.items() if week == gameweek and label != "recorded"
        )
        for gameweek in REPLAY_WEEKS
    }


def _points_table(results: Results, arms: Iterable[str]) -> dict[str, Any]:
    """Every scored decision's official points, compactly.

    For each arm and decision, ``weeks`` maps a gameweek to the first seed's points by
    member ordinal; ``other_seeds`` lists, for each further seed, only the member-weeks
    whose points differ from the first seed's, as ``[gameweek, member, points]``.
    """

    table: dict[str, Any] = {}
    first = SOLVER_SEEDS[0]
    for arm in arms:
        seeds = SOLVER_SEEDS[1:] if arm in CANDIDATES else ()
        table[arm] = {}
        for kind in KINDS:
            weeks = {
                str(gameweek): [
                    int(row["points"])
                    for _, row in sorted(results[(gameweek, arm, first, kind)].items())
                ]
                for gameweek in REPLAY_WEEKS
            }
            others = {
                str(seed): [
                    [gameweek, member, int(row["points"])]
                    for gameweek in REPLAY_WEEKS
                    for member, row in sorted(results[(gameweek, arm, seed, kind)].items())
                    if row["points"] != results[(gameweek, arm, first, kind)][member]["points"]
                ]
                for seed in seeds
            }
            table[arm][kind] = {"weeks": weeks, "other_seeds": others}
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
    provenance, checked = work_provenance(work, weeks)
    workers, workers_source = search_workers(results)
    unproved = sorted(
        [gameweek, arm, seed, kind, member, row["status"]]
        for (gameweek, arm, seed, kind), rows in results.items()
        for member, row in rows.items()
        if not row["proved"]
    )
    statuses: dict[str, int] = defaultdict(int)
    for rows in results.values():
        for row in rows.values():
            statuses[
                f"{row['status']}, tie-break {'proved' if row['proved'] else 'not proved'}"
            ] += 1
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
    control: dict[str, Any] = {"description": CANDIDATES["control"]}
    control |= {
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
    first = weeks[REPLAY_WEEKS[0]]
    clusters = len(REPLAY_WEEKS)
    shrink = Z_ONE_SIDED["alpha_0.05"] * math.sqrt((clusters - 1) / clusters)
    return {
        "measurement": "forecast_candidate_replay",
        "season": SEASON,
        "league_id": LEAGUE,
        "gameweeks": list(REPLAY_WEEKS),
        "decisions_per_arm": sum(len(week["members"]) for week in weeks.values()),
        "repository_commit": revision,
        "repository_dirty": dirty,
        "solving_commits": [provenance["solving_commit"]],
        "provenance": provenance,
        "solver_seeds": list(SOLVER_SEEDS),
        "bootstrap": {
            "draws": BOOTSTRAP_DRAWS,
            "seed": BOOTSTRAP_SEED,
            "unit": "gameweek",
            "percentile_half_width_over_t": shrink / t_quantile(0.5 + LEVEL / 2, clusters - 1),
            "two_sided_coverage_if_weekly_means_are_normal": 2 * t_cdf(shrink, clusters - 1) - 1,
        },
        "t_interval": {"unit": "weekly mean", "level": LEVEL, "degrees_of_freedom": clusters - 1},
        "power": {
            "weeks": PROSPECTIVE_WEEKS,
            "members_per_week": sum(len(w["members"]) for w in weeks.values()) / len(weeks),
            "power": POWER,
            "test": "one-sided z test, the weekly-mean spread seen here taken as known",
            "conservative_test": (
                f"one-sided t test with {PROSPECTIVE_WEEKS - 1} degrees of freedom, the spread "
                "no lower than the independence floor"
            ),
            "independence_floor": (
                "standard deviation of the member-week differences over the square root of "
                "the members per week"
            ),
        },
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
                "chances_restored": checked["weeks"][str(gameweek)]["chances_restored"],
            }
            for gameweek, week in sorted(weeks.items())
        },
        "position_level_factors": {
            str(gameweek): week["position_level_factors"]
            for gameweek, week in sorted(weeks.items())
        },
        "defcon_sharp_weights": {
            str(gameweek): week["defcon_sharp_weights"] for gameweek, week in sorted(weeks.items())
        },
        "solves": {
            "count": sum(len(rows) for rows in results.values()),
            "by_status": dict(sorted(statuses.items())),
            "unproved": unproved,
            "limits": {
                "deterministic_time": MEASUREMENT_DETERMINISTIC_TIME_LIMIT,
                "wall_clock_seconds": MEASUREMENT_WALL_TIME_LIMIT_SECONDS,
                "search_workers": workers,
                "search_workers_read_from": workers_source,
            },
        },
        "control": control,
        "candidates": candidates,
        "oracles": oracles,
        "published_reproduction": _published_check(weeks, results, checked["published"]),
        "states_planned_on_capture_prices": _capture_priced_states(results),
        "week_checks": checked["weeks"],
        "diagnosis": diagnosis(weeks, results),
        "points": _points_table(results, arms),
        "first_week_defcon_component": first["defcon"],
    }


def rerun_check(results: Results, earlier: Path) -> dict[str, Any]:
    """Compare every task an earlier, independent solve run also wrote, decision by decision."""

    commits = sorted(
        json.loads(path.read_bytes())["repository_commit"]
        for path in earlier.glob("solved-at-*.json")
    )
    compared = 0
    differing = []
    seen = set()
    keys = ("points", "hit", "xi", "bench", "captain", "vice", "bought", "sold", "proved")
    for path in sorted((earlier / "results").glob("*.json")):
        document = json.loads(path.read_bytes())
        key = (document["gameweek"], document["arm"], document["seed"], document["kind"])
        if key not in results:
            continue
        compared += 1
        seen.add(key)
        then = {int(row["member"]): [row[k] for k in keys] for row in document["rows"]}
        now = {member: [row[k] for k in keys] for member, row in results[key].items()}
        if then != now:
            differing.append(list(key))
    by_arm: dict[str, int] = defaultdict(int)
    missing: dict[str, int] = defaultdict(int)
    for key in results:
        by_arm[key[1]] += 1
        if key not in seen:
            missing[key[1]] += 1
    return {
        "earlier_commits": commits,
        "tasks_compared": compared,
        "tasks_differing": differing,
        "tasks_by_arm": dict(sorted(by_arm.items())),
        "tasks_not_compared_by_arm": dict(sorted(missing.items())),
    }


def report(
    work: Path, json_output: Path, markdown_output: Path, earlier: Path | None = None
) -> None:
    """Write the record, then render the page from the record as written, so the page is
    the committed JSON rendered whatever order the record was built in."""

    record = build(work)
    if earlier is not None:
        record["rerun_check"] = rerun_check(load(work)[1], earlier)
    write_record(json_output, record)
    written = json.loads(json_output.read_text(encoding="utf-8"))
    write_text(markdown_output, markdown(written))


def write_record(path: Path, record: Mapping[str, Any]) -> None:
    """The record as ``write_json`` writes one, refusing a NaN or an infinity rather than
    writing a token a strict JSON parser rejects."""

    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, indent=2, sort_keys=True, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")

"""Evaluate the preregistered paired gameweek reading for the fixed position levels."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np

SEASONS = ("2021-22", "2022-23", "2023-24", "2024-25")
POSITIONS = ("GK", "DEF", "MID", "FWD")
ARMS = ("control", "candidate")
SEEDS = (20261206, 104729, 130363)
DRAWS = 10_000
THRESHOLD = 1.5
FOLDS = {(season, gw) for season in SEASONS for gw in range(2, 39)} - {("2022-23", 7)}
Row = dict[str, Any]


def _validate(row: Row) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", row["input_sha256"]):
        raise ValueError("A fold needs its input digest.")
    if set(row["arms"]) != set(ARMS) or row["players"] < 15 or not math.isfinite(row["points"]):
        raise ValueError("Incomplete paired fold.")
    for arm in row["arms"].values():
        if arm["solver_status"] != "OPTIMAL" or arm["tie_break_completed"] is not True:
            raise ValueError("Both arms need a proved optimum and a completed tie-break.")
        if (
            not all(
                math.isfinite(arm[k])
                for k in ("score", "expected_sum", "mse", "objective", "budget")
            )
            or arm["mse"] < 0
            or arm["budget"] <= 0
        ):
            raise ValueError("Invalid fold reading.")
        squad, xi, bench = map(set, (arm["squad"], arm["xi"], arm["bench"]))
        if (
            len(arm["squad"]),
            len(squad),
            len(arm["xi"]),
            len(xi),
            len(arm["bench"]),
            len(bench),
        ) != (15, 15, 11, 11, 4, 4) or (
            xi | bench != squad
            or not {arm["captain"], arm["vice"]} <= xi
            or arm["captain"] == arm["vice"]
        ):
            raise ValueError("Incomplete scored squad.")
        if (
            set(arm["rank"]) != set(POSITIONS)
            or sum(r["n"] for r in arm["rank"].values()) != row["players"]
        ):
            raise ValueError("Missing position rank reading.")
        for reading in arm["rank"].values():
            n, corr = reading["n"], reading["r"]
            if n < 0 or (
                corr is not None and (n < 3 or not math.isfinite(corr) or abs(corr) > 1.0000000001)
            ):
                raise ValueError("Invalid position rank reading.")


def _read_arm(rows: Sequence[Row], name: str) -> Row:
    arms = [r["arms"][name] for r in rows]
    n = len(rows)
    expected = math.fsum(arm["expected_sum"] for arm in arms)
    scored = math.fsum(r["points"] for r in rows)
    ranks = {}
    for pos in POSITIONS:
        defined = [a["rank"][pos] for a in arms if a["rank"][pos]["r"] is not None]
        players = sum(r["n"] for r in defined)
        ranks[pos] = {
            "defined_weeks": len(defined),
            "paired_players": players,
            "spearman": math.fsum(r["n"] * r["r"] for r in defined) / players if players else None,
        }
    net = sum(a["score"] for a in arms)
    return {
        "squads": n,
        "net_total": net,
        "net_mean": net / n,
        "player_weeks": sum(r["players"] for r in rows),
        "player_points": scored,
        "expected_points": expected,
        "scored_per_expected": scored / expected if expected else None,
        "weekly_mean_squared_error": math.fsum(a["mse"] for a in arms) / n,
        "rank": ranks,
        "proof_budget_counts": dict(sorted(Counter(str(a["budget"]) for a in arms).items())),
    }


def _paired(rows: Sequence[Row]) -> Row:
    differences = [r["arms"]["candidate"]["score"] - r["arms"]["control"]["score"] for r in rows]
    return {
        "decisions": len(rows),
        "gain_total": sum(differences),
        "gain_mean": sum(differences) / len(rows),
        "won": sum(d > 0 for d in differences),
        "tied": differences.count(0),
        "lost": sum(d < 0 for d in differences),
    }


def _interval(strata: Sequence[np.ndarray], seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    totals = np.zeros(DRAWS)
    for values in strata:
        weeks = rng.integers(len(values), size=(DRAWS, len(values)))
        totals += values[weeks].sum(axis=1)
    means = totals / sum(len(v) for v in strata)
    low, high = np.quantile(means, [0.05, 0.95], method="linear")
    return [float(low), float(high)]


def summarize(rows: Sequence[Row]) -> Row:
    ordered = sorted(rows, key=lambda r: (r["season"], r["gameweek"]))
    keys = {(r["season"], r["gameweek"]) for r in ordered}
    if len(ordered) != len(FOLDS) or keys != FOLDS:
        raise ValueError("Expected the 147 unique registered development gameweeks.")
    for r in ordered:
        _validate(r)
    pairs = _paired(ordered)
    grouped = {s: [r for r in ordered if r["season"] == s] for s in SEASONS}
    differences = [
        np.array([r["arms"]["candidate"]["score"] - r["arms"]["control"]["score"] for r in season])
        for season in grouped.values()
    ]
    intervals = {str(seed): _interval(differences, seed) for seed in SEEDS}
    passed = pairs["gain_mean"] >= THRESHOLD and all(low > 0 for low, _ in intervals.values())
    changed: Counter[str] = Counter()
    for row in ordered:
        a, b = (row["arms"][arm] for arm in ARMS)
        changes = {
            "fifteen": set(a["squad"]) != set(b["squad"]),
            "eleven": set(a["xi"]) != set(b["xi"]),
            "eleven_order": a["xi"] != b["xi"],
            "bench_order": a["bench"] != b["bench"],
            "captain": a["captain"] != b["captain"],
            "vice": a["vice"] != b["vice"],
        }
        changed.update({k: int(v) for k, v in changes.items()})
        changed["any"] += int(any(changes.values()))
    digest = hashlib.sha256(
        "".join(f"{r['season']} {r['gameweek']} {r['input_sha256']}\n" for r in ordered).encode()
    ).hexdigest()
    return {
        "contract": "advice_position_levels_v1",
        "candidate": {"GK": 1.033, "FWD": 1.091},
        "preregistration": "https://github.com/MyManDev/football-squad-optimizer/pull/1603",
        "inputs_sha256": digest,
        "gate": {
            **pairs,
            "threshold": THRESHOLD,
            "passed": passed,
            "intervals_90": intervals,
            "draws": DRAWS,
            "seeds": list(SEEDS),
            "resampling_unit": "paired whole gameweek within season",
            "percentile_method": "linear",
        },
        "changed": dict(changed),
        "arms": {a: _read_arm(ordered, a) for a in ARMS},
        "season_gains": {
            s: {**_paired(part), "arms": {a: _read_arm(part, a) for a in ARMS}}
            for s, part in grouped.items()
        },
        "folds": ordered,
    }


def _format(value: float | None, places: int = 3) -> str:
    return "—" if value is None else f"{value:.{places}f}"


def markdown(document: Row) -> str:
    gate = document["gate"]
    verdict = "Passed" if gate["passed"] else "Failed"
    decision = (
        "The result qualifies for a separately reviewed versioned serving change."
        if gate["passed"]
        else "This closes the fixed position adjustment. The served forecast stays in place."
    )
    lines = [
        "# Position levels and squad selection",
        "",
        f"**{verdict}.** The paired change was {gate['gain_total']:+d} realized squad points "
        f"across {gate['decisions']} decisions, or {gate['gain_mean']:+.3f} per gameweek. "
        f"{decision}",
        "",
        "The registered pass requires at least +1.5 points per gameweek and a positive lower "
        "90% bound for each of three seeds. Each interval uses 10,000 resamples of paired "
        "whole gameweeks within seasons and linearly interpolated percentiles. "
        f"[Preregistration]({document['preregistration']}).",
        "",
        "| Seed | Lower 90% | Upper 90% |",
        "| ---: | ---: | ---: |",
    ]
    for seed, (low, high) in gate["intervals_90"].items():
        lines.append(f"| {seed} | {low:+.3f} | {high:+.3f} |")
    lines += [
        "",
        "## Scored squads",
        "",
        "| Season | Decisions | Control total | Candidate total | Mean paired gain |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for season, row in [
        *document["season_gains"].items(),
        ("All seasons", {**gate, "arms": document["arms"]}),
    ]:
        arms = row["arms"]
        lines.append(
            f"| {season} | {row['decisions']} | {arms['control']['net_total']} | "
            f"{arms['candidate']['net_total']} | {row['gain_mean']:+.3f} |"
        )
    c = document["changed"]
    lines += [
        "",
        f"The candidate changed the fifteen in {c['fifteen']} decisions, the eleven's "
        f"membership in {c['eleven']}, the ordered bench in {c['bench_order']}, the captain "
        f"in {c['captain']} and the vice-captain in {c['vice']}. It won {gate['won']} weeks, "
        f"tied {gate['tied']} and lost {gate['lost']}.",
        "",
        "## Player readings",
        "",
        "| Forecast | Player-weeks | Expected | Scored | Scored per expected | Weekly MSE | "
        "GK rank | DEF rank | MID rank | FWD rank |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, arm in document["arms"].items():
        ranks = " | ".join(_format(arm["rank"][pos]["spearman"]) for pos in POSITIONS)
        lines.append(
            f"| {name.title()} | {arm['player_weeks']} | {arm['expected_points']:.2f} | "
            f"{arm['player_points']:.0f} | {_format(arm['scored_per_expected'])} | "
            f"{arm['weekly_mean_squared_error']:.4f} | {ranks} |"
        )
    lines += [
        "",
        "Level divides total scored by total expected points. Squared error gives each "
        "gameweek equal weight. Rank is Spearman agreement inside each week and position, "
        "weighted by the number of paired players with a defined correlation.",
        "",
        "Both arms pass through the live projection path with the same missing historical "
        "availability observations and the original player appearance probabilities. Those "
        "probabilities are available to the bench-order rule. Both solver objectives "
        "were proved on every fold. The descriptive decomposition used the historical "
        "decision search budget and its original bench inputs, so its chosen total is a "
        "separate reading. [Decomposition](https://github.com/MyManDev/football-squad-optimizer/pull/1602).",
        "",
        "## Reproduction",
        "",
        "Run the measurement with the bounded historical archive, the frozen component handoff "
        "directory and a local working directory.",
        "",
        "```shell",
        "python -m scripts.measure_advice_position_levels --data <data-root> "
        "--handoff <handoff-dir> --work <work-dir>",
        "```",
        "",
        f"The combined fold input digest is `{document['inputs_sha256']}`. "
        "The companion JSON contains each input digest, both proved decisions, their scoring "
        "and their search budgets.",
        "",
    ]
    return "\n".join(lines)

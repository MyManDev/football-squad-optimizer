"""Aggregate fixed-fifteen lineup regret by whole gameweek and capture."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from math import fsum
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from squadopt.prediction.availability import STATUS_AVAILABLE, STATUS_DOUBTFUL, UNAVAILABLE_STATUSES

SIDES = ("advice", "member", "development")
LABELS = {"advice": "Advice", "member": "Members", "development": "Development"}
PARTS = ("bench_order", "zero_minute_starter", "played_starter")
SEED = 20261206
DRAWS = 10_000
Row = dict[str, Any]


def totals(rows: Sequence[Row]) -> Row:
    return {
        "decisions": len(rows),
        **{k: sum(r[k] for r in rows) for k in ("observed", "eleven_only", "loss", *PARTS)},
        "zero_minute_starters": sum(len(r["zero_minute_starters"]) for r in rows),
        "zero_minute_replacements_gain": sum(r["zero_minute_replacements_gain"] for r in rows),
        "bench_order_overlap": sum(r["bench_order_overlap"] for r in rows),
        "single_played_swaps": sum(
            r["played_stage_change"]["direct_played_swap"] is not None for r in rows
        ),
        "playing_stage_gains": sum(r["played_starter"] > 0 for r in rows),
    }


def flag(obs: Row) -> str:
    status, chance = obs["status"], obs["chance_of_playing"]
    if (chance is not None and chance < 100) or status in (STATUS_DOUBTFUL, *UNAVAILABLE_STATUSES):
        return "flagged"
    if status == STATUS_AVAILABLE or chance == 100:
        return "unflagged"
    return "unknown"


def live_flags(rows: list[Row]) -> Row:
    buckets: dict[str, list[Row]] = defaultdict(list)
    flags: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        classes = {flag(a) for a in r["absences"]}
        label = next(iter(classes)) if len(classes) == 1 else "mixed" if classes else "none"
        buckets[label].append(r)
        for observation in r["absences"]:
            flags[flag(observation)].append(observation)
    summary = {}
    for label, absences in sorted(flags.items()):
        chances = [
            a["appearance_probability"] for a in absences if a["appearance_probability"] is not None
        ]
        summary[label] = {
            "zero_minute_starters": len(absences),
            "known_forecast_probabilities": len(chances),
            "mean_forecast_probability": fsum(chances) / len(chances) if chances else None,
        }
    return {
        "by_absence": summary,
        "by_decision": {k: totals(v) for k, v in sorted(buckets.items())},
    }


def paired_week_interval(differences: Sequence[int]) -> list[float]:
    if not differences:
        raise ValueError("At least one paired gameweek is required.")
    values = np.array(differences)
    picks = np.random.default_rng(SEED).integers(len(values), size=(DRAWS, len(values)))
    interval = np.quantile(values[picks].sum(axis=1), [0.05, 0.95], method="linear")
    return [float(bound) for bound in interval]


def summarize(rows: list[Row]) -> Row:
    sides = {side: [r for r in rows if r["side"] == side] for side in SIDES}
    weeks = []
    for gw in range(4, 14):
        players = {
            s: {r["member"]: r for r in sides[s] if r["gameweek"] == gw}
            for s in ("advice", "member")
        }
        if set(players["advice"]) != set(range(1, 16)) or set(players["advice"]) != set(
            players["member"]
        ):
            raise ValueError("Expected fifteen paired members in each live gameweek.")
        live = [r for pair in players.values() for r in pair.values()]
        clocks = {
            (r["captured_at_utc"], r["deadline_utc"], r["hours_before_deadline"]) for r in live
        }
        if len(clocks) != 1:
            raise ValueError("Unexpected spread in capture times. Report each captured decision.")
        captured, deadline, hours = clocks.pop()
        week = {
            "gameweek": gw,
            "captured_at_utc": captured,
            "deadline_utc": deadline,
            "hours_before_deadline": hours,
            **{s: totals(list(p.values())) for s, p in players.items()},
        }
        week["paired_net"] = sum(
            players["advice"][i]["observed"] - players["member"][i]["observed"]
            for i in players["advice"]
        )
        weeks.append(week)
    hours = [w["hours_before_deadline"] for w in weeks]
    timing = {}
    for key in ("loss", *PARTS):
        estimates = {}
        for side in ("advice", "member", "advice_minus_member"):
            values = [
                (
                    w[side][key]
                    if side != "advice_minus_member"
                    else w["advice"][key] - w["member"][key]
                )
                for w in weeks
            ]
            estimates[side] = (
                float(spearmanr(hours, values).statistic)
                if len(set(hours)) > 1 and len(set(values)) > 1
                else None
            )
        timing[key] = estimates
    diffs = {
        "net": [w["paired_net"] for w in weeks],
        **{k: [w["advice"][k] - w["member"][k] for w in weeks] for k in ("loss", *PARTS)},
    }
    development = sides["development"]
    seasons = {
        s: totals([r for r in development if r["season"] == s])
        for s in sorted({r["season"] for r in development})
    }
    return {
        "contract": "advice_eleven_loss_v1",
        "populations": {s: totals(part) for s, part in sides.items()},
        "live_weeks": weeks,
        "development_seasons": seasons,
        "availability": {s: live_flags(sides[s]) for s in ("advice", "member")},
        "capture_hours_spearman": timing,
        "paired": {
            k: {
                "total": sum(d),
                "per_member_week": sum(d) / 150,
                "interval_90_total": paired_week_interval(d),
            }
            for k, d in diffs.items()
        },
        "bootstrap": {
            "unit": "whole gameweek, keeping both sides of every member pair",
            "seed": SEED,
            "draws": DRAWS,
        },
        "decisions": rows,
    }


def markdown(doc: Row) -> str:
    def fmt(n: float | None) -> str:
        return "n/a" if n is None else f"{n:.3f}"

    def intervals(pair: Row) -> str:
        lo, hi = pair["interval_90_total"]
        return f"[{lo:+,.1f}, {hi:+,.1f}]"

    paired = doc["paired"]
    lines = [
        "# Where the fixed fifteen lose points",
        "",
        f"Across GW4-13 in league 352490, the advice left {doc['populations']['advice']['loss']} "
        "points in its eleven and bench and the members left "
        f"{doc['populations']['member']['loss']}. "
        f"The paired difference was {paired['loss']['total']:+} points, or "
        f"{paired['loss']['per_member_week']:+.3f} per member-week (90% total interval "
        f"{intervals(paired['loss'])}).",
        "",
        "| Population | Decisions | Observed net | Best net | Bench order | Zero-minute "
        "starters | Playing starters | Total loss | Captured status/chance |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for s, t in doc["populations"].items():
        flags = "Available" if s != "development" else "Unavailable on archive folds"
        lines.append(
            f"| {LABELS[s]} | {t['decisions']} | {t['observed']:,} | {t['eleven_only']:,} | "
            f"{t['bench_order']} | {t['zero_minute_starter']} | {t['played_starter']} | "
            f"{t['loss']} | {flags} |"
        )
    lines.extend(
        [
            "",
            "The comparison holds the fifteen, captain, vice, hit and chip fixed. First it "
            "chooses the best bench order for the original eleven. Next it can replace "
            "zero-minute starters while retaining every starter who played minutes. Finally it "
            "can replace starters who played. Each increment is the extra net score at that "
            "step. The ordering assigns overlaps to the first change that realizes them. Zero "
            "minutes can still count as participation for an automatic substitution when the "
            "player received a card. The official scorer verifies the maximizing lineup at "
            "every step.",
            "",
            "As a separate check, each original zero-minute starter can instead exchange "
            "places with a reserve, with all other reserves keeping their original slots. "
            "The table shows the gain from this change alone and the points it shares with "
            "bench reordering. Counting both gains in full would count that overlap twice.",
            "",
            "| Population | Fixed-order absence swap gain | Overlap with bench order | "
            "Decisions gaining from playing-starter choices | Of which a single scoring swap |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for s, t in doc["populations"].items():
        lines.append(
            f"| {LABELS[s]} | {t['zero_minute_replacements_gain']} | {t['bench_order_overlap']} | "
            f"{t['playing_stage_gains']} | {t['single_played_swaps']} |"
        )
    lines.extend(
        [
            "",
            f"Of the paired {paired['loss']['total']:+} excess loss, "
            f"{paired['played_starter']['total']:+} points came from choices among players "
            f"who played and {paired['bench_order']['total']:+} from bench order. Some gains "
            "require several scoring slots to change together. Every changed slot and its "
            "points are in the decision record.",
            "",
            "## Live capture times and losses",
            "",
            "Each loss cell gives bench order, zero-minute starters and playing starters, in "
            "that order. Each week includes the same fifteen members on both sides.",
            "",
            "| GW | Capture UTC | Deadline UTC | Hours before deadline | Advice losses | "
            "Member losses | Advice minus member net |",
            "| ---: | --- | --- | ---: | --- | --- | ---: |",
        ]
    )
    for w in doc["live_weeks"]:
        parts = [" / ".join(str(w[s][k]) for k in PARTS) for s in ("advice", "member")]
        lines.append(
            f"| {w['gameweek']} | {w['captured_at_utc']} | {w['deadline_utc']} | "
            f"{w['hours_before_deadline']:.2f} | {parts[0]} | {parts[1]} | {w['paired_net']:+} |"
        )
    net = paired["net"]
    lines.extend(
        [
            "",
            f"The suggested plans led members by {net['total']:+} net points "
            f"({net['per_member_week']:+.3f} per member-week). The paired 90% interval for the "
            f"total is {intervals(net)}. The {DRAWS:,} draws resample ten whole weeks with "
            "replacement, carrying every member and both scores together. The resampling seed "
            f"is {SEED}.",
            "",
            "Rank correlations use ten weekly observations. The table reports the relation "
            "between hours before deadline and each loss.",
            "",
            "| Loss | Advice | Members | Paired difference |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    names = {
        "loss": "Total",
        "bench_order": "Bench order",
        "zero_minute_starter": "Zero-minute starters",
        "played_starter": "Playing starters",
    }
    for k in ("loss", *PARTS):
        c = doc["capture_hours_spearman"][k]
        lines.append(
            f"| {names[k]} | {fmt(c['advice'])} | {fmt(c['member'])} | "
            f"{fmt(c['advice_minus_member'])} |"
        )
    lines.extend(
        [
            "",
            "The paired playing-starter loss has little rank association with capture age "
            "over these ten weeks. The largest excess occurs in the week with the shortest "
            "lead time. The observed difference points to the ordering of players who played. "
            "These ten observations give limited information about the effect of moving a capture.",
            "",
            "## Availability of zero-minute starters",
            "",
            "A captured flag is a doubtful or unavailable status, or a recorded chance below "
            "full. Blank chance with available status counts as unflagged. A missing status "
            "and chance remains unknown. Each observation is one starter on one side of a "
            "member-week, so a player selected by several members appears several times.",
            "",
            "| Side | Capture | Zero-minute starters | Known raw forecast probabilities | Mean "
            "raw probability |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
    )
    for s, data in doc["availability"].items():
        for k, g in data["by_absence"].items():
            lines.append(
                f"| {LABELS[s]} | {k} | {g['zero_minute_starters']} | "
                f"{g['known_forecast_probabilities']} | {fmt(g['mean_forecast_probability'])} |"
            )
    lines.extend(
        [
            "",
            "Grouping whole decisions keeps interacting absences together. Mixed means that "
            "the same eleven contained more than one class of zero-minute starter.",
            "",
            "| Side | Zero-minute starter flags | Decisions | Fixed-order absence swap gain | "
            "Extra gain after bench reordering |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
    )
    for s, data in doc["availability"].items():
        for k, g in data["by_decision"].items():
            lines.append(
                f"| {LABELS[s]} | {k} | {g['decisions']} | {g['zero_minute_replacements_gain']} "
                f"| {g['zero_minute_starter']} |"
            )
    lines.extend(
        [
            "",
            "## Development folds",
            "",
            "| Season | Decisions | Bench order | Zero-minute starters | Playing starters | "
            "Total loss | Status/chance |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for s, g in doc["development_seasons"].items():
        lines.append(
            f"| {s} | {g['decisions']} | {g['bench_order']} | {g['zero_minute_starter']} | "
            f"{g['played_starter']} | {g['loss']} | Unavailable |"
        )
    lines.extend(
        [
            "",
            "The [decision record](advice_eleven_loss.json) contains the ordered plans, "
            "substitutions, raw capture status and chance, raw forecast appearance probability "
            "and its served value for every live zero-minute starter. It also includes every "
            "fixed-squad optimum and weekly pair. The original decisions and their independent "
            "lineup optimum were cross-checked with [the "
            "decomposition](advice_regret_decomposition.md).",
            "",
            "## Reproduction",
            "",
            "```sh",
            "python -m scripts.measure_advice_eleven_loss --data DATA --tree GW14_LEAGUE_TREE "
            "--handoff FROZEN_HANDOFF --development PREPARED_FOLDS --workers 4",
            "```",
            "",
            "The four explicitly named development seasons can be prepared from the pinned "
            "handoff. The ordered development choices in the record are digest-checked when "
            "replayed. With the original archived plans available, pass their directory via "
            "`--plans`.",
            "",
        ]
    )
    return "\n".join(lines)

"""Measure advice regret on league 352490 and the four development seasons.

python -m scripts.measure_advice_regret_decomposition --data /path/to/data \
    --handoff /path/to/phase_c_component_oof_v1 --work /path/to/scratch

The independent preparation, per-season and per-live-week stages can also be run as
scripts._advice_regret_folds, scripts._advice_regret_development and
scripts._advice_regret_live. --report-only assembles completed stage outputs.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scripts import _advice_regret_development as development
from scripts import _advice_regret_folds as folds
from scripts import _advice_regret_live as live
from scripts._provenance import REPOSITORY_ROOT, _git_revision

COLUMNS = (
    "chosen",
    "hindsight",
    "gap",
    "transfers",
    "eleven",
    "captain",
    "transfers_only",
    "eleven_only",
    "captain_only",
    "eleven_and_captain",
    "transfers_only_gain",
    "eleven_only_gain",
    "captain_only_gain",
)
SIDES = ("development", "advice", "member")
NAMES = {
    "development": "Development decisions",
    "advice": "League advice",
    "member": "Members' own decisions",
}
DRAWS = 10_000
SEED = 20261206


def save(path: Path, document: object) -> None:
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["transfers"] + row["eleven"] + row["captain"] != row["gap"]:
            raise ValueError("The additive parts do not reconcile.")
        grouped[(row["season"], row["gameweek"])].append(
            {
                **row,
                **{
                    f"{arm}_gain": row[arm] - row["chosen"]
                    for arm in ("transfers_only", "eleven_only", "captain_only")
                },
            }
        )
    weeks = [
        {
            "season": season,
            "gameweek": gw,
            "decisions": len(items),
            **{k: sum(item[k] for item in items) for k in COLUMNS},
        }
        for (season, gw), items in sorted(grouped.items())
    ]
    # Keep all members together, stratify by season and keep the pairing across readings.
    rng = np.random.default_rng(SEED)
    draws = np.zeros((DRAWS, len(COLUMNS)))
    for season in sorted({item["season"] for item in weeks}):
        values = np.array(
            [[item[k] for k in COLUMNS] for item in weeks if item["season"] == season]
        )
        indices = rng.integers(0, len(values), size=(DRAWS, len(values)))
        draws += values[indices].sum(axis=1)
    interval = np.quantile(draws, [0.05, 0.95], axis=0)
    return {
        "decisions": len(rows),
        "gameweeks": len(weeks),
        "total": {k: sum(w[k] for w in weeks) for k in COLUMNS},
        "interval_90_total": {
            k: [round(float(x), 2) for x in interval[:, i]] for i, k in enumerate(COLUMNS)
        },
        "weeks": weeks,
    }


def rebuild(data: Path, work: Path, gw: int) -> None:
    """Use the historical planner whose policy and decision were recorded together."""
    handoff = json.loads((data / "handoffs" / f"2026-27-gw{gw:02d}.json").read_bytes())
    snap = handoff["source_snapshot_id"]
    records = data / "member_baselines" / "2026-27" / f"gw{gw:02d}"
    league = json.loads(
        (data / "snapshots" / snap / "payloads" / "league-352490-standings.json").read_bytes()
    )
    entry = league["standings"]["results"][0]["entry"]
    baseline = json.loads((records / f"entry-{entry}" / snap / "advice.json").read_bytes())
    revision = baseline["provenance"]["repository_commit"]
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("Expected a pinned repository revision.")
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        archive = Path(tmp) / "source.zip"
        subprocess.run(
            ["git", "archive", "--format=zip", f"--output={archive}", revision, "src"],
            check=True,
            cwd=REPOSITORY_ROOT,
        )
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("_advice_regret_replay.py")),
                "--data",
                str(data),
                "--week",
                str(gw),
                "--revision",
                revision,
                "--output",
                str(work / f"replay-{gw}.json"),
            ],
            check=True,
            env={**os.environ, "PYTHONPATH": str(Path(tmp) / "src")},
        )


def report(work: Path) -> dict[str, Any]:
    rows = []
    for season in folds.SEASONS:
        batch = json.loads((work / f"{season}.json").read_bytes())
        if any(r["season"] != season or r["side"] != "development" for r in batch):
            raise ValueError("Wrong development population.")
        rows.extend(batch)
    for gw in range(4, 14):
        batch = json.loads((work / f"live-{gw}.json").read_bytes())
        if any(r["season"] != live.SEASON or r["gameweek"] != gw for r in batch):
            raise ValueError("Wrong live population.")
        rows.extend(batch)
    if len({(r["side"], r["season"], r["gameweek"], r.get("member")) for r in rows}) != len(rows):
        raise ValueError("Duplicate decision.")
    if Counter(r["side"] for r in rows) != {"development": 147, "advice": 150, "member": 150}:
        raise ValueError("Expected 147 frozen folds and both sides of 150 league decisions.")
    replays = [json.loads((work / f"replay-{w}.json").read_bytes()) for w in range(10, 14)]
    if any(r["rebuilt"] != 15 or r["identical_scoring_plans"] != 15 for r in replays):
        raise ValueError("Historical baseline replay differs from the retained record.")
    earlier = json.loads((REPOSITORY_ROOT / "docs/phase_c_component_evaluation.json").read_bytes())
    archived_scores = {
        r["fold_id"]: r["component_realized_score"] for r in earlier["decision_comparison"]["folds"]
    }
    development_rows = [r for r in rows if r["side"] == "development"]
    comparison = {
        "identical_scores": sum(
            r["chosen"] == archived_scores[f"{r['season']}-gw{r['gameweek']:02d}"]
            for r in development_rows
        ),
        "score_differences": {
            f"{r['season']}-gw{r['gameweek']:02d}": r["chosen"]
            - archived_scores[f"{r['season']}-gw{r['gameweek']:02d}"]
            for r in development_rows
            if r["chosen"] != archived_scores[f"{r['season']}-gw{r['gameweek']:02d}"]
        },
    }
    member_rows = [r for r in rows if r["side"] == "member"]
    affordability = {
        "outside_budget": sum(not r["affordable_at_decision_prices"] for r in member_rows),
        "different_hit": sum(
            r["recorded_hit"] != r["hit_from_starting_state"] for r in member_rows
        ),
        "outside_club_quota": sum(not r["fits_club_quota"] for r in member_rows),
    }
    return {
        "member_feasibility_at_capture": affordability,
        "prior_development_score_crosscheck": comparison,
        "forecast_solver_statuses": dict(
            Counter(r["forecast_solver_status"] for r in rows if r["side"] == "development")
        ),
        "contract": "advice_regret_decomposition_v1",
        "development_seasons": list(folds.SEASONS),
        "live_season": live.SEASON,
        "league": live.LEAGUE,
        "outcome_snapshot": live.OUTCOME,
        "resampling": {
            "unit": "whole gameweek within season",
            "draws": DRAWS,
            "seed": SEED,
            "interval": 0.90,
        },
        "historical_replays": replays,
        "source_handoff": json.loads(
            (REPOSITORY_ROOT / "docs/phase_c_component_evaluation.json").read_bytes()
        )["source"]["table_sha256"],
        "populations": {side: aggregate([r for r in rows if r["side"] == side]) for side in SIDES},
        "decisions": rows,
    }


def markdown(doc: dict[str, Any]) -> str:
    advice = doc["populations"]["advice"]
    totals = advice["total"]
    members = doc["populations"]["member"]["total"]["chosen"]
    count = advice["decisions"]
    difference = totals["chosen"] - members
    lines = [
        "# Where the advice loses points",
        "",
        f"Squad selection accounted for {totals['transfers']:,} of the {totals['gap']:,} "
        f"hindsight points in the league advice. Across {count:,} member-weeks, "
        f"the advice scored {totals['chosen']:,} net points and members scored {members:,}. "
        f"The difference was {difference:+,} points, or {difference / count:+.2f} per decision.",
        "",
        "| Population | Decisions | Chosen net | Exact hindsight net | Gap | "
        "Transfers / squad selection | Eleven and bench | Captain |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for side in SIDES:
        group = doc["populations"][side]
        totals = group["total"]
        lines.append(
            f"| {NAMES[side]} | {group['decisions']} | "
            + " | ".join(f"{totals[k]:,}" for k in COLUMNS[:6])
            + " |"
        )
    lines += [
        "",
        "## Reading the split",
        "",
        "The additive split first changes the captain and vice among the observed "
        "eleven, then gives the same fifteen their best legal eleven, bench and "
        "captain, then opens the transfer market. Each column adds the points gained "
        "at that step. The order allocates interactions. The transfer column "
        "therefore includes the value of giving an incoming player a starting slot or "
        "the armband.",
        "",
        "The independent interventions below use net points on the original decision. "
        "Captain alone changes the armbands. Eleven alone changes starters and bench "
        "order while keeping the original captain and vice in the eleven. Transfers "
        "alone maximizes legal net points under the original formation, starting slots, bench "
        "order and armband roles. Retained players keep their roles and recruits replace "
        "outgoing players of the same position. Each restricted optimum is verified against "
        "the official scorer. The independent gains can overlap.",
        "",
        "The oracle uses each week's full eligible pool, the fifteen squad places, a "
        "legal eleven, at most three per club, the original budget, sale prices and "
        "free transfers. It holds each side's observed chip fixed. The objective is "
        "realized net points at the game's four-point hit. The recorded forecast plan "
        "already embodies its planner's caution margin. At equal integer objectives "
        "the oracle first maximizes retention of the observed fifteen. A zero-gap "
        "integer solve gives an upper bound on any legal final eleven. Each accepted "
        "oracle lineup also attains that bound under the repository's official "
        "autosub and captain scorer. The lineup-only search enumerates valid "
        "selections and bench orders. Within the eleven, outfielders retain their relative "
        "order from the original fifteen.",
        "",
        "The development folds are independent opening-budget squads with 1,000 "
        "tenths to spend, with no inherited players or transfer charges. Their "
        "transfer column measures squad selection. They use the digest-pinned "
        "component handoff and its direct-control fallback fitted on the four allowed "
        "seasons. Each chosen squad uses the historical decision solver "
        "configuration. Live plans come from capture-matched one-week advice or the "
        "tracked baseline. GW4 uses the actual uplifted handoff named in the record. "
        "For GW10-13 the historical code and captured inputs reproduce all 60 stored "
        "scoring decisions. Realized scores on both sides are checked against all 150 "
        "published comparisons. The settled picks are reversed through the game's "
        "recorded automatic substitutions before measuring a member's alternatives.",
        "",
        f"Development reproduces {doc['prior_development_score_crosscheck']['identical_scores']} "
        "of the previously published realized scores. This run fits the direct-control fallback "
        "only on the four named seasons, includes card participation and uses the current solver "
        "with the historical work budget. The JSON identifies each changed fold. Forecast-plan "
        "solver statuses are distinct from the proven hindsight optima.",
        "",
        "## Whole-gameweek intervals",
        "",
        "Each interval is for the population total. The 10,000 paired draws resample "
        "entire gameweeks within each season, keeping all league members together. "
        "Dividing by the decision count gives the interval in points per decision.",
        "",
        "| Population | Gap | Transfers / squad selection | Eleven and bench | Captain |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for side in SIDES:
        intervals = doc["populations"][side]["interval_90_total"]
        lines.append(
            "| "
            + NAMES[side]
            + " | "
            + " | ".join(
                f"[{intervals[k][0]:,.1f}, {intervals[k][1]:,.1f}]"
                for k in ("gap", "transfers", "eleven", "captain")
            )
            + " |"
        )
    lines += [
        "",
        "## One decision at a time",
        "",
        "Additional realized points against the observed plan, with 90% intervals for the total.",
        "",
        "| Population | Transfers alone | Eleven and bench alone | Captain alone |",
        "| --- | ---: | ---: | ---: |",
    ]
    for side in SIDES:
        group = doc["populations"][side]
        cells = []
        for arm in ("transfers_only_gain", "eleven_only_gain", "captain_only_gain"):
            lo, hi = group["interval_90_total"][arm]
            cells.append(f"{group['total'][arm]:,} [{lo:,.1f}, {hi:,.1f}]")
        lines.append("| " + NAMES[side] + " | " + " | ".join(cells) + " |")
    finance = doc["member_feasibility_at_capture"]
    lines += [
        "",
        f"At the captured decision prices, {finance['outside_budget']} observed member squads "
        f"cost more than the available budget. The recorded transfer charge differs from the "
        f"capture-implied charge in {finance['different_hit']} of 150 cases. Each member's "
        "chosen column uses the game's actual points and charge. Every counterfactual transfer "
        "uses the original capture's prices, bank and free transfers.",
        "",
    ]
    for side in SIDES:
        group = doc["populations"][side]
        lines += [
            "",
            f"## {NAMES[side]} by gameweek",
            "",
            "| Season / GW | Chosen | Hindsight | Gap | Transfers | Eleven | Captain | "
            "Transfers alone, net | Eleven alone, net | Captain alone, net |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for week in [
            *group["weeks"],
            {"season": "Total", "gameweek": "", "decisions": group["decisions"], **group["total"]},
        ]:
            lines.append(
                f"| {week['season']} {week['gameweek']} | "
                + " | ".join(str(week[k]) for k in COLUMNS[:9])
                + " |"
            )
    lines += [
        "",
        "[Decision rows, whole-week draws and historical replay "
        "checks](advice_regret_decomposition.json).",
        "",
    ]
    lines += [
        "## Reproduction",
        "",
        "Run from the research checkout. Use the original four-season handoff directory, "
        "the local season data root and the GW14 league tree. The command verifies the "
        "published advice hash, the played score and the historical baseline replay before "
        "writing this record.",
        "",
        "```sh",
        "python -m scripts.measure_advice_regret_decomposition \\",
        "  --data /path/to/data --handoff /path/to/frozen-handoff \\",
        "  --work /path/to/scratch --tree /path/to/data/leagues/352490",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument(
        "--tree", type=Path, default=REPOSITORY_ROOT / "web/public/data/leagues/352490"
    )
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    data = args.data.resolve()
    if not args.report_only:
        inputs = work / "development"
        folds.prepare(data / "raw/vaastav-fpl", args.handoff, inputs)
        for season in folds.SEASONS:
            development.run(inputs, season, work / f"{season}.json")
        for gw in range(4, 14):
            save(work / f"live-{gw}.json", live.run(data, args.tree, gw))
        for gw in range(10, 14):
            rebuild(data, work, gw)
    document = report(work)
    document["repository_commit"], document["repository_dirty"] = _git_revision()
    out = REPOSITORY_ROOT / "docs/research/advice_regret_decomposition"
    save(out.with_suffix(".json"), document)
    out.with_suffix(".md").write_text(markdown(document), encoding="utf-8")


if __name__ == "__main__":
    main()

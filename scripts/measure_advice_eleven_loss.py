"""Measure the fixed-armband eleven and bench loss on the frozen decisions in PR 1602.

Run from the repository root with python -m scripts.measure_advice_eleven_loss --help.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from scripts._advice_eleven_development import development_decision, verify_development_plans
from scripts._advice_eleven_live import live_decisions
from scripts._advice_eleven_report import markdown, summarize
from scripts._advice_eleven_split import split
from scripts._advice_regret import Plan
from scripts._advice_regret_folds import prepare
from scripts._provenance import REPOSITORY_ROOT, _git_revision, write_json, write_text

REFERENCE_DIGEST = "68666ce584ac18d2486ba0e1e8b6c8f28167592bd6675fbafed4ab31b2a5e009"
RESEARCH = REPOSITORY_ROOT / "docs/research"
RECORD = RESEARCH / "advice_eleven_loss.json"
Row = dict[str, Any]


def development_row(
    case: tuple[str, int, Mapping[str, Any] | None], *, directory: Path, plans: Path | None
) -> tuple[Row, Plan]:
    season, gw, observed = case
    week, plan = development_decision(directory, plans, season, gw, observed=observed)
    return {
        "side": "development",
        "season": season,
        "gameweek": gw,
        **split(week, plan, hit=plan.hit),
    }, plan


def live_rows(gw: int, *, data: Path, tree: Path) -> list[Row]:
    rows = []
    for decision in live_decisions(data, tree, gw):
        delay = (
            datetime.fromisoformat(decision.deadline_utc.replace("Z", "+00:00"))
            - datetime.fromisoformat(decision.captured_at_utc.replace("Z", "+00:00"))
        ).total_seconds() / 3600
        if delay < 0:
            raise ValueError("Advice capture is after the deadline.")
        losses = split(decision.week, decision.plan, hit=decision.plan.hit)
        absences = [
            {"player_id": p, **decision.observations[p]}
            for p in decision.plan.xi
            if decision.week.minutes[p] == 0
        ]
        if set(losses["zero_minute_starters"]) != {a["player_id"] for a in absences}:
            raise ValueError("Missing decision-time observation for a zero-minute starter.")
        rows.append(
            {
                "side": decision.side,
                "season": "2026-27",
                "gameweek": gw,
                "member": decision.member,
                "captured_at_utc": decision.captured_at_utc,
                "deadline_utc": decision.deadline_utc,
                "hours_before_deadline": delay,
                "absences": absences,
                **losses,
            }
        )
    return rows


def decision_key(row: Row) -> tuple[str, str, int, int | None]:
    return row["side"], row["season"], row["gameweek"], row.get("member")


def check_reference(rows: list[Row], reference: list[Row]) -> None:
    expected = {decision_key(r): (r["chosen"], r["eleven_only"]) for r in reference}
    seen = {decision_key(r): (r["observed"], r["eleven_only"]) for r in rows}
    if len(rows) != 447 or len(seen) != len(rows) or seen != expected:
        raise ValueError(
            "The observed score and fixed-armband optimum must match all 447 decisions."
        )
    for r in rows:
        gains = [r[k] for k in ("bench_order", "zero_minute_starter", "played_starter")]
        if min(gains) < 0 or sum(gains) != r["eleven_only"] - r["observed"]:
            raise ValueError("The three fixed-squad increments must reconcile.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument(
        "--handoff", type=Path, help="Prepare the four development seasons if needed."
    )
    parser.add_argument("--plans", type=Path, help="Original archived development decisions.")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    reference_file = RESEARCH / "advice_regret_decomposition.json"
    contents = reference_file.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(contents).hexdigest() != REFERENCE_DIGEST:
        raise ValueError("Expected the complete PR 1602 decision record.")
    reference = json.loads(contents)["decisions"]
    if not args.development.is_dir():
        if args.handoff is None:
            parser.error("Preparing development data requires --handoff.")
        prepare(args.data / "raw/vaastav-fpl", args.handoff, args.development)
    frozen = {}
    if args.plans is None and RECORD.is_file():
        old = json.loads(RECORD.read_bytes())
        frozen = {
            (r["season"], r["gameweek"]): r["witnesses"]["observed"]
            for r in old["decisions"]
            if r["side"] == "development"
        }
    cases = [
        (r["season"], r["gameweek"], frozen.get((r["season"], r["gameweek"])))
        for r in reference
        if r["side"] == "development"
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        development = list(
            pool.map(partial(development_row, directory=args.development, plans=args.plans), cases)
        )
        verify_development_plans({(r["season"], r["gameweek"]): p for r, p in development})
        rows = [r for r, _ in development]
        for batch in pool.map(partial(live_rows, data=args.data, tree=args.tree), range(4, 14)):
            rows.extend(batch)
    check_reference(rows, reference)
    document = summarize(rows)
    document["repository_commit"], document["repository_dirty"] = _git_revision()
    document["reference_sha256_lf"] = REFERENCE_DIGEST
    write_json(RECORD, document)
    write_text(RECORD.with_suffix(".md"), markdown(document))


if __name__ == "__main__":
    main()

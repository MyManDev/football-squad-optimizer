"""Replay GW4-13 or take the single registered reading after GW24 is settled."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from scripts._prospective_price_inputs import load_cohorts
from scripts._prospective_price_manifest import PROSPECTIVE, REPLAY, window_members
from scripts._prospective_price_score import reading, score_week
from scripts._provenance import REPOSITORY_ROOT, _git_revision

from squadopt.data.atomic import write_document_once

PROTOCOL = REPOSITORY_ROOT / "docs/research/prospective_real_squad_price_prereg.md"
RESULT = PROTOCOL.with_name("prospective_real_squad_price.json")


def measure(data: Path, trees: list[Path], *, replay: bool) -> dict[str, Any]:
    weeks = REPLAY if replay else PROSPECTIVE
    refs = window_members(data, trees, weeks)
    # Verify official settlement, every roster, and all inputs before the first
    # paired solve. No prefix of the prospective window produces a reading.
    cohorts = list(load_cohorts(data, refs))
    expected = Counter((r.gameweek, r.member) for r in refs)
    observed = Counter((c.gameweek, member) for c in cohorts for member in c.held)
    if observed != expected or {w for w, _ in observed} != set(weeks):
        raise ValueError("The captured squads differ from the full published cohort.")
    rows = []
    sources = []
    for cohort in cohorts:
        rows.extend(score_week(cohort.market, cohort.outcomes, cohort.held, cohort.gameweek))
        sources.append(
            {
                "gameweek": cohort.gameweek,
                "decision_capture": cohort.capture,
                "outcome_capture": cohort.outcome_capture,
                "decision_captured_at_utc": cohort.captured_at_utc,
                "outcome_captured_at_utc": cohort.outcome_captured_at_utc,
                "deadline": cohort.deadline,
                "model_version": cohort.model_version,
                "handoff_fingerprint": cohort.handoff_fingerprint,
                "handoff_sha256": cohort.handoff_sha256,
                "members": sorted(cohort.held),
            }
        )
    if Counter((r["gameweek"], r["member"]) for r in rows) != expected:
        raise ValueError("Each registered member-week must have exactly one paired score.")
    summary: dict[str, Any] = dict(reading(rows))
    if replay and (
        summary["decisions"],
        summary["control_points"],
        summary["candidate_points"],
    ) != (
        150,
        7912,
        7956,
    ):
        raise ValueError("The qualification replay disagrees with the original 150 live decisions.")
    if not replay:
        summary["passes"] = summary["mean"] >= 0.10 and summary["interval_90"][0] > 0
    revision, dirty = _git_revision()
    protocol = PROTOCOL.read_bytes().replace(b"\r\n", b"\n")
    terms = protocol.split(b"\n## Publication receipt\n", maxsplit=1)[0]
    return {
        "contract": "prospective_real_squad_price_v1",
        "mode": "qualification_replay" if replay else "registered_final",
        "repository_commit": revision,
        "repository_dirty": dirty,
        "protocol_sha256_lf": hashlib.sha256(protocol).hexdigest(),
        "registered_terms_sha256_lf": hashlib.sha256(terms).hexdigest(),
        "weeks": list(weeks),
        "bootstrap": {"unit": "whole gameweek", "draws": 10_000, "seed": 20261206},
        "summary": summary,
        "sources": sources,
        "decisions": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("replay", "final"))
    parser.add_argument("--data", required=True, type=Path, help="Local capture/retention root.")
    parser.add_argument(
        "--tree",
        required=True,
        action="append",
        type=Path,
        help="League 352490 publication directory; repeat for archived members.",
    )
    parser.add_argument(
        "--replay-output", type=Path, help="Optional new JSON file for the historical replay."
    )
    args = parser.parse_args()
    replay = args.mode == "replay"
    if not replay and args.replay_output is not None:
        parser.error("The final reading has one registered output path.")
    output = args.replay_output if replay else RESULT
    if replay and output is not None and output.resolve() == RESULT.resolve():
        parser.error("A historical replay cannot occupy the prospective result path.")
    if output is not None and output.exists():
        parser.error(f"The reading already exists at {output}.")
    document = measure(args.data, args.tree, replay=replay)
    if output is not None:
        write_document_once(document, output)
    print(json.dumps(document["summary"], allow_nan=False))


if __name__ == "__main__":
    main()

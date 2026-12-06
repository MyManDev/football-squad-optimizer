"""Resolve the complete registered group from local publications and pre-deadline standings."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from scripts._prospective_price_inputs import MemberWeekRef, captured_members

from squadopt.data.timestamps import as_instant

LEAGUE = 352490
SEASON = "2026-27"
REPLAY = range(4, 14)
PROSPECTIVE = range(15, 25)


def _payload(path: Path) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(path.read_bytes())["payload"]
    if payload["season"] != SEASON or payload["league_id"] != LEAGUE:
        raise ValueError("A publication is for another league or season.")
    return payload


def window_members(data: Path, trees: Sequence[Path], weeks: range) -> list[MemberWeekRef]:
    if weeks not in (PROSPECTIVE, REPLAY):
        raise ValueError("The reading requires one complete registered ten-week window.")
    listings = [(tree, _payload(tree / "members.json")) for tree in trees]
    if not any((listing.get("scored_gameweek") or 0) >= weeks[-1] for _, listing in listings):
        raise ValueError(f"Wait for a published settlement through GW{weeks[-1]}.")

    # A late publication can omit a former member. The published advice reference
    # from the decision week survives even when that person's history never settles.
    decisions: dict[tuple[int, int], tuple[bool, str, MemberWeekRef]] = {}
    outcomes: dict[int, tuple[str, str]] = {}
    published_members: dict[int, set[int]] = defaultdict(set)
    for tree, listing in listings:
        for item in listing["members"]:
            entry = int(item["entry_id"])
            if listing["gameweek"] in weeks:
                published_members[listing["gameweek"]].add(entry)
            history = _payload(tree / "history" / f"{entry}.json")
            if history["entry_id"] != entry:
                raise ValueError("History has the wrong entry.")
            for row in history["weeks"]:
                gw = row["gameweek"]
                if gw not in weeks or row["status"] not in ("available", "unsettled"):
                    continue
                settled = row["status"] == "available"
                if settled:
                    stamp = row["outcome_captured_at_utc"]
                    outcome = row["outcome_snapshot_id"]
                    if as_instant(stamp) <= as_instant(row["deadline_utc"]):
                        raise ValueError(f"GW{gw} outcome precedes the played week.")
                    prior = outcomes.get(gw)
                    if prior is None or as_instant(stamp) > as_instant(prior[0]):
                        outcomes[gw] = (stamp, outcome)
                    elif as_instant(stamp) == as_instant(prior[0]) and outcome != prior[1]:
                        raise ValueError(
                            "Conflicting official outcome captures at the same instant."
                        )
                if not row.get("advice_snapshot_id") or not row.get("advice_sha256"):
                    continue
                ref = MemberWeekRef(
                    gameweek=gw,
                    entry=entry,
                    member=0,
                    capture=row["advice_snapshot_id"],
                    outcome_capture="",
                    deadline=row["deadline_utc"],
                    advice_sha256=row["advice_sha256"],
                )
                advice_time = row["advice_captured_at_utc"]
                if as_instant(advice_time) >= as_instant(ref.deadline):
                    raise ValueError(f"GW{gw} advice falls after the deadline.")
                previous = decisions.get((gw, entry))
                if previous is not None:
                    old_settled, old_time, old = previous
                    if old_settled and not settled:
                        continue
                    if (
                        old_settled == settled
                        and old != ref
                        and (settled or as_instant(old_time) == as_instant(advice_time))
                    ):
                        raise ValueError(f"Conflicting published pre-deadline decisions in GW{gw}.")
                    if old_settled == settled and as_instant(old_time) >= as_instant(advice_time):
                        continue
                decisions[gw, entry] = (settled, advice_time, ref)

    if weeks[-1] not in outcomes:
        raise ValueError(f"Wait for official outcome publication for GW{weeks[-1]}.")
    grouped: dict[int, list[MemberWeekRef]] = defaultdict(list)
    for _, _, ref in decisions.values():
        capture = outcomes.get(ref.gameweek, outcomes[weeks[-1]])[1]
        grouped[ref.gameweek].append(replace(ref, outcome_capture=capture))
    members_by_capture: dict[str, frozenset[int]] = {}
    complete = []
    for gw in weeks:
        expected = published_members[gw].copy()
        rows = []
        for ref in grouped[gw]:
            if ref.capture not in members_by_capture:
                members_by_capture[ref.capture] = captured_members(data, ref.capture)
            roster = members_by_capture[ref.capture]
            expected.update(roster)
            if ref.entry in roster:
                rows.append(ref)
        if not expected or expected != {row.entry for row in rows}:
            raise ValueError(f"Incomplete decision history for the captured GW{gw} league members.")
        complete.extend(rows)
    ordinals = {entry: i for i, entry in enumerate(sorted({r.entry for r in complete}), 1)}
    return [
        replace(r, member=ordinals[r.entry])
        for r in sorted(complete, key=lambda r: (r.gameweek, r.entry))
    ]

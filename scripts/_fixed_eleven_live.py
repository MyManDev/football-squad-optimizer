"""The pre-deadline held squads and separate settled observations for the live reading."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from scripts._advice_regret_live import DECISION_CAPTURES, LEAGUE, OUTCOME, SEASON, LiveFiles

from squadopt.application.weekly_suggestion_eval import select_record
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    entry_active_chip,
    entry_picks_payload,
    entry_squad_from_picks,
    live_event_outcomes,
    live_payload,
    player_codes,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant
from squadopt.live import read_projection_handoff
from squadopt.live.free_hit import FREE_HIT_CHIP, free_hit_basis_gameweek
from squadopt.live.recommendation import project, read_inputs


@dataclass(frozen=True)
class HeldMember:
    member: int
    held: tuple[int, ...]
    basis_gameweek: int
    advice_chip: str | None
    advice_hit: int
    played_chip: str | None
    played_hit: int
    record_contract: str


@dataclass(frozen=True)
class LiveFixedWeek:
    gameweek: int
    capture: str
    deadline: str
    model_version: str
    fingerprint: str
    market: pd.DataFrame
    outcomes: pd.DataFrame
    members: tuple[HeldMember, ...]


def fixed_live_week(root: Path, tree: Path, gw: int) -> LiveFixedWeek:
    """Read only 2026-27 GW4-13. Verify the saved fifteen against the source picks.

    market covers every decision-time position and price in the capture. outcomes is
    separate, with the later game's points, minutes and card-only participation.
    """
    if gw not in range(4, 14):
        raise ValueError("Expected a descriptive 2026-27 gameweek from four to thirteen.")
    capture = DECISION_CAPTURES[gw]
    files = LiveFiles(root)
    bootstrap = files.payload(capture, BOOTSTRAP_PAYLOAD)
    codes = player_codes(bootstrap)
    inputs = read_inputs(
        CapturedSnapshot(files.metadata(capture), {BOOTSTRAP_PAYLOAD: bootstrap}),
        season=SEASON,
        gameweek=gw,
    )
    listing = json.loads((tree / "members.json").read_bytes())["payload"]
    if listing["season"] != SEASON or listing["league_id"] != LEAGUE:
        raise ValueError("Wrong live league or season.")
    members: list[HeldMember] = []
    fingerprints: set[str] = set()
    versions: set[str] = set()
    deadlines: set[str] = set()
    for member, entry in enumerate(sorted(m["entry_id"] for m in listing["members"]), 1):
        history = json.loads((tree / "history" / f"{entry}.json").read_bytes())["payload"]
        if (history["season"], history["league_id"], history["entry_id"]) != (
            SEASON,
            LEAGUE,
            entry,
        ):
            raise ValueError("Published history names the wrong member or season.")
        (row,) = (w for w in history["weeks"] if w["gameweek"] == gw)
        if row["status"] != "available" or row["advice_snapshot_id"] != capture:
            raise ValueError("Expected the published captured decision.")
        deadline = row["deadline_utc"]
        record = select_record(
            root / "advice_records",
            season=SEASON,
            gameweek=gw,
            entry_id=entry,
            deadline_utc=deadline,
            published={(entry, gw): capture},
            league_id=LEAGUE,
            baseline_record_root=root / "member_baselines",
        )
        if record is None or record["player_id_space"] != "fpl_element_code":
            raise ValueError("No matching captured record and persistent player codes.")
        state = record["state"]
        if (
            state["source_snapshot_id"] != capture
            or state["picks_gameweek"] != gw - 1
            or as_instant(inputs.captured_at_utc) >= as_instant(deadline)
            or as_instant(inputs.deadline.deadline_utc) != as_instant(deadline)
        ):
            raise ValueError("The held squad must come from the pre-deadline capture.")
        held = tuple(state["held_squad"])

        def free_hit(week: int, entry_id: int = entry) -> bool:
            picks = files.payload(capture, entry_picks_payload(entry_id, week))
            return entry_active_chip(picks, entry_id=entry_id, gameweek=week) == FREE_HIT_CHIP

        basis = gw - 1
        if free_hit(basis):
            earlier = free_hit_basis_gameweek(basis, was_free_hit=free_hit)
            if earlier is None:
                raise ValueError("Missing the squad inherited after a Free Hit.")
            basis = earlier
        captured = entry_squad_from_picks(
            files.payload(capture, entry_picks_payload(entry, basis)),
            entry_id=entry,
            gameweek=basis,
        )
        if len(set(held)) != 15 or set(held) != {codes[p] for p in captured.squad}:
            raise ValueError(f"GW{gw} member {member}: recorded and captured held squads differ.")
        (advice,) = (
            a
            for a in record["advice"]
            if a["advice_sha256"] == row["advice_sha256"]
            and a["strategy"] == "saf-puan"
            and a["window"] == 1
            and a.get("rival_entry_id") is None
            and a.get("published_path", f"advice/{entry}/saf-puan/1.json")
            == f"advice/{entry}/saf-puan/1.json"
        )
        played = files.played(DECISION_CAPTURES[gw + 1], entry, gw)
        members.append(
            HeldMember(
                member,
                held,
                basis,
                advice["chip"],
                int(advice["transfer_hit_points"]),
                played.chip,
                played.hit,
                record["contract_version"],
            )
        )
        fingerprints.add(record["provenance"]["projection_handoff_fingerprint"])
        versions.add(record["provenance"]["model_version"])
        deadlines.add(deadline)

    if len(members) != 15 or len(fingerprints) != 1 or len(versions) != 1 or len(deadlines) != 1:
        raise ValueError("Incomplete or inconsistent live decision inputs.")
    (fingerprint,) = fingerprints
    (model_version,) = versions
    (deadline,) = deadlines
    handoffs = (
        read_projection_handoff(p)
        for p in (root / "handoffs" / "by-capture" / capture).glob("*.json")
    )
    (handoff,) = (h for h in handoffs if h.fingerprint == fingerprint)
    if handoff.model_version != model_version:
        raise ValueError("The selected record and handoff name different models.")
    market = project(inputs, in_season=handoff).table
    settled = files.payload(OUTCOME, BOOTSTRAP_PAYLOAD)
    if gw not in scored_gameweeks(settled):
        raise ValueError("Official gameweek outcomes are not settled.")
    outcomes = live_event_outcomes(files.payload(OUTCOME, live_payload(gw)), settled, gameweek=gw)[
        ["player_id", "total_points", "minutes", "card_participation"]
    ].copy()
    if not market.player_id.is_unique or not outcomes.player_id.is_unique:
        raise ValueError("Duplicate player in the forecast or outcome.")
    if market[["player_id", "position", "price_tenths", "expected_points"]].isna().any().any():
        raise ValueError("Missing position, decision-time price or served forecast.")
    if outcomes.isna().any().any():
        raise ValueError("Missing official gameweek points, minutes or participation.")
    positions = market.set_index("player_id")["position"].to_dict()
    scored = set(outcomes.player_id)
    for item in members:
        if Counter(positions[p] for p in item.held) != {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}:
            raise ValueError("Held squad does not satisfy positional quotas.")
        if not set(item.held) <= scored:
            raise ValueError("Missing outcome for a member of the held squad.")
    return LiveFixedWeek(
        gw, capture, deadline, model_version, fingerprint, market, outcomes, tuple(members)
    )

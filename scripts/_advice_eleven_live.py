"""Recover each recorded eleven and what its advice capture knew about its players."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

import pandas as pd
from scripts._advice_regret import Plan, Week
from scripts._advice_regret_live import DECISION_CAPTURES, LEAGUE, SEASON, LiveFiles

from squadopt.application.weekly_suggestion_eval import _advice, select_record
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD
from squadopt.data.timestamps import as_instant
from squadopt.live import read_projection_handoff
from squadopt.live.recommendation import project, read_inputs


class PlayerObservation(TypedDict):
    status: str
    chance_of_playing: int | None
    appearance_probability: float | None
    served_appearance_probability: float | None
    minutes: int


@dataclass(frozen=True)
class LiveDecision:
    week: Week
    plan: Plan
    gameweek: int
    member: int
    side: Literal["advice", "member"]
    captured_at_utc: str
    deadline_utc: str
    observations: dict[int, PlayerObservation]


def _evidence(
    files: LiveFiles, capture: str, gameweek: int, fingerprint: str
) -> tuple[Week, str, str, dict[int, PlayerObservation]]:
    week = files.week(capture, gameweek, fingerprint)
    metadata = files.metadata(capture)
    bootstrap = files.payload(capture, BOOTSTRAP_PAYLOAD)
    inputs = read_inputs(
        CapturedSnapshot(metadata, {BOOTSTRAP_PAYLOAD: bootstrap}), season=SEASON, gameweek=gameweek
    )
    if as_instant(metadata.captured_at_utc) >= as_instant(inputs.deadline.deadline_utc):
        raise ValueError("Availability was captured after the decision closed.")
    candidates = (
        read_projection_handoff(path)
        for path in (files.root / "handoffs" / "by-capture" / capture).glob("*.json")
    )
    (handoff,) = (
        candidate
        for candidate in candidates
        if candidate.source_snapshot_id == capture and candidate.fingerprint == fingerprint
    )
    served = project(inputs, in_season=handoff).table.set_index("player_id")
    if served.expected_points.to_dict() != week.xp:
        raise ValueError("Appearance probabilities and replay prices are from different forecasts.")
    raw_chances = handoff.appearance_probability or {}
    served_chances = (
        served.appearance_probability.dropna().to_dict()
        if "appearance_probability" in served
        else {}
    )
    observations: dict[int, PlayerObservation] = {}
    fields = inputs.availability[["player_id", "status", "chance_of_playing"]]
    for player, status, chance in fields.itertuples(index=False, name=None):
        observations[player] = {
            "status": status,
            "chance_of_playing": None if pd.isna(chance) else int(chance),
            "appearance_probability": raw_chances.get(player),
            "served_appearance_probability": served_chances.get(player),
            "minutes": week.minutes[player],
        }
    return week, metadata.captured_at_utc, inputs.deadline.deadline_utc, observations


def live_decisions(data: Path, tree: Path, gameweek: int) -> list[LiveDecision]:
    """Use the published league's stable anonymous ordinals and #1602's replay scorer."""
    if gameweek not in range(4, 14):
        raise ValueError("The paired live population is gameweeks 4 through 13.")
    listing = json.loads((tree / "members.json").read_bytes())["payload"]
    if (listing["season"], listing["league_id"]) != (SEASON, LEAGUE):
        raise ValueError("Wrong league or season for the published advice.")
    entries = sorted(member["entry_id"] for member in listing["members"])
    if len(set(entries)) != 15 or len(entries) != 15:
        raise ValueError("The recorded cohort must contain fifteen different members.")

    capture = DECISION_CAPTURES[gameweek]
    files = LiveFiles(data)
    pools: dict[str, tuple[Week, str, str, dict[int, PlayerObservation]]] = {}
    decisions: list[LiveDecision] = []
    for member, entry in enumerate(entries, 1):
        history = json.loads((tree / "history" / f"{entry}.json").read_bytes())["payload"]
        if (history["season"], history["league_id"], history["entry_id"]) != (
            SEASON,
            LEAGUE,
            entry,
        ):
            raise ValueError("History belongs to a different member, league or season.")
        (row,) = (row for row in history["weeks"] if row["gameweek"] == gameweek)
        if row["status"] != "available" or row["advice_snapshot_id"] != capture:
            raise ValueError("The paired decision is missing its published advice capture.")
        record = select_record(
            data / "advice_records",
            season=SEASON,
            gameweek=gameweek,
            entry_id=entry,
            deadline_utc=row["deadline_utc"],
            published={(entry, gameweek): capture},
            league_id=LEAGUE,
            baseline_record_root=data / "member_baselines",
        )
        if record is None:
            raise ValueError("Published advice has no matching frozen decision record.")
        selected = _advice(record)
        if not selected["scoring_complete"] or selected["advice_sha256"] != row["advice_sha256"]:
            raise ValueError("Selected advice differs from the published history.")
        fingerprint = record["provenance"]["projection_handoff_fingerprint"]
        if fingerprint not in pools:
            pools[fingerprint] = _evidence(files, capture, gameweek, fingerprint)
        week, captured, deadline, observations = pools[fingerprint]
        if as_instant(captured) != as_instant(row["advice_captured_at_utc"]) or as_instant(
            deadline
        ) != as_instant(row["deadline_utc"]):
            raise ValueError("Capture or deadline differs from the published week.")
        advice = Plan(
            tuple(selected["starting_xi"]),
            tuple(selected["bench"]),
            selected["captain"],
            selected["vice_captain"],
            int(selected["transfer_hit_points"]),
            selected["chip"],
        )
        played = files.played(DECISION_CAPTURES[gameweek + 1], entry, gameweek)
        sides: tuple[tuple[Literal["advice", "member"], Plan, str], ...] = (
            ("advice", advice, "suggested"),
            ("member", played, "actual"),
        )
        for side, plan, source in sides:
            if week.official(plan) != row[source]["net_points"]:
                raise ValueError("Recovered eleven, armbands, chip and hit must replay the score.")
            decisions.append(
                LiveDecision(
                    week,
                    plan,
                    gameweek,
                    member,
                    side,
                    captured,
                    deadline,
                    {player: observations[player] for player in plan.squad},
                )
            )
    return decisions

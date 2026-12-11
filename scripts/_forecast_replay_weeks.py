"""Load one settled 2026-27 week of league 352490 for the forecast candidate replay.

A week is the decision capture the published history names, the bare component base that
was served from it, the base with today's defensive contribution term, the official
outcomes of a later capture in which the week is finished and checked, and each member's
recorded starting state (squad, bank, free transfers, sale prices, chips used). Nothing
here solves or scores; nothing here writes.

The weeks before GW15 were served the bare base (``phase_c_control_components_v1``). The
forecast the weekly builder publishes today is that base plus the fixed defensive
contribution term, decided through ``project`` with the availability rule and the club
appearance return. Both are rebuilt here from the retained base and the capture, so the
replay's control is decided under today's recipe and its candidates under that recipe with
one change each.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pandas as pd
from scripts._forecast_level_forward_inputs import week_outcomes

from squadopt.application.defcon_component import served_handoff
from squadopt.application.entries import EntryPicks
from squadopt.application.weekly_suggestion_eval import select_record
from squadopt.data.snapshots import CapturedSnapshot, read_snapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    live_event_outcomes,
    live_payload,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import (
    InSeasonProjection,
    RecommendationInputs,
    read_inputs,
)
from squadopt.live.rules import SeasonRules, read_season_rules
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION

SEASON = "2026-27"
LEAGUE = 352490
REPLAY_WEEKS = tuple(range(4, 15))


@dataclass(frozen=True)
class MemberState:
    """One member's starting state for one decision, by a stable ordinal, never a name."""

    member: int
    entry: int
    picks: EntryPicks
    published_net_points: int | None


@dataclass(frozen=True)
class ReplayWeek:
    gameweek: int
    capture: str
    outcome_capture: str
    deadline_utc: str
    snapshot: CapturedSnapshot
    inputs: RecommendationInputs
    rules: SeasonRules
    base: InSeasonProjection
    served: InSeasonProjection
    outcomes: pd.DataFrame
    members: tuple[MemberState, ...]


def _payload(path: Path) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(path.read_bytes())["payload"]
    if payload["season"] != SEASON or payload["league_id"] != LEAGUE:
        raise ValueError("A publication is for another league or season.")
    return payload


def _picks(entry: int, gameweek: int, state: dict[str, Any]) -> EntryPicks:
    return EntryPicks(
        entry_id=entry,
        season=SEASON,
        gameweek=gameweek - 1,
        squad=tuple(int(p) for p in state["held_squad"]),
        starting_xi=tuple(int(p) for p in state["held_starting_xi"]),
        captain=int(state["held_captain"]),
        vice_captain=int(state["held_vice_captain"]),
        bank_tenths=int(state["bank_tenths"]),
        free_transfers=int(state["free_transfers"]),
        free_transfers_known=bool(state["free_transfers_known"]),
        chips_used={str(k): tuple(int(w) for w in v) for k, v in state["chips_used"].items()},
        purchase_prices={int(k): int(v) for k, v in (state["purchase_prices"] or {}).items()},
        purchase_prices_known=bool(state["purchase_prices_known"]),
        squad_sell_value_tenths=state.get("squad_sell_value_tenths"),
        source_snapshot_id=str(state["source_snapshot_id"]),
    )


def published_rows(tree: Path, gameweek: int) -> list[tuple[int, int, dict[str, Any]]]:
    """(ordinal, entry, history row) for every member of the published tree, for one week."""

    listing = _payload(tree / "members.json")
    entries = sorted(int(item["entry_id"]) for item in listing["members"])
    rows = []
    for ordinal, entry in enumerate(entries, 1):
        history = _payload(tree / "history" / f"{entry}.json")
        if history["entry_id"] != entry:
            raise ValueError("Published history belongs to another member.")
        matches = [row for row in history["weeks"] if row["gameweek"] == gameweek]
        if len(matches) != 1:
            raise ValueError(f"GW{gameweek}: one published history row per member is required.")
        rows.append((ordinal, entry, matches[0]))
    return rows


def outcome_table(snapshot: CapturedSnapshot, gameweek: int) -> pd.DataFrame:
    bootstrap = snapshot.payloads[BOOTSTRAP_PAYLOAD]
    if gameweek not in scored_gameweeks(bootstrap):
        raise ValueError(f"GW{gameweek} is not finished and checked in the outcome capture.")
    frame = live_event_outcomes(
        snapshot.payloads[live_payload(gameweek)], bootstrap, gameweek=gameweek
    )
    columns = ["player_id", "total_points", "minutes", "card_participation"]
    table = frame[columns].copy()
    awarded = {
        code: row["defensive_contribution"]
        for code, row in week_outcomes(snapshot, gameweek).items()
    }
    table["defensive_contribution"] = table.player_id.map(awarded).fillna(0).astype("int64")
    if not table.player_id.is_unique or table[columns].isna().any().any():
        raise ValueError("The official outcome table is incomplete.")
    return table


LegacyChances = Callable[[CapturedSnapshot, InSeasonProjection], Mapping[int, float]]


def load_week(
    data: Path, tree: Path, gameweek: int, *, legacy_chances: LegacyChances | None = None
) -> ReplayWeek:
    """Every input of one replayed decision week, checked against the published tree.

    The GW4 and GW5 bases were written before a handoff carried its appearance chances,
    and the declared term needs them. ``legacy_chances`` restores them from a refit of the
    same declared model; it must give back every served number as ``chance * points``
    on the modelled rows, and the base is refused when it does not.
    """

    if gameweek not in REPLAY_WEEKS:
        raise ValueError(f"GW{gameweek} is outside the settled replay weeks.")
    rows = published_rows(tree, gameweek)
    captures = {row["advice_snapshot_id"] for _, _, row in rows if row["status"] == "available"}
    outcomes = {row["outcome_snapshot_id"] for _, _, row in rows if row["status"] == "available"}
    deadlines = {row["deadline_utc"] for _, _, row in rows}
    if len(captures) != 1 or len(outcomes) != 1 or len(deadlines) != 1:
        raise ValueError(f"GW{gameweek}: the league must share one decision and outcome capture.")
    (capture,), (outcome_capture,), (deadline,) = captures, outcomes, deadlines
    snapshot = read_snapshot(data / "snapshots", capture)
    if as_instant(snapshot.metadata.captured_at_utc) >= as_instant(deadline):
        raise ValueError(f"GW{gameweek}: the decision capture is not before the deadline.")
    inputs = read_inputs(snapshot, season=SEASON, gameweek=gameweek)
    rules = read_season_rules(snapshot, season=SEASON)
    base = read_projection_handoff(handoff_path_for(data / "handoffs", SEASON, gameweek))
    if (base.source_snapshot_id, base.model_version, base.gameweek) != (
        capture,
        COMPONENT_MODEL_VERSION,
        gameweek,
    ):
        raise ValueError(f"GW{gameweek}: the retained week handoff is not the bare served base.")
    if base.appearance_probability is None:
        if legacy_chances is None:
            raise ValueError(f"GW{gameweek}: the base states no chances and none were restored.")
        base = replace(base, appearance_probability=dict(legacy_chances(snapshot, base)))
    served = served_handoff(snapshot, base)
    if served.diagnostics.get("defcon_component_status") != "added":
        raise ValueError(f"GW{gameweek}: today's term could not be added to the served base.")
    outcome_snapshot = read_snapshot(data / "snapshots", outcome_capture)
    if as_instant(outcome_snapshot.metadata.captured_at_utc) <= as_instant(deadline):
        raise ValueError(f"GW{gameweek}: the outcome capture precedes the played week.")
    members = []
    for ordinal, entry, row in rows:
        if row["status"] != "available":
            continue
        record = select_record(
            data / "advice_records",
            season=SEASON,
            gameweek=gameweek,
            entry_id=entry,
            deadline_utc=deadline,
            published={(entry, gameweek): capture},
            league_id=LEAGUE,
            baseline_record_root=data / "member_baselines",
        )
        if record is None or record["state"]["source_snapshot_id"] != capture:
            raise ValueError(f"GW{gameweek}: a member has no recorded state for the capture.")
        suggested = row.get("suggested") or {}
        net = suggested.get("net_points")
        members.append(
            MemberState(
                member=ordinal,
                entry=entry,
                picks=_picks(entry, gameweek, record["state"]),
                published_net_points=None if net is None else int(net),
            )
        )
    return ReplayWeek(
        gameweek=gameweek,
        capture=capture,
        outcome_capture=outcome_capture,
        deadline_utc=deadline,
        snapshot=snapshot,
        inputs=inputs,
        rules=rules,
        base=base,
        served=served,
        outcomes=outcome_table(outcome_snapshot, gameweek),
        members=tuple(members),
    )


def load_weeks(
    data: Path, tree: Path, weeks: Sequence[int], *, legacy_chances: LegacyChances | None = None
) -> Iterator[ReplayWeek]:
    for gameweek in weeks:
        yield load_week(data, tree, gameweek, legacy_chances=legacy_chances)

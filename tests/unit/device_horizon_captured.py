"""The plain device horizon on real league members of a captured decision week.

Generalises the GW12 replay (`device_horizon_replay.py`, published table plus a
reconstructed calendar, synthetic squads at the frozen price) to the weeks whose capture
and projection handoff are on this machine: the document and member entries are the ones
the weekly publication builds with the device horizon on, from the server's own
`device_plan_table`, `device_plan_horizon` and `device_plan_entry`. The members are the
ordinary league's first `members` (five by default) in ascending entry order, with their
own held squads, banks, free transfers and sale prices, so sale prices below the buy price
occur as they do in the league. Entry ids stay in this process; members are named by
ordinal.

Reads only the main checkout's `data/` by absolute path. A member's season history is
reduced to its current-season arrays before any parser sees it, as the service speed
runner does, so no earlier season's row is read.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from scripts._prospective_price_inputs import _Captures, captured_members
from scripts.measure_service_window_speed import _season_history

from squadopt.application.advice import member_horizon_builder
from squadopt.application.capture_entries import CapturePicksProvider
from squadopt.application.device_plan import (
    device_plan_entry,
    device_plan_horizon,
    device_plan_table,
)
from squadopt.application.entries import EntryPicks, held_squad_from_picks
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import project, read_inputs
from squadopt.live.rules import read_season_rules

SEASON = "2026-27"
LEAGUE = 352490
CAPTURES = {
    13: "fpl-live-20261201T020056Z-abde764d066b",
    14: "fpl-live-20261205T030227Z-750d418e1ffd",
    15: "fpl-live-20261207T091556Z-3878282eeb4f",
    16: "fpl-live-20261216T020103Z-26a8af265e25",
}


def sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def captured_problem(
    data: Path,
    week: int,
    members: int = 5,
    others: Callable[[CapturedSnapshot], Iterable[EntryPicks]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The week's device document with its horizon, and the first members' entries.

    With ``others``, the entries are those managers' instead of the league's members'.
    """
    capture = CAPTURES[week]
    files = _Captures(data)
    entries = sorted(captured_members(data, capture))[:members]
    if len(entries) != members:
        raise ValueError("The ordinary league cohort is smaller than requested.")
    meta = files.metadata(capture)
    prefixes = tuple(f"entry-{entry}-" for entry in entries)
    names = {"bootstrap-static.json", "fixtures.json", *(f"entry-{e}.json" for e in entries)}
    payloads = {}
    for name, checksum in meta.checksums.items():
        if (
            name in names
            or name.startswith(prefixes)
            or re.fullmatch(r"event-gw\d+-live\.json", name)
        ):
            payloads[name] = (
                _season_history(data / "snapshots" / capture / "payloads" / name, checksum)
                if name.endswith("-history.json")
                else files.payload(capture, name)
            )
    snapshot = CapturedSnapshot(meta, payloads)
    inputs = read_inputs(snapshot, season=SEASON, gameweek=week)
    handoff = read_projection_handoff(handoff_path_for(data / "handoffs", SEASON, week))
    if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (capture, SEASON, week):
        raise ValueError("The projection handoff belongs to a different decision.")
    projection = project(inputs, None, in_season=handoff)
    rules = read_season_rules(snapshot, season=SEASON)
    builder = member_horizon_builder(snapshot, season=SEASON, in_season=handoff)
    horizon = device_plan_horizon(inputs, projection, rules, builder)
    if horizon is None:
        raise ValueError("The capture has no complete three- and five-week horizon.")
    # As the device receives it: the JSON form of what the publication writes.
    document: dict[str, Any] = json.loads(
        json.dumps(device_plan_table(inputs, projection, rules, league_id=LEAGUE, horizon=horizon))
    )
    prices = {
        int(str(row["player_id"])): int(str(row["price_tenths"]))
        for _, row in inputs.players.iterrows()
    }
    buy = {int(player["id"]): int(player["buy_tenths"]) for player in document["players"]}
    provider = CapturePicksProvider(snapshot, capture)
    squads = (
        others(snapshot)
        if others is not None
        else (provider.picks(entry_id, SEASON, week - 1) for entry_id in entries)
    )
    cohort: list[dict[str, Any]] = []
    for ordinal, picks in enumerate(squads, start=1):
        entry = device_plan_entry(
            inputs,
            projection,
            held_squad_from_picks(picks, current_prices=prices),
            rules,
            horizon=horizon,
        )
        if entry is None:
            raise ValueError(f"Manager {ordinal} has no plannable squad this week.")
        cohort.append(
            {"member": f"gw{week}-member{ordinal}", "entry": json.loads(json.dumps(entry))}
        )
    provenance = {
        "season": SEASON,
        "gameweek": week,
        "source_snapshot_id": capture,
        "projection_handoff_fingerprint": handoff.fingerprint,
        "document_sha256": sha256(document),
        "players": len(document["players"]),
        "members": [
            {
                "member": member["member"],
                "free_transfers": member["entry"]["free_transfers"],
                "bank_tenths": member["entry"]["bank_tenths"],
                "sale_basis_gaps": sum(
                    int(price) != buy[int(player)]
                    for player, price in member["entry"]["sell_tenths"].items()
                ),
                "sale_gap_tenths": sum(
                    buy[int(player)] - int(price)
                    for player, price in member["entry"]["sell_tenths"].items()
                ),
                "entry_sha256": sha256(member["entry"]),
            }
            for member in cohort
        ],
    }
    return {"document": document, "members": cohort}, provenance

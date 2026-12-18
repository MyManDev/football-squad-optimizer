"""The complete FPL roster for browsing, independent of the optimizer's pool."""

import json
from typing import Any

from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import BOOTSTRAP_PAYLOAD, FPL_LIVE_SOURCE
from squadopt.data.player_catalog import POSITIONS
from squadopt.data.player_catalog import validate_catalog as validate_catalog
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.live import infer_season


def player_catalog(snapshot: CapturedSnapshot) -> dict[str, Any]:
    if snapshot.metadata.source != FPL_LIVE_SOURCE:
        raise DataError("Player catalog requires an FPL capture")
    bootstrap = json.loads(snapshot.payloads[BOOTSTRAP_PAYLOAD])
    teams = [{"id": row["id"], "name": row["name"]} for row in bootstrap["teams"]]
    names = {row["id"]: row["name"] for row in teams}
    players = []
    for row in bootstrap["elements"]:
        player = {
            # Persist the cross-season player code used by existing comments, not element id.
            "id": row["code"],
            "name": f"{row['first_name']} {row['second_name']}".strip(),
            "team_id": row["team"],
            "team": names[row["team"]],
            "position": POSITIONS[row["element_type"]],
        }
        short_name = row.get("web_name")
        if isinstance(short_name, str) and short_name.strip():
            player["short_name"] = short_name.strip()
        players.append(player)
    return validate_catalog(
        {
            "contract_version": "player_catalog_v1",
            "season": infer_season(snapshot),
            "source_snapshot_id": snapshot.metadata.snapshot_id,
            "captured_at_utc": snapshot.metadata.captured_at_utc,
            "teams": sorted(teams, key=lambda row: row["name"]),
            "players": sorted(players, key=lambda row: (row["name"], row["id"])),
        }
    )

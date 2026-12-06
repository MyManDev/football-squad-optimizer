"""Rebuild a stored one-week baseline using its recorded code revision.

Run under the recorded revision's src directory on PYTHONPATH. Only bootstrap,
the capture-specific projection handoff and the recorded pre-deadline state enter
the solve. No member history or result is available to the planner.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from squadopt.application.advice import AdviseEntryRequest, advise_entry, solve_member_control
from squadopt.application.advice_record import RecordCapture, build_member_baseline_record
from squadopt.application.entries import EntryPicks
from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata, payload_checksum
from squadopt.live import read_projection_handoff
from squadopt.live.recommendation import project, read_inputs
from squadopt.live.rules import read_season_rules


class RecordedProvider:
    def __init__(self, value: EntryPicks) -> None:
        self.value = value

    def picks(self, entry_id: int, season: str, gameweek: int) -> EntryPicks:
        if (entry_id, season, gameweek) != (
            self.value.entry_id,
            self.value.season,
            self.value.gameweek,
        ):
            raise ValueError("Unexpected entry or week.")
        return self.value


def replay(data: Path, gw: int, revision: str) -> dict[str, Any]:
    handoff = read_projection_handoff(data / "handoffs" / f"2026-27-gw{gw:02d}.json")
    snap = handoff.source_snapshot_id
    source = data / "snapshots" / snap
    meta = SnapshotMetadata(**json.loads((source / "metadata.json").read_bytes()))
    bootstrap = (source / "payloads" / "bootstrap-static.json").read_bytes()
    if payload_checksum(bootstrap) != meta.checksums["bootstrap-static.json"]:
        raise ValueError("Bootstrap checksum mismatch.")
    snapshot = CapturedSnapshot(meta, {"bootstrap-static.json": bootstrap})
    inputs = read_inputs(snapshot, season="2026-27", gameweek=gw)
    projection = project(inputs, in_season=handoff)
    rules = read_season_rules(snapshot, season="2026-27")
    matches = 0
    count = 0
    # The public membership manifest limits the private baseline store to this league.
    league = json.loads(
        (data / "snapshots" / snap / "payloads" / "league-352490-standings.json").read_bytes()
    )
    for listing in league["standings"]["results"]:
        entry = listing["entry"]
        path = (
            data
            / "member_baselines"
            / "2026-27"
            / f"gw{gw:02d}"
            / f"entry-{entry}"
            / snap
            / "advice.json"
        )
        record = json.loads(path.read_bytes())
        if (
            record["provenance"]["repository_commit"] != revision
            or record["provenance"]["projection_handoff_fingerprint"] != handoff.fingerprint
        ):
            raise ValueError("Baseline provenance mismatch.")
        state = record["state"]
        picks = EntryPicks(
            entry_id=entry,
            season="2026-27",
            gameweek=gw - 1,
            squad=tuple(state["held_squad"]),
            starting_xi=tuple(state["held_starting_xi"]),
            captain=state["held_captain"],
            vice_captain=state["held_vice_captain"],
            bank_tenths=state["bank_tenths"],
            free_transfers=state["free_transfers"],
            free_transfers_known=state["free_transfers_known"],
            chips_used={k: tuple(v) for k, v in state["chips_used"].items()},
            purchase_prices={int(k): v for k, v in (state["purchase_prices"] or {}).items()},
            purchase_prices_known=state["purchase_prices_known"],
            squad_sell_value_tenths=state["squad_sell_value_tenths"],
            source_snapshot_id=state["source_snapshot_id"],
        )
        control = solve_member_control(picks, inputs, projection, rules)
        request = AdviseEntryRequest("2026-27", gw, 352490, entry)
        payload = advise_entry(
            request,
            provider=RecordedProvider(picks),
            inputs=inputs,
            projection=projection,
            rules=rules,
            control=control,
        )
        rebuilt = build_member_baseline_record(
            picks,
            projection,
            payload,
            capture=RecordCapture(snap, inputs.captured_at_utc),
            generated_at_utc=record["generated_at_utc"],
            commit=revision,
        )
        fields = (
            "starting_xi",
            "bench",
            "captain",
            "vice_captain",
            "moves",
            "chip",
            "transfer_hit_points",
        )
        documents = rebuilt["advice"]
        if not isinstance(documents, list) or len(documents) != 1:
            raise ValueError("Expected one rebuilt baseline decision.")
        matches += all(documents[0][k] == record["advice"][0][k] for k in fields)
        count += 1
    return {
        "gameweek": gw,
        "commit": revision,
        "rebuilt": count,
        "identical_scoring_plans": matches,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--week", type=int, choices=(10, 11, 12, 13), required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(replay(args.data, args.week, args.revision)), encoding="utf-8"
    )

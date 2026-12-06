"""Read the published 2026-27 choices and their decision-time budgets."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from scripts._advice_regret import Budget, Plan, Week, measure

from squadopt.application.weekly_suggestion_eval import select_record
from squadopt.data.snapshots import (
    CapturedSnapshot,
    SnapshotMetadata,
    build_snapshot_id,
    payload_checksum,
    snapshot_fingerprint,
)
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    entry_picks_payload,
    live_event_outcomes,
    live_payload,
    player_codes,
    scored_gameweeks,
)
from squadopt.live import read_projection_handoff
from squadopt.live.recommendation import project, read_inputs
from squadopt.planning.pricing import sell_price_tenths, spending_power

SEASON = "2026-27"
LEAGUE = 352490
DECISION_CAPTURES = {
    4: "fpl-live-20260912T100000Z-24613792ef57",
    5: "fpl-live-20260918T122516Z-cd5c04029774",
    6: "fpl-live-20261010T035732Z-c77d032165af",
    7: "fpl-live-20261016T060154Z-b1702d00c8cd",
    8: "fpl-live-20261023T111647Z-a2cd55fde426",
    9: "fpl-live-20261030T070058Z-8b2a93c0babe",
    10: "fpl-live-20261106T083154Z-8b1a248398c6",
    11: "fpl-live-20261121T030214Z-3d3cac1a09b8",
    12: "fpl-live-20261127T103417Z-2907c387f11f",
    13: "fpl-live-20261201T020056Z-abde764d066b",
    14: "fpl-live-20261205T030227Z-750d418e1ffd",
}
OUTCOME = DECISION_CAPTURES[14]


class LiveFiles:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._payloads: dict[tuple[str, str], bytes] = {}

    def metadata(self, capture: str) -> SnapshotMetadata:
        if capture not in DECISION_CAPTURES.values():
            raise ValueError("Unexpected live capture.")
        doc = json.loads((self.root / "snapshots" / capture / "metadata.json").read_bytes())
        if doc["snapshot_id"] != capture or doc["source"] != "fpl-live":
            raise ValueError("Wrong captured source.")
        meta = SnapshotMetadata(**doc)
        digest = snapshot_fingerprint(
            source=meta.source,
            captured_at_utc=meta.captured_at_utc,
            schema_version=meta.schema_version,
            checksums=meta.checksums,
        )
        wanted = build_snapshot_id(
            source=meta.source, captured_at_utc=meta.captured_at_utc, fingerprint=digest
        )
        if digest != meta.fingerprint or wanted != capture:
            raise ValueError("Invalid live capture manifest.")
        return meta

    def payload(self, capture: str, name: str) -> bytes:
        key = capture, name
        if key in self._payloads:
            return self._payloads[key]
        meta = self.metadata(capture)
        value = (self.root / "snapshots" / capture / "payloads" / name).read_bytes()
        if payload_checksum(value) != meta.checksums[name]:
            raise ValueError("Captured payload digest mismatch.")
        self._payloads[key] = value
        return value

    def played(self, capture: str, entry: int, gw: int) -> Plan:
        picks = json.loads(self.payload(capture, entry_picks_payload(entry, gw)))
        codes = player_codes(self.payload(capture, BOOTSTRAP_PAYLOAD))
        rows = sorted(picks["picks"], key=lambda r: r["position"])
        players = [r["element"] for r in rows]
        # The settled endpoint swaps the two positions. Undo those substitutions
        # to recover the selections the manager could actually change at deadline.
        for sub in reversed(picks["automatic_subs"]):
            if sub["event"] != gw:
                raise ValueError("Automatic substitution belongs to a different week.")
            i, j = players.index(sub["element_in"]), players.index(sub["element_out"])
            players[i], players[j] = players[j], players[i]
        ordered = tuple(codes[p] for p in players)
        (captain,) = (codes[r["element"]] for r in rows if r["is_captain"])
        (vice,) = (codes[r["element"]] for r in rows if r["is_vice_captain"])
        if picks["entry_history"]["event"] != gw:
            raise ValueError("Played picks belong to a different week.")
        return Plan(
            ordered[:11],
            ordered[11:],
            captain,
            vice,
            picks["entry_history"]["event_transfers_cost"],
            picks["active_chip"],
        )

    def week(self, capture: str, gw: int, fingerprint: str) -> Week:
        bootstrap = self.payload(capture, BOOTSTRAP_PAYLOAD)
        inputs = read_inputs(
            CapturedSnapshot(self.metadata(capture), {BOOTSTRAP_PAYLOAD: bootstrap}),
            season=SEASON,
            gameweek=gw,
        )
        candidates = (
            read_projection_handoff(p)
            for p in (self.root / "handoffs" / "by-capture" / capture).glob("*.json")
        )
        (handoff,) = (
            h
            for h in candidates
            if h.fingerprint == fingerprint and h.source_snapshot_id == capture
        )
        table = project(inputs, in_season=handoff).table
        settled = self.payload(OUTCOME, BOOTSTRAP_PAYLOAD)
        if gw not in scored_gameweeks(settled):
            raise ValueError("Unsettled outcome.")
        outcomes = live_event_outcomes(
            self.payload(OUTCOME, live_payload(gw)), settled, gameweek=gw
        )
        rows = table[["player_id", "position", "team_id", "price_tenths", "expected_points"]].merge(
            outcomes[["player_id", "total_points", "minutes", "card_participation"]],
            on="player_id",
            how="left",
            validate="one_to_one",
        )
        return Week(rows)


def run(root: Path, tree: Path, gw: int) -> list[dict[str, Any]]:
    files = LiveFiles(root)
    listing = json.loads((tree / "members.json").read_bytes())["payload"]
    if (listing["season"], listing["league_id"]) != (SEASON, LEAGUE):
        raise ValueError("Wrong league or season.")
    rows = []
    pools: dict[tuple[str, str], Week] = {}
    for member, entry in enumerate(sorted(m["entry_id"] for m in listing["members"]), 1):
        history = json.loads((tree / "history" / f"{entry}.json").read_bytes())["payload"]
        if (history["season"], history["league_id"], history["entry_id"]) != (
            SEASON,
            LEAGUE,
            entry,
        ):
            raise ValueError("Published history belongs to another season, league or member.")
        (week,) = (w for w in history["weeks"] if w["gameweek"] == gw)
        if week["status"] != "available":
            rows.append(
                {
                    "side": "unavailable",
                    "member": member,
                    "season": SEASON,
                    "gameweek": gw,
                    "reason": week["reason"],
                }
            )
            continue
        snap = week["advice_snapshot_id"]
        if snap != DECISION_CAPTURES[gw]:
            raise ValueError("History names a different decision capture.")
        record = select_record(
            root / "advice_records",
            season=SEASON,
            gameweek=gw,
            entry_id=entry,
            deadline_utc=week["deadline_utc"],
            published={(entry, gw): snap},
            league_id=LEAGUE,
            baseline_record_root=root / "member_baselines",
        )
        if record is None:
            raise ValueError("The published plan has no matching decision record.")
        fingerprint = record["provenance"]["projection_handoff_fingerprint"]
        key = snap, fingerprint
        if key not in pools:
            pools[key] = files.week(snap, gw, fingerprint)
        pool = pools[key]
        (selected,) = (
            a
            for a in record["advice"]
            if a["window"] == 1
            and a["strategy"] == "saf-puan"
            and a.get("rival_entry_id") is None
            and a.get("published_path", f"advice/{entry}/saf-puan/1.json")
            == f"advice/{entry}/saf-puan/1.json"
        )
        if not selected["scoring_complete"] or selected["advice_sha256"] != week["advice_sha256"]:
            raise ValueError("Recorded plan differs from the published history.")
        plan = Plan(
            tuple(selected["starting_xi"]),
            tuple(selected["bench"]),
            selected["captain"],
            selected["vice_captain"],
            int(selected["transfer_hit_points"]),
            selected["chip"],
        )
        raw = record["state"]
        purchase = raw["purchase_prices"] or {}
        market = pool.frame.price_tenths.to_dict()
        sales = {
            p: sell_price_tenths(market[p], purchase.get(str(p), market[p]))
            for p in raw["held_squad"]
        }
        power = spending_power(
            bank_tenths=raw["bank_tenths"],
            sell_prices_tenths=sales,
            stated_squad_sell_value_tenths=(
                None if raw["purchase_prices_known"] else raw.get("squad_sell_value_tenths")
            ),
        )
        budget = Budget(power.bank_tenths, power.sell_prices_tenths, raw["free_transfers"])
        next_capture = DECISION_CAPTURES[gw + 1]
        played = files.played(next_capture, entry, gw)
        for side, pick, expected in [
            ("advice", plan, week["suggested"]),
            ("member", played, week["actual"]),
        ]:
            if expected is None:
                continue
            retained = set(pick.squad) & budget.sales.keys()
            incoming = set(pick.squad) - retained
            bank_after = (
                budget.bank
                + sum(value for p, value in budget.sales.items() if p not in retained)
                - sum(pool.market[p] for p in incoming)
            )
            captured_hit = (
                0
                if pick.chip in ("wildcard", "freehit")
                else budget.hit_price * max(0, len(incoming) - budget.free)
            )
            clubs = Counter(pool.frame.team_id[p] for p in pick.squad)
            values = measure(pool, budget, pick)
            if values["chosen"] != expected["net_points"]:
                raise ValueError(
                    f"GW{gw} member {member}, {side}: replay {values['chosen']} differs "
                    f"from published {expected['net_points']}."
                )
            rows.append(
                {
                    "side": side,
                    "season": SEASON,
                    "gameweek": gw,
                    "member": member,
                    "source_snapshot_id": snap,
                    "model_version": record["provenance"]["model_version"],
                    "record_contract": record["contract_version"],
                    "chip": pick.chip,
                    "recorded_hit": pick.hit,
                    "hit_from_starting_state": captured_hit,
                    "affordable_at_decision_prices": bank_after >= 0,
                    "fits_club_quota": max(clubs.values()) <= 3,
                    **values,
                }
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--week", choices=range(4, 14), type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    opts = parser.parse_args()
    opts.output.write_text(
        json.dumps(run(opts.root, opts.tree, opts.week), indent=2), encoding="utf-8"
    )

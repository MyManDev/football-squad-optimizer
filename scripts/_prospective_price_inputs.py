"""Load the exact captured squads, forecasts and final outcomes named by league history."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pandas as pd
from scripts._advice_regret_live import LEAGUE, SEASON, LiveFiles

from squadopt.application.advice_record import (
    load_member_advice_record,
    rebuilt_shown_capture,
    record_directory,
)
from squadopt.application.weekly_suggestion_eval import (
    _advice,
    _check_baseline_identity,
    _check_record_identity,
)
from squadopt.data.snapshots import (
    CapturedSnapshot,
    SnapshotMetadata,
    build_snapshot_id,
    snapshot_fingerprint,
    snapshot_id_second,
)
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    MAX_PUBLISHED_LEAGUE_PAGES,
    entry_active_chip,
    entry_picks_payload,
    entry_squad_from_picks,
    fpl_captured_league_standings,
    league_standings_page_payload,
    league_standings_payload,
    live_event_outcomes,
    live_payload,
    player_codes,
    scored_gameweeks,
)
from squadopt.data.timestamps import as_instant
from squadopt.live import read_projection_handoff
from squadopt.live.free_hit import FREE_HIT_CHIP, free_hit_basis_gameweek
from squadopt.live.recommendation import (
    RecommendationInputs,
    project,
    read_inputs,
    season_from_bootstrap,
)


@dataclass(frozen=True)
class MemberWeekRef:
    gameweek: int
    member: int
    entry: int
    capture: str
    outcome_capture: str
    deadline: str
    advice_sha256: str


@dataclass(frozen=True)
class CaptureCohort:
    gameweek: int
    capture: str
    outcome_capture: str
    deadline: str
    model_version: str
    handoff_fingerprint: str
    market: pd.DataFrame
    outcomes: pd.DataFrame
    held: dict[int, tuple[int, ...]]
    captured_at_utc: str
    outcome_captured_at_utc: str
    handoff_sha256: str


class _Captures(LiveFiles):
    """Keep the existing per-payload checksum check, using each named manifest's own identity."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self._metadata: dict[str, SnapshotMetadata] = {}

    def metadata(self, capture: str) -> SnapshotMetadata:
        if capture not in self._metadata:
            if not re.fullmatch(r"fpl-live-\d{8}T\d{6}Z-[a-f0-9]{12}", capture):
                raise ValueError("Expected a canonical FPL capture ID.")
            stamp = snapshot_id_second(capture)
            if not as_instant("2026-07-01T00:00:00Z") <= stamp < as_instant("2027-07-01T00:00:00Z"):
                raise ValueError("Capture ID is outside the 2026-27 season.")
            path = self.root / "snapshots" / capture / "metadata.json"
            meta = SnapshotMetadata(**json.loads(path.read_bytes()))
            fingerprint = snapshot_fingerprint(
                source=meta.source,
                captured_at_utc=meta.captured_at_utc,
                schema_version=meta.schema_version,
                checksums=meta.checksums,
            )
            expected = build_snapshot_id(
                source=meta.source, captured_at_utc=meta.captured_at_utc, fingerprint=fingerprint
            )
            if (meta.source, meta.snapshot_id, expected, meta.fingerprint) != (
                "fpl-live",
                capture,
                capture,
                fingerprint,
            ):
                raise ValueError("Capture identity or manifest fingerprint differs.")
            self._metadata[capture] = meta
        return self._metadata[capture]

    def bootstrap(self, capture: str) -> bytes:
        value = self.payload(capture, BOOTSTRAP_PAYLOAD)
        if season_from_bootstrap(value) != SEASON:
            raise ValueError("The captured game deadlines belong to another season.")
        return value


def captured_members(data: Path, capture: str) -> frozenset[int]:
    """Open just the named league's published standings, including any continuation pages."""
    files = _Captures(data)
    files.bootstrap(capture)
    names = [league_standings_payload(LEAGUE)]
    names.extend(
        league_standings_page_payload(LEAGUE, page)
        for page in range(2, MAX_PUBLISHED_LEAGUE_PAGES + 1)
    )
    checksums = files.metadata(capture).checksums
    pages = {name: files.payload(capture, name) for name in names if name in checksums}
    first = json.loads(pages[names[0]])
    if first.get("league", {}).get("id") != LEAGUE or not isinstance(
        first.get("standings", {}).get("has_next"), bool
    ):
        raise ValueError("The captured standings must identify the league and pagination.")
    standings = fpl_captured_league_standings(pages, league_id=LEAGUE)
    members = frozenset(row.entry_id for row in standings)
    if not members or len(members) != len(standings):
        raise ValueError("The captured league must have unique members.")
    return members


def _record(files: _Captures, ref: MemberWeekRef) -> dict[str, Any]:
    baseline = files.root / "member_baselines"
    args = (SEASON, ref.gameweek, ref.entry, ref.capture)
    legacy = not record_directory(baseline, *args).is_dir()
    if legacy and ref.gameweek not in range(4, 14):
        raise ValueError("The prospective reading requires the captured member baseline.")
    store = files.root / "advice_records" if legacy else baseline
    record = cast(dict[str, Any], load_member_advice_record(store, *args))
    if legacy:
        _check_record_identity(
            record, season=SEASON, gameweek=ref.gameweek, entry_id=ref.entry, league_id=LEAGUE
        )
    else:
        _check_baseline_identity(record, season=SEASON, gameweek=ref.gameweek, entry_id=ref.entry)
    captured = as_instant(files.metadata(ref.capture).captured_at_utc)
    generated = as_instant(record["generated_at_utc"])
    if (
        record["capture"]["snapshot_id"] != ref.capture
        or as_instant(record["capture"]["captured_at_utc"]) != captured
        or record["state"]["source_snapshot_id"] != ref.capture
        or record["state"]["picks_gameweek"] != ref.gameweek - 1
        or generated < captured
        or (
            generated >= as_instant(ref.deadline)
            and not (ref.gameweek in range(4, 14) and rebuilt_shown_capture(record) == ref.capture)
        )
    ):
        raise ValueError("The held state or record clock differs from the published capture.")
    if _advice(record)["advice_sha256"] != ref.advice_sha256:
        raise ValueError("Recorded advice differs from the public member-week digest.")
    return record


def _held(
    files: _Captures, ref: MemberWeekRef, record: dict[str, Any], codes: dict[int, int]
) -> tuple[int, ...]:
    def picks(gw: int) -> bytes:
        return files.payload(ref.capture, entry_picks_payload(ref.entry, gw))

    def free_hit(gw: int) -> bool:
        return entry_active_chip(picks(gw), entry_id=ref.entry, gameweek=gw) == FREE_HIT_CHIP

    previous = ref.gameweek - 1
    basis = (
        free_hit_basis_gameweek(previous, was_free_hit=free_hit) if free_hit(previous) else previous
    )
    if basis is None:
        raise ValueError("Missing the squad inherited after a Free Hit.")
    captured = entry_squad_from_picks(picks(basis), entry_id=ref.entry, gameweek=basis)
    held = tuple(record["state"]["held_squad"])
    if len(held) != 15 or len(set(held)) != 15 or set(held) != {codes[p] for p in captured.squad}:
        raise ValueError("The stored held fifteen differs from the captured prior picks.")
    return held


def _market(
    data: Path, inputs: RecommendationInputs, fingerprint: str, version: str
) -> tuple[pd.DataFrame, str]:
    matches = []
    for path in (data / "handoffs" / "by-capture" / inputs.snapshot_id).glob("*.json"):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != path.stem:
            raise ValueError("The retained forecast bytes differ from their content address.")
        handoff = read_projection_handoff(path)
        if handoff.fingerprint == fingerprint and handoff.model_version == version:
            matches.append((handoff, digest))
    if len(matches) != 1:
        raise ValueError("Expected one retained forecast matching the selected record.")
    handoff, digest = matches[0]
    if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
        inputs.snapshot_id,
        inputs.season,
        inputs.deadline.gameweek,
    ):
        raise ValueError(
            "The retained forecast names a different decision capture, season or week."
        )
    table = project(inputs, in_season=handoff).table
    if (
        not table.player_id.is_unique
        or table[["position", "price_tenths", "expected_points"]].isna().any().any()
    ):
        raise ValueError("The served decision market is incomplete.")
    return table, digest


def _outcomes(files: _Captures, capture: str, gameweek: int, deadline: str) -> pd.DataFrame:
    bootstrap = files.bootstrap(capture)
    if as_instant(files.metadata(capture).captured_at_utc) <= as_instant(
        deadline
    ) or gameweek not in scored_gameweeks(bootstrap):
        raise ValueError("The named outcome capture has no settled and checked gameweek.")
    rows = live_event_outcomes(
        files.payload(capture, live_payload(gameweek)), bootstrap, gameweek=gameweek
    )
    scores = rows[["player_id", "total_points", "minutes", "card_participation"]].copy()
    if not scores.player_id.is_unique or scores.isna().any().any():
        raise ValueError("The official outcome table is incomplete.")
    return scores


def load_cohorts(data: Path, refs: Sequence[MemberWeekRef]) -> Iterator[CaptureCohort]:
    """Prepare one market per member-selected forecast and outcome pair without scoring it."""
    files = _Captures(data)
    groups: dict[tuple[int, str, str, str], list[MemberWeekRef]] = defaultdict(list)
    seen_entries: set[tuple[int, int]] = set()
    seen_ordinals: set[tuple[int, int]] = set()
    for ref in refs:
        if (
            (ref.gameweek, ref.entry) in seen_entries
            or (ref.gameweek, ref.member) in seen_ordinals
            or ref.member < 1
            or ref.entry < 1
            or ref.gameweek not in (*range(4, 14), *range(15, 25))
        ):
            raise ValueError("Invalid or repeated member-week identity.")
        seen_entries.add((ref.gameweek, ref.entry))
        seen_ordinals.add((ref.gameweek, ref.member))
        groups[ref.gameweek, ref.capture, ref.outcome_capture, ref.deadline].append(ref)
    outcomes: dict[tuple[int, str, str], pd.DataFrame] = {}
    for (gw, capture, outcome, deadline), members in sorted(groups.items()):
        bootstrap = files.bootstrap(capture)
        meta = files.metadata(capture)
        inputs = read_inputs(
            CapturedSnapshot(meta, {BOOTSTRAP_PAYLOAD: bootstrap}), season=SEASON, gameweek=gw
        )
        if as_instant(inputs.deadline.deadline_utc) != as_instant(deadline) or as_instant(
            meta.captured_at_utc
        ) >= as_instant(deadline):
            raise ValueError("The decision capture does not precede the published deadline.")
        codes = dict(player_codes(bootstrap))
        holdings: dict[tuple[str, str], dict[int, tuple[int, ...]]] = defaultdict(dict)
        recorded_players: dict[int, dict[str, Any]] = {}
        for ref in members:
            record = _record(files, ref)
            recorded_players[ref.member] = record["players"]
            provenance = record["provenance"]
            holdings[provenance["projection_handoff_fingerprint"], provenance["model_version"]][
                ref.member
            ] = _held(files, ref, record, codes)
        key = gw, outcome, deadline
        if key not in outcomes:
            outcomes[key] = _outcomes(files, outcome, gw, deadline)
        scores = outcomes[key]
        for (fingerprint, version), held in sorted(holdings.items()):
            market, digest = _market(data, inputs, fingerprint, version)
            positions = market.set_index("player_id").position.to_dict()
            prices = market.set_index("player_id").price_tenths.to_dict()
            expected = market.set_index("player_id").expected_points.to_dict()
            scored = set(scores.player_id)
            for member, squad in held.items():
                if (
                    Counter(positions[p] for p in squad) != {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
                    or not set(squad) <= scored
                ):
                    raise ValueError("A captured squad is missing positions or official outcomes.")
                for player in squad:
                    archived = recorded_players[member][str(player)]
                    if (
                        archived["position"],
                        archived["price_tenths"],
                        archived["expected_points"],
                    ) != (positions[player], prices[player], expected[player]):
                        raise ValueError(
                            "The retained projection differs from the member's frozen roster."
                        )
            yield CaptureCohort(
                gw,
                capture,
                outcome,
                deadline,
                version,
                fingerprint,
                market,
                scores,
                held,
                meta.captured_at_utc,
                files.metadata(outcome).captured_at_utc,
                digest,
            )

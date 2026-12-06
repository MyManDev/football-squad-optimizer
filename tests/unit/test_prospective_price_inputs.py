import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest
from scripts import _prospective_price_inputs as inputs

from squadopt.application.advice_record import REBUILT_AFTER_DEADLINE
from squadopt.data.errors import DataSourceError
from squadopt.data.snapshots import write_snapshot
from squadopt.data.sources.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    league_standings_page_payload,
    league_standings_payload,
)


def _json(value):
    return json.dumps(value).encode()


def _page(page, more):
    return _json(
        {
            "league": {"id": inputs.LEAGUE},
            "last_updated_data": "synthetic",
            "standings": {
                "page": page,
                "has_next": more,
                "results": [
                    {
                        "entry": page + 10,
                        "entry_name": "sample",
                        "player_name": "sample",
                        "rank": page,
                        "rank_sort": page,
                    }
                ],
            },
        }
    )


def _capture(data, second=True, *, checked=True):
    payloads = {
        BOOTSTRAP_PAYLOAD: _json(
            {
                "events": [
                    {
                        "id": 15,
                        "deadline_time": "2026-12-12T13:30:00Z",
                        "finished": True,
                        "data_checked": checked,
                    }
                ]
            }
        ),
        league_standings_payload(inputs.LEAGUE): _page(1, True),
        "unrelated.json": b"This document is not needed.",
    }
    if second:
        payloads[league_standings_page_payload(inputs.LEAGUE, 2)] = _page(2, False)
    return write_snapshot(
        data / "snapshots",
        source="fpl-live",
        captured_at_utc="2026-12-13T12:00:00Z",
        payloads=payloads,
    ).snapshot_id


@pytest.fixture
def capture_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("cap")


def test_complete_captured_members_read_only_this_leagues_pages(capture_dir):
    cap = _capture(capture_dir)
    # The manifest still lists this file. Opening the whole capture would fail.
    (capture_dir / "snapshots" / cap / "payloads" / "unrelated.json").unlink()
    assert inputs.captured_members(capture_dir, cap) == {11, 12}
    page = (
        capture_dir
        / "snapshots"
        / cap
        / "payloads"
        / league_standings_page_payload(inputs.LEAGUE, 2)
    )
    page.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        inputs.captured_members(capture_dir, cap)


def test_missing_continuation_page_refuses_the_roster(capture_dir):
    with pytest.raises(DataSourceError, match="Missing captured standings page"):
        inputs.captured_members(capture_dir, _capture(capture_dir, second=False))


def test_unchecked_outcome_is_refused_before_reading_live_points(capture_dir):
    cap = _capture(capture_dir, checked=False)
    with pytest.raises(ValueError, match="settled and checked"):
        inputs._outcomes(inputs._Captures(capture_dir), cap, 15, "2026-12-12T13:30:00Z")


def test_prospective_member_requires_the_selected_baseline(tmp_path):
    ref = inputs.MemberWeekRef(
        15,
        1,
        17,
        "fpl-live-20261211T120000Z-123456789abc",
        "fpl-live-20261213T120000Z-123456789abc",
        "2026-12-12T13:30:00Z",
        "a" * 64,
    )
    with pytest.raises(ValueError, match="requires the captured member baseline"):
        inputs._record(inputs._Captures(tmp_path), ref)
    with pytest.raises(ValueError, match="repeated member-week"):
        list(inputs.load_cohorts(tmp_path, [ref, replace(ref, capture=ref.outcome_capture)]))


@pytest.mark.parametrize("gameweek", [13, 15])
def test_late_rebuilt_baselines_are_only_eligible_for_the_historical_replay(
    capture_dir, monkeypatch, gameweek
):
    captured = "2026-12-11T12:00:00Z"
    ref = inputs.MemberWeekRef(
        gameweek,
        1,
        17,
        "fpl-live-20261211T120000Z-123456789abc",
        "outcome",
        "2026-12-12T13:30:00Z",
        "a" * 64,
    )
    directory = inputs.record_directory(
        capture_dir / "member_baselines", inputs.SEASON, gameweek, ref.entry, ref.capture
    )
    directory.mkdir(parents=True)
    commit = "b" * 40
    record = {
        "generated_at_utc": "2026-12-14T00:00:00Z",
        "contract_version": "member_baseline_record_v1",
        "season": inputs.SEASON,
        "entry_id": ref.entry,
        "gameweek": gameweek,
        "source": "server_one_week_baseline",
        "player_id_space": "fpl_element_code",
        "capture": {"snapshot_id": ref.capture, "captured_at_utc": captured},
        "state": {"source_snapshot_id": ref.capture, "picks_gameweek": gameweek - 1},
        "advice": [{"strategy": "saf-puan", "window": 1, "advice_sha256": ref.advice_sha256}],
        "provenance": {"repository_commit": commit},
        REBUILT_AFTER_DEADLINE: {
            "shown_capture": ref.capture,
            "site_commit": commit,
            "solver_commit": commit,
        },
    }
    monkeypatch.setattr(inputs, "load_member_advice_record", lambda *_: record)
    monkeypatch.setattr(
        inputs._Captures, "metadata", lambda *_: SimpleNamespace(captured_at_utc=captured)
    )
    if gameweek == 13:
        assert inputs._record(inputs._Captures(capture_dir), ref) == record
    else:
        with pytest.raises(ValueError, match="record clock"):
            inputs._record(inputs._Captures(capture_dir), ref)


def test_matching_record_fingerprint_cannot_cross_capture_season_or_week(capture_dir, monkeypatch):
    capture = "decision"
    folder = capture_dir / "handoffs" / "by-capture" / capture
    folder.mkdir(parents=True)
    (folder / f"{hashlib.sha256(b'fake').hexdigest()}.json").write_bytes(b"fake")
    fake = SimpleNamespace(
        fingerprint="registered",
        model_version="served",
        source_snapshot_id="other",
        season=inputs.SEASON,
        gameweek=15,
    )
    monkeypatch.setattr(inputs, "read_projection_handoff", lambda _: fake)
    choice = SimpleNamespace(
        snapshot_id=capture, season=inputs.SEASON, deadline=SimpleNamespace(gameweek=15)
    )
    with pytest.raises(ValueError, match="different decision capture"):
        inputs._market(capture_dir, choice, "registered", "served")


def test_same_gameweek_preserves_each_members_named_capture(tmp_path, monkeypatch):
    positions = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    squad = tuple(range(1, 16))
    market = pd.DataFrame(
        {"player_id": squad, "position": positions, "price_tenths": 50, "expected_points": 2.0}
    )
    roster = {
        str(p): {"position": pos, "price_tenths": 50, "expected_points": 2.0}
        for p, pos in zip(squad, positions, strict=True)
    }
    refs = [
        inputs.MemberWeekRef(15, 1, 11, "capture-A", "outcome", "2026-12-12T13:30:00Z", "a" * 64),
        inputs.MemberWeekRef(15, 2, 12, "capture-B", "outcome", "2026-12-12T13:30:00Z", "b" * 64),
    ]
    monkeypatch.setattr(inputs._Captures, "bootstrap", lambda *_: b"dummy")
    monkeypatch.setattr(
        inputs._Captures,
        "metadata",
        lambda *_: SimpleNamespace(captured_at_utc="2026-12-09T12:00:00Z"),
    )
    monkeypatch.setattr(
        inputs,
        "read_inputs",
        lambda *_, **__: SimpleNamespace(deadline=SimpleNamespace(deadline_utc=refs[0].deadline)),
    )
    monkeypatch.setattr(inputs, "player_codes", lambda _: {})
    monkeypatch.setattr(
        inputs,
        "_record",
        lambda _, ref: {
            "provenance": {
                "projection_handoff_fingerprint": ref.capture,
                "model_version": "new-version",
            },
            "players": roster,
        },
    )
    monkeypatch.setattr(inputs, "_held", lambda *_: squad)
    monkeypatch.setattr(inputs, "_market", lambda *_: (market, "a" * 64))
    monkeypatch.setattr(inputs, "_outcomes", lambda *_: pd.DataFrame({"player_id": squad}))
    result = list(inputs.load_cohorts(tmp_path, refs))
    assert [(r.capture, r.handoff_fingerprint, set(r.held)) for r in result] == [
        ("capture-A", "capture-A", {1}),
        ("capture-B", "capture-B", {2}),
    ]

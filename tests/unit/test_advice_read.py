"""The read side: league state from the published tree, advice from the cache only."""

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from squadopt.platform.advice_cache import FileAdviceCache, advice_cache_key
from squadopt.platform.advice_read import (
    AdviceBackendNotReadyError,
    AdviceNotComputedError,
    AdviceReadStore,
    AdviceRequestContext,
    FileLeagueDirectory,
    LeagueNotConnectedError,
    UnknownEntryError,
    UnknownStrategyError,
    UnsupportedAdviceRequestError,
)

LEAGUE_ID = 352490
CONTEXT = AdviceRequestContext(
    advice_contract_version="advice_v1",
    capture_snapshot_id="fpl-live-20260826T083133Z-d45f1bea8b68",
    season="2026-27",
    gameweek=3,
    projection_handoff_fingerprint="f" * 64,
    repository_commit="abc1234",
    configuration_fingerprint="d" * 64,
)


def _valid_advice_document(entry_id: int = 313686) -> bytes:
    import json as _json

    return _json.dumps(
        {
            "contract_version": "provisional_league_ui_v1",
            "generated_at_utc": "2026-08-27T12:00:00Z",
            "source_kind": "live",
            "payload": {
                "season": "2026-27",
                "gameweek": 3,
                "entry_id": entry_id,
                "league_id": 352490,
                "mode": "saf-puan",
                "window": 1,
                "moves": [],
                "data_quality": "complete",
                "missing_fields": [],
            },
        }
    ).encode("utf-8")


class _Context:
    def __init__(self, context: AdviceRequestContext | None) -> None:
        self._context = context

    def current(self) -> AdviceRequestContext | None:
        return self._context


def _publish_members(root: Path, league_id: int = LEAGUE_ID) -> None:
    payload = {
        "league_id": league_id,
        "league_name": "Test League",
        "season": "2026-27",
        "gameweek": 3,
        "members": [
            {"member_kind": "human", "entry_id": 313686},
            {"member_kind": "human", "entry_id": 2199732},
            {"member_kind": "system", "entry_id": 0},
        ],
    }
    document = {"contract_version": "provisional_league_ui_v1", "payload": payload}
    path = root / "league" / "members.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8", newline="\n")


def _store(tmp_path: Path, *, context: AdviceRequestContext | None = CONTEXT) -> AdviceReadStore:
    _publish_members(tmp_path / "site")
    return AdviceReadStore(
        FileLeagueDirectory(tmp_path / "site"),
        FileAdviceCache(tmp_path / "cache"),
        _Context(context),
        {"saf-puan": False, "fark-yarat": True},
    )


def test_league_state_reads_the_published_tree_and_counts_humans(tmp_path: Path) -> None:
    store = _store(tmp_path)
    connected = store.league_state(LEAGUE_ID)
    assert connected["connected"] is True
    assert connected["member_count"] == 2  # the system row is not a member
    assert store.league_state(999999) == {
        "contract_version": "league_state_v1",
        "league_id": 999999,
        "connected": False,
    }
    assert connected["contract_version"] == "league_state_v1"


def test_a_hit_returns_the_exact_cached_bytes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    cache = FileAdviceCache(tmp_path / "cache")
    key = advice_cache_key(
        advice_contract_version=CONTEXT.advice_contract_version,
        capture_snapshot_id=CONTEXT.capture_snapshot_id,
        season=CONTEXT.season,
        gameweek=CONTEXT.gameweek,
        league_id=LEAGUE_ID,
        entry_id=313686,
        strategy="saf-puan",
        window=1,
        projection_handoff_fingerprint=CONTEXT.projection_handoff_fingerprint,
        repository_commit=CONTEXT.repository_commit,
        configuration_fingerprint=CONTEXT.configuration_fingerprint,
    )
    cache.put(key, _valid_advice_document())

    result = store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="saf-puan", window=1)

    assert result == _valid_advice_document()
    # The reader and producer agree: a rival-free request cannot name a rival.
    with pytest.raises(UnsupportedAdviceRequestError):
        store.read_advice(
            league_id=LEAGUE_ID,
            entry_id=313686,
            strategy="saf-puan",
            window=1,
            rival_entry_id=2199732,
        )


def test_every_refusal_is_typed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(UnknownStrategyError):
        store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="yok", window=1)
    with pytest.raises(LeagueNotConnectedError):
        store.read_advice(league_id=1, entry_id=313686, strategy="saf-puan", window=1)
    with pytest.raises(UnknownEntryError):
        store.read_advice(league_id=LEAGUE_ID, entry_id=42, strategy="saf-puan", window=1)
    with pytest.raises(UnsupportedAdviceRequestError):
        store.read_advice(
            league_id=LEAGUE_ID,
            entry_id=313686,
            strategy="fark-yarat",
            window=1,
            rival_entry_id=42,
        )
    with pytest.raises(AdviceNotComputedError):
        store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="saf-puan", window=1)


@pytest.mark.parametrize(
    "context", [replace(CONTEXT, gameweek=4), replace(CONTEXT, season="2027-28")]
)
def test_a_tree_from_another_week_is_not_ready_and_names_both_weeks(
    tmp_path: Path, context: AdviceRequestContext
) -> None:
    """The tree and the capture are published apart; both readable is not both current."""

    store = _store(tmp_path, context=context)
    with pytest.raises(AdviceBackendNotReadyError) as refused:
        store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="saf-puan", window=1)
    assert "2026-27 gameweek 3" in str(refused.value)
    assert f"{context.season} gameweek {context.gameweek}" in str(refused.value)
    # A request the tree itself refuses is still refused as what it is.
    with pytest.raises(UnknownEntryError):
        store.read_advice(league_id=LEAGUE_ID, entry_id=42, strategy="saf-puan", window=1)

    directory = FileLeagueDirectory(tmp_path / "site")
    assert directory.readable()
    assert not directory.matches(context)
    assert directory.matches(CONTEXT)
    assert not directory.matches(None)
    # League state needs no capture, so it has no week to disagree with.
    assert store.league_state(LEAGUE_ID)["connected"] is True


class _OlderTree:
    """A directory whose payload predates the gameweek field."""

    def league(self, league_id: int) -> Mapping[str, object] | None:
        return {
            "league_id": league_id,
            "league_name": "Test League",
            "season": "2026-27",
            "members": [{"member_kind": "human", "entry_id": 313686}],
        }


def test_a_tree_that_names_no_gameweek_matches_nothing(tmp_path: Path) -> None:
    store = AdviceReadStore(
        _OlderTree(), FileAdviceCache(tmp_path / "cache"), _Context(CONTEXT), {"saf-puan": False}
    )
    with pytest.raises(AdviceBackendNotReadyError, match="2026-27 no gameweek"):
        store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="saf-puan", window=1)
    # The file reader already refuses such a tree outright, so it cannot match either.
    _publish_members(tmp_path / "site")
    path = tmp_path / "site" / "league" / "members.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    del document["payload"]["gameweek"]
    path.write_text(json.dumps(document), encoding="utf-8")
    assert not FileLeagueDirectory(tmp_path / "site").matches(CONTEXT)


def test_no_context_is_not_ready_not_a_404(tmp_path: Path) -> None:
    store = _store(tmp_path, context=None)
    with pytest.raises(AdviceBackendNotReadyError):
        store.read_advice(league_id=LEAGUE_ID, entry_id=313686, strategy="saf-puan", window=1)
    # League state needs no capture: the published tree alone answers it.
    assert store.league_state(LEAGUE_ID)["connected"] is True


@pytest.mark.parametrize(
    "broken",
    [
        b"not json",
        b'{"payload": null}',
        json.dumps(
            {
                "contract_version": "provisional_league_ui_v1",
                "payload": {
                    "league_id": LEAGUE_ID,
                    "season": "2026-27",
                    "gameweek": 3,
                    "league_name": "League",
                    "members": [{"member_kind": "human", "entry_id": True}],
                },
            }
        ).encode(),
    ],
)
def test_invalid_directory_is_not_ready_instead_of_disconnected(
    tmp_path: Path,
    broken: bytes,
) -> None:
    store = _store(tmp_path)
    directory = FileLeagueDirectory(tmp_path / "site")
    (tmp_path / "site" / "league" / "members.json").write_bytes(broken)
    assert not directory.readable()
    with pytest.raises(AdviceBackendNotReadyError):
        store.league_state(LEAGUE_ID)


def _publish_directory(root: Path, *leagues: int) -> None:
    """A site with a directory: each league's tree under ``leagues/<id>/``, with one
    human entry rendered from the same capture."""

    rows = []
    for league_id in leagues:
        tree = root / "leagues" / str(league_id)
        _publish_members(root, league_id)
        tree.parent.mkdir(parents=True, exist_ok=True)
        (root / "league").rename(tree)
        entries = tree / "entries"
        entries.mkdir(exist_ok=True)
        for entry_id in (313686, 2199732):
            (entries / f"{entry_id}.json").write_text(
                json.dumps({"payload": {"source_snapshot_id": CONTEXT.capture_snapshot_id}}),
                encoding="utf-8",
            )
        rows.append(
            {
                "league_id": league_id,
                "league_name": "Test League",
                "season": "2026-27",
                "gameweek": 3,
                "path": f"leagues/{league_id}",
            }
        )
    (root / "leagues.json").write_text(
        json.dumps({"contract_version": "league_directory_v1", "payload": {"leagues": rows}}),
        encoding="utf-8",
    )


def test_a_site_with_a_directory_serves_each_listed_league_from_its_own_tree(
    tmp_path: Path,
) -> None:
    site = tmp_path / "site"
    _publish_directory(site, LEAGUE_ID, 7)
    directory = FileLeagueDirectory(site)
    assert directory.readable()
    assert directory.matches(CONTEXT)
    assert (directory.league(LEAGUE_ID) or {})["league_id"] == LEAGUE_ID
    assert (directory.league(7) or {})["league_id"] == 7
    assert directory.league(999999) is None
    # Every league's human entries name the one capture the publication rendered from.
    assert directory.published_snapshot_id() == (CONTEXT.capture_snapshot_id, "2026-27", 3)
    assert directory.published_capture_unusable_reason is None

    # A league rendered from another capture, or for another week, is not one publication.
    other = site / "leagues" / "7" / "entries" / "313686.json"
    other.write_text(
        json.dumps({"payload": {"source_snapshot_id": "fpl-live-20260826T090000Z-ffffffffffff"}}),
        encoding="utf-8",
    )
    assert directory.published_snapshot_id() is None
    assert "disagree on the capture" in str(directory.published_capture_unusable_reason)
    members = site / "leagues" / "7" / "members.json"
    document = json.loads(members.read_text(encoding="utf-8"))
    document["payload"]["gameweek"] = 2
    members.write_text(json.dumps(document), encoding="utf-8")
    assert not directory.matches(CONTEXT)


def test_a_directory_that_cannot_be_read_is_not_ready(tmp_path: Path) -> None:
    site = tmp_path / "site"
    _publish_members(site)
    (site / "leagues.json").write_text("{", encoding="utf-8")
    directory = FileLeagueDirectory(site)
    assert not directory.readable()
    assert not directory.matches(CONTEXT)
    with pytest.raises(AdviceBackendNotReadyError):
        directory.league(LEAGUE_ID)

"""The advice GET routes: reads only, typed refusals, and a clean 503 when absent."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from squadopt.api.app import create_app
from squadopt.platform.advice_cache import FileAdviceCache, advice_cache_key
from squadopt.platform.advice_read import (
    AdviceReadStore,
    AdviceRequestContext,
    FileLeagueDirectory,
)
from squadopt.platform.backend_runtime import CANONICAL_SITE_ORIGIN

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
    def current(self) -> AdviceRequestContext:
        return CONTEXT


def _publish_members(root: Path) -> None:
    payload = {
        "league_id": LEAGUE_ID,
        "league_name": "Test League",
        "season": "2026-27",
        "gameweek": 3,
        "members": [
            {"member_kind": "human", "entry_id": 313686},
            {"member_kind": "human", "entry_id": 2199732},
        ],
    }
    document = {"contract_version": "provisional_league_ui_v1", "payload": payload}
    path = root / "league" / "members.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8", newline="\n")


def _client(
    tmp_path: Path, *, allowed_origins: tuple[str, ...] = ()
) -> tuple[TestClient, FileAdviceCache]:
    _publish_members(tmp_path / "site")
    cache = FileAdviceCache(tmp_path / "cache")
    store = AdviceReadStore(
        FileLeagueDirectory(tmp_path / "site"), cache, _Context(), {"saf-puan": False}
    )
    application = create_app(
        data_root=tmp_path / "site", advice_store=store, allowed_origins=allowed_origins
    )
    return TestClient(application, raise_server_exceptions=False), cache


def test_league_state_and_the_three_answers(tmp_path: Path) -> None:
    client, _cache = _client(tmp_path)

    connected = client.get(f"/api/v1/leagues/{LEAGUE_ID}")
    assert connected.status_code == 200
    assert connected.json()["connected"] is True

    unknown = client.get("/api/v1/leagues/999999")
    assert unknown.status_code == 200
    assert unknown.json() == {
        "contract_version": "league_state_v1",
        "league_id": 999999,
        "connected": False,
    }


def test_advice_is_a_pure_cache_read(tmp_path: Path) -> None:
    client, cache = _client(tmp_path)
    url = f"/api/v1/leagues/{LEAGUE_ID}/entries/313686/advice?strategy=saf-puan&window=1"

    miss = client.get(url)
    assert miss.status_code == 204  # nothing stored is an answer, with no body to read
    assert miss.content == b""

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

    hit = client.get(url)
    assert hit.status_code == 200
    assert hit.content == _valid_advice_document()  # the exact cached bytes


def test_nothing_stored_is_204_with_no_body_and_the_site_may_read_it(tmp_path: Path) -> None:
    """A member page reads the store on open; its browser logged a 404 as a failed load."""

    site = CANONICAL_SITE_ORIGIN
    client, _cache = _client(tmp_path, allowed_origins=(site,))
    url = f"/api/v1/leagues/{LEAGUE_ID}/entries/313686/advice"
    selection = {"strategy": "saf-puan", "window": 1}

    miss = client.get(url, params=selection, headers={"Origin": site})
    assert miss.status_code == 204
    assert miss.content == b""
    assert "content-type" not in miss.headers
    assert miss.headers["cache-control"] == "no-cache"
    assert miss.headers["access-control-allow-origin"] == site

    elsewhere = client.get(url, params=selection, headers={"Origin": "https://elsewhere.example"})
    assert elsewhere.status_code == 204
    assert "access-control-allow-origin" not in elsewhere.headers

    # The schema names the answer on both GETs; the POST never gives it.
    paths = client.app.openapi()["paths"]
    for path in (
        "/api/v1/leagues/{league_id}/entries/{entry_id}/advice",
        "/api/v1/public/leagues/{league_id}/entries/{entry_id}/advice",
    ):
        assert "204" in paths[path]["get"]["responses"]
        assert "204" not in paths[path]["post"]["responses"]


def test_refusals_map_onto_status_codes(tmp_path: Path) -> None:
    client, _cache = _client(tmp_path)
    base = f"/api/v1/leagues/{LEAGUE_ID}/entries"

    unknown_entry = client.get(f"{base}/42/advice?strategy=saf-puan&window=1")
    assert unknown_entry.status_code == 404
    assert unknown_entry.json()["error"]["code"] == "UNKNOWN_ENTRY"

    unknown_strategy = client.get(f"{base}/313686/advice?strategy=bilinmez&window=1")
    assert unknown_strategy.status_code == 404
    assert unknown_strategy.json()["error"]["code"] == "UNKNOWN_STRATEGY"

    bad_window = client.get(f"{base}/313686/advice?strategy=saf-puan&window=2")
    assert bad_window.status_code == 422

    disconnected = client.get("/api/v1/leagues/1/entries/313686/advice?strategy=saf-puan&window=1")
    assert disconnected.status_code == 404
    assert disconnected.json()["error"]["code"] == "LEAGUE_NOT_CONNECTED"


def test_without_a_store_the_routes_say_disabled_and_the_old_app_is_untouched(
    tmp_path: Path,
) -> None:
    application = create_app(data_root=tmp_path / "site")
    client = TestClient(application, raise_server_exceptions=False)

    league = client.get(f"/api/v1/leagues/{LEAGUE_ID}")
    assert league.status_code == 503
    assert league.json()["error"]["code"] == "ADVICE_BACKEND_DISABLED"

    health = client.get("/health")
    assert health.status_code == 200  # the read-only app is exactly what it was


@pytest.mark.parametrize(
    "corruption", ["unversioned", "opening_hit", "later_hit", "alternative_hit"]
)
def test_corrupted_cache_bytes_are_an_internal_error_not_a_published_document(
    tmp_path: Path,
    corruption: str,
) -> None:
    """The review's exact risk: bytes that do not carry the versioned shape must not
    travel out under the route's claim."""

    client, cache = _client(tmp_path)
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
    document = json.loads(_valid_advice_document())
    if corruption == "opening_hit":
        document["payload"]["transfer_hit_points"] = -4
    elif corruption == "later_hit":
        document["payload"]["plan_weeks"] = [
            {
                "gameweek": 3,
                "transfers_in": [],
                "transfers_out": [],
                "transfer_hit_points": -4,
                "chip": None,
                "free_transfers_before": 1,
                "free_transfers_after": 2,
                "expected_points": 50,
            }
        ]
    elif corruption == "alternative_hit":
        document["payload"]["alternative_plan"] = {
            "kind": "with_hits",
            "overlap_applied": 0,
            "transfer_hit_points": -4,
            "expected_points_cost": 0,
        }
    else:
        document = {"anything": "at all"}
    cache.put(key, json.dumps(document).encode())

    response = client.get(
        f"/api/v1/leagues/{LEAGUE_ID}/entries/313686/advice?strategy=saf-puan&window=1"
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "anything" not in response.text  # the corrupted bytes never travel out


def test_the_committed_read_schemas_match_their_generators() -> None:
    import json

    from squadopt.platform.advice_documents import (
        ADVICE_READ_SCHEMA_PATH,
        LEAGUE_STATE_SCHEMA_PATH,
        advice_read_schema,
        league_state_schema,
    )

    assert json.loads(ADVICE_READ_SCHEMA_PATH.read_text(encoding="utf-8")) == advice_read_schema()
    assert json.loads(LEAGUE_STATE_SCHEMA_PATH.read_text(encoding="utf-8")) == league_state_schema()

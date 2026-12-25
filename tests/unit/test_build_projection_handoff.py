"""Tests for the in-season handoff producer.

The producer's own arithmetic is tested in ``test_in_season_blend.py``. What matters here is
the wiring, and specifically the three things that would fail late rather than loudly on a
deadline day: the handoff has to describe the capture the decision will run on, it has to
land on the path the tick waits at, and it has to satisfy the consumer's reader rather than
merely look plausible.

The deadline calendar, club list and squad shape are borrowed from the live path's own tests
so the two do not drift apart. Elements and fixtures are built here because the producer
reads fields those tests do not need: the cumulative counters, and a kick-off time without
which the capture's season phase cannot be established.
"""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from scripts import build_projection_handoff as command
from tests.unit.test_live_transfers import EVENTS, SHAPE, TEAMS

from squadopt.application import projection_handoff as producer
from squadopt.contracts import OPTIONAL_COLUMNS
from squadopt.data.errors import DataSourceError
from squadopt.data.snapshots import write_snapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD, FIXTURES_PAYLOAD
from squadopt.live import CONTROL_MODEL_NAME, handoff_path_for, read_projection_handoff
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.projection_retention import publish_retained_handoff
from squadopt.prediction.component_dataset import (
    COMPONENT_HISTORY_WINDOW,
    component_feature_columns,
)
from squadopt.prediction.component_dataset import (
    FEATURE_CONTRACT_VERSION as COMPONENT_FEATURE_CONTRACT_VERSION,
)
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION, fit_component_models
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS
from squadopt.prediction.elite_evidence import (
    COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
    COMPONENT_ELITE_MODEL_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
    ELITE_EVIDENCE_POLICY_VERSION,
)
from squadopt.prediction.in_season import (
    IN_SEASON_FEATURE_CONTRACT_VERSION,
    IN_SEASON_MODEL_VERSION,
)
from squadopt.prediction.integration import PredictionProvenance
from squadopt.scenarios.components import COMPONENT_INPUT_COLUMNS

SEASON = "2026-27"
HISTORY_SEASON = "2025-26"
FIRST_KICKOFF = "2026-08-21T19:00:00Z"
# After the opening gameweek, before the second deadline: the instant a real GW2 capture
# is taken, and the only phase in which a capture carries in-season history.
GW2_CAPTURED_AT = "2026-08-28T15:30:00Z"
BEFORE_ANY_KICKOFF = "2026-08-20T17:00:00Z"


@pytest.mark.parametrize(
    "name",
    [
        "COMPONENT_FEATURE_CONTRACT_VERSION",
        "COMPONENT_HISTORY_WINDOW",
        "COMPONENT_MODEL_VERSION",
        "CONTROL_MODEL_NAME",
        "_component_table",
    ],
)
def test_legacy_live_caller_symbols_reexport_the_installed_owner(name: str) -> None:
    assert getattr(command, name) is getattr(producer, name)


COUNTERS = (
    "minutes",
    "total_points",
    "starts",
    "goals_scored",
    "assists",
    "clean_sheets",
    "goals_conceded",
    "saves",
    "bonus",
    "bps",
    "own_goals",
)


def _elements(*, played: dict[int, tuple[int, int]] | None = None) -> list[dict[str, Any]]:
    """The roster, with cumulative counters. ``played`` maps code -> (minutes, points)."""

    minutes_and_points = played or {}
    records: list[dict[str, Any]] = []
    code = 1000
    for element_type, count in SHAPE:
        for index in range(count):
            code += 1
            minutes, points = minutes_and_points.get(code, (0, 0))
            record: dict[str, Any] = {
                "code": code,
                "id": code - 1000,
                "first_name": "Player",
                "second_name": f"{code}",
                "team": (index % 6) + 1,
                "element_type": element_type,
                "now_cost": 45 + (index % 4) * 5,
                "status": "a",
                "chance_of_playing_next_round": None,
                "news": "",
                "news_added": None,
            }
            record.update({name: 0 for name in COUNTERS})
            record["minutes"] = minutes
            record["total_points"] = points
            records.append(record)
    return records


def _bootstrap(elements: list[dict[str, Any]] | None = None) -> bytes:
    finished = [dict(EVENTS[0], finished=True, data_checked=True), *EVENTS[1:]]
    document = {
        "events": finished,
        "teams": TEAMS,
        "elements": _elements() if elements is None else elements,
    }
    return json.dumps(document).encode("utf-8")


def _live(elements: list[dict[str, Any]] | None = None, *, unlisted: tuple[int, ...] = ()) -> bytes:
    """One played week's live document, listing every element but the codes ``unlisted``.

    The blend reads only who is listed, to count the weeks each player could have played
    in; the component model's reading of these documents is injected where it matters.
    """

    return json.dumps(
        {
            "elements": [
                {
                    "id": record["id"],
                    "stats": {"minutes": 0, "starts": 0, "total_points": 0},
                    "explain": [],
                }
                for record in (_elements() if elements is None else elements)
                if record["code"] not in unlisted
            ]
        }
    ).encode("utf-8")


def _fixtures(*, finished: bool = True) -> bytes:
    return json.dumps(
        [
            {
                "id": 1,
                "event": 1,
                "team_h": 1,
                "team_a": 2,
                "team_h_difficulty": 3,
                "team_a_difficulty": 2,
                "kickoff_time": FIRST_KICKOFF,
                "finished": finished,
                "provisional_start_time": False,
            }
        ]
    ).encode("utf-8")


def _panel() -> pd.DataFrame:
    """A completed season for some of the roster, so carry-over exists for some codes."""

    rows: list[dict[str, Any]] = []
    for code in (1001, 1004, 1012):
        for gameweek in range(1, 11):
            rows.append(
                {
                    "season": HISTORY_SEASON,
                    "gameweek": gameweek,
                    "player_id": code,
                    "name": f"Player {code}",
                    "team_id": "Club 1",
                    "position": "MID",
                    "price_tenths": 50,
                    "minutes": 90,
                    "total_points": 5,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture(name="world")
def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    snapshot_root = tmp_path / "snapshots"
    after = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=GW2_CAPTURED_AT,
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                _elements(played={1001: (90, 6), 1004: (20, 4), 1013: (75, 5)})
            ),
            FIXTURES_PAYLOAD: _fixtures(),
        },
    )
    before = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=BEFORE_ANY_KICKOFF,
        payloads={BOOTSTRAP_PAYLOAD: _bootstrap(), FIXTURES_PAYLOAD: _fixtures()},
    )
    monkeypatch.setattr(producer, "build_panel", lambda root: _panel())
    return {
        "snapshot_root": snapshot_root,
        "archive_root": tmp_path,
        "handoff_root": tmp_path / "handoffs",
        "after": after.snapshot_id,
        "before": before.snapshot_id,
    }


def _build(world: dict[str, Any], **kwargs: Any) -> tuple[Any, Path | None, dict[str, object]]:
    return producer.build(
        world["snapshot_root"],
        world["archive_root"],
        world["handoff_root"],
        writer=publish_retained_handoff,
        **kwargs,
        capture_reader=FILE_CAPTURE_READER,
    )


# --- the contract with the consumer -----------------------------------------


def test_the_handoff_reads_back_through_the_consumers_own_reader(
    world: dict[str, Any],
) -> None:
    """Producer and consumer agreeing is a measurement here, not an assumption.

    ``read_projection_handoff`` recomputes the fingerprint and refuses a file that does not
    match, so a successful read is the two sides agreeing on every field.
    """

    projection, written, _ = _build(world, snapshot_id=world["after"])

    assert written is not None
    reread = read_projection_handoff(written)
    assert reread.fingerprint == projection.fingerprint
    assert reread.expected_points == projection.expected_points
    retained = (
        written.parent
        / "by-capture"
        / projection.source_snapshot_id
        / f"{hashlib.sha256(written.read_bytes()).hexdigest()}.json"
    )
    assert retained.read_bytes() == written.read_bytes()


def test_the_handoff_lands_on_the_path_the_tick_waits_at(world: dict[str, Any]) -> None:
    """Resolved through the tick's own helper, so producer and consumer cannot drift."""

    _, written, report = _build(world, snapshot_id=world["after"])

    assert written == handoff_path_for(world["handoff_root"], SEASON, 2)
    assert written is not None
    assert written.name == "2026-27-gw02.json"
    assert report["handoff_path"] == str(written)


def test_the_handoff_names_the_capture_it_was_built_from(world: dict[str, Any]) -> None:
    """The live path refuses a projection made from a different capture."""

    projection, _, _ = _build(world, snapshot_id=world["after"])

    assert projection.source_snapshot_id == world["after"]


def test_the_target_deadline_is_read_from_the_capture(world: dict[str, Any]) -> None:
    """A hand-passed gameweek can be wrong, and the refusal would come after the work."""

    projection, _, report = _build(world, snapshot_id=world["after"])

    assert projection.gameweek == 2
    assert projection.season == SEASON
    assert report["gameweeks_played"] == 1


def test_the_identity_is_the_control_name_and_the_in_season_version(
    world: dict[str, Any],
) -> None:
    """The name is not this path's to choose; only the version distinguishes it."""

    projection, _, _ = _build(world, snapshot_id=world["after"])

    assert projection.model_name == CONTROL_MODEL_NAME
    assert projection.model_version == IN_SEASON_MODEL_VERSION
    assert projection.feature_contract_version == IN_SEASON_FEATURE_CONTRACT_VERSION


# --- coverage ---------------------------------------------------------------


def test_every_rostered_player_appears_in_the_handoff(world: dict[str, Any]) -> None:
    """A missing code is refused by the consumer, so producing one is a producer defect."""

    projection, _, report = _build(world, snapshot_id=world["after"])

    expected_players = sum(count for _, count in SHAPE)
    assert len(projection.expected_points) == expected_players
    assert report["players"] == expected_players
    assert all(value >= 0.0 for value in projection.expected_points.values())


def test_the_declared_weights_travel_with_the_handoff(world: dict[str, Any]) -> None:
    """They surface in the weekly report only if they are in the diagnostics."""

    projection, _, _ = _build(world, snapshot_id=world["after"])

    assert projection.diagnostics["gameweeks_played"] == 1
    assert projection.diagnostics["in_season_weight"] == pytest.approx(1 / 7)
    assert projection.diagnostics["carry_over_weight"] == pytest.approx(6 / 7)


def test_verified_elite_evidence_changes_identity_and_round_trips(
    world: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    control, _, _ = _build(world, snapshot_id=world["after"], dry_run=True)
    rows = []
    ordered_players = sorted(control.expected_points)
    for offset, player_id in enumerate(ordered_players):
        count = 100 if offset < 11 else 0
        rows.append(
            {
                "season": SEASON,
                "target_gameweek": 2,
                "captured_at_utc": "2026-08-27T08:00:00Z",
                "deadline_timestamp_utc": EVENTS[1]["deadline_time"],
                "player_id": player_id,
                "elite_cohort_size": 100,
                "elite_members_observed": 100,
                "elite_start_count_lag1": count,
                "elite_start_share_lag1": count / 100,
                "elite_evidence_observed": True,
            }
        )
    evidence = pd.DataFrame(rows)
    evidence.attrs.update(
        {
            "elite_members_missing_picks": 0,
            "unmapped_picked_elements": (),
            "table_sha256": "a" * 64,
            "generated_at_utc": "2026-08-27T09:00:00Z",
        }
    )
    monkeypatch.setattr(producer, "read_player_evidence_artifact", lambda *_: evidence)
    table_path = tmp_path / "evidence.csv"
    manifest_path = tmp_path / "evidence.json"
    table_path.write_text("unused\n", encoding="utf-8")
    manifest_path.write_text("{}\n", encoding="utf-8")

    projection, written, report = _build(
        world,
        snapshot_id=world["after"],
        evidence_table_path=table_path,
        evidence_manifest_path=manifest_path,
    )

    assert written is not None
    reread = read_projection_handoff(written)
    assert reread.fingerprint == projection.fingerprint
    assert projection.model_version == ELITE_EVIDENCE_MODEL_VERSION
    assert projection.expected_points[1001] == pytest.approx(control.expected_points[1001] * 1.05)
    last_player = ordered_players[-1]
    assert projection.expected_points[last_player] == pytest.approx(
        control.expected_points[last_player]
    )
    assert report["elite_evidence_policy_version"] == ELITE_EVIDENCE_POLICY_VERSION
    assert report["elite_evidence_manifest_sha256"]
    assert report["version_is_promoted"] is True


def test_evidence_paths_are_an_explicit_pair(world: dict[str, Any], tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="requires both"):
        _build(
            world,
            snapshot_id=world["after"],
            evidence_table_path=tmp_path / "evidence.csv",
        )


@pytest.mark.parametrize("development_only", [False, True])
def test_the_command_uses_the_component_path_without_evidence_arguments(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    development_only: bool,
) -> None:
    class Called(Exception):
        pass

    def fake_build(*_args: object, **kwargs: object) -> None:
        assert kwargs["control_only"] is False
        assert kwargs["evidence_table_path"] is None
        assert kwargs["evidence_manifest_path"] is None
        assert kwargs["development_only"] is development_only
        raise Called

    monkeypatch.setattr(command, "build", fake_build)
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_projection_handoff",
            "--snapshot-root",
            str(tmp_path),
            "--archive-root",
            str(tmp_path),
        ]
        + (["--development-only"] if development_only else []),
    )

    with pytest.raises(Called):
        command.main()


def test_the_command_forwards_the_verified_evidence_pair(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    table_path = tmp_path / "evidence.csv"
    manifest_path = tmp_path / "evidence.json"

    class Called(Exception):
        pass

    def fake_build(*_args: object, **kwargs: object) -> None:
        assert kwargs["evidence_table_path"] == table_path
        assert kwargs["evidence_manifest_path"] == manifest_path
        raise Called

    monkeypatch.setattr(command, "build", fake_build)
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_projection_handoff",
            "--snapshot-root",
            str(tmp_path),
            "--archive-root",
            str(tmp_path),
            "--evidence-table",
            str(table_path),
            "--evidence-manifest",
            str(manifest_path),
        ],
    )

    with pytest.raises(Called):
        command.main()


# --- refusals ---------------------------------------------------------------


def test_a_capture_taken_before_the_counters_reset_is_refused(world: dict[str, Any]) -> None:
    """Its counters are the previous season's; building from them is the silent failure."""

    with pytest.raises(DataSourceError, match="no in-season history"):
        _build(world, snapshot_id=world["before"])


def test_a_dry_run_writes_nothing(world: dict[str, Any]) -> None:
    projection, written, report = _build(world, snapshot_id=world["after"], dry_run=True)

    assert written is None
    assert not Path(str(report["handoff_path"])).exists()
    assert projection.fingerprint


def test_the_latest_capture_is_used_when_none_is_named(world: dict[str, Any]) -> None:
    """Identifiers sort by capture instant, so the newest is the last."""

    projection, _, _ = _build(world)

    assert projection.source_snapshot_id == world["after"]


@pytest.mark.parametrize("development_only", [False, True])
def test_development_only_restricts_the_outer_fallback_archive(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch, development_only: bool
) -> None:
    reads: list[dict[str, object]] = []

    def panel(root: Path, **kwargs: object) -> pd.DataFrame:
        assert root == world["archive_root"]
        reads.append(kwargs)
        return _panel().assign(season="2024-25")

    monkeypatch.setattr(producer, "build_panel", panel)
    projection, _, report = _build(
        world, snapshot_id=world["after"], development_only=development_only, dry_run=True
    )

    assert reads == (
        [{"seasons": producer.COMPONENT_TRAINING_SEASONS}] if development_only else [{}]
    )
    if development_only:
        assert projection.diagnostics["fallback_training_seasons"] == list(
            producer.COMPONENT_TRAINING_SEASONS
        )
    else:
        assert "fallback_training_seasons" not in report


@pytest.mark.parametrize("season,target", [("2026-27", 1), ("2025-26", 2)])
def test_development_only_refuses_nonprospective_targets_before_archive_reads(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch, season: str, target: int
) -> None:
    monkeypatch.setattr(producer, "infer_season", lambda _snapshot: season)
    monkeypatch.setattr(
        producer, "build_panel", lambda *_args, **_kwargs: pytest.fail("archive read")
    )
    with pytest.raises(SystemExit, match="2026-27 in-season"):
        _build(
            world,
            snapshot_id=world["after"],
            gameweek=target,
            development_only=True,
            dry_run=True,
        )


def test_the_report_says_whether_the_version_is_promoted(world: dict[str, Any]) -> None:
    """A refusal at verification should be predictable from the producer's own output."""

    _, _, report = _build(world, snapshot_id=world["after"], dry_run=True)

    assert "version_is_promoted" in report
    assert isinstance(report["version_is_promoted"], bool)


def test_component_model_is_the_default_when_the_capture_has_settled_history(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-08-28T15:31:00Z",
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                _elements(played={1001: (90, 6), 1004: (20, 4), 1013: (75, 5)})
            ),
            FIXTURES_PAYLOAD: _fixtures(),
            "event-gw01-live.json": _live(),
        },
    )

    def fake_component(*_args: object, fallback: pd.DataFrame, **_kwargs: object) -> object:
        table = fallback.loc[:, ["player_id", "expected_points"]].copy(deep=True)
        table["expected_points"] = table["expected_points"].add(1.0)
        return table, {"component_fingerprint": "a" * 64}

    monkeypatch.setattr(producer, "_component_table", fake_component)

    projection, _, report = _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)

    assert projection.model_version == COMPONENT_MODEL_VERSION
    assert projection.feature_contract_version == COMPONENT_FEATURE_CONTRACT_VERSION
    assert report["projection_selection"] == "phase_c_component_default"
    assert report["version_is_promoted"] is True
    # This capture states no scoring rules, so the term cannot be counted from it: the
    # base is published as the base and the report says why.
    assert report["defcon_component_status"] == "refused"
    assert projection.augmentation_fingerprint is None


def _component_capture(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> str:
    snapshot = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-08-28T15:31:00Z",
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                _elements(played={1001: (90, 6), 1004: (20, 4), 1013: (75, 5)})
            ),
            FIXTURES_PAYLOAD: _fixtures(),
            "event-gw01-live.json": _live(),
        },
    )

    def fake_component(*_args: object, fallback: pd.DataFrame, **_kwargs: object) -> object:
        table = fallback.loc[:, ["player_id", "expected_points"]].copy(deep=True)
        return table, {"component_fingerprint": "a" * 64}

    monkeypatch.setattr(producer, "_component_table", fake_component)
    return snapshot.snapshot_id


def test_the_builder_publishes_what_the_defensive_contribution_step_returns(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    identifier = _component_capture(world, monkeypatch)
    seen: list[str] = []

    def fake_served(snapshot: Any, base: Any) -> Any:
        seen.append(base.model_version)
        assert snapshot.metadata.snapshot_id == identifier
        return replace(
            base,
            model_version=DEFCON_SERVED_VERSIONS[base.model_version],
            expected_points={code: value + 1.0 for code, value in base.expected_points.items()},
            augmentation_fingerprint="b" * 64,
            diagnostics={**dict(base.diagnostics), "defcon_component_status": "added"},
        )

    monkeypatch.setattr(producer, "served_handoff", fake_served)

    projection, written, report = _build(world, snapshot_id=identifier)

    assert seen == [COMPONENT_MODEL_VERSION]
    assert projection.model_version == DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
    assert report["model_version"] == projection.model_version
    assert report["version_is_promoted"] is True
    assert report["defcon_component_status"] == "added"
    assert report["fingerprint"] == projection.fingerprint
    assert written is not None
    reread = read_projection_handoff(written)
    assert reread.fingerprint == projection.fingerprint
    assert reread.augmentation_fingerprint == "b" * 64


def test_the_bare_component_base_is_published_on_request(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    identifier = _component_capture(world, monkeypatch)

    def never(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("The bare base must not be completed.")

    monkeypatch.setattr(producer, "served_handoff", never)

    projection, _, report = _build(
        world, snapshot_id=identifier, defensive_contribution=False, dry_run=True
    )

    assert projection.model_version == COMPONENT_MODEL_VERSION
    assert "defcon_component_status" not in report


def test_the_command_forwards_the_bare_component_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    received: list[bool] = []

    def fake_build(*_args: object, **kwargs: Any) -> object:
        received.append(kwargs["defensive_contribution"])
        raise SystemExit(0)

    monkeypatch.setattr(command, "build", fake_build)
    for extra in ([], ["--bare-component"]):
        monkeypatch.setattr(
            "sys.argv",
            [
                "build_projection_handoff",
                "--snapshot-root",
                str(tmp_path),
                "--archive-root",
                str(tmp_path),
                *extra,
            ],
        )
        with pytest.raises(SystemExit):
            command.main()

    assert received == [True, False]


def test_the_component_model_reads_only_its_own_window_from_every_played_week(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A capture keeps every played week because the football history reads GW1 onward.

    The component model's inputs must not move with it: from a GW7 capture holding GW1 to
    GW6 it still reads only the ``COMPONENT_HISTORY_WINDOW`` weeks before the target.
    """

    opening = datetime(2026, 8, 21, 17, 30, tzinfo=UTC)
    events = [
        {
            "id": week,
            "deadline_time": (opening + timedelta(weeks=week - 1))
            .isoformat()
            .replace("+00:00", "Z"),
            "finished": week < 7,
            "data_checked": week < 7,
        }
        for week in range(1, 9)
    ]
    bootstrap = json.loads(_bootstrap())
    bootstrap["events"] = events
    snapshot = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-09-29T12:00:00Z",
        payloads={
            BOOTSTRAP_PAYLOAD: json.dumps(bootstrap).encode("utf-8"),
            FIXTURES_PAYLOAD: _fixtures(),
            **{f"event-gw{week:02d}-live.json": _live() for week in range(1, 7)},
        },
    )
    read: list[list[int]] = []

    def fake_component(
        *_args: object,
        fallback: pd.DataFrame,
        event_payloads: dict[int, bytes],
        **_kwargs: object,
    ) -> object:
        read.append(sorted(event_payloads))
        table = fallback.loc[:, ["player_id", "expected_points"]].copy(deep=True)
        return table, {"component_fingerprint": "a" * 64}

    monkeypatch.setattr(producer, "_component_table", fake_component)

    _, _, report = _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)

    assert COMPONENT_HISTORY_WINDOW == 5
    assert read == [[2, 3, 4, 5, 6]]
    assert report["projection_selection"] == "phase_c_component_default"


def _evidence_for(
    control: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, list[int]]:
    """A verified-looking Top-100 evidence pair: the first eleven players at full support."""

    rows = []
    ordered_players = sorted(control.expected_points)
    for offset, player_id in enumerate(ordered_players):
        count = 100 if offset < 11 else 0
        rows.append(
            {
                "season": SEASON,
                "target_gameweek": 2,
                "captured_at_utc": "2026-08-27T08:00:00Z",
                "deadline_timestamp_utc": EVENTS[1]["deadline_time"],
                "player_id": player_id,
                "elite_cohort_size": 100,
                "elite_members_observed": 100,
                "elite_start_count_lag1": count,
                "elite_start_share_lag1": count / 100,
                "elite_evidence_observed": True,
            }
        )
    evidence = pd.DataFrame(rows)
    evidence.attrs.update(
        {
            "elite_members_missing_picks": 0,
            "unmapped_picked_elements": (),
            "table_sha256": "b" * 64,
            "generated_at_utc": "2026-08-27T09:00:00Z",
        }
    )
    monkeypatch.setattr(producer, "read_player_evidence_artifact", lambda *_: evidence)
    table_path = tmp_path / "evidence.csv"
    manifest_path = tmp_path / "evidence.json"
    table_path.write_text("unused\n", encoding="utf-8")
    manifest_path.write_text("{}\n", encoding="utf-8")
    return table_path, manifest_path, ordered_players


def test_evidence_on_the_component_base_is_its_own_promoted_identity(
    world: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Top-100 uplift and the component model are one policy on two bases: with
    settled history the uplift sits on the component projection and the handoff names
    that, round-trips through the consumer's reader, and is promoted."""

    snapshot = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-08-28T15:31:00Z",
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                _elements(played={1001: (90, 6), 1004: (20, 4), 1013: (75, 5)})
            ),
            FIXTURES_PAYLOAD: _fixtures(),
            "event-gw01-live.json": _live(),
        },
    )

    def fake_component(*_args: object, fallback: pd.DataFrame, **_kwargs: object) -> object:
        table = fallback.loc[:, ["player_id", "expected_points"]].copy(deep=True)
        table["expected_points"] = table["expected_points"].add(1.0)
        return table, {"component_fingerprint": "a" * 64}

    monkeypatch.setattr(producer, "_component_table", fake_component)
    component, _, _ = _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)
    assert component.model_version == COMPONENT_MODEL_VERSION
    table_path, manifest_path, ordered_players = _evidence_for(component, tmp_path, monkeypatch)

    projection, written, report = _build(
        world,
        snapshot_id=snapshot.snapshot_id,
        evidence_table_path=table_path,
        evidence_manifest_path=manifest_path,
    )

    assert written is not None
    assert read_projection_handoff(written).fingerprint == projection.fingerprint
    assert projection.model_version == COMPONENT_ELITE_MODEL_VERSION
    assert projection.feature_contract_version == COMPONENT_ELITE_FEATURE_CONTRACT_VERSION
    assert projection.evidence_fingerprint is not None
    # The uplift sits on the component numbers, not on the legacy blend beneath them.
    assert projection.expected_points[1001] == pytest.approx(component.expected_points[1001] * 1.05)
    last_player = ordered_players[-1]
    assert projection.expected_points[last_player] == pytest.approx(
        component.expected_points[last_player]
    )
    assert report["projection_selection"] == "phase_c_component_elite"
    assert report["elite_evidence_base_selection"] == "phase_c_component_default"
    assert report["version_is_promoted"] is True


def test_evidence_without_component_history_stays_the_legacy_elite_candidate(
    world: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    control, _, _ = _build(world, snapshot_id=world["after"], dry_run=True)
    table_path, manifest_path, _ = _evidence_for(control, tmp_path, monkeypatch)
    projection, _, report = _build(
        world,
        snapshot_id=world["after"],
        evidence_table_path=table_path,
        evidence_manifest_path=manifest_path,
        dry_run=True,
    )
    assert projection.model_version == ELITE_EVIDENCE_MODEL_VERSION
    assert report["projection_selection"] == "legacy_elite_candidate"
    assert report["elite_evidence_base_selection"] == "legacy_control_fallback"


def test_the_latest_capture_is_the_latest_live_one(world: dict[str, Any]) -> None:
    """A Top-100 capture sharing the root sorts after every live one and is not a
    projection input."""

    write_snapshot(
        world["snapshot_root"],
        source="fpl-top100",
        captured_at_utc="2099-01-01T00:00:00Z",
        payloads={"league-352490-standings-page-1.json": b"{}"},
    )

    assert producer._latest_snapshot_id(
        world["snapshot_root"], capture_reader=FILE_CAPTURE_READER
    ).startswith("fpl-live-")


def test_an_older_capture_records_the_legacy_fallback_reason(world: dict[str, Any]) -> None:
    projection, _, report = _build(world, snapshot_id=world["after"], dry_run=True)

    assert projection.model_version == IN_SEASON_MODEL_VERSION
    assert report["projection_selection"] == "legacy_control_fallback"
    assert report["component_fallback_reason"] == "missing_live_history_payloads"


def test_control_only_is_an_explicit_rollback_even_with_component_history(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-08-28T15:31:00Z",
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(),
            FIXTURES_PAYLOAD: _fixtures(),
            "event-gw01-live.json": _live(),
        },
    )
    monkeypatch.setattr(
        producer,
        "_component_table",
        lambda *_args, **_kwargs: pytest.fail("component model must not run"),
    )

    projection, _, report = _build(
        world, snapshot_id=snapshot.snapshot_id, control_only=True, dry_run=True
    )

    assert projection.model_version == IN_SEASON_MODEL_VERSION
    assert report["projection_selection"] == "explicit_legacy_control"


@pytest.mark.parametrize("include_components", [False, True])
@pytest.mark.parametrize("conditional_points", [5, -5])
def test_component_wiring_fits_composes_and_records_row_level_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    include_components: bool,
    conditional_points: int,
) -> None:
    feature_columns = component_feature_columns()
    training_rows = []
    for index in range(360):
        appeared = index % 3 != 0
        training_rows.append(
            {
                "season": "2024-25",
                "gameweek": index // 24 + 1,
                "player_id": index + 1,
                "appearance_target": int(appeared),
                "minutes_target": 70 if appeared else pd.NA,
                "points_target": conditional_points if appeared else pd.NA,
                **{column: float(index % 7 + 1) for column in feature_columns},
            }
        )
    training = pd.DataFrame(training_rows)
    scoring = pd.DataFrame(
        [
            {"player_id": 1001, **{column: 2.0 for column in feature_columns}},
            {
                "player_id": 1002,
                **{
                    column: (pd.NA if column == feature_columns[0] else 2.0)
                    for column in feature_columns
                },
            },
        ]
    )
    scoring["fixture_count"] = [1, 1]

    def development_only(*_args, seasons):
        assert seasons == producer.COMPONENT_TRAINING_SEASONS
        return pd.DataFrame()

    monkeypatch.setattr(producer, "build_panel", development_only)
    monkeypatch.setattr(producer, "build_fixture_panel", development_only)
    monkeypatch.setattr(producer, "load_team_codes", lambda *_args: pd.DataFrame())
    monkeypatch.setattr(
        producer,
        "build_component_modelling_frame",
        lambda *_args, **_kwargs: training,
    )
    monkeypatch.setattr(
        producer,
        "build_live_player_history",
        lambda *_args, **_kwargs: (pd.DataFrame(), (1002,)),
    )
    monkeypatch.setattr(producer, "fixture_snapshot", lambda *_args, **_kwargs: pd.DataFrame())
    monkeypatch.setattr(producer, "_team_bridge", lambda *_args: pd.DataFrame())
    monkeypatch.setattr(
        producer,
        "build_component_scoring_frame",
        lambda *_args, **_kwargs: scoring,
    )

    table, diagnostics = producer._component_table(
        tmp_path,
        bootstrap=b"{}",
        fixtures=b"[]",
        event_payloads={1: b"{}"},
        season=SEASON,
        target=2,
        source_snapshot_id="capture-v1",
        captured_at_utc=GW2_CAPTURED_AT,
        deadline_utc=EVENTS[1]["deadline_time"],
        fallback=pd.DataFrame({"player_id": [1001, 1002], "expected_points": [3.0, 4.0]}),
        include_components=include_components,
    )

    by_player = table.set_index("player_id")
    assert by_player.loc[1001, "expected_points"] >= 0.0
    assert by_player.loc[1002, "expected_points"] == 4.0
    assert diagnostics["route:component_model"] == 1
    assert diagnostics["route:direct_control"] == 1
    assert diagnostics["component_history_incomplete_players"] == 1
    # The chance the player appears is estimated for the component-model row and missing for
    # the direct-control one, which is the whole point of carrying it: the consumer can tell
    # "the model says a third" from "nobody modelled this player".
    assert by_player.loc[1001, "appearance_probability"] == pytest.approx(2.0 / 3.0, abs=0.05)
    assert pd.isna(by_player.loc[1002, "appearance_probability"])
    # One column, not two. The sampler's frame carries the producer's own copy under this
    # name, and a merge that let both through would rename them ``_x`` and ``_y``.
    assert list(table.columns).count("appearance_probability") == 1
    if include_components:
        assert by_player.loc[1001, "raw_expected_points_if_appearance"] == pytest.approx(
            conditional_points
        )
        assert pd.isna(by_player.loc[1002, "raw_expected_points_if_appearance"])
        assert diagnostics["component_training_data_fingerprint"]
        # ``_phase_e_live`` joins the decision pool for ``team_id`` and ``position`` and then
        # narrows to these; every other name it needs has to come from here under one spelling.
        assert {
            name for name in COMPONENT_INPUT_COLUMNS if name not in {"team_id", "position"}
        } <= set(table.columns)
    else:
        assert list(table.columns) == ["player_id", "expected_points", "appearance_probability"]


# --- which optional columns a week's components actually estimated -----------------------


def _components(**columns: object) -> pd.DataFrame:
    """A composed component table narrowed to the fields the carry rule reads."""

    frame = pd.DataFrame({"player_id": [1, 2, 3], "fixture_count": [1, 1, 1]})
    for name, values in columns.items():
        frame[name] = values
    return frame


def test_an_estimated_optional_column_is_carried() -> None:
    frame = _components(appearance_probability=[0.9, None, 0.4])

    assert producer._carried(frame) == ["appearance_probability"]


def test_a_column_no_row_filled_is_not_carried() -> None:
    """An all-absent column is the promise of a number, and the consumer falls back anyway."""

    frame = _components(appearance_probability=[None, None, None])

    assert producer._carried(frame) == []


def test_a_column_the_components_do_not_declare_is_not_invented() -> None:
    assert producer._carried(_components()) == []


def test_the_zeros_a_blank_gameweek_writes_do_not_make_a_column_estimated() -> None:
    """``_compose`` zeroes every number of a no-fixture row, including one nobody estimates.

    Counting those would make the carried set depend on whether some club is idle this week,
    and would hand the consumer a column whose only filled rows say "will not start" about
    players who are not playing. It is why ``start_probability`` stays out while the component
    contract keeps declaring it.
    """

    frame = _components(start_probability=[0.0, None, None])
    frame["fixture_count"] = [0, 1, 1]

    assert producer._carried(frame) == []
    assert producer._carried(frame.assign(fixture_count=[1, 1, 1])) == ["start_probability"]


def test_the_carried_order_is_the_contract_order_not_the_frame_order() -> None:
    """Two frames carrying the same columns have to narrow to the same shape."""

    frame = _components(start_probability=[0.5, 0.5, 0.5], appearance_probability=[0.9, 0.9, 0.9])

    assert producer._carried(frame) == list(OPTIONAL_COLUMNS)


# --- which chances the producer states --------------------------------------


def test_the_producer_states_a_chance_only_for_the_players_it_modelled() -> None:
    """A player the column leaves missing is left out, not entered at zero.

    Zero is the claim that the player will certainly not appear. The direct-control
    route leaves its component inputs absent by contract, so what it means there is that
    nobody modelled the player, and a consumer dividing by the number would bench
    everyone that route touched.
    """

    frame = pd.DataFrame(
        {
            "player_id": [1, 2, 3],
            "expected_points": [4.0, 3.0, 2.0],
            "appearance_probability": [0.9, None, 0.4],
        }
    )

    assert producer._appearance(frame) == {1: 0.9, 3: 0.4}


def test_a_projection_without_the_column_states_nothing_rather_than_nothing_at_all() -> None:
    """``None`` against ``{}``: the legacy blend does not decompose its points, and a
    mapping of nobody would claim it had tried and found nobody."""

    frame = pd.DataFrame({"player_id": [1, 2], "expected_points": [4.0, 3.0]})

    assert producer._appearance(frame) is None


# --- the in-season sample is a payload fact, not a calendar one --------------


def _capture_with(
    world: dict[str, Any],
    events: list[dict[str, Any]],
    captured_at: str = "2026-08-28T15:31:00Z",
    *,
    matches_finished: bool = True,
) -> Any:
    """One capture whose bootstrap carries exactly the settlement flags given.

    ``captured_at`` chooses the target, because the target is the first deadline the capture
    instant has not reached. A test that needs more than one gameweek before the target has
    to move the instant rather than the calendar. ``matches_finished`` is the fixture list's
    word on gameweek 1's one match, the only match the capture holds.
    """

    document = {"events": events, "teams": TEAMS, "elements": _elements()}
    return write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc=captured_at,
        payloads={
            BOOTSTRAP_PAYLOAD: json.dumps(document).encode("utf-8"),
            FIXTURES_PAYLOAD: _fixtures(finished=matches_finished),
        },
    )


def test_a_settled_predecessor_is_accepted(world: dict[str, Any]) -> None:
    """The ordinary case, and the one the refusal must stay silent on.

    Gameweek 2 is the open target and gameweek 1 is finished and checked, so the calendar's
    count and the payload's own answer agree and nothing is raised. The fixture list is not
    asked, so a checked capture's handoff says nothing new.
    """

    settled = [dict(EVENTS[0], finished=True, data_checked=True), *EVENTS[1:]]
    snapshot = _capture_with(world, settled, matches_finished=False)

    projection, _, report = _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)

    assert projection.gameweek == 2
    assert "gameweeks_played_before_the_check" not in report


UNCHECKED = [
    ({"finished": False, "data_checked": False}, "the event list has not caught up at all"),
    ({"finished": True, "data_checked": False}, "finished and not yet checked"),
]


@pytest.mark.parametrize(("flags", "why"), UNCHECKED)
def test_a_predecessor_still_being_played_is_refused(
    world: dict[str, Any], flags: dict[str, bool], why: str
) -> None:
    """A mid-gameweek capture looks complete to the calendar and is not (#224)."""

    events = [dict(EVENTS[0], **flags), *EVENTS[1:]]
    snapshot = _capture_with(world, events, matches_finished=False)

    with pytest.raises(SystemExit, match=r"\[1\] are not over in this capture"):
        _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)


@pytest.mark.parametrize(("flags", "why"), UNCHECKED)
def test_a_predecessor_whose_matches_are_all_finished_is_played_before_its_check(
    world: dict[str, Any], flags: dict[str, bool], why: str
) -> None:
    """The check follows the last match by many hours, and the projection needs the matches.

    Gameweek 13 of 2026-27 had every fixture finished thirteen hours after its last
    kick-off while its event said finished false and checked false, and the capture for
    gameweek 14 was refused as mid-gameweek. The handoff names the week it counted before
    its check, so a projection built in between can be told from one built after.
    """

    snapshot = _capture_with(world, [dict(EVENTS[0], **flags), *EVENTS[1:]])

    projection, written, report = _build(world, snapshot_id=snapshot.snapshot_id)

    assert projection.gameweek == 2
    assert report["gameweeks_played"] == 1
    assert report["gameweeks_played_before_the_check"] == [1]
    assert written is not None
    reread = read_projection_handoff(written)
    assert reread.fingerprint == projection.fingerprint
    assert reread.diagnostics["gameweeks_played_before_the_check"] == [1]


def test_the_refusal_reads_the_set_and_not_the_count(world: dict[str, Any]) -> None:
    """A gap in the middle is the same defect, and counting would not see it.

    The target is gameweek 3, so two weeks precede it. Gameweek 1 is settled, gameweek 2 is
    not, and gameweek 3 itself is marked settled. So the count a naive rule would compare,
    `target - 1 = 2` against two settled weeks, **agrees**, while the set does not: the
    settled weeks are {1, 3} and the ones that had to be are {1, 2}. The fixture list holds
    no match of gameweek 2, so it does not call that week over either.
    """

    events = [
        dict(EVENTS[0], finished=True, data_checked=True),
        dict(EVENTS[1], finished=False, data_checked=False),
        dict(EVENTS[2], finished=True, data_checked=True),
    ]
    # After gameweek 2's deadline, so the target is 3 and two weeks precede it.
    snapshot = _capture_with(world, events, captured_at="2026-09-01T09:00:00Z")

    with pytest.raises(SystemExit, match=r"\[2\] are not over in this capture"):
        _build(world, snapshot_id=snapshot.snapshot_id, dry_run=True)


# --- the minutes denominator is the weeks a player was listed in -------------


def _listed_capture(
    world: dict[str, Any],
    *,
    unlisted: dict[int, tuple[int, ...]],
    captured_at: str = "2026-09-08T12:00:00Z",
) -> Any:
    """A capture open for gameweek 4 with all three played weeks' live documents.

    ``unlisted`` maps a played week to the codes its document leaves out. Player 1001 has
    270 minutes and 1013 has 75, so both carry season minutes.
    """

    opening = datetime(2026, 8, 21, 17, 30, tzinfo=UTC)
    events = [
        {
            "id": week,
            "deadline_time": (opening + timedelta(weeks=week - 1))
            .isoformat()
            .replace("+00:00", "Z"),
            "finished": week < 4,
            "data_checked": week < 4,
        }
        for week in range(1, 6)
    ]
    elements = _elements(played={1001: (270, 18), 1013: (75, 5)})
    document = {"events": events, "teams": TEAMS, "elements": elements}
    return write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc=captured_at,
        payloads={
            BOOTSTRAP_PAYLOAD: json.dumps(document).encode("utf-8"),
            FIXTURES_PAYLOAD: _fixtures(),
            **{
                f"event-gw{week:02d}-live.json": _live(elements, unlisted=unlisted.get(week, ()))
                for week in (1, 2, 3)
            },
        },
    )


def test_a_player_first_listed_in_gameweek_three_is_not_charged_the_weeks_before(
    world: dict[str, Any],
) -> None:
    """The regression: 75 minutes in the one week he was registered for is 75 a week.

    Dividing by the calendar's three weeks read it as 25 a week, two of them invented zeros,
    and the direct-control route priced him with that number. Player 1013 has no completed
    season, so his in-season term is shrunk against the price prior at the rate weight
    75 / (75 + 270), and the term itself is his points per listed gameweek: 5 / 1, not 5 / 3.
    Every other player is listed in every week and must not move.
    """

    late = _listed_capture(world, unlisted={1: (1013,), 2: (1013,)})
    every_week = _listed_capture(world, unlisted={}, captured_at="2026-09-08T12:01:00Z")

    listed, _, report = _build(world, snapshot_id=late.snapshot_id, control_only=True, dry_run=True)
    calendar, _, _ = _build(
        world, snapshot_id=every_week.snapshot_id, control_only=True, dry_run=True
    )

    assert report["gameweeks_played"] == 3
    assert report["in_season_minutes_denominator"] == "gameweeks_listed"
    assert report["players_listed_in_fewer_gameweeks"] == 1
    assert report["players_listed_in_no_gameweek"] == 0
    rate_weight = 75 / (75 + 270)
    assert listed.expected_points[1013] - calendar.expected_points[1013] == pytest.approx(
        rate_weight * (5 / 1 - 5 / 3)
    )
    others = {code: value for code, value in listed.expected_points.items() if code != 1013}
    assert others == {code: calendar.expected_points[code] for code in others}


def test_a_player_no_played_week_lists_has_no_in_season_zero(world: dict[str, Any]) -> None:
    """Absent is not zero: an unlisted player's carried minutes are not pulled toward nothing.

    Player 1012 has a completed season and no minutes. Listed in every week, his zero is an
    observation and lowers his playing time; listed in none, there is no observation and the
    carried record answers alone.
    """

    never = _listed_capture(world, unlisted={1: (1012,), 2: (1012,), 3: (1012,)})
    every_week = _listed_capture(world, unlisted={}, captured_at="2026-09-08T12:01:00Z")

    unlisted, _, report = _build(
        world, snapshot_id=never.snapshot_id, control_only=True, dry_run=True
    )
    listed, _, _ = _build(
        world, snapshot_id=every_week.snapshot_id, control_only=True, dry_run=True
    )

    assert report["players_listed_in_no_gameweek"] == 1
    assert unlisted.expected_points[1012] > listed.expected_points[1012]
    others = {code: value for code, value in unlisted.expected_points.items() if code != 1012}
    assert others == {code: listed.expected_points[code] for code in others}


def test_a_capture_without_every_played_week_keeps_the_calendar_count(
    world: dict[str, Any],
) -> None:
    """Who was listed cannot be read from documents the capture does not hold."""

    _, _, report = _build(world, snapshot_id=world["after"], dry_run=True)

    assert report["in_season_minutes_denominator"] == "gameweeks_played"
    assert "players_listed_in_fewer_gameweeks" not in report
    assert "players_listed_in_no_gameweek" not in report


# --- a club with no match in the target gameweek ------------------------------------------


def test_the_next_match_is_the_first_of_the_club_s_next_gameweek_with_a_fixture() -> None:
    """Gameweek order first, kick-off order inside it, an untimed match last; the target week
    itself and a club with nothing left do not count."""

    fixtures = pd.DataFrame(
        [
            {"team_id": 3, "gameweek": 5, "kickoff": "2026-09-01T14:00:00Z", "home": True},
            {"team_id": 3, "gameweek": 4, "kickoff": "2026-09-20T14:00:00Z", "home": True},
            {"team_id": 3, "gameweek": 4, "kickoff": "2026-09-17T19:00:00Z", "home": False},
            {"team_id": 6, "gameweek": 3, "kickoff": "2026-09-10T14:00:00Z", "home": False},
            {"team_id": 6, "gameweek": 6, "kickoff": None, "home": False},
            {"team_id": 6, "gameweek": 6, "kickoff": "2026-10-01T14:00:00Z", "home": True},
            {"team_id": 9, "gameweek": 2, "kickoff": "2026-08-28T14:00:00Z", "home": True},
        ]
    ).rename(columns={"kickoff": "kickoff_time_utc", "home": "is_home"})
    fixtures["fixture_id"] = range(1, len(fixtures) + 1)

    assert producer._next_match_venues(fixtures, 3) == {3: False, 6: True}


def _component_world(
    monkeypatch: pytest.MonkeyPatch, scoring: pd.DataFrame, fixtures: pd.DataFrame
) -> list[pd.DataFrame]:
    """The component table's inputs, with a predictor that says what it was asked."""

    asked: list[pd.DataFrame] = []

    def predict(_models: object, frame: pd.DataFrame, *, feature_columns: object) -> pd.DataFrame:
        asked.append(frame.copy(deep=True))
        played = frame["fixture_count"].astype("int64").gt(0)
        home = frame["home_fixture_count"].astype("float64")
        appearance = played.astype("float64") * 0.5
        points = (4.0 + 2.0 * home).where(played, 0.0)
        return pd.DataFrame(
            {
                "appearance_probability": appearance,
                "q_start_given_appearance": pd.NA,
                "start_probability": pd.NA,
                "expected_minutes_if_appearance": pd.Series(60.0, index=frame.index).where(
                    played, 0.0
                ),
                "raw_expected_points_if_appearance": points,
                "expected_points_if_appearance": points,
                "control_expected_points": appearance * points,
                "composition_route": "component_model",
                "evidence_status": "not_requested",
            },
            index=frame.index,
        )

    training = pd.DataFrame({"season": ["2024-25"], "gameweek": [1], "player_id": [1]})
    monkeypatch.setattr(producer, "build_panel", lambda *_args, **_kwargs: pd.DataFrame())
    monkeypatch.setattr(producer, "build_fixture_panel", lambda *_args, **_kwargs: pd.DataFrame())
    monkeypatch.setattr(producer, "load_team_codes", lambda *_args: pd.DataFrame())
    monkeypatch.setattr(
        producer, "build_component_modelling_frame", lambda *_args, **_kwargs: training
    )
    monkeypatch.setattr(
        producer,
        "fit_component_models",
        lambda *_args, **_kwargs: type(
            "Fitted", (), {"appearance_rows": 1, "conditional_rows": 1}
        )(),
    )
    monkeypatch.setattr(
        producer, "build_live_player_history", lambda *_args, **_kwargs: (pd.DataFrame(), ())
    )
    monkeypatch.setattr(producer, "fixture_snapshot", lambda *_args, **_kwargs: fixtures)
    monkeypatch.setattr(
        producer,
        "_team_bridge",
        lambda *_args: pd.DataFrame(
            {"season": SEASON, "name": ["Club 1", "Club 2"], "code": [3, 6]}
        ),
    )
    monkeypatch.setattr(
        producer, "build_component_scoring_frame", lambda *_args, **_kwargs: scoring
    )
    monkeypatch.setattr(producer, "predict_components", predict)
    return asked


def _two_clubs() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Club 1 (code 3) plays in gameweek 2; club 2 (code 6) does not, and is at home in 3."""

    feature_columns = component_feature_columns()
    scoring = pd.DataFrame(
        [
            {"player_id": 1001, "team_id": "Club 1", **dict.fromkeys(feature_columns, 2.0)},
            {"player_id": 1002, "team_id": "Club 2", **dict.fromkeys(feature_columns, 3.0)},
        ]
    )
    scoring["fixture_count"] = [1, 0]
    scoring["home_fixture_count"] = [1, 0]
    scoring["away_fixture_count"] = [0, 0]
    fixtures = pd.DataFrame(
        {
            "team_id": [3, 6, 6],
            "gameweek": [2, 3, 3],
            "kickoff_time_utc": ["2026-08-29T14:00:00Z", "2026-09-05T14:00:00Z", None],
            "fixture_id": [1, 2, 3],
            "is_home": [True, True, False],
        }
    )
    return scoring, fixtures


def _table(tmp_path: Path, **kwargs: Any) -> tuple[pd.DataFrame, dict[str, object]]:
    return producer._component_table(
        tmp_path,
        bootstrap=b"{}",
        fixtures=b"[]",
        event_payloads={1: b"{}"},
        season=SEASON,
        target=2,
        source_snapshot_id="capture-v1",
        captured_at_utc=GW2_CAPTURED_AT,
        deadline_utc=EVENTS[1]["deadline_time"],
        fallback=pd.DataFrame({"player_id": [1001, 1002], "expected_points": [3.0, 4.0]}),
        **kwargs,
    )


def test_an_idle_club_is_valued_at_its_next_match_from_the_same_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scoring, fixtures = _two_clubs()
    asked = _component_world(monkeypatch, scoring, fixtures)

    table, diagnostics = _table(tmp_path, next_match=True)

    by_player = table.set_index("player_id")
    # This week is what it always was: nothing for a club that does not play.
    assert by_player.loc[1002, "expected_points"] == 0.0
    assert by_player.loc[1001, "expected_points"] == pytest.approx(0.5 * 6.0)
    # One match at home in gameweek 3, from the same recent minutes, points and price.
    assert by_player.loc[1002, producer.NEXT_MATCH_POINTS] == pytest.approx(0.5 * 6.0)
    assert by_player.loc[1002, producer.NEXT_MATCH_CHANCE] == pytest.approx(0.5)
    assert pd.isna(by_player.loc[1001, producer.NEXT_MATCH_POINTS])
    assert diagnostics["next_match_players"] == 1
    assert len(asked) == 2
    swapped = asked[1]
    assert swapped["player_id"].tolist() == [1002]
    row = swapped.iloc[0]
    assert (row["fixture_count"], row["home_fixture_count"], row["away_fixture_count"]) == (1, 1, 0)
    for column in component_feature_columns():
        if column not in ("fixture_count", "home_fixture_count"):
            assert row[column] == scoring.loc[1, column]


def test_without_the_request_or_an_idle_club_the_table_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scoring, fixtures = _two_clubs()
    asked = _component_world(monkeypatch, scoring, fixtures)
    table, diagnostics = _table(tmp_path)
    assert list(table.columns) == ["player_id", "expected_points", "appearance_probability"]
    assert "next_match_players" not in diagnostics
    assert len(asked) == 1

    everyone = scoring.assign(
        fixture_count=[1, 1], home_fixture_count=[1, 0], away_fixture_count=[0, 1]
    )
    _component_world(monkeypatch, everyone, fixtures)
    table, _ = _table(tmp_path, next_match=True)
    assert list(table.columns) == ["player_id", "expected_points", "appearance_probability"]


def test_the_handoff_states_the_next_match_and_lifts_it_as_it_lifts_the_week(
    world: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    identifier = _component_capture(world, monkeypatch)
    idle = {1001: (2.5, 0.7), 1024: (3.5, 0.4)}

    def fake_component(
        *_args: object, fallback: pd.DataFrame, next_match: bool = False, **_kwargs: object
    ) -> object:
        assert next_match is True
        table = fallback.loc[:, ["player_id", "expected_points"]].copy(deep=True)
        resting = table["player_id"].isin(list(idle))
        table.loc[resting, "expected_points"] = 0.0
        table["appearance_probability"] = 0.6
        table.loc[resting, "appearance_probability"] = 0.0
        table[producer.NEXT_MATCH_POINTS] = table["player_id"].map(
            {code: points for code, (points, _) in idle.items()}
        )
        table[producer.NEXT_MATCH_CHANCE] = table["player_id"].map(
            {code: chance for code, (_, chance) in idle.items()}
        )
        return table, {"component_fingerprint": "a" * 64}

    monkeypatch.setattr(producer, "_component_table", fake_component)

    projection, written, _ = _build(world, snapshot_id=identifier)

    assert dict(projection.next_match_expected_points or {}) == {1001: 2.5, 1024: 3.5}
    assert dict(projection.next_match_appearance_probability or {}) == {1001: 0.7, 1024: 0.4}
    assert projection.expected_points[1001] == 0.0
    assert projection.appearance_probability is not None
    assert projection.appearance_probability[1001] == 0.0
    assert written is not None
    reread = read_projection_handoff(written)
    assert reread.fingerprint == projection.fingerprint
    assert dict(reread.next_match_expected_points or {}) == {1001: 2.5, 1024: 3.5}

    # The Top 100 uplift is the player's: the first eleven are at full support, the last at none.
    table_path, manifest_path, ordered = _evidence_for(projection, tmp_path, monkeypatch)
    assert ordered[0] == 1001 and ordered[-1] == 1024
    lifted, _, _ = _build(
        world,
        snapshot_id=identifier,
        evidence_table_path=table_path,
        evidence_manifest_path=manifest_path,
        dry_run=True,
    )
    assert lifted.next_match_expected_points is not None
    assert lifted.next_match_expected_points[1001] == pytest.approx(2.5 * 1.05)
    assert lifted.next_match_expected_points[1024] == pytest.approx(3.5)


def test_the_sampler_s_table_and_the_next_match_are_not_asked_together(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="one or the other"):
        _table(tmp_path, next_match=True, include_components=True)


def test_an_idle_player_nobody_modelled_takes_the_blend_s_number_for_his_next_match() -> None:
    """The real models on rows whose index is not a range: a player with every feature is
    composed from the components, one with a feature missing is priced by the blend, as this
    week's rows are, with no chance stated for him."""

    feature_columns = component_feature_columns()
    training = pd.DataFrame(
        [
            {
                "season": "2024-25",
                "gameweek": index // 24 + 1,
                "player_id": index + 1,
                "appearance_target": int(index % 3 != 0),
                "minutes_target": 70 if index % 3 != 0 else pd.NA,
                "points_target": 5 if index % 3 != 0 else pd.NA,
                **{column: float(index % 7 + 1) for column in feature_columns},
            }
            for index in range(360)
        ]
    )
    models = fit_component_models(training, feature_columns=feature_columns)
    assert models is not None
    scoring = pd.DataFrame(
        [
            {"player_id": 1003, "team_id": "Club 2", **dict.fromkeys(feature_columns, 2.0)},
            {
                "player_id": 1002,
                "team_id": "Club 2",
                **{
                    column: (pd.NA if column == feature_columns[0] else 2.0)
                    for column in feature_columns
                },
            },
        ],
        index=[7, 3],
    )
    scoring["fixture_count"] = [0, 0]
    scoring["home_fixture_count"] = [0, 0]
    scoring["away_fixture_count"] = [0, 0]
    fixtures = pd.DataFrame(
        {
            "team_id": [6],
            "gameweek": [3],
            "kickoff_time_utc": ["2026-09-05T14:00:00Z"],
            "fixture_id": [9],
            "is_home": [False],
        }
    )

    rows = producer._next_match_rows(
        models,
        scoring,
        fixtures=fixtures,
        bridge=pd.DataFrame({"season": SEASON, "name": ["Club 2"], "code": [6]}),
        target=2,
        fallback_points=pd.Series({1002: 4.0, 1003: 9.0}),
        provenance=PredictionProvenance(
            model_name=CONTROL_MODEL_NAME,
            model_version=COMPONENT_MODEL_VERSION,
            feature_contract_version=COMPONENT_FEATURE_CONTRACT_VERSION,
            training_cutoff="2024-25:GW15",
            training_data_fingerprint="a" * 64,
        ),
        captured_at_utc=GW2_CAPTURED_AT,
        decision_context={"season": SEASON, "gameweek": "2"},
    )

    assert rows is not None
    by_player = rows.set_index("player_id")
    assert by_player.loc[1002, producer.NEXT_MATCH_POINTS] == 4.0
    assert pd.isna(by_player.loc[1002, producer.NEXT_MATCH_CHANCE])
    chance = by_player.loc[1003, producer.NEXT_MATCH_CHANCE]
    assert 0.0 < chance < 1.0
    assert by_player.loc[1003, producer.NEXT_MATCH_POINTS] == pytest.approx(chance * 5.0, abs=0.5)

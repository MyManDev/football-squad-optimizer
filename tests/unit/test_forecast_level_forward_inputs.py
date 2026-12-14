"""The issued forecast's model, availability, DEFCON term and checked public columns."""

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from scripts._forecast_level_forward_inputs import REPAIRED_VERSION, forward_week_details
from tests.unit.test_defcon_reading import START, base, capture, stamp

from squadopt.application.defcon_component import served_handoff
from squadopt.data._long_paths import addressable
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD, FIXTURES_PAYLOAD, live_payload
from squadopt.live import handoff_path_for, read_projection_handoff, write_projection_handoff
from squadopt.live.recommendation import project, read_inputs
from squadopt.optimization.coefficients import scale_expected_points


def _fixture(
    *, final: bool, doubtful_chance: int | None = None
) -> Callable[[dict[str, Any]], None]:
    def extend(docs: dict[str, Any]) -> None:
        # Extend the existing synthetic 13-week capture with two invented fixtures.
        for week in (14, 15):
            closed = final or week < 15
            event = {
                "id": week,
                "deadline_time": stamp(START + timedelta(weeks=week - 1)),
                "finished": closed,
                "data_checked": closed,
            }
            docs[BOOTSTRAP_PAYLOAD]["events"].append(event)
            docs[FIXTURES_PAYLOAD].append(
                {
                    "id": week,
                    "event": week,
                    "team_h": 1,
                    "team_a": 2,
                    "kickoff_time": stamp(START + timedelta(weeks=week - 1, hours=2)),
                    "finished": closed,
                    "finished_provisional": closed,
                }
            )
            if closed:
                new = copy.deepcopy(docs[live_payload(13)])
                for player in new["elements"]:
                    player["explain"][0]["fixture"] = week
                docs[live_payload(week)] = new

    return extend


def _inputs(root: Path, *, repaired: bool, gameweek: int = 15) -> tuple[dict[str, Any], Path]:
    snapshots = root / "snapshots"
    handoffs = root / "handoffs"
    decision = capture(
        snapshots, target=gameweek, change=_fixture(final=False) if gameweek == 15 else None
    )
    outcome = capture(snapshots, final=True, instant_offset=14 * 86400, change=_fixture(final=True))
    original = replace(
        base(decision, target=gameweek),
        appearance_probability={101: 1.0, 102: 0.8, 103: 0.6, 104: 0.5},
    )
    issued = served_handoff(decision, original) if repaired else original
    path = write_projection_handoff(handoff_path_for(handoffs, "2026-27", gameweek), issued)
    inputs = read_inputs(decision, season="2026-27", gameweek=gameweek)
    table = project(inputs, in_season=issued).table
    return {
        "snapshot_root": snapshots,
        "handoff_root": handoffs,
        "players": [{"id": c} for c in table.player_id],
        "scale": 1000,
        "week": {
            "gameweek": gameweek,
            "deadline_utc": inputs.deadline.deadline_utc,
            "forecast_snapshot_id": decision.metadata.snapshot_id,
            "actual_snapshot_id": outcome.metadata.snapshot_id,
            "forecast_generated_at_utc": decision.metadata.captured_at_utc,
            "actual_captured_at_utc": outcome.metadata.captured_at_utc,
            "actual_checked": True,
            "expected_scaled": [scale_expected_points(x, 1000) for x in table.expected_points],
            "actual": [1, 2, 3, 4],
        },
    }, path


def test_replays_the_issued_term_after_both_decisions_and_stamps_the_model(tmp_path: Path) -> None:
    inputs, _ = _inputs(tmp_path, repaired=True)
    detail = forward_week_details(**inputs)
    assert (detail.status, detail.model_version, detail.component_status) == (
        "valid",
        REPAIRED_VERSION,
        "added",
    )
    assert detail.handoff_fingerprint
    defender = detail.players[102]
    assert not defender.left_alone
    assert defender.appearance_probability == pytest.approx(0.4)
    assert defender.defcon_forecast == pytest.approx(0.8)
    assert defender.defcon_scored == 2
    assert defender.appeared and defender.mean_prior_minutes == 90
    mid = detail.players[103]
    assert mid.left_alone and mid.appearance_probability is not None
    assert mid.appearance_probability > 0.6  # fit player's chance receives part of the club return
    assert mid.defcon_forecast == pytest.approx(2 * mid.appearance_probability)
    assert detail.players[101].defcon_forecast == 0.0


def test_bare_handoff_is_void_prospectively_and_zero_term_historically(tmp_path: Path) -> None:
    prospective, path = _inputs(tmp_path, repaired=False)
    result = forward_week_details(**prospective)
    assert result.status == "void" and result.players == {}
    assert result.model_version == "phase_c_control_components_v1"
    historical, path = _inputs(tmp_path / "historical", repaired=False, gameweek=6)
    # A canonical file can be replaced; the frozen handoff then identifies the same forecast.
    archived = (
        Path(addressable(historical["handoff_root"]))
        / "by-capture"
        / historical["week"]["forecast_snapshot_id"]
    )
    archived.mkdir(parents=True)
    content = path.read_bytes()
    Path(addressable(path)).rename(archived / f"{hashlib.sha256(content).hexdigest()}.json")
    valid = forward_week_details(**historical)
    assert valid.status == "valid" and all(v.defcon_forecast == 0 for v in valid.players.values())
    assert [v.defcon_scored for _, v in sorted(valid.players.items())] == [0, 2, 2, 2]


def test_absent_artifact_and_different_public_values_are_distinct(tmp_path: Path) -> None:
    inputs, path = _inputs(tmp_path, repaired=False, gameweek=6)
    inputs["week"]["expected_scaled"][0] += 1
    with pytest.raises(ValueError, match="every public forecast"):
        forward_week_details(**inputs)
    inputs["week"]["expected_scaled"][0] -= 1
    inputs["week"]["actual"][1] += 1
    with pytest.raises(ValueError, match="actual column"):
        forward_week_details(**inputs)
    path.unlink()
    assert forward_week_details(**inputs).status == "unavailable"


def test_repaired_model_also_requires_added_status_and_consistent_archive(tmp_path: Path) -> None:
    inputs, path = _inputs(tmp_path, repaired=True)
    document = json.loads(path.read_bytes())
    document["diagnostics"]["defcon_component_status"] = "refused"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert forward_week_details(**inputs).status == "void"
    document["diagnostics"]["defcon_component_status"] = "added"
    document["diagnostics"]["defcon_component"]["term_total"] += 1
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="total differs"):
        forward_week_details(**inputs)


def test_availability_flag_is_independent_of_missing_or_zero_stated_chance(tmp_path: Path) -> None:
    inputs, path = _inputs(tmp_path, repaired=False, gameweek=6)
    old = read_projection_handoff(path)
    # A doubtful player's stated chance is already zero and the forward is unmodelled.
    # Comparing chances cannot tell whether the captured availability rule cut the player.
    write_projection_handoff(
        path, replace(old, appearance_probability={101: 1.0, 102: 0.0, 103: 0.6})
    )
    result = forward_week_details(**inputs)
    assert result.players[102].left_alone is False
    assert result.players[102].appearance_probability == 0.0
    assert result.players[104].left_alone is True
    assert result.players[104].appearance_probability is None

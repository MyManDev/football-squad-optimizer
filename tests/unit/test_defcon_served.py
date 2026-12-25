"""The served defensive contribution term and the decision that returns appearances.

The declared reading's own checks are in ``test_defcon_reading.py``; its synthetic capture
is borrowed here so the served handoff is tested on the same labels the reading fits.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from tests.unit.test_defcon_reading import base, capture

from squadopt.application.defcon_component import candidate_handoff, served_handoff
from squadopt.data.errors import DataSourceError
from squadopt.data.snapshots import CapturedSnapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD, live_payload
from squadopt.live.recommendation import (
    APPEARANCE_RETURN_MODEL_VERSIONS,
    COMPONENT_DEFCON_MODEL_VERSIONS,
    IN_SEASON_CONTROL_MODEL_VERSIONS,
    InSeasonProjection,
    project,
    read_inputs,
    read_projection_handoff,
    write_projection_handoff,
)
from squadopt.prediction.appearance_return import APPEARANCE_RETURN_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import (
    DEFCON_CANDIDATE_VERSIONS,
    DEFCON_DECLARATION_SHA256,
    DEFCON_SERVED_VERSIONS,
)
from squadopt.prediction.elite_evidence import (
    COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
    COMPONENT_ELITE_MODEL_VERSION,
)
from squadopt.prediction.in_season import (
    IN_SEASON_FEATURE_CONTRACT_VERSION,
    IN_SEASON_MODEL_VERSION,
)

SERVED = DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
# Chances that leave the fit players room, so a returned appearance is a finite step.
ROOM = {101: 1.0, 102: 0.8, 103: 0.6, 104: 0.5}


def _spacious(snapshot: CapturedSnapshot) -> InSeasonProjection:
    return replace(base(snapshot), appearance_probability=ROOM)


# --- the served handoff ------------------------------------------------------


def test_the_served_handoff_adds_the_declared_term_under_a_promoted_name(
    tmp_path: Path,
) -> None:
    snapshot = capture(tmp_path)
    original = base(snapshot)

    served = served_handoff(snapshot, original)

    assert served.model_version == SERVED
    assert served.model_version in IN_SEASON_CONTROL_MODEL_VERSIONS
    assert served.feature_contract_version == original.feature_contract_version
    assert served.appearance_probability == original.appearance_probability
    # Every outfield player earned the award in each of five prior fixtures, so the rate
    # is one and the term is the chance of appearing times the award.
    assert served.expected_points[101] == original.expected_points[101]
    assert served.expected_points[102] == pytest.approx(3.0 + 0.8 * 2)
    assert served.expected_points[103] == pytest.approx(4.0 + 0.9 * 2)
    assert served.expected_points[104] == pytest.approx(5.0 + 0.7 * 2)
    assert original.expected_points[102] == 3.0
    component: Any = served.diagnostics["defcon_component"]
    assert served.diagnostics["defcon_component_status"] == "added"
    assert component["declaration_sha256"] == DEFCON_DECLARATION_SHA256
    assert component["base_fingerprint"] == original.fingerprint
    assert component["base_model_version"] == COMPONENT_MODEL_VERSION
    assert component["fitted_gameweeks"] == [1, 2, 3, 4, 5]
    assert component["left_out_gameweeks"] == []
    assert component["position_appearances"]["DEF"] == 5
    assert component["players_with_a_term"] == 3
    assert component["term_total"] == pytest.approx(2 * (0.8 + 0.9 + 0.7))


def test_the_served_arithmetic_is_the_readings_and_the_name_is_not(tmp_path: Path) -> None:
    snapshot = capture(tmp_path, double=True)
    original = base(snapshot)

    served = served_handoff(snapshot, original)
    candidate = candidate_handoff(snapshot, original, declaration_sha256=DEFCON_DECLARATION_SHA256)

    assert dict(served.expected_points) == pytest.approx(dict(candidate.expected_points))
    assert served.model_version != candidate.model_version
    assert candidate.model_version == DEFCON_CANDIDATE_VERSIONS[COMPONENT_MODEL_VERSION]
    assert candidate.model_version not in IN_SEASON_CONTROL_MODEL_VERSIONS
    assert served.augmentation_fingerprint != candidate.augmentation_fingerprint
    assert served.fingerprint != candidate.fingerprint


def test_the_served_handoff_reads_back_through_the_consumers_reader(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    served = served_handoff(snapshot, base(snapshot))

    path = write_projection_handoff(tmp_path / "served.json", served)

    reread = read_projection_handoff(path)
    assert reread.fingerprint == served.fingerprint
    assert reread.model_version == SERVED
    assert reread.augmentation_fingerprint == served.augmentation_fingerprint


def test_a_carry_over_base_travels_unchanged_and_says_so(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    carried = InSeasonProjection(
        "2026-27",
        6,
        snapshot.metadata.snapshot_id,
        "component",
        IN_SEASON_MODEL_VERSION,
        IN_SEASON_FEATURE_CONTRACT_VERSION,
        {101: 2.0, 102: 3.0, 103: 4.0, 104: 5.0},
    )

    served = served_handoff(snapshot, carried)

    assert served.model_version == IN_SEASON_MODEL_VERSION
    assert dict(served.expected_points) == dict(carried.expected_points)
    assert served.augmentation_fingerprint is None
    assert served.diagnostics["defcon_component_status"] == "not_defined"


def test_another_season_is_left_alone_before_the_capture_is_read(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    later = replace(base(snapshot), season="2027-28")

    served = served_handoff(CapturedSnapshot(snapshot.metadata, {}), later)

    assert served.model_version == COMPONENT_MODEL_VERSION
    assert served.diagnostics["defcon_component_status"] == "not_defined"


def test_a_capture_that_cannot_give_the_term_publishes_the_base(tmp_path: Path) -> None:
    def change(documents: dict[str, Any]) -> None:
        entry = documents[live_payload(1)]["elements"][1]
        entry["explain"].append(entry["explain"][0])

    snapshot = capture(tmp_path, change=change)
    original = base(snapshot)

    served = served_handoff(snapshot, original)

    assert served.model_version == COMPONENT_MODEL_VERSION
    assert dict(served.expected_points) == dict(original.expected_points)
    assert served.augmentation_fingerprint is None
    assert served.diagnostics["defcon_component_status"] == "refused"
    assert "DefconInputError" in str(served.diagnostics["defcon_component_refusal"])


def test_a_week_played_but_not_yet_checked_is_left_out_and_named(tmp_path: Path) -> None:
    def change(documents: dict[str, Any]) -> None:
        documents[BOOTSTRAP_PAYLOAD]["events"][4]["data_checked"] = False

    snapshot = capture(tmp_path, change=change)
    original = base(snapshot)

    served = served_handoff(snapshot, original)

    component: Any = served.diagnostics["defcon_component"]
    assert served.model_version == SERVED
    assert component["fitted_gameweeks"] == [1, 2, 3, 4]
    assert component["left_out_gameweeks"] == [5]
    assert component["position_appearances"]["DEF"] == 4
    assert live_payload(5) not in component["input_hashes"]
    # The reading itself still refuses such a capture; only the served handoff goes on.
    with pytest.raises(ValueError, match="not settled"):
        candidate_handoff(snapshot, original, declaration_sha256=DEFCON_DECLARATION_SHA256)


def test_the_top_100_base_keeps_its_evidence_identity(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    elite = replace(
        base(snapshot),
        model_version=COMPONENT_ELITE_MODEL_VERSION,
        feature_contract_version=COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
        evidence_fingerprint="e" * 64,
    )

    served = served_handoff(snapshot, elite)

    assert served.model_version == DEFCON_SERVED_VERSIONS[COMPONENT_ELITE_MODEL_VERSION]
    assert served.model_version in IN_SEASON_CONTROL_MODEL_VERSIONS
    assert served.evidence_fingerprint == "e" * 64
    assert served.feature_contract_version == COMPONENT_ELITE_FEATURE_CONTRACT_VERSION
    path = write_projection_handoff(tmp_path / "elite.json", served)
    assert read_projection_handoff(path).fingerprint == served.fingerprint


# --- the identity a served version must carry --------------------------------


def test_the_served_names_are_the_ones_that_return_appearances() -> None:
    assert set(COMPONENT_DEFCON_MODEL_VERSIONS) == set(DEFCON_SERVED_VERSIONS.values())
    assert APPEARANCE_RETURN_MODEL_VERSIONS == COMPONENT_DEFCON_MODEL_VERSIONS
    assert not set(DEFCON_CANDIDATE_VERSIONS.values()) & set(IN_SEASON_CONTROL_MODEL_VERSIONS)
    assert not set(DEFCON_SERVED_VERSIONS.values()) & set(DEFCON_CANDIDATE_VERSIONS.values())


@pytest.mark.parametrize(
    "change",
    [
        {"augmentation_fingerprint": None},
        {"feature_contract_version": COMPONENT_ELITE_FEATURE_CONTRACT_VERSION},
        {"evidence_fingerprint": "e" * 64},
    ],
)
def test_a_served_name_without_its_identity_is_refused(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    snapshot = capture(tmp_path)
    served = served_handoff(snapshot, base(snapshot))

    with pytest.raises(DataSourceError, match="defensive contribution term"):
        replace(served, **change)


# --- the decision ------------------------------------------------------------


def test_a_served_handoff_returns_what_the_rule_removed_to_the_club(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    served = served_handoff(snapshot, _spacious(snapshot))
    inputs = read_inputs(snapshot, season="2026-27", gameweek=6)

    projection = project(inputs, in_season=served)

    table = projection.table.set_index("player_id")
    chance = table["appearance_probability"]
    # The doubtful defender keeps half of his stated chance and of his points.
    assert chance.loc[102] == pytest.approx(0.4)
    assert table.loc[102, "expected_points"] == pytest.approx((3.0 + 0.8 * 2) * 0.5)
    # The two fit outfield players take the 0.4 he lost; the keeper takes none of it.
    assert chance.loc[103] + chance.loc[104] == pytest.approx(0.6 + 0.5 + 0.4, abs=1e-9)
    assert chance.loc[103] > 0.6
    assert chance.loc[104] > 0.5
    assert chance.loc[101] == 1.0
    assert table.loc[101, "expected_points"] == 2.0
    # Points move with the chance: the points of an appearance are what they were.
    assert table.loc[103, "expected_points"] / chance.loc[103] == pytest.approx(
        (4.0 + 0.6 * 2) / 0.6
    )
    assert table.loc[104, "expected_points"] / chance.loc[104] == pytest.approx(
        (5.0 + 0.5 * 2) / 0.5
    )
    diagnostics = projection.diagnostics
    assert diagnostics["appearance_return_contract_version"] == (APPEARANCE_RETURN_CONTRACT_VERSION)
    assert diagnostics["appearance_return_removed"] == pytest.approx(0.4)
    assert diagnostics["appearance_return_returned"] == pytest.approx(0.4, abs=1e-9)
    assert diagnostics["appearance_return_players"] == 2
    assert diagnostics["model_version"] == SERVED


def test_a_handoff_published_before_the_rule_is_decided_as_it_was(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    original = _spacious(snapshot)
    inputs = read_inputs(snapshot, season="2026-27", gameweek=6)

    projection = project(inputs, in_season=original)

    table = projection.table.set_index("player_id")
    assert table.loc[102, "expected_points"] == pytest.approx(3.0 * 0.5)
    assert table.loc[103, "expected_points"] == 4.0
    assert table.loc[104, "expected_points"] == 5.0
    assert table.loc[103, "appearance_probability"] == 0.6
    assert "appearance_return_contract_version" not in projection.diagnostics


def test_the_readings_candidate_is_decided_without_the_return(tmp_path: Path) -> None:
    snapshot = capture(tmp_path)
    candidate = candidate_handoff(
        snapshot, _spacious(snapshot), declaration_sha256=DEFCON_DECLARATION_SHA256
    )
    inputs = read_inputs(snapshot, season="2026-27", gameweek=6)

    projection = project(inputs, in_season=candidate)

    table = projection.table.set_index("player_id")
    assert table.loc[103, "expected_points"] == pytest.approx(4.0 + 0.6 * 2)
    assert table.loc[103, "appearance_probability"] == 0.6
    assert "appearance_return_contract_version" not in projection.diagnostics


def test_the_term_of_one_match_is_added_to_the_next_match(tmp_path: Path) -> None:
    """A club with no match this week: its next match is completed with the declared term
    once, at the chance the base states for that match, and this week is unchanged."""

    snapshot = capture(tmp_path)
    # Three players worth nothing this week, as a club without a match is, with a chance of
    # nought so the week's own term leaves them there.
    idle = replace(
        base(snapshot),
        expected_points={101: 0.0, 102: 0.0, 103: 0.0, 104: 5.0},
        appearance_probability={101: 0.0, 102: 0.0, 103: 0.0, 104: 0.7},
    )
    original = replace(
        idle,
        next_match_expected_points={101: 1.0, 102: 1.5, 103: 2.5},
        next_match_appearance_probability={101: 0.9, 102: 0.4, 103: 0.6},
    )

    served = served_handoff(snapshot, original)
    plain = served_handoff(snapshot, idle)

    assert served.model_version == SERVED
    assert served.next_match_expected_points is not None
    # A goalkeeper earns no term.
    assert served.next_match_expected_points[101] == 1.0
    assert served.next_match_expected_points[102] == pytest.approx(1.5 + 0.4 * 2)
    assert served.next_match_expected_points[103] == pytest.approx(2.5 + 0.6 * 2)
    assert served.next_match_appearance_probability == original.next_match_appearance_probability
    component: Any = served.diagnostics["defcon_component"]
    assert component["next_match_term_total"] == pytest.approx(0.4 * 2 + 0.6 * 2)
    assert dict(served.expected_points) == dict(plain.expected_points)
    assert plain.next_match_expected_points is None
    assert "next_match_term_total" not in plain.diagnostics["defcon_component"]  # type: ignore[operator]
    # The candidate of the reading completes it the same way.
    candidate = candidate_handoff(snapshot, original, declaration_sha256=DEFCON_DECLARATION_SHA256)
    assert dict(candidate.next_match_expected_points or {}) == dict(
        served.next_match_expected_points
    )
    terms: Any = candidate.diagnostics["defcon_component"]
    assert terms["next_match_terms"] == pytest.approx({"101": 0.0, "102": 0.8, "103": 1.2})

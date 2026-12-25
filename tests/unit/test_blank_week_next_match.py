"""A club with no match in the decided gameweek, valued at its next match in the weeks after.

The decided week's numbers are the operational control's and stay exactly as they are: a
club that does not play is worth nothing this week. What changes is a longer plan's later
weeks. They used to be this week's number times a fixture ratio, and a zero times anything
is zero, so a three- or five-week plan never bought such a club's players for the weeks
after the blank one. The handoff now states what one match of the club's next gameweek is
worth to each of its players, the live path decides it through the same availability steps
as this week's numbers, and a later week reads it times its own fixture count.

The calendar here is synthetic, as in ``test_projection_horizon_builder``: gameweek 2 leaves
clubs 1 and 2 without a match, club 1 plays twice in gameweek 3, and both are idle again in 4.
"""

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from tests.unit.test_live_recommendation import SEASON, _bootstrap, _elements
from tests.unit.test_projection_horizon_builder import (
    CLUB_OF_PLAYER,
    PLAYER_CODES,
    _capture,
    _fixture,
)

from squadopt.application.advice import (
    WINDOW_NEXT_MATCH_LIMIT,
    WINDOW_STATED_LIMITS,
    window_stated_limits,
)
from squadopt.contracts.handoff_versions import (
    COMPONENT_FEATURE_CONTRACT_VERSION,
    DEFCON_SERVED_VERSIONS,
)
from squadopt.data.errors import DataSourceError
from squadopt.live.horizon import (
    HORIZON_POST_PROCESSING_CONTRACT_VERSION,
    NEXT_MATCH_POST_PROCESSING_CONTRACT_VERSION,
    NEXT_MATCH_SCALING_RULE_VERSION,
    build_projection_horizon,
)
from squadopt.live.recommendation import (
    APPEARANCE_RETURN_MODEL_VERSIONS,
    InSeasonProjection,
    project,
    read_inputs,
    read_projection_handoff,
    write_projection_handoff,
)
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.in_season import (
    IN_SEASON_FEATURE_CONTRACT_VERSION,
    IN_SEASON_MODEL_VERSION,
)

FOUR_EVENTS = [
    {"id": week, "deadline_time": f"2026-08-{20 + week:02d}T17:30:00Z", "finished": False}
    for week in (1, 2, 3, 4)
]
IDLE = (1, 2)
IDLE_PLAYERS = tuple(player for player in PLAYER_CODES if CLUB_OF_PLAYER[player] in IDLE)
PLAYING = tuple(player for player in PLAYER_CODES if CLUB_OF_PLAYER[player] not in IDLE)
NEXT_MATCH = {player: 2.0 + index / 10.0 for index, player in enumerate(IDLE_PLAYERS)}
GOALKEEPERS = {int(record["code"]) for record in _elements() if record["element_type"] == 1}


FOUR_WEEKS = {
    1: ((1, 2), (3, 4), (5, 6)),
    2: ((3, 4), (5, 6)),
    3: ((1, 2), (3, 4), (5, 6), (1, 6)),
    4: ((3, 4), (5, 6)),
}
#: Clubs 1 and 2 are idle in gameweeks 2 and 3 and play again in 4.
IDLE_TWICE = {
    1: ((1, 2), (3, 4), (5, 6)),
    2: ((3, 4), (5, 6)),
    3: ((3, 4), (5, 6)),
    4: ((1, 2), (3, 4), (5, 6)),
}


def _four_weeks(weeks: dict[int, tuple[tuple[int, int], ...]] = FOUR_WEEKS) -> bytes:
    records = []
    identifier = 0
    for week, pairs in weeks.items():
        for home, away in pairs:
            identifier += 1
            records.append(_fixture(identifier, week, home, away))
    return json.dumps(records).encode("utf-8")


def _snapshot(
    tmp_path: Path,
    *,
    flags: dict[int, tuple[str, int | None]] | None = None,
    weeks: dict[int, tuple[tuple[int, int], ...]] = FOUR_WEEKS,
) -> Any:
    elements = _elements()
    for record in elements:
        if flags and int(record["code"]) in flags:
            record["status"], record["chance_of_playing_next_round"] = flags[int(record["code"])]
    return _capture(
        tmp_path,
        fixtures=_four_weeks(weeks),
        bootstrap=_bootstrap(events=FOUR_EVENTS, elements=elements),
    )


def _handoff(
    snapshot: Any, *, next_match: dict[int, float] | None = NEXT_MATCH
) -> InSeasonProjection:
    return InSeasonProjection(
        season=SEASON,
        gameweek=2,
        source_snapshot_id=snapshot.metadata.snapshot_id,
        model_name="squadopt-deterministic-baseline",
        model_version=IN_SEASON_MODEL_VERSION,
        feature_contract_version=IN_SEASON_FEATURE_CONTRACT_VERSION,
        expected_points={
            int(player): (0.0 if CLUB_OF_PLAYER[int(player)] in IDLE else 5.0)
            for player in PLAYER_CODES
        },
        next_match_expected_points=next_match,
    )


def _served(snapshot: Any, *, chances: dict[int, float]) -> InSeasonProjection:
    """The handoff as the served component model states it, with every appearance chance."""

    return replace(
        _handoff(snapshot),
        model_version=DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION],
        feature_contract_version=COMPONENT_FEATURE_CONTRACT_VERSION,
        augmentation_fingerprint="c" * 64,
        appearance_probability={
            player: (0.0 if player in IDLE_PLAYERS else 0.8) for player in PLAYER_CODES
        },
        next_match_appearance_probability=chances,
    )


def _points(horizon: Any, gameweek: int) -> dict[int, float]:
    rows = horizon.table.loc[horizon.table["gameweek"] == gameweek]
    return dict(
        zip(
            (int(player) for player in rows["player_id"]),
            (float(points) for points in rows["expected_points"]),
            strict=True,
        )
    )


# --- the longer plan's later weeks ---------------------------------------------------


def test_the_decided_week_is_untouched_and_the_later_weeks_read_the_next_match(
    tmp_path: Path,
) -> None:
    snapshot = _snapshot(tmp_path)
    with_next = build_projection_horizon(
        snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot)
    )
    without = build_projection_horizon(
        snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot, next_match=None)
    )

    # The decided week is the control's, to the bit, with or without the addition.
    assert _points(with_next, 2) == _points(without, 2)
    assert all(_points(with_next, 2)[player] == 0.0 for player in IDLE_PLAYERS)
    third, fourth = _points(with_next, 3), _points(with_next, 4)
    for player in IDLE_PLAYERS:
        # Club 1 plays twice in gameweek 3 and club 2 once; neither plays in gameweek 4.
        matches = 2 if CLUB_OF_PLAYER[player] == 1 else 1
        assert third[player] == pytest.approx(NEXT_MATCH[player] * matches)
        assert fourth[player] == 0.0
    # Every club that plays now keeps today's relative rule exactly.
    for gameweek in (3, 4):
        reference = _points(without, gameweek)
        assert {p: _points(with_next, gameweek)[p] for p in PLAYING} == {
            p: reference[p] for p in PLAYING
        }
    # Without the number the idle clubs stay at zero, as they always did.
    assert all(_points(without, 3)[player] == 0.0 for player in IDLE_PLAYERS)


def test_the_horizon_names_the_rule_only_where_a_later_week_used_it(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path)
    used = build_projection_horizon(snapshot, (2, 3), season=SEASON, in_season=_handoff(snapshot))
    unused = build_projection_horizon(
        snapshot, (2, 3), season=SEASON, in_season=_handoff(snapshot, next_match=None)
    )
    one_week = build_projection_horizon(snapshot, (2,), season=SEASON, in_season=_handoff(snapshot))

    assert used.post_processing_contract_version == NEXT_MATCH_POST_PROCESSING_CONTRACT_VERSION
    assert NEXT_MATCH_SCALING_RULE_VERSION in used.post_processing_contract_version
    # A horizon the addition did not touch keeps the identity it always had.
    assert unused.post_processing_contract_version == HORIZON_POST_PROCESSING_CONTRACT_VERSION
    assert one_week.post_processing_contract_version == HORIZON_POST_PROCESSING_CONTRACT_VERSION
    assert used.horizon_fingerprint != unused.horizon_fingerprint


def test_two_builds_of_one_horizon_are_identical(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path)
    first, second = (
        build_projection_horizon(snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot))
        for _ in range(2)
    )
    assert first.horizon_fingerprint == second.horizon_fingerprint
    assert first.table.equals(second.table)


# --- the live path decides the next match as it decides this week ---------------------


def test_a_player_ruled_out_now_is_out_of_his_next_match_too(tmp_path: Path) -> None:
    injured, doubtful = IDLE_PLAYERS[1], IDLE_PLAYERS[2]
    snapshot = _snapshot(tmp_path, flags={injured: ("i", 0), doubtful: ("d", 50)})
    handoff = _handoff(snapshot)
    projection = project(read_inputs(snapshot, season=SEASON, gameweek=2), in_season=handoff)

    decided = projection.next_match_expected_points
    assert decided is not None
    assert set(decided) == set(IDLE_PLAYERS)
    assert decided[injured] == 0.0
    assert decided[doubtful] == pytest.approx(NEXT_MATCH[doubtful] * 0.5)
    for player in IDLE_PLAYERS:
        if player not in (injured, doubtful):
            assert decided[player] == NEXT_MATCH[player]
    # The decided week's table is not touched by it.
    plain = project(
        read_inputs(snapshot, season=SEASON, gameweek=2),
        in_season=_handoff(snapshot, next_match=None),
    )
    assert plain.next_match_expected_points is None
    assert projection.table.equals(plain.table)

    horizon = build_projection_horizon(snapshot, (2, 3), season=SEASON, in_season=handoff)
    third = _points(horizon, 3)
    assert third[injured] == 0.0
    assert third[doubtful] == pytest.approx(
        decided[doubtful] * (1 + (CLUB_OF_PLAYER[doubtful] == 1))
    )


def test_a_flagged_player_s_next_match_goes_to_his_fit_club_mates(tmp_path: Path) -> None:
    """Under a version that returns removed appearances, the next match is decided the same
    way: what a flagged player of an idle club loses goes to that club's fit players of his
    group, and nobody else moves."""

    club_one_outfield = [
        player
        for player in IDLE_PLAYERS
        if CLUB_OF_PLAYER[player] == 1 and player not in GOALKEEPERS
    ]
    flagged = club_one_outfield[0]
    snapshot = _snapshot(tmp_path, flags={flagged: ("d", 50)})
    chances = dict.fromkeys(IDLE_PLAYERS, 0.5)
    handoff = _served(snapshot, chances=chances)
    assert handoff.model_version in APPEARANCE_RETURN_MODEL_VERSIONS

    decided = project(
        read_inputs(snapshot, season=SEASON, gameweek=2), in_season=handoff
    ).next_match_expected_points
    assert decided is not None
    assert decided[flagged] == pytest.approx(NEXT_MATCH[flagged] * 0.5)
    lifted = [player for player in club_one_outfield[1:] if decided[player] > NEXT_MATCH[player]]
    assert lifted == club_one_outfield[1:]
    for player in IDLE_PLAYERS:
        if CLUB_OF_PLAYER[player] == 2 or player in GOALKEEPERS:
            assert decided[player] == NEXT_MATCH[player]
    # The group's appearances are whole again: what the flagged player lost, his mates took.
    before = sum(chances[player] for player in club_one_outfield)
    after = sum(
        chances[player] * decided[player] / NEXT_MATCH[player] for player in club_one_outfield
    )
    assert after == pytest.approx(before)


# --- the handoff contract -------------------------------------------------------------


def test_an_empty_mapping_states_nothing_and_keeps_the_fingerprint(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path)
    plain = _handoff(snapshot, next_match=None)
    empty = _handoff(snapshot, next_match={})
    assert empty.next_match_expected_points is None
    assert empty.fingerprint == plain.fingerprint


def test_the_next_match_is_part_of_the_identity_and_round_trips(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path / "capture")
    plain = _handoff(snapshot, next_match=None)
    stated = _served(snapshot, chances=dict.fromkeys(IDLE_PLAYERS, 0.5))
    assert _handoff(snapshot).fingerprint != plain.fingerprint

    written = write_projection_handoff(tmp_path / "stated.json", stated)
    document = json.loads(written.read_text(encoding="utf-8"))
    assert set(document["next_match_expected_points"]) == {str(p) for p in IDLE_PLAYERS}
    assert set(document["next_match_appearance_probability"]) == {str(p) for p in IDLE_PLAYERS}
    reread = read_projection_handoff(written)
    assert reread.fingerprint == stated.fingerprint
    assert dict(reread.next_match_expected_points or {}) == NEXT_MATCH

    # A file from before the field, like any week every club plays, has neither key.
    old = json.loads(write_projection_handoff(tmp_path / "plain.json", plain).read_text("utf-8"))
    assert "next_match_expected_points" not in old
    assert "next_match_appearance_probability" not in old
    assert read_projection_handoff(tmp_path / "plain.json").next_match_expected_points is None


@pytest.mark.parametrize(
    ("points", "chances", "message"),
    [
        ({9999: 1.0}, None, "gives no expected points"),
        ({IDLE_PLAYERS[0]: -0.5}, None, "not negative"),
        ({IDLE_PLAYERS[0]: math.nan}, None, "not negative"),
        ({IDLE_PLAYERS[0]: 1.0}, {IDLE_PLAYERS[0]: 1.5}, "lies in"),
        ({IDLE_PLAYERS[0]: 1.0}, {IDLE_PLAYERS[1]: 0.5}, "no next-match points"),
        (None, {IDLE_PLAYERS[0]: 0.5}, "no next-match points"),
        ({PLAYING[0]: 1.0}, None, "worth 5.0 this week"),
    ],
)
def test_a_malformed_next_match_is_refused(
    tmp_path: Path,
    points: dict[int, float] | None,
    chances: dict[int, float] | None,
    message: str,
) -> None:
    snapshot = _snapshot(tmp_path)
    with pytest.raises(DataSourceError, match=message):
        replace(
            _handoff(snapshot, next_match=None),
            next_match_expected_points=points,
            next_match_appearance_probability=chances,
        )


def test_a_window_that_never_reads_the_next_match_keeps_its_identity(tmp_path: Path) -> None:
    """Idle again in the window's only later week: no number changes, so neither does the
    identity nor the fingerprint. One week further the next match is read, and named."""

    snapshot = _snapshot(tmp_path, weeks=IDLE_TWICE)
    stated = build_projection_horizon(snapshot, (2, 3), season=SEASON, in_season=_handoff(snapshot))
    plain = build_projection_horizon(
        snapshot, (2, 3), season=SEASON, in_season=_handoff(snapshot, next_match=None)
    )
    assert stated.table.equals(plain.table)
    assert stated.post_processing_contract_version == HORIZON_POST_PROCESSING_CONTRACT_VERSION
    assert stated.horizon_fingerprint == plain.horizon_fingerprint

    longer = build_projection_horizon(
        snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot)
    )
    assert longer.post_processing_contract_version == NEXT_MATCH_POST_PROCESSING_CONTRACT_VERSION
    assert all(_points(longer, 4)[player] == NEXT_MATCH[player] for player in IDLE_PLAYERS)


def test_a_next_match_every_player_is_ruled_out_of_keeps_the_identity(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path, flags=dict.fromkeys(IDLE_PLAYERS, ("i", 0)))
    stated = build_projection_horizon(
        snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot)
    )
    plain = build_projection_horizon(
        snapshot, (2, 3, 4), season=SEASON, in_season=_handoff(snapshot, next_match=None)
    )
    assert stated.table.equals(plain.table)
    assert stated.post_processing_contract_version == HORIZON_POST_PROCESSING_CONTRACT_VERSION


def test_without_next_match_chances_the_rule_applies_and_nothing_is_returned(
    tmp_path: Path,
) -> None:
    """A producer that states next-match points but no chance for them: the availability rule
    still applies, and the return, which moves chances, has none to move."""

    flagged = next(
        player
        for player in IDLE_PLAYERS
        if CLUB_OF_PLAYER[player] == 1 and player not in GOALKEEPERS
    )
    snapshot = _snapshot(tmp_path, flags={flagged: ("d", 50)})
    handoff = replace(
        _served(snapshot, chances=dict.fromkeys(IDLE_PLAYERS, 0.5)),
        next_match_appearance_probability=None,
    )
    decided = project(
        read_inputs(snapshot, season=SEASON, gameweek=2), in_season=handoff
    ).next_match_expected_points
    assert decided is not None
    assert decided[flagged] == pytest.approx(NEXT_MATCH[flagged] * 0.5)
    assert all(
        decided[player] == NEXT_MATCH[player] for player in IDLE_PLAYERS if player != flagged
    )


def test_the_window_says_how_an_idle_club_is_read(tmp_path: Path) -> None:
    """The window's stated limits name the rule its numbers were made by: an idle club read
    from its next match where the projection gives one, and at zero otherwise."""

    snapshot = _snapshot(tmp_path)
    inputs = read_inputs(snapshot, season=SEASON, gameweek=2)
    stated = window_stated_limits(project(inputs, in_season=_handoff(snapshot)))
    plain = window_stated_limits(project(inputs, in_season=_handoff(snapshot, next_match=None)))
    assert stated[0] == WINDOW_NEXT_MATCH_LIMIT
    assert plain[0] == WINDOW_STATED_LIMITS[0]
    assert stated[1:] == plain[1:]

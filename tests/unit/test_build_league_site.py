"""The league-site builder's two pure decisions: whose score, and from which week.

Both are tested over hand-built payload bytes rather than a capture on disk, because
``data/snapshots/`` is gitignored â€” a test that needed a real capture would pass on the
machine that produced one and fail everywhere else.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from scripts.build_league_site import (
    last_scored_gameweek,
    member_points,
    resolve_live_snapshot_id,
)
from tests.unit.test_early_results import OFFICIAL, SHORT, early_payloads

from squadopt.application.league_publication import (
    published_member_points,
    published_standings,
)
from squadopt.application.league_views import MemberStanding, _rank_movement
from squadopt.data.errors import DataError
from squadopt.data.snapshots import write_snapshot
from squadopt.data.sources.fpl_live import (
    LeagueStanding,
    entry_history_payload,
    entry_picks_payload,
)
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER


def _history(rows: list[dict[str, Any]]) -> bytes:
    return json.dumps({"chips": [], "current": rows}).encode("utf-8")


def _events(rows: list[dict[str, Any]]) -> bytes:
    return json.dumps({"events": rows}).encode("utf-8")


def test_each_member_is_scored_from_their_own_history() -> None:
    payloads = {
        "entry-11-history.json": _history(
            [
                {"event": 1, "points": 73, "total_points": 73},
                {"event": 2, "points": 51, "total_points": 124},
            ]
        ),
        "entry-22-history.json": _history([{"event": 1, "points": 46, "total_points": 46}]),
    }

    scores = member_points(payloads, [11, 22], gameweek=1)

    assert {entry: week.points for entry, week in scores.items()} == {11: 73, 22: 46}
    assert scores[11].total_points == 73


def test_a_member_the_capture_does_not_cover_is_omitted_rather_than_zeroed() -> None:
    """Omission becomes a null on the page; a zero would claim they scored nothing."""

    payloads = {"entry-11-history.json": _history([{"event": 1, "points": 73, "total_points": 73}])}

    scores = member_points(payloads, [11, 22], gameweek=1)

    assert 22 not in scores
    assert set(scores) == {11}


def test_a_member_who_has_not_played_the_asked_week_is_omitted() -> None:
    payloads = {"entry-11-history.json": _history([{"event": 1, "points": 73, "total_points": 73}])}

    assert member_points(payloads, [11], gameweek=2) == {}


@pytest.mark.parametrize(
    ("events", "before", "expected"),
    [
        ([{"id": 1, "finished": True, "data_checked": True}], 2, 1),
        # Finished but unchecked: bonus has not landed, so the week is not publishable.
        ([{"id": 1, "finished": True, "data_checked": False}], 2, None),
        # Building for the week that just scored: its own points are not "last week's".
        ([{"id": 1, "finished": True, "data_checked": True}], 1, None),
        (
            [
                {"id": 1, "finished": True, "data_checked": True},
                {"id": 2, "finished": True, "data_checked": True},
                {"id": 3, "finished": False, "data_checked": False},
            ],
            3,
            2,
        ),
    ],
)
def test_the_published_week_is_the_last_final_one_before_the_build(
    events: list[dict[str, Any]], before: int, expected: int | None
) -> None:
    assert last_scored_gameweek(_events(events), before=before) == expected


def test_the_table_moves_to_a_week_whose_matches_are_over_before_the_games_check() -> None:
    """Built for gameweek 3 with every match of gameweek 2 finished and its event not
    yet finished: the game has applied no substitution, so each member's week is scored
    from the picks they named and the total is the checked week before plus that net."""

    week, scores = published_member_points(early_payloads(entry_ids=(11, 22)), [11, 22], before=3)

    assert week == 2 and sorted(scores) == [11, 22]
    assert scores[11].points == OFFICIAL and scores[11].points > SHORT
    assert scores[11].transfer_cost == 4
    assert scores[11].total_points == 60 + OFFICIAL - 4


def test_the_table_stays_on_the_checked_week_when_a_member_cannot_be_scored() -> None:
    payloads = early_payloads(entry_ids=(11, 22), without_picks=(22,))

    week, scores = published_member_points(payloads, [11, 22], before=3)

    assert week == 1 and {entry: row.total_points for entry, row in scores.items()} == {
        11: 60,
        22: 60,
    }


def test_the_table_reads_the_histories_once_the_game_has_finalised_the_week() -> None:
    week, scores = published_member_points(early_payloads(event_finished=True), [11], before=3)

    assert week == 2 and scores[11].points == SHORT


@pytest.mark.parametrize(
    "options", [{"matches_over": False}, {"event_finished": True, "checked": True}]
)
def test_the_table_is_unchanged_while_a_week_is_played_and_after_its_check(
    options: dict[str, Any],
) -> None:
    payloads = early_payloads(**options)

    week, scores = published_member_points(payloads, [11], before=3)

    expected = 2 if options.get("checked") else 1
    assert week == expected
    assert scores == member_points(payloads, [11], gameweek=expected)


def test_no_week_is_published_before_any_is_over() -> None:
    payloads = early_payloads(gameweek=1, matches_over=False)

    assert published_member_points(payloads, [11], before=2) == (None, {})


def _page(*members: tuple[int, int, int | None]) -> tuple[LeagueStanding, ...]:
    """The standings page as the game last wrote it: entry, rank, last rank."""

    return tuple(
        LeagueStanding(
            entry_id=entry,
            entry_name=f"Team {entry}",
            player_name=f"Manager {entry}",
            rank=rank,
            rank_sort=rank,
            last_rank=last_rank,
        )
        for entry, rank, last_rank in members
    )


def _with_history_week(
    payloads: dict[str, bytes], entry_id: int, *, total: int, points: int
) -> dict[str, bytes]:
    """The same capture with one member's first week rewritten."""

    name = entry_history_payload(entry_id)
    document = json.loads(payloads[name])
    document["current"][0].update({"points": points, "total_points": total})
    return {**payloads, name: json.dumps(document).encode("utf-8")}


def _movement(place: tuple[int, int | None]) -> tuple[str, int | None]:
    return _rank_movement(
        MemberStanding(
            entry_id=1, team_name="Team", manager_name="Manager", rank=place[0], last_rank=place[1]
        )
    )


def test_an_early_week_orders_the_table_by_its_totals_and_keeps_the_page_as_last_place() -> None:
    """The standings page still says gameweek 1: member 11 first on 70, member 22 second
    on 60. Gameweek 2's matches are over and both score the same week, but member 11
    paid a hit of 20, so member 22 passes them. The page's rank becomes the last rank
    and the movement the table shows comes out of that pair."""

    payloads = _with_history_week(
        early_payloads(entry_ids=(11, 22), cost=0), 11, total=70, points=70
    )
    picks = json.loads(payloads[entry_picks_payload(11, 2)])
    picks["entry_history"]["event_transfers_cost"] = 20
    payloads[entry_picks_payload(11, 2)] = json.dumps(picks).encode("utf-8")
    page = _page((11, 1, 2), (22, 2, 1))

    week, scores, places = published_standings(payloads, [11, 22], page, before=3)

    assert week == 2
    assert scores[11].total_points == 70 + OFFICIAL - 20
    assert scores[22].total_points == 60 + OFFICIAL
    assert places == {22: (1, 2), 11: (2, 1)}
    assert _movement(places[22]) == ("up", 1)
    assert _movement(places[11]) == ("down", 1)


def test_an_early_week_tie_keeps_the_standings_pages_order() -> None:
    """Both members reach the same total. The page lists member 22 first, so member 22
    stays first, and neither has moved."""

    payloads = early_payloads(entry_ids=(11, 22))
    page = _page((22, 1, 1), (11, 2, 2))

    week, scores, places = published_standings(payloads, [11, 22], page, before=3)

    assert week == 2 and scores[11].total_points == scores[22].total_points
    assert places == {22: (1, 1), 11: (2, 2)}
    assert _movement(places[22]) == ("same", 0)
    assert _movement(places[11]) == ("same", 0)


def test_a_standings_row_without_a_score_leaves_the_table_on_the_checked_week() -> None:
    """Member 33 is on the standings page and the capture cannot score their week. A
    table cannot be ordered around a missing total, so nothing moves: the week, the
    scores and the places are the checked week's."""

    payloads = early_payloads(entry_ids=(11, 22))
    page = _page((11, 1, 2), (22, 2, 1), (33, 3, 3))

    week, scores, places = published_standings(payloads, [11, 22, 33], page, before=3)

    assert week == 1
    assert scores == member_points(payloads, [11, 22, 33], gameweek=1)
    assert places == {11: (1, 2), 22: (2, 1), 33: (3, 3)}


def test_a_finalised_week_the_game_has_not_checked_is_ordered_the_same_way() -> None:
    """The event says finished and the check has not landed: the points come from the
    histories, the standings page is still a week behind, and the places follow the
    same rule."""

    payloads = early_payloads(entry_ids=(11, 22), event_finished=True)
    history = json.loads(payloads[entry_history_payload(22)])
    history["current"][-1]["total_points"] += 30
    payloads[entry_history_payload(22)] = json.dumps(history).encode("utf-8")
    page = _page((11, 1, 1), (22, 2, 2))

    week, scores, places = published_standings(payloads, [11, 22], page, before=3)

    assert week == 2 and scores[22].total_points > scores[11].total_points
    assert places == {22: (1, 2), 11: (2, 1)}


@pytest.mark.parametrize(
    "options", [{"matches_over": False}, {"event_finished": True, "checked": True}]
)
def test_the_checked_weeks_places_are_the_standings_pages_own(options: dict[str, Any]) -> None:
    """While the points belong to the last checked week the page's rank and last rank
    are published as they are, whatever the totals say."""

    payloads = early_payloads(entry_ids=(11, 22), **options)
    page = _page((22, 1, 5), (11, 2, None))

    week, scores, places = published_standings(payloads, [11, 22], page, before=3)

    expected = 2 if options.get("checked") else 1
    assert week == expected
    assert scores == member_points(payloads, [11, 22], gameweek=expected)
    assert places == {22: (1, 5), 11: (2, None)}


def test_the_pool_mapper_runs_render_member_only() -> None:
    """A pool worker rebuilds the batch's context itself, so the mapper must refuse any
    function but ``render_member`` rather than silently running its own."""

    import functools
    from concurrent.futures import ThreadPoolExecutor

    from scripts.build_league_site import pool_mapper

    from squadopt.application.league_views import render_member

    with ThreadPoolExecutor(max_workers=1) as executor:
        mapper = pool_mapper(executor)
        with pytest.raises(ValueError, match="render_member only"):
            mapper(len, [])  # type: ignore[arg-type]
        bound = functools.partial(
            render_member, provider=None, inputs=None, projection=None, rules=None
        )
        assert list(mapper(bound, [])) == []  # type: ignore[arg-type]


def test_the_league_tree_is_built_from_the_latest_live_capture(tmp_path: Path) -> None:
    """A cohort capture must not win the selection on the strength of its name.

    Top-100 and elite-picks captures share the snapshot root and their identifiers sort
    after every ``fpl-live`` one, so "the last directory" is not "the latest capture".
    Only a live capture carries the entry histories and standings the tree is built from.
    """

    live = write_snapshot(
        tmp_path,
        source="fpl-live",
        captured_at_utc="2026-08-21T15:00:00Z",
        payloads={"bootstrap-static.json": b"{}"},
    ).snapshot_id
    cohort = write_snapshot(
        tmp_path,
        source="fpl-top100",
        captured_at_utc="2026-01-01T12:00:00Z",
        payloads={"league-352490-standings-page-1.json": b"{}"},
    ).snapshot_id

    assert resolve_live_snapshot_id(tmp_path, None, capture_reader=FILE_CAPTURE_READER) == live
    # Naming a capture is the operator's own choice and is checked against them all.
    assert resolve_live_snapshot_id(tmp_path, cohort, capture_reader=FILE_CAPTURE_READER) == cohort


def test_a_root_holding_no_live_capture_names_what_is_missing(tmp_path: Path) -> None:
    write_snapshot(
        tmp_path,
        source="fpl-elite-picks",
        captured_at_utc="2026-08-21T15:00:00Z",
        payloads={"league-352490-standings-page-1.json": b"{}"},
    )

    with pytest.raises(DataError, match="No fpl-live"):
        resolve_live_snapshot_id(tmp_path, None, capture_reader=FILE_CAPTURE_READER)


def test_a_refused_advice_record_names_the_escape_a_deadline_needs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The record refuses a week it already holds, and the refusal has to be actionable.

    The published files are already on disk when this fires: only the record refused. An
    operator reading it minutes before a deadline must be told what to do next, or they
    will improvise â€” and every improvisation here (deleting the record, pointing the build
    somewhere else) destroys the evidence the record exists to be.
    """

    import sys

    import scripts.build_league_site as build_league_site

    from squadopt.application.advice_record import AdviceRecordConflictError
    from squadopt.data.capture import CaptureReader

    def refuse(root: Path, requested: str | None, *, capture_reader: CaptureReader) -> str:
        raise AdviceRecordConflictError("advice/101/saf-puan/1.json: published_sha256 moved")

    monkeypatch.setattr(build_league_site, "resolve_live_snapshot_id", refuse)
    monkeypatch.setattr(sys, "argv", ["build_league_site", "--league", "352490"])

    assert build_league_site.main() == 1

    printed = capsys.readouterr().err
    assert "published_sha256 moved" in printed
    assert "--no-advice-record" in printed
    assert "scripts.run_week" in printed


def _by_hand_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *extra: str
) -> tuple[Any, list[dict[str, Any]]]:
    """``build_league_site.main`` up to the solve, with the capture and the build faked.

    Returns the module and the list each ``league_mapper`` call appends its keyword
    arguments to; the mapper hands back a build whose one member had two three-week
    searches, one answered by native HiGHS and one fallen back.
    """

    import sys
    from contextlib import contextmanager
    from types import SimpleNamespace

    import scripts.build_league_site as build_league_site

    from squadopt.planning.native_highs import (
        CP_SAT_BACKEND,
        NATIVE_BACKEND,
        NativeWindowOutcome,
    )

    prepared = SimpleNamespace(
        request=SimpleNamespace(snapshot_id="named-capture"),
        registrations=(101,),
        standings=(101,),
        season="2026-27",
        inputs=SimpleNamespace(deadline=SimpleNamespace(gameweek=8)),
        scored_gameweek=None,
        scored_members=0,
    )
    member = SimpleNamespace(
        entry_id=101,
        rendered=True,
        reason="",
        native_windows=(
            NativeWindowOutcome(3, NATIVE_BACKEND, "1.15.1", ""),
            NativeWindowOutcome(3, CP_SAT_BACKEND, "1.15.1", "The native solve did not prove"),
        ),
    )
    built = SimpleNamespace(
        report=SimpleNamespace(rendered_count=1, members=(member,), removed=(), files=()),
        top100_note="",
        purchase_prices_note="",
        legacy_tree=None,
    )
    mapped: list[dict[str, Any]] = []

    @contextmanager
    def mapper(request: Any, workers: int, **keywords: Any) -> Any:
        mapped.append(keywords)
        yield map

    monkeypatch.setattr(
        build_league_site, "resolve_live_snapshot_id", lambda *_, capture_reader: "named-capture"
    )
    monkeypatch.setattr(
        build_league_site, "prepare_league_publication", lambda _, *, capture_reader: prepared
    )
    monkeypatch.setattr(build_league_site, "leagues_beside", lambda *_, **__: ())
    monkeypatch.setattr(build_league_site, "league_mapper", mapper)
    monkeypatch.setattr(build_league_site, "publish_prepared_league", lambda *_, **__: built)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_league_site",
            "--league",
            "352490",
            "--snapshot-root",
            str(tmp_path),
            "--out",
            str(tmp_path / "out"),
            "--no-advice-record",
            *extra,
        ],
    )
    return build_league_site, mapped


def test_a_by_hand_build_refuses_a_native_child_without_the_pinned_highs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every window would otherwise fall back to CP-SAT in silence and publish plans the
    weekly run does not publish from the same capture."""

    build_league_site, mapped = _by_hand_build(monkeypatch, tmp_path)
    monkeypatch.setattr(build_league_site, "native_window_version", lambda: "1.14.0")

    assert build_league_site.main() == 1

    printed = capsys.readouterr().err
    assert "loads HiGHS 1.14.0" in printed
    assert "highspy==1.15.1" in printed
    assert "--cp-sat-windows" in printed
    assert mapped == [], "nothing may be solved after the refusal"

    def missing() -> str:
        raise RuntimeError("No module named 'highspy'")

    monkeypatch.setattr(build_league_site, "native_window_version", missing)
    assert build_league_site.main() == 1
    assert "cannot start in this environment: No module named 'highspy'" in (
        capsys.readouterr().err
    )
    assert mapped == []


def test_a_by_hand_build_prints_which_backend_answered_each_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    build_league_site, mapped = _by_hand_build(monkeypatch, tmp_path)
    monkeypatch.setattr(build_league_site, "native_window_version", lambda: "1.15.1")

    assert build_league_site.main() == 0

    assert mapped == [{"native_windows": True}]
    printed = capsys.readouterr().out
    assert "window solver: native HiGHS 1.15.1" in printed
    assert (
        "  windows       101  3 weeks: 2 searches, 1 native HiGHS 1.15.1, 1 CP-SAT fallback"
    ) in printed
    assert "fallback x1: The native solve did not prove" in printed


def test_a_cp_sat_only_build_binds_no_native_solver_and_starts_no_child(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rehearsal's comparison build: the same capture with every window on CP-SAT."""

    build_league_site, mapped = _by_hand_build(monkeypatch, tmp_path, "--cp-sat-windows")

    def probe() -> str:
        raise AssertionError("a CP-SAT-only build must not start the native child")

    monkeypatch.setattr(build_league_site, "native_window_version", probe)

    assert build_league_site.main() == 0

    assert mapped == [{"native_windows": False}]
    assert "window solver: CP-SAT alone for every search" in capsys.readouterr().out

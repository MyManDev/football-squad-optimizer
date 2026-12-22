"""The Top-100 column's earlier weeks, read from the captures the store already holds.

Each publish used to attach one Top-100 week, the week of the cohort capture the run named,
so the column showed a single figure. ``top100_history`` reads every other played week from
the stored captures, best effort: the latest elite-picks capture taken in a week, paired
with the standings capture it was taken from, gives that week's mean the way
``top100_week`` always has. What is pinned here is that each week takes its own latest
pair, that nothing from another season or from a later second than the live capture is
opened and nothing taken after it is used, that a capture which does not read or check
out is left out with one line naming the check it failed and never stops the scoreboard,
that the run's own week still comes from the captures it names, and that every cell names
its cohort capture.

Every capture is synthetic and written through the real store.
"""

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from squadopt.application.scoreboard import (
    ScoreboardPublicationRequest,
    publish_scoreboard,
    read_cohort,
    read_cohort_picks,
    scoreboard_payload,
    top100_history,
    top100_week,
)
from squadopt.data.capture import CaptureReaderWithRead
from squadopt.data.snapshots import CapturedSnapshot, read_snapshot, write_snapshot
from squadopt.data.sources import (
    BOOTSTRAP_PAYLOAD,
    FPL_ELITE_PICKS_SOURCE,
    FPL_LIVE_SOURCE,
    FPL_TOP100_SOURCE,
    FPL_TOP200_SOURCE,
)
from squadopt.platform.storage.capture_reader import FILE_CAPTURE_READER
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS

SEASON = "2026-27"
DEADLINES = {
    1: "2026-08-21T17:30:00Z",
    2: "2026-08-28T17:30:00Z",
    3: "2026-09-04T17:30:00Z",
    4: "2026-09-12T12:30:00Z",
    5: "2026-09-19T10:00:00Z",
}
#: The live capture: GW4 is being played, GW1 to GW3 are finished and checked.
LIVE_AT = "2026-09-14T09:00:00Z"
#: A Top-100 manager's entry id is ``ENTRY + rank``. No printed line may carry one.
ENTRY = 900_000
#: The mean of ranks 1..100 each scoring its own rank.
HUNDRED = 50.5


def _bootstrap(finished_through: int, *, year: int = 2026) -> bytes:
    events = [
        {
            "id": gameweek,
            "deadline_time": deadline.replace("2026-", f"{year}-"),
            "finished": gameweek <= finished_through,
            "data_checked": gameweek <= finished_through,
            "average_entry_score": 50 if gameweek <= finished_through else 0,
            "highest_score": 120 if gameweek <= finished_through else None,
        }
        for gameweek, deadline in DEADLINES.items()
    ]
    return json.dumps({"events": events}).encode("utf-8")


def _pages(ranks: range, total: Callable[[int], int], entry: int) -> dict[str, bytes]:
    """The Overall standings pages for ``ranks``, fifty to a page, ``total(rank)`` gross."""

    pages: dict[str, bytes] = {}
    for start in range(ranks.start, ranks.stop, 50):
        page = (start - 1) // 50 + 1
        rows = [
            {
                "entry": entry + rank,
                "rank": rank,
                "rank_sort": rank,
                "event_total": total(rank),
                "total": 300,
            }
            for rank in range(start, min(start + 50, ranks.stop))
        ]
        pages[f"league-314-standings-page-{page:02d}.json"] = json.dumps(
            {"league": {"id": 314}, "standings": {"page": page, "results": rows}}
        ).encode("utf-8")
    return pages


def cohort(
    root: Path,
    at: str,
    *,
    finished_through: int,
    ranks: range = range(1, 101),
    total: Callable[[int], int] = lambda rank: rank,
    entry: int = ENTRY,
    source: str = FPL_TOP100_SOURCE,
    year: int = 2026,
) -> str:
    """A standings capture: the bootstrap as it stood at ``at`` and the ranked pages."""

    return write_snapshot(
        root,
        source=source,
        captured_at_utc=at,
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(finished_through, year=year),
            **_pages(ranks, total, entry),
        },
    ).snapshot_id


def picks(
    root: Path, at: str, *, gameweek: int, ranks: range = range(1, 101), cost: int = 0
) -> str:
    """An elite-picks capture of ``gameweek``: rank ``n`` scored ``n`` gross, less ``cost``."""

    documents = {
        f"entry-{ENTRY + rank}-picks-gw{gameweek:02d}.json": json.dumps(
            {
                "active_chip": None,
                "automatic_subs": [],
                "entry_history": {"event": gameweek, "points": rank, "event_transfers_cost": cost},
                "picks": [],
            }
        ).encode("utf-8")
        for rank in ranks
    }
    return write_snapshot(
        root, source=FPL_ELITE_PICKS_SOURCE, captured_at_utc=at, payloads=documents
    ).snapshot_id


class Spy:
    """A capture reader that counts what it opens."""

    def __init__(self) -> None:
        self.opened: Counter[str] = Counter()

    def __call__(self, root: Path, identifier: str) -> CapturedSnapshot:
        self.opened[identifier] += 1
        return read_snapshot(root, identifier)


def history(root: Path, *, as_of: str = LIVE_AT, read: Spy | None = None) -> dict[int, Any]:
    return top100_history(
        root,
        season=SEASON,
        bootstrap=_bootstrap(3),
        as_of_utc=as_of,
        capture_reader=FILE_CAPTURE_READER
        if read is None
        else CaptureReaderWithRead(FILE_CAPTURE_READER, read),
    )


def no_manager_in(printed: str) -> bool:
    """A store error names a picks payload, ``entry-<id>-...``; a printed line must not."""

    return "entry-" not in printed and str(ENTRY + 7) not in printed


def test_every_week_a_stored_pair_covers_gets_its_own_mean(tmp_path: Path) -> None:
    """One cell per week, each from the latest pair taken in it, netted as ``top100_week``
    nets; the cell names both of its captures and whether its week was final."""

    two = cohort(tmp_path, "2026-09-01T10:00:00Z", finished_through=2)
    two_picks = picks(tmp_path, "2026-09-01T10:00:20Z", gameweek=2, cost=1)
    three = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3)
    three_picks = picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3, cost=2)
    four = cohort(tmp_path, "2026-09-13T10:00:00Z", finished_through=3)
    four_picks = picks(tmp_path, "2026-09-13T10:00:20Z", gameweek=4, cost=4)

    weeks = history(tmp_path)

    assert sorted(weeks) == [2, 3, 4]
    assert weeks[2] == {
        **top100_week(
            read_cohort(tmp_path, two, capture_reader=FILE_CAPTURE_READER),
            read_cohort_picks(tmp_path, two_picks, capture_reader=FILE_CAPTURE_READER),
        ),
        "cohort_snapshot_id": two,
    }
    assert (weeks[2]["basis"], weeks[2]["hit_points"], weeks[2]["final"]) == ("net", 100.0, True)
    assert weeks[2]["mean_score"] == pytest.approx(HUNDRED - 1)
    assert weeks[2]["picks_snapshot_id"] == two_picks
    assert weeks[3]["mean_score"] == pytest.approx(HUNDRED - 2)
    assert (weeks[3]["picks_snapshot_id"], weeks[3]["cohort_snapshot_id"]) == (three_picks, three)
    # The week still being played is its own capture's, and not final.
    assert weeks[4]["mean_score"] == pytest.approx(HUNDRED - 4)
    assert (weeks[4]["picks_snapshot_id"], weeks[4]["cohort_snapshot_id"]) == (four_picks, four)
    assert weeks[4]["final"] is False


def test_the_latest_pair_of_a_week_wins_and_the_older_ones_are_not_opened(
    tmp_path: Path,
) -> None:
    early_cohort = cohort(tmp_path, "2026-09-08T02:00:00Z", finished_through=3)
    early = picks(tmp_path, "2026-09-08T02:00:10Z", gameweek=3, cost=8)
    late_cohort = cohort(tmp_path, "2026-09-11T02:00:00Z", finished_through=3)
    late = picks(tmp_path, "2026-09-11T02:00:10Z", gameweek=3, cost=1)
    spy = Spy()

    weeks = history(tmp_path, read=spy)

    assert (weeks[3]["picks_snapshot_id"], weeks[3]["cohort_snapshot_id"]) == (late, late_cohort)
    assert weeks[3]["mean_score"] == pytest.approx(HUNDRED - 1)
    assert early not in spy.opened and early_cohort not in spy.opened
    assert set(spy.opened.values()) == {1}


def test_a_capture_from_a_later_second_than_the_live_capture_is_never_opened(
    tmp_path: Path,
) -> None:
    cohort(tmp_path, "2026-09-13T10:00:00Z", finished_through=3)
    kept = picks(tmp_path, "2026-09-13T10:00:20Z", gameweek=4, cost=1)
    later_cohort = cohort(tmp_path, "2026-09-14T10:00:00Z", finished_through=3)
    later = picks(tmp_path, "2026-09-14T10:00:20Z", gameweek=4, cost=9)
    spy = Spy()

    weeks = history(tmp_path, read=spy)

    assert weeks[4]["picks_snapshot_id"] == kept
    assert later not in spy.opened and later_cohort not in spy.opened
    # Read as of a later live capture, the same store gives the later pair.
    assert history(tmp_path, as_of="2026-09-14T11:00:00Z")[4]["picks_snapshot_id"] == later


def test_a_capture_in_the_live_captures_second_but_after_it_is_opened_and_not_used(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An identifier carries the whole second only, so a capture from the live capture's
    own second is opened to read the time its metadata records, and passed over without a
    line when that time is later."""

    cohort(tmp_path, "2026-09-13T10:00:00Z", finished_through=3)
    kept = picks(tmp_path, "2026-09-13T10:00:20Z", gameweek=4)
    same_second = picks(tmp_path, "2026-09-14T09:00:00.700Z", gameweek=4, cost=9)
    spy = Spy()

    weeks = history(tmp_path, as_of="2026-09-14T09:00:00.500Z", read=spy)

    assert weeks[4]["picks_snapshot_id"] == kept
    assert spy.opened[same_second] == 1
    assert capsys.readouterr().out == ""


def test_another_seasons_captures_are_never_opened(tmp_path: Path) -> None:
    """A gameweek number repeats every season: last season's GW3 pair must not fill this
    season's GW3. Taken before this season's first deadline, it is never opened."""

    cohort(tmp_path, "2024-09-10T10:00:00Z", finished_through=3, year=2024)
    picks(tmp_path, "2024-09-10T10:00:20Z", gameweek=3)
    spy = Spy()

    assert history(tmp_path, read=spy) == {}
    assert not spy.opened


def test_a_standings_capture_of_another_season_is_left_out_with_a_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stray = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3, year=2024)
    picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3)

    assert history(tmp_path) == {}
    assert (
        f"Top-100 history leaves out {stray}: it describes season 2024-25, not 2026-27."
        in capsys.readouterr().out
    )


def test_an_unreadable_picks_capture_is_left_out_and_the_week_takes_the_next_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cohort(tmp_path, "2026-09-08T02:00:00Z", finished_through=3)
    older = picks(tmp_path, "2026-09-08T02:00:10Z", gameweek=3, cost=1)
    cohort(tmp_path, "2026-09-11T02:00:00Z", finished_through=3)
    damaged = picks(tmp_path, "2026-09-11T02:00:10Z", gameweek=3, cost=2)
    payload = tmp_path / damaged / "payloads" / f"entry-{ENTRY + 7}-picks-gw03.json"
    payload.write_bytes(payload.read_bytes() + b" ")

    weeks = history(tmp_path)

    assert weeks[3]["picks_snapshot_id"] == older
    printed = capsys.readouterr().out
    assert printed.splitlines() == [
        f"Top-100 history leaves out {damaged}: it does not read (SnapshotIntegrityError)."
    ]
    assert no_manager_in(printed)


def test_a_partial_standings_capture_is_left_out_and_its_week_stays_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    partial = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3, ranks=range(1, 100))
    orphan = picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3, ranks=range(1, 100))

    assert history(tmp_path) == {}
    assert capsys.readouterr().out.splitlines() == [
        f"Top-100 history leaves out {partial}: it is not one week's standings of ranks "
        "1..100 (DataError).",
        f"Top-100 history leaves out {orphan}: no stored standings capture of gameweek 3, "
        "taken no later than it, ranks every manager it holds.",
    ]


@pytest.mark.parametrize(
    ("bootstrap", "reason"),
    [
        (None, "it carries no bootstrap or no Overall standings pages (DataError)"),
        (b"{}", "its bootstrap does not name a season (DataSourceError)"),
        (
            # FPL moved the GW4 deadline forward after the identifier's second was stamped.
            _bootstrap(3).replace(b"2026-09-12T12:30:00Z", b"2026-09-09T12:30:00Z"),
            "its own deadlines do not place it in gameweek 3",
        ),
    ],
    ids=["no-bootstrap", "no-season", "moved-deadline"],
)
def test_a_standings_capture_left_out_names_the_check_it_failed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    bootstrap: bytes | None,
    reason: str,
) -> None:
    """Every one of ranks 1..100 is on the pages, so a line blaming the standings would
    send whoever reads it to the wrong payload: it names the check that failed."""

    standings = write_snapshot(
        tmp_path,
        source=FPL_TOP100_SOURCE,
        captured_at_utc="2026-09-10T10:00:00Z",
        payloads={
            **_pages(range(1, 101), lambda rank: rank, ENTRY),
            **({} if bootstrap is None else {BOOTSTRAP_PAYLOAD: bootstrap}),
        },
    ).snapshot_id

    assert history(tmp_path) == {}
    assert capsys.readouterr().out.splitlines() == [
        f"Top-100 history leaves out {standings}: {reason}."
    ]


def test_a_capture_whose_recorded_time_does_not_read_is_left_out_with_a_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A recorded time with no zone cannot be ordered against the live capture's. Both
    captures are left out, each with its line, and the history goes on."""

    standings = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3)
    held = picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3)

    def zoneless(root: Path, identifier: str) -> CapturedSnapshot:
        snapshot = read_snapshot(root, identifier)
        recorded = snapshot.metadata.captured_at_utc.removesuffix("Z")
        return CapturedSnapshot(
            metadata=replace(snapshot.metadata, captured_at_utc=recorded),
            payloads=snapshot.payloads,
        )

    weeks = top100_history(
        tmp_path,
        season=SEASON,
        bootstrap=_bootstrap(3),
        as_of_utc=LIVE_AT,
        capture_reader=CaptureReaderWithRead(FILE_CAPTURE_READER, zoneless),
    )

    assert weeks == {}
    assert capsys.readouterr().out.splitlines() == [
        f"Top-100 history leaves out {held}: its capture time does not read (DataSourceError).",
        f"Top-100 history leaves out {standings}: its capture time does not read "
        "(DataSourceError).",
    ]


def test_a_picks_capture_missing_one_of_the_hundred_gives_its_cohorts_gross_mean(
    tmp_path: Path,
) -> None:
    """One unreadable member is not a failed capture, and a mean netted over 99 would be
    neither net nor gross: the week is gross, as ``top100_week`` has it."""

    standings = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3)
    picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3, ranks=range(1, 100), cost=4)

    week = history(tmp_path)[3]

    assert (week["basis"], week["picks_snapshot_id"]) == ("gross", None)
    assert week["mean_score"] == pytest.approx(HUNDRED)
    assert week["cohort_snapshot_id"] == standings


def test_picks_of_another_week_than_the_one_they_were_taken_in_are_left_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A picks capture taken in GW4 holding GW3 picks cannot net GW4's cohort; GW4 falls
    back to its standings, gross, and GW3 is not filled from GW4's captures."""

    standings = cohort(tmp_path, "2026-09-13T10:00:00Z", finished_through=3)
    stale = picks(tmp_path, "2026-09-13T10:00:20Z", gameweek=3, cost=4)

    weeks = history(tmp_path)

    assert sorted(weeks) == [4]
    assert (weeks[4]["basis"], weeks[4]["cohort_snapshot_id"]) == ("gross", standings)
    assert (
        f"Top-100 history leaves out {stale}: it holds gameweek 3 picks and was taken in 4."
        in capsys.readouterr().out
    )


def test_a_week_with_standings_and_no_picks_takes_the_latest_standings_gross(
    tmp_path: Path,
) -> None:
    cohort(tmp_path, "2026-09-08T02:00:00Z", finished_through=2, total=lambda rank: 10)
    latest = cohort(tmp_path, "2026-09-11T02:00:00Z", finished_through=3)

    week = history(tmp_path)[3]

    assert (week["basis"], week["cohort_snapshot_id"], week["final"]) == ("gross", latest, True)
    assert week["mean_score"] == pytest.approx(HUNDRED)


def test_picks_pair_with_the_standings_that_rank_their_managers(tmp_path: Path) -> None:
    """A picks capture records no link to its standings capture, so the pair is proved from
    the bytes: a later standings capture that ranks other managers is passed over."""

    taken_from = cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3)
    cohort(tmp_path, "2026-09-10T10:00:05Z", finished_through=3, entry=ENTRY + 500)
    picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3, cost=1)

    week = history(tmp_path)[3]

    assert week["cohort_snapshot_id"] == taken_from
    assert week["basis"] == "net" and week["mean_score"] == pytest.approx(HUNDRED - 1)


def test_a_top200_capture_gives_the_mean_of_its_first_hundred_ranks(tmp_path: Path) -> None:
    """Ranks 1..100 of a Top-200 capture are the Top-100: a 200-manager picks capture nets
    them, and the capture alone gives the gross mean of the same hundred."""

    top200 = cohort(
        tmp_path,
        "2026-09-10T10:00:00Z",
        finished_through=3,
        ranks=range(1, 201),
        source=FPL_TOP200_SOURCE,
    )
    picks(tmp_path, "2026-09-10T10:00:20Z", gameweek=3, ranks=range(1, 201), cost=1)
    cohort(
        tmp_path,
        "2026-09-13T10:00:00Z",
        finished_through=3,
        ranks=range(1, 201),
        source=FPL_TOP200_SOURCE,
    )

    weeks = history(tmp_path)

    assert weeks[3]["cohort_snapshot_id"] == top200
    assert (weeks[3]["basis"], weeks[3]["cohort_size"], weeks[3]["hit_points"]) == (
        "net",
        100,
        100.0,
    )
    assert weeks[3]["mean_score"] == pytest.approx(HUNDRED - 1)
    assert weeks[4]["basis"] == "gross"
    assert weeks[4]["mean_score"] == pytest.approx(HUNDRED)


def test_a_live_bootstrap_without_deadlines_leaves_the_history_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cohort(tmp_path, "2026-09-10T10:00:00Z", finished_through=3)

    assert (
        top100_history(
            tmp_path,
            season=SEASON,
            bootstrap=b"{}",
            as_of_utc=LIVE_AT,
            capture_reader=FILE_CAPTURE_READER,
        )
        == {}
    )
    assert "the live capture's deadlines do not read" in capsys.readouterr().out


def test_the_named_week_keeps_its_own_cell_and_stored_cells_fill_the_rest(
    tmp_path: Path,
) -> None:
    """``scoreboard_payload`` takes a stored cell only for a played week the named cohort
    does not describe, and the named week's cell names its cohort capture as a stored one
    does."""

    named = read_cohort(
        tmp_path,
        cohort(tmp_path, "2026-09-13T10:00:00Z", finished_through=3),
        capture_reader=FILE_CAPTURE_READER,
    )
    stored = {
        week: {"gameweek": week, "basis": "gross", "mean_score": float(week)} for week in (2, 4, 5)
    }

    document = scoreboard_payload(
        season=SEASON,
        league_id=352490,
        bootstrap=_bootstrap(3),
        captured_at_utc=LIVE_AT,
        source_snapshot_id="fpl-live-20260914T090000Z-000000000000",
        histories={},
        registered=[],
        ledger_entries=(),
        cohort=named,
        generated_at_utc=LIVE_AT,
        top100_weeks=stored,
    )

    payload = document["payload"]
    assert isinstance(payload, dict)
    rows = {row["gameweek"]: row["top100"] for row in payload["gameweeks"]}
    assert sorted(rows) == [1, 2, 3, 4]
    assert rows[4] == {**top100_week(named), "cohort_snapshot_id": named.snapshot_id}
    assert rows[2] == stored[2] and rows[2] is not stored[2]
    assert rows[1] is None and rows[3] is None


# --- the publication -----------------------------------------------------------------


def _request(
    root: Path,
    tmp_path: Path,
    *,
    cohort_snapshot_id: str | None = None,
    elite_snapshot_id: str | None = None,
) -> ScoreboardPublicationRequest:
    live = write_snapshot(
        root,
        source=FPL_LIVE_SOURCE,
        captured_at_utc=LIVE_AT,
        payloads={BOOTSTRAP_PAYLOAD: _bootstrap(3)},
    ).snapshot_id
    registry = tmp_path / "registry.json"
    registry.write_text(
        json.dumps(
            {"contract_version": "entry_registry_v1", "entries": [{"entry_id": 11, "label": "a"}]}
        ),
        encoding="utf-8",
    )
    return ScoreboardPublicationRequest(
        snapshot_root=root,
        snapshot_id=live,
        registry_path=registry,
        ledger_root=tmp_path / "ledger",
        out_dir=tmp_path / "site",
        league_id=352490,
        season=SEASON,
        cohort_snapshot_id=cohort_snapshot_id,
        elite_snapshot_id=elite_snapshot_id,
        now_utc="2026-09-14T09:30:00Z",
    )


def test_the_publication_keeps_the_named_week_and_fills_the_others(tmp_path: Path) -> None:
    """The run's own week is the named pair's mean, as before; every other played week
    carries its stored mean, every cell names its own cohort capture, the payload's capture
    ids stay the run's, and no capture is opened twice."""

    root = tmp_path / "snapshots"
    two = cohort(root, "2026-09-01T10:00:00Z", finished_through=2)
    two_picks = picks(root, "2026-09-01T10:00:20Z", gameweek=2, cost=1)
    cohort(root, "2026-09-10T10:00:00Z", finished_through=3)
    three_picks = picks(root, "2026-09-10T10:00:20Z", gameweek=3, cost=2)
    named = cohort(root, "2026-09-13T10:00:00Z", finished_through=3)
    named_picks = picks(root, "2026-09-13T10:00:20Z", gameweek=4, cost=4)
    spy = Spy()

    result = publish_scoreboard(
        _request(root, tmp_path, cohort_snapshot_id=named, elite_snapshot_id=named_picks),
        capture_reader=CaptureReaderWithRead(FILE_CAPTURE_READER, spy),
        league_documents=LEAGUE_DOCUMENTS,
    )

    payload = result.document["payload"]
    rows = {row["gameweek"]: row["top100"] for row in payload["gameweeks"]}
    assert rows[1] is None
    assert (rows[2]["cohort_snapshot_id"], rows[2]["picks_snapshot_id"]) == (two, two_picks)
    assert rows[3]["picks_snapshot_id"] == three_picks
    assert rows[4] == {
        **top100_week(
            read_cohort(root, named, capture_reader=FILE_CAPTURE_READER),
            read_cohort_picks(root, named_picks, capture_reader=FILE_CAPTURE_READER),
        ),
        "cohort_snapshot_id": named,
    }
    assert (payload["cohort_snapshot_id"], payload["cohort_picks_snapshot_id"]) == (
        named,
        named_picks,
    )
    # The named pair is the newest of its week, and still opened once.
    assert set(spy.opened.values()) == {1}
    written = json.loads(result.target.read_text(encoding="utf-8"))["payload"]["gameweeks"]
    assert [row["top100"] is not None for row in written] == [False, True, True, True]


def test_without_named_captures_the_store_fills_every_week_it_covers(tmp_path: Path) -> None:
    root = tmp_path / "snapshots"
    cohort(root, "2026-09-13T10:00:00Z", finished_through=3)
    latest = picks(root, "2026-09-13T10:00:20Z", gameweek=4)

    payload = publish_scoreboard(
        _request(root, tmp_path),
        league_documents=LEAGUE_DOCUMENTS,
        capture_reader=FILE_CAPTURE_READER,
    ).document["payload"]

    assert payload["gameweeks"][3]["top100"]["picks_snapshot_id"] == latest
    assert (payload["cohort_snapshot_id"], payload["cohort_picks_snapshot_id"]) == (None, None)


def test_a_broken_store_never_stops_the_publication(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "snapshots"
    broken = cohort(root, "2026-09-01T10:00:00Z", finished_through=2)
    (root / broken / "payloads" / "league-314-standings-page-01.json").write_bytes(b"{")
    picks(root, "2026-09-01T10:00:20Z", gameweek=2)
    garbled = picks(root, "2026-09-10T10:00:20Z", gameweek=3)
    (root / garbled / "metadata.json").write_text("{}", encoding="utf-8")
    named = cohort(root, "2026-09-13T10:00:00Z", finished_through=3)
    named_picks = picks(root, "2026-09-13T10:00:20Z", gameweek=4)

    result = publish_scoreboard(
        _request(root, tmp_path, cohort_snapshot_id=named, elite_snapshot_id=named_picks),
        league_documents=LEAGUE_DOCUMENTS,
        capture_reader=FILE_CAPTURE_READER,
    )

    rows = {row["gameweek"]: row["top100"] for row in result.document["payload"]["gameweeks"]}
    assert rows[2] is None and rows[3] is None
    assert rows[4]["picks_snapshot_id"] == named_picks
    printed = capsys.readouterr().out
    assert f"leaves out {broken}: it does not read (SnapshotIntegrityError)." in printed
    assert f"leaves out {garbled}: it does not read (SnapshotIntegrityError)." in printed
    assert no_manager_in(printed)

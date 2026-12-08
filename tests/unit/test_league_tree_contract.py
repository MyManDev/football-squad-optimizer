"""The league tree contract: where a league's tree is, and the directory of leagues."""

import hashlib
import json
from pathlib import Path

import pytest

from squadopt.application.league_publication import adopt_legacy_tree
from squadopt.contracts.league_tree import (
    LEAGUE_DIRECTORY_FILE,
    LEGACY_TREE,
    LeagueDirectoryError,
    PublishedLeague,
    device_plan_capture,
    device_plan_path,
    device_plan_sha256,
    find_league_tree,
    league_tree,
    league_tree_dir,
    legacy_tree_league_id,
    published_league_trees,
    read_league_directory,
    single_league_tree,
    write_league_directory,
)
from squadopt.platform.storage.league_document_writer import LEAGUE_DOCUMENT_WRITER


def _league(league_id: int, **changes: object) -> PublishedLeague:
    record = {
        "league_id": league_id,
        "league_name": f"League {league_id}",
        "season": "2026-27",
        "gameweek": 7,
        "path": league_tree(league_id).as_posix(),
    }
    record.update(changes)
    return PublishedLeague(**record)  # type: ignore[arg-type]


def _legacy(root: Path, league_id: int | None) -> Path:
    tree = root / LEGACY_TREE
    tree.mkdir(parents=True)
    payload = {} if league_id is None else {"league_id": league_id}
    (tree / "members.json").write_text(json.dumps({"payload": payload}), encoding="utf-8")
    return tree


def test_a_league_tree_is_its_id_under_leagues() -> None:
    assert league_tree(352490).as_posix() == "leagues/352490"
    assert league_tree_dir(Path("site/data"), 7) == Path("site/data/leagues/7")
    for bad in (0, -1, True, "7"):
        with pytest.raises(LeagueDirectoryError):
            league_tree(bad)  # type: ignore[arg-type]


def test_the_directory_is_written_whole_and_read_back(tmp_path: Path) -> None:
    write_league_directory(
        tmp_path, [_league(9), _league(7)], generated_at_utc="2026-10-04T10:00:00Z"
    )
    document = json.loads((tmp_path / LEAGUE_DIRECTORY_FILE).read_text(encoding="utf-8"))
    assert document["contract_version"] == "league_directory_v1"
    assert document["generated_at_utc"] == "2026-10-04T10:00:00Z"
    assert [row["league_id"] for row in document["payload"]["leagues"]] == [7, 9]
    assert read_league_directory(tmp_path) == [_league(7), _league(9)]
    # Written whole: a league the next publication did not render is not listed.
    write_league_directory(tmp_path, [_league(9)], generated_at_utc="2026-10-11T10:00:00Z")
    assert [row.league_id for row in read_league_directory(tmp_path)] == [9]


@pytest.mark.parametrize(
    "leagues",
    [
        pytest.param([], id="no-league"),
        pytest.param([_league(7), _league(7)], id="a-league-twice"),
        pytest.param([_league(7), _league(9, path="leagues/7")], id="two-leagues-one-tree"),
        pytest.param([_league(7, league_name="")], id="no-name"),
        pytest.param([_league(7, gameweek=0)], id="no-week"),
        pytest.param([_league(7, path="../elsewhere")], id="path-outside"),
    ],
)
def test_a_directory_no_reader_accepts_is_not_written(
    tmp_path: Path, leagues: list[PublishedLeague]
) -> None:
    with pytest.raises(LeagueDirectoryError):
        write_league_directory(tmp_path, leagues, generated_at_utc="2026-10-04T10:00:00Z")
    assert not (tmp_path / LEAGUE_DIRECTORY_FILE).exists()


def test_a_directory_of_the_wrong_shape_is_refused_on_read(tmp_path: Path) -> None:
    assert read_league_directory(tmp_path) == []
    (tmp_path / LEAGUE_DIRECTORY_FILE).write_text('{"payload": {"leagues": []}}', encoding="utf-8")
    with pytest.raises(LeagueDirectoryError):
        read_league_directory(tmp_path)


def test_a_site_without_a_directory_is_read_as_the_legacy_tree(tmp_path: Path) -> None:
    assert find_league_tree(tmp_path, 352490) == tmp_path / LEGACY_TREE
    assert published_league_trees(tmp_path) == [tmp_path / LEGACY_TREE]
    assert single_league_tree(tmp_path) == tmp_path / LEGACY_TREE
    assert legacy_tree_league_id(tmp_path) is None
    _legacy(tmp_path, 352490)
    assert legacy_tree_league_id(tmp_path) == 352490


def test_a_directory_says_which_leagues_the_site_publishes(tmp_path: Path) -> None:
    write_league_directory(tmp_path, [_league(7), _league(9)], generated_at_utc="x")
    assert find_league_tree(tmp_path, 7) == tmp_path / "leagues" / "7"
    # A league the directory does not list is not published, legacy tree or not.
    _legacy(tmp_path, 352490)
    assert find_league_tree(tmp_path, 352490) is None
    with pytest.raises(LeagueDirectoryError, match="does not publish league 352490"):
        single_league_tree(tmp_path, 352490)
    with pytest.raises(LeagueDirectoryError, match="lists 2 leagues"):
        single_league_tree(tmp_path)
    assert published_league_trees(tmp_path) == [
        tmp_path / "leagues" / "7",
        tmp_path / "leagues" / "9",
    ]


def test_the_legacy_tree_is_adopted_once_and_refused_when_it_is_not_the_leagues(
    tmp_path: Path,
) -> None:
    assert adopt_legacy_tree(tmp_path, 352490, document_writer=LEAGUE_DOCUMENT_WRITER) is None
    legacy = _legacy(tmp_path, 352490)
    (legacy / "history").mkdir()
    (legacy / "history" / "101.json").write_text("{}", encoding="utf-8")
    assert adopt_legacy_tree(tmp_path, 352490, document_writer=LEAGUE_DOCUMENT_WRITER) == (
        "adopted",
        tmp_path / "leagues" / "352490",
    )
    assert not legacy.exists()
    assert (tmp_path / "leagues" / "352490" / "history" / "101.json").is_file()
    assert adopt_legacy_tree(tmp_path, 352490, document_writer=LEAGUE_DOCUMENT_WRITER) is None

    # Another league's tree, or one that names no league, cannot be adopted.
    other = tmp_path / "other"
    _legacy(other, 7)
    with pytest.raises(LeagueDirectoryError, match="names league 7, not league 352490"):
        adopt_legacy_tree(other, 352490, document_writer=LEAGUE_DOCUMENT_WRITER)
    unnamed = tmp_path / "unnamed"
    _legacy(unnamed, None)
    with pytest.raises(LeagueDirectoryError, match="names league None"):
        adopt_legacy_tree(unnamed, 352490, document_writer=LEAGUE_DOCUMENT_WRITER)

    # Beside a directory, a legacy tree is a leftover nothing lists.
    write_league_directory(tmp_path, [_league(352490)], generated_at_utc="x")
    leftover = _legacy(tmp_path, 352490)
    assert adopt_legacy_tree(tmp_path, 352490, document_writer=LEAGUE_DOCUMENT_WRITER) == (
        "removed",
        leftover,
    )
    assert not leftover.exists()


def test_a_capture_s_device_plan_table_lives_under_device_by_its_capture() -> None:
    assert device_plan_path("fpl-live-20261010T035732Z-c77d032165af").as_posix() == (
        "device/fpl-live-20261010T035732Z-c77d032165af/device-plan.json"
    )
    assert device_plan_capture("device/cap/device-plan.json") == "cap"
    assert device_plan_capture("leagues/352490/device-plan.json") is None
    assert device_plan_capture("device/cap/other.json") is None
    for bad in ("", " cap", "a/b", "..", ".", 7):
        with pytest.raises(LeagueDirectoryError):
            device_plan_path(bad)  # type: ignore[arg-type]


def test_a_directory_line_names_its_device_plan_table_and_two_leagues_may_share_it(
    tmp_path: Path,
) -> None:
    table = device_plan_path("cap").as_posix()
    digest = "0123456789abcdef" * 4
    named = {"device_plan": table, "device_plan_sha256": digest}
    with_table = [_league(7, **named), _league(9, **named)]
    write_league_directory(tmp_path, with_table, generated_at_utc="2026-10-11T10:00:00Z")
    rows = json.loads((tmp_path / LEAGUE_DIRECTORY_FILE).read_text(encoding="utf-8"))
    assert [row["device_plan"] for row in rows["payload"]["leagues"]] == [table, table]
    assert [row["device_plan_sha256"] for row in rows["payload"]["leagues"]] == [digest] * 2
    assert read_league_directory(tmp_path) == with_table
    # A line from before the table has no key at all, and reads back as None.
    write_league_directory(tmp_path, [_league(9)], generated_at_utc="2026-10-11T10:00:00Z")
    rows = json.loads((tmp_path / LEAGUE_DIRECTORY_FILE).read_text(encoding="utf-8"))
    assert "device_plan" not in rows["payload"]["leagues"][0]
    assert "device_plan_sha256" not in rows["payload"]["leagues"][0]
    assert read_league_directory(tmp_path)[0].device_plan is None
    assert read_league_directory(tmp_path)[0].device_plan_sha256 is None
    # Sharing a table is not sharing a tree.
    with pytest.raises(LeagueDirectoryError, match="share a tree"):
        write_league_directory(
            tmp_path,
            [_league(7, **named), _league(9, path="leagues/7", **named)],
            generated_at_utc="x",
        )


@pytest.mark.parametrize("device_plan", ["", "/device/cap/device-plan.json", "../x.json", 7])
def test_a_directory_line_with_an_unusable_device_plan_is_refused(
    tmp_path: Path, device_plan: object
) -> None:
    with pytest.raises(LeagueDirectoryError, match="device plan"):
        write_league_directory(
            tmp_path,
            [_league(7, device_plan=device_plan, device_plan_sha256="a" * 64)],
            generated_at_utc="x",
        )


@pytest.mark.parametrize(
    "named",
    [
        {"device_plan": "device/cap/device-plan.json"},
        {"device_plan_sha256": "a" * 64},
        {"device_plan": "device/cap/device-plan.json", "device_plan_sha256": "A" * 64},
        {"device_plan": "device/cap/device-plan.json", "device_plan_sha256": "a" * 63},
        {"device_plan": "device/cap/device-plan.json", "device_plan_sha256": "a" * 65},
        {"device_plan": "device/cap/device-plan.json", "device_plan_sha256": 7},
    ],
)
def test_a_directory_line_names_its_device_plan_with_the_sha256_of_its_bytes(
    tmp_path: Path, named: dict[str, object]
) -> None:
    # The table at a path is replaced when its capture is published again, so a line
    # that names it carries its version too, and only with it.
    with pytest.raises(LeagueDirectoryError, match="sha256 of its bytes"):
        write_league_directory(tmp_path, [_league(7, **named)], generated_at_utc="x")


def test_the_device_plan_digest_is_the_sha256_of_the_table_file(tmp_path: Path) -> None:
    table = device_plan_path("cap").as_posix()
    assert device_plan_sha256(tmp_path, table) is None
    (tmp_path / "device" / "cap").mkdir(parents=True)
    body = b'{"payload": {}}\n'
    (tmp_path / table).write_bytes(body)
    assert device_plan_sha256(tmp_path, table) == hashlib.sha256(body).hexdigest()

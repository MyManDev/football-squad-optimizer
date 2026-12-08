"""File boundaries shared by the weekly publisher, the tree reader and older callers."""

import json
from pathlib import Path

import pytest

from squadopt.contracts.league_list import LeagueListError
from squadopt.contracts.league_tree import (
    LEAGUE_DIRECTORY_FILE,
    LeagueDirectoryError,
    PublishedLeague,
)
from squadopt.platform.storage.league_documents import (
    legacy_tree_league_id,
    read_league_directory,
    read_league_list,
    write_league_directory,
)


def test_each_reader_keeps_its_invalid_encoding_behavior(tmp_path: Path) -> None:
    target = tmp_path / LEAGUE_DIRECTORY_FILE
    target.write_bytes(b"\xff")
    with pytest.raises(LeagueListError) as invalid:
        read_league_list(target)
    assert str(invalid.value) == f"{target} does not parse as JSON."
    assert isinstance(invalid.value.__cause__, UnicodeDecodeError)
    with pytest.raises(UnicodeDecodeError):
        read_league_directory(tmp_path)

    members = tmp_path / "league" / "members.json"
    members.parent.mkdir()
    members.write_bytes(b"\xff")
    assert legacy_tree_league_id(tmp_path) is None


def test_directory_validates_rows_before_creating_the_publication_directory(tmp_path: Path) -> None:
    root = tmp_path / "new"
    with pytest.raises(LeagueDirectoryError, match="at least one league"):
        write_league_directory(root, [], generated_at_utc="now")
    assert not root.exists()

    row = PublishedLeague(7, "Lig", "2026-27", 1, "leagues/7")
    with pytest.raises(TypeError, match="not JSON serializable"):
        write_league_directory(root, [row], generated_at_utc=object())  # type: ignore[arg-type]
    assert root.is_dir()
    assert not (root / LEAGUE_DIRECTORY_FILE).exists()


def test_directory_preserves_escaped_names_field_order_and_lf_bytes(tmp_path: Path) -> None:
    row = PublishedLeague(7, "Üç", "2026-27", 1, "leagues/7")
    target = write_league_directory(tmp_path, [row], generated_at_utc="now")
    expected = {
        "contract_version": "league_directory_v1",
        "generated_at_utc": "now",
        "source_kind": "live",
        "payload": {
            "leagues": [
                {
                    "league_id": 7,
                    "league_name": "Üç",
                    "season": "2026-27",
                    "gameweek": 1,
                    "path": "leagues/7",
                }
            ]
        },
    }
    assert target.read_bytes() == (json.dumps(expected, indent=2) + "\n").encode("ascii")
    assert read_league_directory(tmp_path) == [row]

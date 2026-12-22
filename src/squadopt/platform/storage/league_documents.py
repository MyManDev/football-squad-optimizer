"""Filesystem access for the operator's league list and the site's published league trees."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from uuid import uuid4

from squadopt.contracts.league_list import LeagueListError, parse_league_list_text
from squadopt.contracts.league_tree import (
    LEAGUE_DIRECTORY_FILE,
    LEGACY_TREE,
    LeagueDirectoryError,
    PublishedLeague,
    league_directory_document,
    parse_league_directory,
    parse_legacy_tree_league_id,
)
from squadopt.data._long_paths import addressable
from squadopt.data.atomic import document_bytes, replace_retrying

if TYPE_CHECKING:
    from squadopt.application.ports.league_documents import LeagueDocuments


def read_league_list(path: Path) -> tuple[int, ...]:
    """The league ids the file at ``path`` lists."""

    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise LeagueListError(f"No league list at {path}.") from error
    except ValueError as error:
        raise LeagueListError(f"{path} does not parse as JSON.") from error
    return parse_league_list_text(text, path)


def device_plan_sha256(site_data_root: Path, device_plan: str) -> str | None:
    """The sha256 of the table a directory line names, as its file's bytes, or None where
    the file is missing. A line carries it as ``device_plan_sha256``."""

    target = Path(site_data_root) / Path(*PurePosixPath(device_plan).parts)
    if not target.is_file():
        return None
    return hashlib.sha256(target.read_bytes()).hexdigest()


def read_league_directory(site_data_root: Path) -> list[PublishedLeague]:
    """The directory under ``data/``; an empty list where the site publishes none yet."""

    target = Path(site_data_root) / LEAGUE_DIRECTORY_FILE
    if not target.is_file():
        return []
    return parse_league_directory(target.read_text(encoding="utf-8"), target)


def write_league_directory(
    site_data_root: Path,
    leagues: Iterable[PublishedLeague],
    *,
    generated_at_utc: str,
    source_kind: str = "live",
) -> Path:
    """Write the directory: exactly the leagues given, sorted by league id.

    The directory is what the last publication rendered, so it is written whole; a league
    the run did not render is not listed, and every line is checked the way a reader
    checks it before it is written, so no line can be written that no reader accepts.
    """

    document = league_directory_document(
        leagues, generated_at_utc=generated_at_utc, source_kind=source_kind
    )
    target = Path(site_data_root) / LEAGUE_DIRECTORY_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    return target


def _tree_path(site_data_root: Path, league: PublishedLeague) -> Path:
    return Path(site_data_root) / Path(*PurePosixPath(league.path).parts)


def legacy_tree_league_id(site_data_root: Path) -> int | None:
    """The league the legacy tree names, or None where there is no legacy tree.

    A members document that cannot be read names no league; the caller decides whether
    an unreadable tree is a refusal.
    """

    members = Path(site_data_root) / LEGACY_TREE / "members.json"
    if not members.is_file():
        return None
    try:
        text = members.read_text(encoding="utf-8")
    except (ValueError, OSError):
        return None
    return parse_legacy_tree_league_id(text)


def find_league_tree(site_data_root: Path, league_id: int) -> Path | None:
    """The tree a reader opens for a league, or None where the site does not publish it.

    The directory's line for the league. A site from before the directory has one league
    under ``data/league/``, read for any id: its members document names the league, and
    the caller checks it (an unreadable one is the caller's refusal, not an absence). A
    directory that does not list the league is a site that does not publish it, legacy
    tree or not.
    """

    leagues = read_league_directory(site_data_root)
    if not leagues:
        return Path(site_data_root) / LEGACY_TREE
    for league in leagues:
        if league.league_id == league_id:
            return _tree_path(site_data_root, league)
    return None


def published_league_trees(site_data_root: Path) -> list[Path]:
    """Every tree the site publishes: one per directory line, in directory order, or the
    legacy tree alone where the site publishes no directory."""

    leagues = read_league_directory(site_data_root)
    if not leagues:
        return [Path(site_data_root) / LEGACY_TREE]
    return [_tree_path(site_data_root, league) for league in leagues]


def single_league_tree(site_data_root: Path, league_id: int | None = None) -> Path:
    """The one tree a single-league reader opens.

    With an id, that league's tree, which the site must publish. Without one, the only
    league the directory lists, or the legacy tree where the site publishes no directory;
    a directory listing several leagues needs the id.
    """

    if league_id is not None:
        tree = find_league_tree(site_data_root, league_id)
        if tree is None:
            raise LeagueDirectoryError(f"The site does not publish league {league_id}.")
        return tree
    leagues = read_league_directory(site_data_root)
    if len(leagues) > 1:
        raise LeagueDirectoryError(
            f"{Path(site_data_root) / LEAGUE_DIRECTORY_FILE} lists {len(leagues)} leagues; "
            "say which one (--league)."
        )
    if leagues:
        return _tree_path(site_data_root, leagues[0])
    return Path(site_data_root) / LEGACY_TREE


@dataclass(frozen=True, slots=True)
class FileLeagueDocuments:
    """The publication port backed by the site's league documents."""

    def read_league_directory(self, site_data_root: Path) -> list[PublishedLeague]:
        return read_league_directory(site_data_root)

    def write_league_directory(
        self,
        site_data_root: Path,
        leagues: Iterable[PublishedLeague],
        *,
        generated_at_utc: str,
        source_kind: str = "live",
    ) -> Path:
        return write_league_directory(
            site_data_root, leagues, generated_at_utc=generated_at_utc, source_kind=source_kind
        )

    def legacy_tree_league_id(self, site_data_root: Path) -> int | None:
        return legacy_tree_league_id(site_data_root)

    def device_plan_sha256(self, site_data_root: Path, device_plan: str) -> str | None:
        return device_plan_sha256(site_data_root, device_plan)

    def find_league_tree(self, site_data_root: Path, league_id: int) -> Path | None:
        return find_league_tree(site_data_root, league_id)

    def write_text(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8", newline="\n")

    def replace_tree(self, source: Path, destination: Path) -> None:
        replace_retrying(source, destination)

    def write_identity(self, target: Path, record: Mapping[str, object]) -> None:
        temporary = target.with_name(target.name + ".tmp-" + uuid4().hex)
        try:
            Path(addressable(temporary)).write_bytes(document_bytes(record))
            replace_retrying(temporary, target)
        finally:
            Path(addressable(temporary)).unlink(missing_ok=True)


LEAGUE_DOCUMENTS: LeagueDocuments = FileLeagueDocuments()

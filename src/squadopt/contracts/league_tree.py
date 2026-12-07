"""Where a published league's tree lives, and the directory that lists the leagues.

A site publishes ``data/leagues.json``, the directory, and one tree per league under
``data/leagues/<league_id>/`` (members.json, entries/, advice/, scoreboard.json, the
device-plan document, history/). The directory is the set of leagues the last publication
rendered: one run renders every league from one capture for one week, and writes the
directory whole. Beside the trees, one device-plan table per capture lives under
``data/device/<capture>/device-plan.json``: the same table for every league of the run.
A directory line names its league's table under ``device_plan`` and the sha256 of the
table file's bytes under ``device_plan_sha256``. The path is the capture's, but the table
is replaced when the week is published again from that capture, so the digest is its
version: a reader asks for it at that digest and checks the bytes against it. The site
lets a browser keep the path for a year whatever the query, so the bare path can still
serve an earlier table of the capture. A line from before the table has neither. Readers
read the directory first; a site from before it carried one league under
``data/league/`` and is read as a directory of one, and the first publication into the
new layout adopts that tree as the league's own. Every writer and reader of a league tree
takes its path from here, so no module spells the layout.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final

from squadopt._compat import document_exports as _document_exports

__getattr__, __dir__ = _document_exports(globals())

if TYPE_CHECKING:

    def device_plan_sha256(site_data_root: Path, device_plan: str) -> str | None: ...
    def find_league_tree(site_data_root: Path, league_id: int) -> Path | None: ...
    def legacy_tree_league_id(site_data_root: Path) -> int | None: ...
    def published_league_trees(site_data_root: Path) -> list[Path]: ...
    def read_league_directory(site_data_root: Path) -> list[PublishedLeague]: ...
    def single_league_tree(site_data_root: Path, league_id: int | None = None) -> Path: ...
    def write_league_directory(
        site_data_root: Path,
        leagues: Iterable[PublishedLeague],
        *,
        generated_at_utc: str,
        source_kind: str = "live",
    ) -> Path: ...


__all__ = [
    "DEVICE_PLAN_FILE",
    "DEVICE_ROOT",
    "LEAGUES_ROOT",
    "LEAGUE_DIRECTORY_CONTRACT_VERSION",
    "LEAGUE_DIRECTORY_FILE",
    "LEGACY_TREE",
    "PLAYER_FIGURES_FILE",
    "LeagueDirectoryError",
    "PublishedLeague",
    "device_plan_capture",
    "device_plan_path",
    "device_plan_sha256",
    "find_league_tree",
    "league_directory_document",
    "league_tree",
    "league_tree_dir",
    "legacy_tree_league_id",
    "parse_league_directory",
    "parse_legacy_tree_league_id",
    "player_figures_path",
    "published_league_trees",
    "read_league_directory",
    "single_league_tree",
    "write_league_directory",
]

LEAGUE_DIRECTORY_CONTRACT_VERSION: Final = "league_directory_v1"
LEAGUE_DIRECTORY_FILE: Final = "leagues.json"
LEAGUES_ROOT: Final = "leagues"
#: The single tree a site published before the directory existed.
LEGACY_TREE: Final = "league"
#: The per-capture device-plan tables, one directory per capture.
DEVICE_ROOT: Final = "device"
DEVICE_PLAN_FILE: Final = "device-plan.json"
#: The capture's player figures, beside its device-plan table.
PLAYER_FIGURES_FILE: Final = "player-figures.json"
_SHA256: Final = re.compile(r"[0-9a-f]{64}")


class LeagueDirectoryError(ValueError):
    """The directory is not the document the contract describes."""


def league_tree(league_id: int) -> PurePosixPath:
    """The league's tree, relative to ``data/``: ``leagues/<league_id>``."""

    if isinstance(league_id, bool) or not isinstance(league_id, int) or league_id <= 0:
        raise LeagueDirectoryError(f"A league id is a positive integer; got {league_id!r}.")
    return PurePosixPath(LEAGUES_ROOT) / str(league_id)


def league_tree_dir(site_data_root: Path, league_id: int) -> Path:
    """The league's tree under a site's ``data/`` directory."""

    return Path(site_data_root) / Path(*league_tree(league_id).parts)


def device_plan_path(snapshot_id: str) -> PurePosixPath:
    """The capture's device-plan table, relative to ``data/``:
    ``device/<capture>/device-plan.json``."""

    if (
        not isinstance(snapshot_id, str)
        or not snapshot_id
        or snapshot_id != snapshot_id.strip()
        or "/" in snapshot_id
        or "\\" in snapshot_id
        or snapshot_id in (".", "..")
    ):
        raise LeagueDirectoryError(f"A capture id names one directory; got {snapshot_id!r}.")
    return PurePosixPath(DEVICE_ROOT) / snapshot_id / DEVICE_PLAN_FILE


def player_figures_path(snapshot_id: str) -> PurePosixPath:
    """The capture's player figures, relative to ``data/``:
    ``device/<capture>/player-figures.json``, beside the capture's device-plan table."""

    return device_plan_path(snapshot_id).with_name(PLAYER_FIGURES_FILE)


def device_plan_capture(device_plan: str) -> str | None:
    """The capture a directory line's ``device_plan`` names, or None where the path is
    not a per-capture table (``device/<capture>/device-plan.json``)."""

    parts = PurePosixPath(device_plan).parts
    if len(parts) == 3 and parts[0] == DEVICE_ROOT and parts[2] == DEVICE_PLAN_FILE:
        return parts[1]
    return None


@dataclass(frozen=True, slots=True)
class PublishedLeague:
    """One line of the directory: the league, its season and deadline, and its tree."""

    league_id: int
    league_name: str
    season: str
    gameweek: int
    path: str
    #: The league's device-plan table, relative to ``data/`` (``device_plan_path``); None on
    #: a line from before the per-capture table, whose readers take the tree's own copy.
    device_plan: str | None = None
    #: The sha256 of that table's file, its version: the table at a path is replaced when
    #: its capture is published again. Present exactly when ``device_plan`` is.
    device_plan_sha256: str | None = None

    def as_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "league_id": int(self.league_id),
            "league_name": str(self.league_name),
            "season": str(self.season),
            "gameweek": int(self.gameweek),
            "path": str(self.path),
        }
        if self.device_plan is not None:
            # Not coerced: a value that is not a path is refused where the line is checked.
            record["device_plan"] = self.device_plan
        if self.device_plan_sha256 is not None:
            record["device_plan_sha256"] = self.device_plan_sha256
        return record


def _published(record: object) -> PublishedLeague:
    if not isinstance(record, dict):
        raise LeagueDirectoryError("A directory line is an object.")
    league_id, name, season, gameweek, path, device_plan, digest = (
        record.get("league_id"),
        record.get("league_name"),
        record.get("season"),
        record.get("gameweek"),
        record.get("path"),
        record.get("device_plan"),
        record.get("device_plan_sha256"),
    )
    if device_plan is not None and (
        not isinstance(device_plan, str)
        or not device_plan
        or PurePosixPath(device_plan).is_absolute()
        or ".." in PurePosixPath(device_plan).parts
    ):
        raise LeagueDirectoryError(f"A directory line names no usable device plan: {record!r}.")
    if (device_plan is None) != (digest is None) or (
        digest is not None and (not isinstance(digest, str) or not _SHA256.fullmatch(digest))
    ):
        raise LeagueDirectoryError(
            f"A directory line names its device plan with the sha256 of its bytes: {record!r}."
        )
    if (
        isinstance(league_id, bool)
        or not isinstance(league_id, int)
        or league_id <= 0
        or not isinstance(name, str)
        or not name.strip()
        or not isinstance(season, str)
        or not season.strip()
        or isinstance(gameweek, bool)
        or not isinstance(gameweek, int)
        or gameweek <= 0
        or not isinstance(path, str)
        or PurePosixPath(path).is_absolute()
        or ".." in PurePosixPath(path).parts
        or not path
    ):
        raise LeagueDirectoryError(f"A directory line is not a published league: {record!r}.")
    return PublishedLeague(league_id, name, season, gameweek, path, device_plan, digest)


def parse_league_directory(text: str, source: Path) -> list[PublishedLeague]:
    """Validate the directory text, retaining the source name in diagnostics."""

    document = json.loads(text)
    if (
        not isinstance(document, dict)
        or document.get("contract_version") != LEAGUE_DIRECTORY_CONTRACT_VERSION
        or not isinstance(document.get("payload"), dict)
        or not isinstance(document["payload"].get("leagues"), list)
    ):
        raise LeagueDirectoryError(f"{source} is not a league directory.")
    leagues = [_published(record) for record in document["payload"]["leagues"]]
    ids = [league.league_id for league in leagues]
    if len(set(ids)) != len(ids):
        raise LeagueDirectoryError(f"{source} lists a league twice.")
    return leagues


def league_directory_document(
    leagues: Iterable[PublishedLeague],
    *,
    generated_at_utc: str,
    source_kind: str = "live",
) -> dict[str, Any]:
    """The complete publication directory, validated and ordered by league id."""

    rows = sorted((_published(league.as_record()) for league in leagues), key=lambda r: r.league_id)
    if not rows:
        raise LeagueDirectoryError("A directory lists at least one league.")
    if len({row.league_id for row in rows}) != len(rows):
        raise LeagueDirectoryError("A directory lists a league once.")
    if len({row.path for row in rows}) != len(rows):
        raise LeagueDirectoryError("Two leagues cannot share a tree.")
    return {
        "contract_version": LEAGUE_DIRECTORY_CONTRACT_VERSION,
        "generated_at_utc": generated_at_utc,
        "source_kind": source_kind,
        "payload": {"leagues": [row.as_record() for row in rows]},
    }


def parse_legacy_tree_league_id(text: str) -> int | None:
    """The league named in a legacy members document, if readable."""

    try:
        document = json.loads(text)
        league_id = document["payload"]["league_id"]
    except (ValueError, KeyError, TypeError):
        return None
    return league_id if isinstance(league_id, int) and not isinstance(league_id, bool) else None

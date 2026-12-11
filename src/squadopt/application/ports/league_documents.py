"""League directory operations used by publication and settlement."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from squadopt.contracts.league_tree import PublishedLeague


class LeagueDocuments(Protocol):
    def read_league_directory(self, site_data_root: Path) -> list[PublishedLeague]: ...

    def write_league_directory(
        self,
        site_data_root: Path,
        leagues: Iterable[PublishedLeague],
        *,
        generated_at_utc: str,
        source_kind: str = "live",
    ) -> Path: ...

    def legacy_tree_league_id(self, site_data_root: Path) -> int | None: ...

    def device_plan_sha256(self, site_data_root: Path, device_plan: str) -> str | None: ...

    def find_league_tree(self, site_data_root: Path, league_id: int) -> Path | None: ...

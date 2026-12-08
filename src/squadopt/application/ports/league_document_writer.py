"""The writes through which league publication exposes documents and freezes advice."""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol


class LeagueDocumentWriter(Protocol):
    """Filesystem boundaries for the existing publication and create-once rules."""

    def write_text(self, path: Path, text: str) -> None: ...

    def replace_tree(self, source: Path, destination: Path) -> None: ...

    def write_identity(self, target: Path, record: Mapping[str, object]) -> None: ...

    def write_advice_record(
        self,
        directory: Path,
        record: Mapping[str, object],
        payload: bytes,
        check_existing: Callable[[bytes], None],
    ) -> None: ...

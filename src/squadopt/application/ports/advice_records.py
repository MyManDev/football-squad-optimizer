"""The store of immutable member advice records, kept apart from the published tree."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol


class AdviceRecordFiles(Protocol):
    def write_record(
        self,
        directory: Path,
        record: Mapping[str, object],
        payload: bytes,
        check_existing: Callable[[bytes], None],
    ) -> None:
        """Land one record at its own address, once.

        The record appears complete or not at all. Where one already stands there,
        ``check_existing`` receives its bytes and decides whether it is the same advice;
        nothing is overwritten.
        """
        ...

"""Filesystem adapter for the capture reader port."""

from dataclasses import dataclass
from pathlib import Path

from squadopt.data.capture import CapturedSnapshot, CaptureReader
from squadopt.data.snapshots import list_snapshot_ids, read_snapshot


@dataclass(frozen=True, slots=True)
class FileCaptureReader:
    def read_snapshot(self, root: Path | str, snapshot_id: str) -> CapturedSnapshot:
        return read_snapshot(root, snapshot_id)

    def list_snapshot_ids(self, root: Path | str, *, source: str | None = None) -> tuple[str, ...]:
        return list_snapshot_ids(root, source=source)


FILE_CAPTURE_READER: CaptureReader = FileCaptureReader()

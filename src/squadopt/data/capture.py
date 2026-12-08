"""The value of a capture, its identity, and the port for reading verified captures."""

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Final, Protocol

from squadopt.data.canonical import sha256_of_bytes
from squadopt.data.errors import DataSourceError
from squadopt.data.timestamps import as_instant, normalize_utc_timestamp

# Bumped only when the on-disk layout changes in a way an existing reader cannot
# interpret. It is part of the fingerprint, so a layout change can never silently
# reuse the identifier of a snapshot written under the old layout.
SNAPSHOT_SCHEMA_VERSION: Final = "snapshot_v1"

# The identifier carries a readable timestamp so a directory listing sorts into
# capture order, and a digest prefix so two captures inside the same second stay
# distinct. Integrity does not rest on this prefix: the full digest lives in the
# metadata and is recomputed on every read.
_ID_TIMESTAMP_FORMAT: Final = "%Y%m%dT%H%M%SZ"
_ID_DIGEST_CHARACTERS: Final = 12


@dataclass(frozen=True, slots=True)
class SnapshotMetadata:
    """What was captured, from where, and when.

    ``fingerprint`` covers the source, the capture time, the schema version and every
    payload checksum. Recomputing it on read is what turns "these files are on disk"
    into "these are the bytes that were captured".
    """

    snapshot_id: str
    source: str
    captured_at_utc: str
    schema_version: str
    checksums: Mapping[str, str]
    fingerprint: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "checksums", MappingProxyType(dict(self.checksums)))


@dataclass(frozen=True, slots=True)
class CapturedSnapshot:
    """A verified snapshot: its metadata and the payload bytes it recorded."""

    metadata: SnapshotMetadata
    payloads: Mapping[str, bytes]

    def __post_init__(self) -> None:
        object.__setattr__(self, "payloads", MappingProxyType(dict(self.payloads)))


def payload_checksum(content: bytes) -> str:
    """Return the SHA-256 digest of one raw payload.

    The same digest a table manifest records (`squadopt.data.checksums`), so a payload and
    a table hash mean the same thing.
    """

    return sha256_of_bytes(content)


def normalize_captured_at(value: str) -> str:
    """Return the canonical UTC spelling of a capture timestamp.

    The capture time is not decoration. Availability is only usable as an inference
    rule because we can show the capture preceded the deadline, and that argument is
    worthless if the timestamp is ambiguous. A naive timestamp or a non-UTC offset is
    therefore rejected instead of being assumed to mean UTC.

    Whatever precision the caller supplies is preserved. Truncating to whole seconds
    would silently merge two distinct captures.
    """

    return normalize_utc_timestamp(value, label="captured_at_utc")


def snapshot_fingerprint(
    *,
    source: str,
    captured_at_utc: str,
    schema_version: str,
    checksums: Mapping[str, str],
) -> str:
    """Return the digest binding a capture's provenance to its contents.

    Serialisation is sorted and separator-fixed so the digest depends on the values
    and not on dictionary ordering or formatting choices.
    """

    document = json.dumps(
        {
            "source": source,
            "captured_at_utc": captured_at_utc,
            "schema_version": schema_version,
            "checksums": dict(sorted(checksums.items())),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(document.encode("utf-8")).hexdigest()


def build_snapshot_id(*, source: str, captured_at_utc: str, fingerprint: str) -> str:
    """Return the directory-safe identifier for a capture."""

    stamp = as_instant(captured_at_utc).strftime(_ID_TIMESTAMP_FORMAT)
    return f"{source}-{stamp}-{fingerprint[:_ID_DIGEST_CHARACTERS]}"


def snapshot_id_second(snapshot_id: str) -> datetime:
    """The capture time an identifier carries, to the whole second.

    ``build_snapshot_id`` writes the capture time between the source and the digest, so a
    listing can be placed in time without opening any capture. The stamp is the capture time
    truncated to the second: it orders exactly against a whole-second instant such as a
    deadline, and anything finer needs the ``captured_at_utc`` that ``read_snapshot``
    verifies.
    """

    parts = snapshot_id.rsplit("-", 2)
    if len(parts) == 3:
        try:
            return datetime.strptime(parts[1], _ID_TIMESTAMP_FORMAT).replace(tzinfo=UTC)
        except ValueError:
            pass
    raise DataSourceError(
        f"{snapshot_id!r} is not a snapshot identifier: it carries no capture stamp between "
        "its source and its digest."
    )


class CaptureReader(Protocol):
    """Read the bytes captured at a named root or list the captures it holds."""

    def read_snapshot(self, root: Path | str, snapshot_id: str) -> CapturedSnapshot: ...

    def list_snapshot_ids(
        self, root: Path | str, *, source: str | None = None
    ) -> tuple[str, ...]: ...


@dataclass(frozen=True, slots=True)
class CaptureReaderWithRead:
    """Use a scoped read function (for example, a publication cache) with the same listing."""

    source: CaptureReader
    read: Callable[[Path, str], CapturedSnapshot]

    def read_snapshot(self, root: Path | str, snapshot_id: str) -> CapturedSnapshot:
        return self.read(Path(root), snapshot_id)

    def list_snapshot_ids(self, root: Path | str, *, source: str | None = None) -> tuple[str, ...]:
        return self.source.list_snapshot_ids(root, source=source)

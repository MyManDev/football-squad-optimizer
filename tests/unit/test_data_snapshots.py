"""Tests for the immutable pre-deadline snapshot store.

Every payload here is invented. The store is deliberately ignorant of payload
meaning, so exercising it needs no live source and no network.
"""

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from squadopt.data.errors import (
    DataSourceError,
    SnapshotExistsError,
    SnapshotIntegrityError,
)
from squadopt.data.snapshots import (
    METADATA_FILENAME,
    PAYLOAD_DIRECTORY,
    SNAPSHOT_SCHEMA_VERSION,
    build_snapshot_id,
    list_snapshot_ids,
    normalize_captured_at,
    payload_checksum,
    read_snapshot,
    snapshot_fingerprint,
    snapshot_id_second,
    write_snapshot,
)

SOURCE = "fpl-live"
CAPTURED_AT = "2026-08-21T16:00:00Z"
PAYLOADS = {
    "bootstrap-static.json": b'{"events": []}',
    "fixtures.json": b"[]",
}


def _write(root: Path, *, captured_at: str = CAPTURED_AT, **overrides: object) -> str:
    payloads = overrides.get("payloads", PAYLOADS)
    assert isinstance(payloads, dict)
    metadata = write_snapshot(
        root,
        source=str(overrides.get("source", SOURCE)),
        captured_at_utc=captured_at,
        payloads=payloads,
    )
    return metadata.snapshot_id


# --- round trip -------------------------------------------------------------


def test_written_payloads_are_returned_unchanged(tmp_path: Path) -> None:
    identifier = _write(tmp_path)

    snapshot = read_snapshot(tmp_path, identifier)

    assert dict(snapshot.payloads) == PAYLOADS


def test_metadata_records_provenance_and_checksums(tmp_path: Path) -> None:
    identifier = _write(tmp_path)

    metadata = read_snapshot(tmp_path, identifier).metadata

    assert metadata.source == SOURCE
    assert metadata.captured_at_utc == CAPTURED_AT
    assert metadata.schema_version == SNAPSHOT_SCHEMA_VERSION
    assert dict(metadata.checksums) == {
        name: payload_checksum(content) for name, content in PAYLOADS.items()
    }


def test_identifier_sorts_by_capture_time_and_names_its_source(tmp_path: Path) -> None:
    identifier = _write(tmp_path)

    assert identifier.startswith(f"{SOURCE}-20260821T160000Z-")


def test_an_identifier_gives_back_its_capture_time_to_the_second(tmp_path: Path) -> None:
    """A listing is placed in time without opening a capture, a source with hyphens too."""

    identifier = _write(tmp_path, source="fpl-elite-picks", captured_at="2026-10-30T07:00:40.33Z")

    assert snapshot_id_second(identifier) == datetime(2026, 10, 30, 7, 0, 40, tzinfo=UTC)
    assert read_snapshot(tmp_path, identifier).metadata.captured_at_utc.startswith(
        "2026-10-30T07:00:40.33"
    )


@pytest.mark.parametrize(
    "identifier", ["fpl-live", "fpl-live-20261030-abc", "fpl-live-2026103OT070040Z-abc", ""]
)
def test_a_name_without_a_capture_stamp_is_refused(identifier: str) -> None:
    with pytest.raises(DataSourceError, match="carries no capture stamp"):
        snapshot_id_second(identifier)


# --- determinism ------------------------------------------------------------


def test_identical_captures_produce_identical_identifiers(tmp_path: Path) -> None:
    """Same source, same instant, same bytes must fingerprint the same way."""

    first = _write(tmp_path / "a")
    second = _write(tmp_path / "b")

    assert first == second


def test_metadata_serialization_is_byte_identical_for_identical_captures(tmp_path: Path) -> None:
    first = _write(tmp_path / "a")
    second = _write(tmp_path / "b")

    assert (tmp_path / "a" / first / METADATA_FILENAME).read_bytes() == (
        tmp_path / "b" / second / METADATA_FILENAME
    ).read_bytes()


def test_metadata_is_written_with_lf_line_endings_on_every_platform(tmp_path: Path) -> None:
    """A real Windows capture's metadata carried 62 CRLF endings; the bytes now match Linux's."""

    identifier = _write(tmp_path)
    raw = (tmp_path / identifier / METADATA_FILENAME).read_bytes()

    assert b"\r" not in raw
    assert raw == (json.dumps(json.loads(raw), indent=2, sort_keys=True) + "\n").encode("utf-8")


def test_metadata_leaves_no_staging_file_beside_it(tmp_path: Path) -> None:
    identifier = _write(tmp_path)

    assert sorted(entry.name for entry in (tmp_path / identifier).iterdir()) == [
        METADATA_FILENAME,
        PAYLOAD_DIRECTORY,
    ]


def test_a_metadata_write_that_dies_part_way_leaves_no_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bytes are staged in a sibling, so a writer that dies leaves an interrupted capture.

    The write dies after the metadata bytes are written and before they are published. What
    it leaves must be a directory with no metadata, which no listing counts as a capture,
    and not a half-written file that would be listed as the newest one.
    """

    earlier = _write(tmp_path, captured_at="2026-08-21T15:00:00Z")

    def die(descriptor: int) -> None:
        raise OSError("the writer was stopped")

    monkeypatch.setattr(os, "fsync", die)
    with pytest.raises(OSError, match="the writer was stopped"):
        _write(tmp_path)
    monkeypatch.undo()

    interrupted = [entry for entry in tmp_path.iterdir() if entry.name != earlier]
    assert len(interrupted) == 1
    assert sorted(entry.name for entry in interrupted[0].iterdir()) == [PAYLOAD_DIRECTORY]
    assert list_snapshot_ids(tmp_path, source=SOURCE) == (earlier,)


def test_a_later_capture_of_the_same_bytes_is_a_different_snapshot(tmp_path: Path) -> None:
    first = _write(tmp_path)
    second = _write(tmp_path, captured_at="2026-08-21T16:00:01Z")

    assert first != second


def test_changed_payload_bytes_change_the_identifier(tmp_path: Path) -> None:
    first = _write(tmp_path)
    second = _write(
        tmp_path,
        payloads={**PAYLOADS, "fixtures.json": b'[{"id": 1}]'},
    )

    assert first != second


def test_payload_ordering_does_not_affect_the_identifier(tmp_path: Path) -> None:
    reversed_payloads = dict(reversed(list(PAYLOADS.items())))

    first = _write(tmp_path / "a")
    second = _write(tmp_path / "b", payloads=reversed_payloads)

    assert first == second


def test_schema_version_participates_in_the_fingerprint() -> None:
    """A layout change must not be able to reuse an existing snapshot's identity."""

    arguments = {
        "source": SOURCE,
        "captured_at_utc": CAPTURED_AT,
        "checksums": {"a.json": payload_checksum(b"{}")},
    }

    assert snapshot_fingerprint(schema_version="snapshot_v1", **arguments) != snapshot_fingerprint(
        schema_version="snapshot_v2", **arguments
    )


# --- immutability -----------------------------------------------------------


def test_rewriting_a_snapshot_is_refused(tmp_path: Path) -> None:
    _write(tmp_path)

    with pytest.raises(SnapshotExistsError, match="never overwritten"):
        _write(tmp_path)


# --- capture timestamps -----------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-08-21T16:00:00Z", "2026-08-21T16:00:00Z"),
        ("2026-08-21T16:00:00+00:00", "2026-08-21T16:00:00Z"),
        ("2026-08-21T16:00:00.123456Z", "2026-08-21T16:00:00.123456Z"),
    ],
)
def test_utc_timestamps_normalize_to_one_spelling(value: str, expected: str) -> None:
    assert normalize_captured_at(value) == expected


def test_sub_second_precision_is_preserved_rather_than_truncated() -> None:
    """Truncating would silently merge two captures taken inside the same second."""

    first = build_snapshot_id(
        source=SOURCE,
        captured_at_utc=normalize_captured_at("2026-08-21T16:00:00.000001Z"),
        fingerprint=payload_checksum(b"a"),
    )
    second = build_snapshot_id(
        source=SOURCE,
        captured_at_utc=normalize_captured_at("2026-08-21T16:00:00.000002Z"),
        fingerprint=payload_checksum(b"b"),
    )

    assert first != second


def test_a_naive_timestamp_is_rejected() -> None:
    with pytest.raises(DataSourceError, match="must state a timezone"):
        normalize_captured_at("2026-08-21T16:00:00")


def test_a_non_utc_offset_is_rejected() -> None:
    """A deadline argument made in local time cannot be audited later."""

    with pytest.raises(DataSourceError, match="must be expressed in UTC"):
        normalize_captured_at("2026-08-21T16:00:00+03:00")


def test_an_unparseable_timestamp_is_rejected() -> None:
    with pytest.raises(DataSourceError, match="ISO-8601"):
        normalize_captured_at("last Tuesday")


# --- name validation --------------------------------------------------------


@pytest.mark.parametrize("source", ["../escape", "FPL-Live", "fpl live", "", "fpl/live"])
def test_a_source_name_that_is_not_a_plain_identifier_is_rejected(
    tmp_path: Path, source: str
) -> None:
    with pytest.raises(DataSourceError, match="lowercase hyphenated identifier"):
        write_snapshot(
            tmp_path,
            source=source,
            captured_at_utc=CAPTURED_AT,
            payloads=PAYLOADS,
        )


@pytest.mark.parametrize("name", ["../escape.json", "nested/file.json", "Bootstrap.json"])
def test_a_payload_name_that_could_escape_the_snapshot_is_rejected(
    tmp_path: Path, name: str
) -> None:
    with pytest.raises(DataSourceError, match="Payload names must be lowercase"):
        write_snapshot(
            tmp_path,
            source=SOURCE,
            captured_at_utc=CAPTURED_AT,
            payloads={name: b"{}"},
        )


def test_decoded_text_is_rejected_in_place_of_raw_bytes(tmp_path: Path) -> None:
    """Storing decoded text would make the checksum depend on the decoder."""

    with pytest.raises(DataSourceError, match="raw bytes"):
        write_snapshot(
            tmp_path,
            source=SOURCE,
            captured_at_utc=CAPTURED_AT,
            payloads={"bootstrap-static.json": "{}"},  # type: ignore[dict-item]
        )


def test_a_snapshot_with_no_payloads_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(DataSourceError, match="at least one named payload"):
        write_snapshot(
            tmp_path,
            source=SOURCE,
            captured_at_utc=CAPTURED_AT,
            payloads={},
        )


# --- integrity --------------------------------------------------------------


def test_an_edited_payload_is_detected(tmp_path: Path) -> None:
    identifier = _write(tmp_path)
    (tmp_path / identifier / PAYLOAD_DIRECTORY / "fixtures.json").write_bytes(b'[{"id": 99}]')

    with pytest.raises(SnapshotIntegrityError, match="does not match its recorded checksum"):
        read_snapshot(tmp_path, identifier)


def test_edited_provenance_is_detected(tmp_path: Path) -> None:
    """Moving the capture time later would make a leaky decision look timely."""

    identifier = _write(tmp_path)
    path = tmp_path / identifier / METADATA_FILENAME
    document = json.loads(path.read_text(encoding="utf-8"))
    document["captured_at_utc"] = "2026-08-21T18:00:00Z"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SnapshotIntegrityError, match="metadata fingerprints to"):
        read_snapshot(tmp_path, identifier)


def test_an_edited_fingerprint_is_detected(tmp_path: Path) -> None:
    identifier = _write(tmp_path)
    path = tmp_path / identifier / METADATA_FILENAME
    document = json.loads(path.read_text(encoding="utf-8"))
    document["fingerprint"] = payload_checksum(b"forged")
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SnapshotIntegrityError):
        read_snapshot(tmp_path, identifier)


def test_metadata_relocated_into_another_directory_is_detected(tmp_path: Path) -> None:
    identifier = _write(tmp_path)
    (tmp_path / identifier).rename(tmp_path / "fpl-live-20260821T160000Z-000000000000")

    with pytest.raises(SnapshotIntegrityError, match="identifying itself as"):
        read_snapshot(tmp_path, "fpl-live-20260821T160000Z-000000000000")


def test_a_missing_payload_file_is_detected(tmp_path: Path) -> None:
    identifier = _write(tmp_path)
    (tmp_path / identifier / PAYLOAD_DIRECTORY / "fixtures.json").unlink()

    with pytest.raises(SnapshotIntegrityError, match="is missing"):
        read_snapshot(tmp_path, identifier)


def test_an_unrecorded_extra_payload_is_detected(tmp_path: Path) -> None:
    """An unrecorded file would otherwise be invisible to the checksum pass."""

    identifier = _write(tmp_path)
    (tmp_path / identifier / PAYLOAD_DIRECTORY / "smuggled.json").write_bytes(b"{}")

    with pytest.raises(SnapshotIntegrityError, match="does not record"):
        read_snapshot(tmp_path, identifier)


def test_reading_an_absent_snapshot_names_what_was_expected(tmp_path: Path) -> None:
    with pytest.raises(DataSourceError, match="No snapshot metadata at"):
        read_snapshot(tmp_path, "fpl-live-20260821T160000Z-000000000000")


def test_unparseable_metadata_is_reported_as_an_integrity_failure(tmp_path: Path) -> None:
    identifier = _write(tmp_path)
    (tmp_path / identifier / METADATA_FILENAME).write_text("{not json", encoding="utf-8")

    with pytest.raises(SnapshotIntegrityError, match="not valid JSON"):
        read_snapshot(tmp_path, identifier)


# --- listing ----------------------------------------------------------------


def test_snapshots_list_in_capture_order(tmp_path: Path) -> None:
    later = _write(tmp_path, captured_at="2026-08-21T17:00:00Z")
    earlier = _write(tmp_path, captured_at="2026-08-21T16:00:00Z")

    assert list_snapshot_ids(tmp_path) == (earlier, later)


def test_a_directory_without_metadata_is_not_listed_as_a_snapshot(tmp_path: Path) -> None:
    """An interrupted capture must not be mistaken for a usable one."""

    identifier = _write(tmp_path)
    (tmp_path / "fpl-live-20260821T170000Z-abcabcabcabc" / PAYLOAD_DIRECTORY).mkdir(parents=True)

    assert list_snapshot_ids(tmp_path) == (identifier,)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b'{\n  "captured_at_utc": "2026-08-21T17:0', "cannot be read as JSON"),
        (b"", "cannot be read as JSON"),
        (b"\xff\xfe\x00not text", "cannot be read as JSON"),
        (b"[]\n", "is not a JSON object"),
    ],
    ids=["truncated", "empty", "not text", "not an object"],
)
def test_a_capture_whose_metadata_does_not_parse_is_skipped_and_logged(
    content: bytes, reason: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Consumers take the last listed capture, so an unreadable newest one must not be listed.

    The earlier capture stays the newest, and the skipped directory is named in the log so
    an operator can see why the listing ended where it did.
    """

    earlier = _write(tmp_path, captured_at="2026-08-21T16:00:00Z")
    broken = _write(tmp_path, captured_at="2026-08-21T17:00:00Z")
    (tmp_path / broken / METADATA_FILENAME).write_bytes(content)

    with caplog.at_level(logging.WARNING, logger="squadopt.data.snapshots"):
        assert list_snapshot_ids(tmp_path, source=SOURCE) == (earlier,)
        assert list_snapshot_ids(tmp_path) == (earlier,)

    assert any(broken in record.getMessage() for record in caplog.records)
    assert all(reason in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig"], ids=["utf-16", "utf-8 with a BOM"])
def test_metadata_the_reader_cannot_decode_is_not_listed_even_when_it_is_an_object(
    encoding: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The listing decodes metadata the way ``read_snapshot`` does: UTF-8, no byte order mark.

    ``json.loads`` on raw bytes also accepts UTF-16, UTF-32 and a UTF-8 BOM, which the reader
    refuses. Here the newest capture's own metadata, a whole and correct object, is re-encoded
    so that only its encoding is wrong; listing it would make it the newest capture and the
    reader would then fail on it.
    """

    earlier = _write(tmp_path, captured_at="2026-08-21T16:00:00Z")
    unreadable = _write(tmp_path, captured_at="2026-08-21T17:00:00Z")
    metadata_path = tmp_path / unreadable / METADATA_FILENAME
    metadata_path.write_bytes(metadata_path.read_text(encoding="utf-8").encode(encoding))

    with pytest.raises((SnapshotIntegrityError, UnicodeDecodeError)):
        read_snapshot(tmp_path, unreadable)
    with caplog.at_level(logging.WARNING, logger="squadopt.data.snapshots"):
        assert list_snapshot_ids(tmp_path, source=SOURCE) == (earlier,)

    assert any(unreadable in record.getMessage() for record in caplog.records)


def test_another_sources_broken_metadata_is_not_opened_for_a_filtered_listing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The filter comes first, so asking for one source does not log another's damage."""

    live = _write(tmp_path)
    cohort = _write(tmp_path, source="fpl-top100")
    (tmp_path / cohort / METADATA_FILENAME).write_bytes(b"{")

    with caplog.at_level(logging.WARNING, logger="squadopt.data.snapshots"):
        assert list_snapshot_ids(tmp_path, source=SOURCE) == (live,)

    assert caplog.records == []


def test_listing_an_absent_root_is_empty_rather_than_an_error(tmp_path: Path) -> None:
    assert list_snapshot_ids(tmp_path / "never-captured") == ()


def test_lexical_order_is_capture_order_only_within_one_source(tmp_path: Path) -> None:
    """The listing's ordering claim, and the exact case where it does not hold.

    An identifier leads with its source, so a sort orders by collector name before it
    orders by time. Several collectors default to the same root, which is how the last
    entry of an unfiltered listing came to mean "whichever source sorts last" rather than
    "the newest capture".
    """

    live = _write(tmp_path, captured_at="2026-08-21T17:00:00Z")
    cohort = _write(tmp_path, source="fpl-top200", captured_at="2026-01-01T12:00:00Z")

    # Older, and still last: the unfiltered listing is a listing, not a choice.
    assert list_snapshot_ids(tmp_path) == (live, cohort)
    assert list_snapshot_ids(tmp_path, source=SOURCE) == (live,)
    assert list_snapshot_ids(tmp_path, source="fpl-top200") == (cohort,)


def test_one_source_still_lists_in_capture_order(tmp_path: Path) -> None:
    later = _write(tmp_path, captured_at="2026-08-21T17:00:00Z")
    earlier = _write(tmp_path, captured_at="2026-08-21T16:00:00Z")
    _write(tmp_path, source="fpl-top100", captured_at="2026-08-21T18:00:00Z")

    assert list_snapshot_ids(tmp_path, source=SOURCE) == (earlier, later)


def test_a_source_nothing_captured_lists_nothing(tmp_path: Path) -> None:
    """Empty rather than falling back to another collector's capture."""

    _write(tmp_path)

    assert list_snapshot_ids(tmp_path, source="fpl-elite-picks") == ()


def test_a_source_filter_is_held_to_the_same_shape_a_capture_is_written_with(
    tmp_path: Path,
) -> None:
    """A filter that cannot name a real source would silently match nothing."""

    _write(tmp_path)

    with pytest.raises(DataSourceError):
        list_snapshot_ids(tmp_path, source="Not A Source")


def test_capture_records_and_identity_helpers_keep_their_storage_imports() -> None:
    from squadopt.data import capture, snapshots

    for name in (
        "CapturedSnapshot",
        "SnapshotMetadata",
        "SNAPSHOT_SCHEMA_VERSION",
        "build_snapshot_id",
        "normalize_captured_at",
        "payload_checksum",
        "snapshot_fingerprint",
        "snapshot_id_second",
    ):
        assert getattr(snapshots, name) is getattr(capture, name)

"""Load a Phase C manifest and the exact CSV bytes its checksums identify."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import pandas as pd

from squadopt.evaluation.component_handoff import (
    OOF_ARTIFACT_COLUMNS,
    ROSTER_ARTIFACT_COLUMNS,
    PhaseCComponentHandoff,
    parse_component_manifest,
    parse_component_manifest_document,
    validate_component_contract,
    validate_component_csv_columns,
    validate_component_rows,
    verified_component_digest,
)
from squadopt.evaluation.models import EvaluationValidationError


def _read_bytes(path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise EvaluationValidationError(f"Cannot read Phase C {label} {path}: {error}") from error


def _manifest(path: Path) -> dict[str, object]:
    return parse_component_manifest_document(_read_bytes(path, "manifest"), str(path))


def _file_sha256(path: Path, label: str) -> str:
    return hashlib.sha256(_read_bytes(path, label)).hexdigest()


def _sha256(path: Path, field: object, label: str) -> str:
    return verified_component_digest(_read_bytes(path, label), field, label)


class _NamedCSVBytes(BytesIO):
    """Pandas infers compression from the path and parses the verified buffer."""

    def __init__(self, content: bytes, path: Path) -> None:
        super().__init__(content)
        self._path = path

    def __fspath__(self) -> str:
        return str(self._path)


def _parse_csv(
    path: Path, content: bytes, columns: tuple[str, ...], dtypes: dict[str, str]
) -> pd.DataFrame:
    try:
        with _NamedCSVBytes(content, path) as source:
            frame = pd.read_csv(source, dtype=dtypes)
    except (OSError, TypeError, ValueError, pd.errors.ParserError) as error:
        raise EvaluationValidationError(f"Cannot read Phase C CSV {path}: {error}") from error
    validate_component_csv_columns(frame, columns, path.name)
    return frame


def _read_csv(path: Path, columns: tuple[str, ...], dtypes: dict[str, str]) -> pd.DataFrame:
    return _parse_csv(path, _read_bytes(path, "CSV"), columns, dtypes)


def read_phase_c_component_handoff(
    table_path: Path,
    roster_path: Path,
    manifest_path: Path,
    *,
    development_contract: str | None = None,
) -> PhaseCComponentHandoff:
    """Read the frozen v1 handoff or explicitly select the separate development contract."""
    table_path, roster_path, manifest_path = map(Path, (table_path, roster_path, manifest_path))
    validate_component_contract(development_contract)
    manifest = parse_component_manifest(
        _read_bytes(manifest_path, "manifest"),
        label=str(manifest_path),
        table_name=table_path.name,
        roster_name=roster_path.name,
        development_contract=development_contract,
    )
    table_bytes = _read_bytes(table_path, "OOF table")
    table_digest = verified_component_digest(
        table_bytes, manifest.document["table_sha256"], "OOF table"
    )
    roster_bytes = _read_bytes(roster_path, "roster")
    roster_digest = verified_component_digest(
        roster_bytes, manifest.document["roster_sha256"], "roster"
    )
    table = _parse_csv(
        table_path, table_bytes, OOF_ARTIFACT_COLUMNS, manifest.column_dtypes(roster=False)
    )
    roster = _parse_csv(
        roster_path, roster_bytes, ROSTER_ARTIFACT_COLUMNS, manifest.column_dtypes(roster=True)
    )
    return validate_component_rows(
        manifest, table, roster, table_digest=table_digest, roster_digest=roster_digest
    )

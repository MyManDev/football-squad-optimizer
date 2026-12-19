"""Offline Python publisher -> real TypeScript consumer, including index addresses."""

import json
import os
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tests.unit.test_league_views import _Provider, _two_member_standings
from tests.unit.test_member_windows import ENTRY, SEASON, _window_world

from squadopt.application.entries import EntryRegistration
from squadopt.application.league_views import build_league_views
from squadopt.platform.advice_documents import validate_advice_document
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS

pytestmark = pytest.mark.skipif(
    os.environ.get("SQUADOPT_PUBLICATION_CONTRACT") != "1",
    reason="Opt-in cross-language acceptance requires installed web dependencies.",
)
window_world = _window_world
ROOT = Path(__file__).resolve().parents[2]


def test_python_publication_is_consumed_by_typescript(
    window_world: dict[str, Any], tmp_path: Path
) -> None:
    picks = window_world["provider"].picks(ENTRY, SEASON, 1)
    output = tmp_path / "league"
    report = build_league_views(
        _Provider({identifier: replace(picks, entry_id=identifier) for identifier in (101, 202)}),
        tuple(
            EntryRegistration(identifier, f"member-{identifier}", "2026-08-23T00:00:00Z")
            for identifier in (101, 202)
        ),
        window_world["inputs"],
        window_world["projection"],
        window_world["rules"],
        horizon_builder=window_world["builder"],
        league_id=352490,
        league_name="Contract fixture",
        out_dir=output,
        standings=_two_member_standings(),
        now=datetime(2026, 8, 23, 12, tzinfo=UTC),
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
    )
    assert report.rendered_count == 2
    assert {name for name in report.files if name.endswith(("/1.json", "/3.json", "/5.json"))} == {
        f"advice/{entry}/saf-puan/{window}.json" for entry in (101, 202) for window in (1, 3, 5)
    }
    documents = []
    for path in sorted(output.rglob("*.json")):
        relative = path.relative_to(output).as_posix()
        if relative.startswith("advice/") and path.name != "index.json":
            validate_advice_document(path.read_bytes())
        documents.append({"path": relative, "document": json.loads(path.read_bytes())})
    bundle = tmp_path / "publication.json"
    bundle.write_text(json.dumps(documents), encoding="utf-8")
    node = shutil.which("node")
    assert node, "The cross-language acceptance job requires Node."
    result = subprocess.run(
        [
            node,
            "node_modules/vitest/vitest.mjs",
            "run",
            "src/features/league/advice/publicationContract.test.ts",
        ],
        cwd=ROOT / "web",
        env={**os.environ, "SQUADOPT_PUBLICATION_FIXTURE": str(bundle)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

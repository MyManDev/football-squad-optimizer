"""The document readers keep their old import paths for one release."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("former", "current", "names"),
    [
        ("contracts.league_list", "platform.storage.league_documents", ("read_league_list",)),
        (
            "contracts.league_tree",
            "platform.storage.league_documents",
            (
                "device_plan_sha256",
                "find_league_tree",
                "legacy_tree_league_id",
                "published_league_trees",
                "read_league_directory",
                "single_league_tree",
                "write_league_directory",
            ),
        ),
        ("evaluation", "platform.runs.component_handoff", ("read_phase_c_component_handoff",)),
        (
            "evaluation.component_handoff",
            "platform.runs.component_handoff",
            ("read_phase_c_component_handoff", "_manifest", "_file_sha256", "_read_csv", "_sha256"),
        ),
    ],
)
def test_old_names_resolve_to_the_adapter(
    former: str, current: str, names: tuple[str, ...]
) -> None:
    old = importlib.import_module(f"squadopt.{former}")
    adapter = importlib.import_module(f"squadopt.{current}")

    for name in names:
        assert name in dir(old)
        assert getattr(old, name) is getattr(adapter, name)
        if not name.startswith("_"):
            assert name in old.__all__


def test_importing_the_core_does_not_load_the_file_adapters() -> None:
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys\n"
            "import squadopt.contracts.league_list, squadopt.contracts.league_tree\n"
            "import squadopt.evaluation.component_handoff\n"
            "assert not any(m.startswith('squadopt.platform') for m in sys.modules)",
        ],
        env={**os.environ, "PYTHONPATH": str(root / "src")},
        cwd=root,
        check=True,
    )

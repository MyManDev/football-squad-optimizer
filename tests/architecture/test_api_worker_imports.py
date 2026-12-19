"""Exercise the production process entry points with independent Python module caches."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

WORKER_MODULES = {
    "squadopt.optimization.optimizer",
    "squadopt.planning.optimizer",
    "ortools.sat.python.cp_model",
    "squadopt.prediction.component_models",
}


@pytest.mark.parametrize("role", ["api", "worker"])
def test_only_the_worker_loads_the_optimizers_and_models(role: str, tmp_path: Path) -> None:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("SQUADOPT_")
    }
    for name in ("STORE", "SITE_DATA", "SNAPSHOT", "HANDOFF"):
        environment[f"SQUADOPT_BACKEND_{name}_ROOT"] = str(tmp_path / name.lower())
    environment["SQUADOPT_BACKEND_SEASON"] = "2099-00"
    environment["SQUADOPT_REPOSITORY_COMMIT"] = "1" * 40
    src = Path(__file__).resolve().parents[2] / "src"
    environment["PYTHONPATH"] = os.pathsep.join((str(src), environment.get("PYTHONPATH", "")))
    entry = (
        "from squadopt.api.runtime import build_app; build_app()"
        if role == "api"
        else "import squadopt.platform.advice_worker"
    )
    expected = [] if role == "api" else sorted(WORKER_MODULES)
    probe = f"""import sys
{entry}
loaded = sorted(set({sorted(WORKER_MODULES)!r}).intersection(sys.modules))
assert loaded == {expected!r}, loaded
"""
    subprocess.run([sys.executable, "-c", probe], env=environment, check=True)

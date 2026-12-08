"""Write the public UI view schema beside the published views."""

import json
from pathlib import Path

from squadopt.contracts.schema_paths import contract_schema_path
from squadopt.contracts.ui_view import UI_VIEW_CONTRACT_VERSION as UI_VIEW_CONTRACT_VERSION
from squadopt.contracts.ui_view import ui_view_schema as ui_view_schema

UI_VIEW_SCHEMA_PATH = contract_schema_path(UI_VIEW_CONTRACT_VERSION)


def write_ui_view_schema(path: Path | None = None) -> Path:
    """Write the schema to ``path`` (default: the committed contract file)."""

    target = Path(path) if path is not None else UI_VIEW_SCHEMA_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(ui_view_schema(), indent=2, sort_keys=True) + "\n", "utf-8")
    return target

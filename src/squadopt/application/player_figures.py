"""The capture's player figures: what the game states about each player beside his price.

The device-plan table (``device_plan.py``) names every player of a capture with his club,
position and price. The league pages also show two figures the game itself publishes and
the table does not carry: a player's points over the season so far, and the share of all
the game's teams that hold him. This document carries them, one row per element, read out
of the capture's bootstrap and nothing else. It is written once per capture, beside the
table, under ``data/device/<capture>/player-figures.json``.

Every figure is the game's own statement at the capture. Nothing here is a forecast, and
the ownership share is a share of teams, never a chance of anything.

The document is optional. A bootstrap that cannot be read as this module expects yields no
document, and the publication goes on without it: a page draws these figures only where
the document is there.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, Final

PLAYER_FIGURES_CONTRACT_VERSION: Final = "player_figures_v1"


def _whole(value: object) -> int | None:
    """``value`` as a whole number, or None for anything else (a bool is not a number)."""

    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _share_tenths(value: object) -> int | None:
    """The game's ``selected_by_percent`` in tenths of a per cent, or None.

    The game states the share as text with one decimal place ("12.3"). It is kept as an
    integer of tenths so that no reader has to round a float.
    """

    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        share = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    if not share.is_finite() or share < 0 or share > 100:
        return None
    return int((share * 10).to_integral_value())


def player_figures(bootstrap: bytes, *, season: str, snapshot_id: str) -> dict[str, Any] | None:
    """The capture's ``player_figures_v1`` document, or None where the bootstrap has none.

    One row per element that states an id, its season points and its ownership share, in
    element id order. An element missing any of the three is left out, and a bootstrap
    that is not JSON, names no elements or yields no row gives None.
    """

    try:
        document = json.loads(bootstrap)
    except ValueError:
        return None
    elements = document.get("elements") if isinstance(document, dict) else None
    if not isinstance(elements, list):
        return None
    rows: dict[int, dict[str, int]] = {}
    for record in elements:
        if not isinstance(record, dict):
            continue
        element_id = _whole(record.get("id"))
        total_points = _whole(record.get("total_points"))
        selected_by_tenths = _share_tenths(record.get("selected_by_percent"))
        if (
            element_id is None
            or element_id <= 0
            or element_id in rows
            or total_points is None
            or selected_by_tenths is None
        ):
            continue
        rows[element_id] = {
            "element_id": element_id,
            "total_points": total_points,
            "selected_by_tenths": selected_by_tenths,
        }
    if not rows:
        return None
    return {
        "contract_version": PLAYER_FIGURES_CONTRACT_VERSION,
        "season": season,
        "source_snapshot_id": snapshot_id,
        "players": [rows[element_id] for element_id in sorted(rows)],
    }

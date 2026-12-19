"""Validate an already published roster for both its producer and the public reader."""

from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from squadopt.data.errors import DataError
from squadopt.data.timestamps import normalize_utc_timestamp

POSITIONS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def validate_catalog(document: Any) -> dict[str, Any]:
    """Reject incomplete identities instead of silently reducing the roster."""
    positive = {"type": "integer", "minimum": 1}
    text = {"type": "string", "minLength": 1}

    def closed(
        properties: dict[str, Any], optional: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return {
            "type": "object",
            "required": list(properties),
            "additionalProperties": False,
            "properties": {**properties, **(optional or {})},
        }

    schema = closed(
        {
            "contract_version": {"const": "player_catalog_v1"},
            "season": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}$"},
            "source_snapshot_id": {"type": "string", "pattern": "^fpl-live-"},
            "captured_at_utc": {"type": "string", "format": "date-time"},
            "teams": {
                "type": "array",
                "minItems": 1,
                "items": closed({"id": positive, "name": text}),
            },
            "players": {
                "type": "array",
                "minItems": 1,
                "items": closed(
                    {
                        "id": positive,
                        "name": text,
                        "team_id": positive,
                        "team": text,
                        "position": {"enum": list(POSITIONS.values())},
                    },
                    {"short_name": {"type": "string", "minLength": 1, "maxLength": 120}},
                ),
            },
        }
    )
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(document)
    # JSON Schema's optional RFC3339 checker is not installed in every runtime.
    try:
        normalize_utc_timestamp(document["captured_at_utc"], label="Roster capture time")
    except DataError as exc:
        raise ValueError("Invalid roster capture time") from exc
    teams = {row["id"]: row["name"] for row in document["teams"]}
    players = document["players"]
    if len(teams) != len(document["teams"]) or len({p["id"] for p in players}) != len(players):
        raise ValueError("Duplicate roster identity")
    if any(teams.get(p["team_id"]) != p["team"] for p in players):
        raise ValueError("Unknown or inconsistent roster team")
    return dict(document)

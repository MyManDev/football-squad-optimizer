"""The additive public shape of recorded weekly history, without computing any score."""

import json
from pathlib import Path
from typing import Any

from squadopt.application.advice_capabilities import TOP100_WEIGHTS
from squadopt.application.mode_selection import MODE_SLUGS
from squadopt.application.strategies import STRATEGY_CATALOG
from squadopt.application.weekly_suggestion_eval import CONTRACT_VERSION
from squadopt.contracts.schema_paths import contract_schema_path
from squadopt.live.rules import CHIP_NAMES


def history_schema() -> dict[str, Any]:
    text = {"type": "string", "minLength": 1}
    nullable_text = {"type": ["string", "null"], "minLength": 1}
    number = {"type": "number"}
    nullable_number = {"type": ["number", "null"]}
    identifier = {"type": "integer", "minimum": 1}
    chip = {"enum": [None, *CHIP_NAMES]}
    score: dict[str, Any] = {
        "type": "object",
        "properties": {
            key: number for key in ("gross_points", "transfer_hit_points", "net_points")
        },
        "required": ["gross_points", "transfer_hit_points", "net_points"],
    }
    suggested = {
        **score,
        "properties": {
            **score["properties"],
            "captain_bonus_points": number,
            "autosub_points": number,
            "chip": chip,
        },
        "required": [*score["required"], "captain_bonus_points", "autosub_points", "chip"],
    }
    contribution_fields = {
        "player_id": identifier,
        "name": text,
        "points": number,
        "multiplier": {"type": "integer", "minimum": 0, "maximum": 3},
        "counted_points": number,
    }
    contribution = {
        "type": "object",
        "properties": contribution_fields,
        "required": list(contribution_fields),
        "additionalProperties": False,
    }
    actual_detail = {
        "type": "object",
        "properties": {
            "source_snapshot_id": text,
            "captain": contribution,
            "transfers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"player_out": text, "player_in": contribution},
                    "required": ["player_out", "player_in"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["source_snapshot_id", "captain", "transfers"],
        "additionalProperties": False,
    }
    actual_score = {
        **score,
        "properties": {
            **score["properties"],
            "details": {"anyOf": [{"type": "null"}, actual_detail]},
        },
    }
    player = {
        "player_id": identifier,
        "name": text,
        "position": {"enum": ["GK", "DEF", "MID", "FWD"]},
        "role": {"enum": ["starter", "bench"]},
        "captain": {"type": "boolean"},
        "vice_captain": {"type": "boolean"},
        "expected_points": nullable_number,
        "realized_points": number,
        "minutes": {"type": "integer", "minimum": 0},
        "multiplier": {"type": "integer", "minimum": 0, "maximum": 3},
        "counted_points": number,
        "forecast_error": nullable_number,
    }
    plan = {
        "published_path": {"type": "string", "pattern": "^advice/[1-9][0-9]*/"},
        "strategy": {
            "enum": [*STRATEGY_CATALOG, *MODE_SLUGS.values()],
            "$comment": "The rival strategies ortak-koru and fark-yarat are read-only history.",
        },
        "window": {"const": 1},
        "rival_entry_id": {"type": ["integer", "null"], "minimum": 1},
        "chip": chip,
        "captain": nullable_text,
        "moves": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"player_out": nullable_text, "player_in": nullable_text},
                "required": ["player_out", "player_in"],
                "additionalProperties": False,
            },
        },
        "top100_weight": {"enum": list(TOP100_WEIGHTS)},
        "managers_word": {"const": True},
        "expected_points_cost": number,
        "expected_points_cost_ceiling": number,
    }
    week: dict[str, Any] = {
        "gameweek": identifier,
        "status": {"enum": ["available", "unsettled", "unavailable"]},
        "reason": nullable_text,
        "actual_reason": nullable_text,
        **{
            key: {"type": ["string", "null"], "pattern": "Z$"}
            for key in (
                "deadline_utc",
                "advice_captured_at_utc",
                "advice_generated_at_utc",
                "outcome_captured_at_utc",
            )
        },
        "advice_snapshot_id": nullable_text,
        "outcome_snapshot_id": nullable_text,
        "advice_sha256": {"type": ["string", "null"], "pattern": "^[a-f0-9]{64}$"},
        "expected_own_points": nullable_number,
        "net_difference": nullable_number,
        "suggested": {"anyOf": [{"type": "null"}, suggested]},
        "actual": {"anyOf": [{"type": "null"}, actual_score]},
        "players": {
            "type": "array",
            "items": {"type": "object", "properties": player, "required": list(player)},
        },
    }
    required_week = list(week)
    # Written only on a week reviewed once its matches were over, before the game's check.
    week["data_checked"] = {"const": False}
    week["advice_source"] = {"const": "requested_server"}
    week["request_cache_key"] = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
    id_list = {"type": "array", "items": identifier, "uniqueItems": True}
    move_ids = {
        key: {"type": ["integer", "null"], "minimum": 1} for key in ("player_out", "player_in")
    }
    lineup = {
        "starting_xi": {**id_list, "minItems": 11, "maxItems": 11},
        "bench": {**id_list, "minItems": 4, "maxItems": 4},
        "captain": identifier,
        "vice_captain": identifier,
        "chip": chip,
        "transfer_hit_points": {"type": "integer", "minimum": 0},
        "moves": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": move_ids,
                "required": list(move_ids),
                "additionalProperties": False,
            },
        },
    }
    week["recorded_lineup"] = {
        "type": "object",
        "properties": lineup,
        "required": list(lineup),
        "additionalProperties": False,
    }
    week["recorded_plans"] = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": plan,
            "required": [
                "published_path",
                "strategy",
                "window",
                "rival_entry_id",
                "chip",
                "captain",
                "moves",
            ],
            "additionalProperties": False,
        },
    }
    payload = {
        "league_id": {"type": "integer", "minimum": 1},
        "entry_id": identifier,
        "season": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}$"},
        "as_of_snapshot_id": text,
        "weeks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": week,
                "required": required_week,
                "dependentRequired": {
                    "advice_source": ["request_cache_key"],
                    "request_cache_key": ["advice_source"],
                },
            },
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://squadopt.dev/contracts/weekly_suggestion_history_v1.schema.json",
        "type": "object",
        "properties": {
            "contract_version": {"const": CONTRACT_VERSION},
            "generated_at_utc": {"type": "string", "pattern": "Z$"},
            "payload": {"type": "object", "properties": payload, "required": list(payload)},
        },
        "required": ["contract_version", "generated_at_utc", "payload"],
    }


def write_history_schema() -> Path:
    path = contract_schema_path(CONTRACT_VERSION)
    path.write_text(
        json.dumps(history_schema(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path

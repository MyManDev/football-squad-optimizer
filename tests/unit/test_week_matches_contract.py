"""The matches view keeps the activity view whole and closes each match's fields."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

CONTRACTS = Path(__file__).resolve().parents[2] / "docs" / "contracts"
SCHEMA = json.loads((CONTRACTS / "week_matches_v1.schema.json").read_text(encoding="utf-8"))
EXAMPLES = json.loads((CONTRACTS / "week_matches_v1.examples.json").read_text(encoding="utf-8"))
ACTIVITY = json.loads((CONTRACTS / "week_activity_v1.schema.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_matches_examples_follow_the_closed_contract(name: str) -> None:
    Draft202012Validator.check_schema(SCHEMA)
    Draft202012Validator(SCHEMA).validate(EXAMPLES[name])


def test_the_score_and_the_activity_are_the_unmodified_activity_contract() -> None:
    for key in ("week", "activity"):
        assert SCHEMA["properties"][key] == ACTIVITY["properties"][key]
    for key, definition in ACTIVITY["$defs"].items():
        assert SCHEMA["$defs"][key] == definition
    assert set(SCHEMA["$defs"]) - set(ACTIVITY["$defs"]) == {"match"}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("home_score", -1),
        ("away_score", 1.5),
        ("minute", -1),
        ("minute", None),
        ("started", 1),
        ("full_time", "true"),
    ],
)
def test_a_match_field_holds_only_its_kind_of_value(field: str, value: object) -> None:
    document = copy.deepcopy(EXAMPLES["in_progress"])
    document["matches"][0][field] = value
    with pytest.raises(ValidationError):
        Draft202012Validator(SCHEMA).validate(document)


def test_raw_upstream_fields_do_not_belong_to_a_match() -> None:
    document = copy.deepcopy(EXAMPLES["in_progress"])
    document["matches"][0]["team_h_score"] = 1
    with pytest.raises(ValidationError):
        Draft202012Validator(SCHEMA).validate(document)


def test_a_view_without_matches_still_carries_the_score() -> None:
    document = EXAMPLES["unavailable"]
    assert document["matches"] is None
    assert document["week"]["contract_version"] == "week_live_v1"

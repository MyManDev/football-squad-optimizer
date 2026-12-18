"""Contract checks for server plan identities and the published plan schema."""

import copy
import json
from dataclasses import replace

import jsonschema

from squadopt.contracts.llmopt_plans import plan_conversation_schema
from squadopt.contracts.schema_paths import contract_schema_path
from squadopt.platform.advice_read import AdviceRequestContext, advice_context_identity


def test_every_existing_server_context_field_changes_the_data_identity() -> None:
    context = AdviceRequestContext("v1", "capture", "2026-27", 8, "handoff", "commit", "config")
    identity = advice_context_identity(context)
    assert identity == advice_context_identity(copy.copy(context))
    for field in context.__dataclass_fields__:
        value = getattr(context, field)
        changed = value + 1 if isinstance(value, int) else value + "-next"
        assert advice_context_identity(replace(context, **{field: changed})) != identity


def test_committed_conversation_schema_matches_the_runtime_writer() -> None:
    schema = plan_conversation_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    assert json.loads(contract_schema_path("llmopt_plans_v1").read_text(encoding="utf-8")) == schema

"""Identify the inputs to a requested model, chip or preference."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from squadopt.contracts.advice_versions import (
    CHIP_CHOICE_BASIS,
    CHIP_STRATEGY_VERSION,
    FOOTBALL_PARTICIPATION_VERSION,
    MANAGERS_WORD_RULE_VERSION,
    OBSERVED_WINDOW_VERSION,
    TOP100_PRICE_BASIS,
)
from squadopt.contracts.football_capabilities import (
    COMPOSITE_REPROJECTION_VERSION,
    football_capabilities,
)
from squadopt.contracts.preferences import NO_PREFERENCES, DecisionPreferences

if TYPE_CHECKING:
    from squadopt.application.manager_words import ManagerWords
    from squadopt.application.top100_weight import Top100Counts
    from squadopt.data.sources.fpl_information import FplInformation
    from squadopt.data.sources.premier_league_injuries import OfficialInjuryReport
    from squadopt.live.football_artifact import FootballForecast


CHIP_SWITCH: Final = "chip"


MODEL_SWITCH: Final = "model"


TOP100_SWITCH: Final = "top100"


MANAGERS_WORD_SWITCH: Final = "managers_word"


SwitchIdentity = dict[str, dict[str, str | int | bool | None]]


class SwitchInputUnavailable(ValueError):
    """A switch was asked for and this capture has no input for it; ``switch`` names it."""

    def __init__(self, switch: str, detail: str) -> None:
        super().__init__(detail)
        self.switch = switch


def _composite_identity(football: FootballForecast) -> dict[str, str]:
    if not football_capabilities(football.horizon.model_version).requires_reprojection:
        return {}
    fingerprint = football.projection.diagnostics.get("composite_reprojection_fingerprint")
    if not isinstance(fingerprint, str) or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None:
        raise SwitchInputUnavailable(MODEL_SWITCH, "Composite reprojection is unbound.")
    return {
        "reprojection_version": COMPOSITE_REPROJECTION_VERSION,
        "reprojection_fingerprint": fingerprint,
    }


@dataclass(frozen=True, slots=True)
class AdviceSwitchInputs:
    """What one capture offers the switches; every field may be absent."""

    top100_counts: Top100Counts | None = None
    manager_words: ManagerWords | None = None
    #: The rotation table's digest from its verified manifest: the word's identity.
    rotation_table_sha256: str | None = None
    #: Why an input is absent, for the operator's log and never for a response.
    notes: tuple[str, ...] = ()
    football: FootballForecast | None = None
    football_components_sha256: str | None = None
    official_information: FplInformation | None = None
    football_components_bound: bool = False
    football_bundle_sha256: str | None = None
    official_injuries: OfficialInjuryReport | None = None

    def decision_information(self, snapshot_id: str) -> dict[str, object] | None:
        if self.football is None:
            return None
        identity = {
            "snapshot_id": snapshot_id,
            "forecast": self.football.fingerprint,
            "components": self.football_components_sha256,
            "components_bound": self.football_components_bound,
            "news": self.rotation_table_sha256,
            "participation": FOOTBALL_PARTICIPATION_VERSION,
            "ready_bundle": self.football_bundle_sha256,
        }
        identity.update(_composite_identity(self.football))
        if self.rotation_table_sha256 is not None:
            # The same news read under a different rule is different information: a plan
            # shown under the old rule must be told it is stale. Only where news is bound,
            # so a revision with no news does not move.
            identity["news_rule"] = MANAGERS_WORD_RULE_VERSION
        revision = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return {
            "version": "football_decision_information_v1",
            "revision": revision,
            "source_snapshot_id": snapshot_id,
            "observed_at": self.official_information.observed_at
            if self.official_information
            else None,
            "coach_news_bound": self.rotation_table_sha256 is not None,
            "minute_components_bound": self.football_components_bound,
        }


def switch_identity(
    inputs: AdviceSwitchInputs,
    *,
    top100_weight: int = 0,
    managers_word: bool = False,
    chip: str | None = None,
    model: str = "current",
    preferences: DecisionPreferences = NO_PREFERENCES,
) -> SwitchIdentity:
    """What the switched-on part of a request adds to its address; empty when all are off.

    Each switch contributes its value **and** the identity of the input it will be
    computed from, together with the version of the rule that applies it. The rule
    versions live here rather than in the configuration fingerprint because that
    fingerprint is in every plain key already written; here they reach only the keys
    they can change.
    """

    identity: SwitchIdentity = {}
    if preferences.active:
        identity["preferences"] = {
            "version": "decision_preferences_v1",
            "value": preferences.canonical(),
        }
    if model != "current":
        if model != "football" or inputs.football is None:
            raise SwitchInputUnavailable(
                MODEL_SWITCH, "This capture has no usable football forecast."
            )
        identity[MODEL_SWITCH] = {
            "name": model,
            "fingerprint": inputs.football.fingerprint,
            "components_sha256": inputs.football_components_sha256,
            "planner_version": OBSERVED_WINDOW_VERSION,
            "participation_version": FOOTBALL_PARTICIPATION_VERSION,
            "rotation_table_sha256": inputs.rotation_table_sha256,
            "ready_bundle_sha256": inputs.football_bundle_sha256,
        }
        identity[MODEL_SWITCH].update(_composite_identity(inputs.football))
        if inputs.rotation_table_sha256 is not None:
            # Which statements bind is the reader's rule, and the same table read under a
            # different rule is a different input. Named only where news is bound, so a
            # football answer with no news keeps the key it was written under.
            identity[MODEL_SWITCH]["news_rule_version"] = MANAGERS_WORD_RULE_VERSION
    if chip is not None:
        identity[CHIP_SWITCH] = {
            "chip": chip,
            "basis": CHIP_CHOICE_BASIS,
            "strategy_version": CHIP_STRATEGY_VERSION,
        }
    if top100_weight:
        counts = inputs.top100_counts
        if counts is None:
            raise SwitchInputUnavailable(
                TOP100_SWITCH,
                "This capture has no usable Top 100 counts, so no setting is offered.",
            )
        identity[TOP100_SWITCH] = {
            "weight": int(top100_weight),
            "price_basis": TOP100_PRICE_BASIS,
            "table_sha256": counts.table_sha256,
            "cohort_snapshot_id": counts.cohort_snapshot_id,
            "picks_snapshot_id": counts.picks_snapshot_id,
            "picks_gameweek": counts.picks_gameweek,
        }
    if managers_word:
        words = inputs.manager_words
        if words is None or inputs.rotation_table_sha256 is None:
            raise SwitchInputUnavailable(
                MANAGERS_WORD_SWITCH,
                "This capture has no coded club news, so the manager's word is not offered.",
            )
        identity[MANAGERS_WORD_SWITCH] = {
            "rule_version": MANAGERS_WORD_RULE_VERSION,
            "rotation_table_sha256": inputs.rotation_table_sha256,
            "source_kind": words.source_kind,
            "source_label": words.source_label,
        }
    return identity

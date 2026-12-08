"""Trusted runtime semantics of the named football model versions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

JOINT_ROLE_MODEL_VERSION = "football_joint_role_minutes_v1"


JOINT_ROLE_RETAINED_HISTORY_MODEL_VERSION = "football_joint_role_retained_history_v1"


JOINT_ROLE_FLAG_MODEL_VERSION = "football_joint_role_retained_flags_v2"


JOINT_ROLE_MODEL_VERSIONS = (
    JOINT_ROLE_MODEL_VERSION,
    JOINT_ROLE_RETAINED_HISTORY_MODEL_VERSION,
)


JOINT_ROLE_COMPONENT_MODEL_VERSIONS = (
    *JOINT_ROLE_MODEL_VERSIONS,
    JOINT_ROLE_FLAG_MODEL_VERSION,
)


COMPOSITE_MODEL_VERSION = "football_composite_v1"


COMPOSITE_REPROJECTION_VERSION = "football_composite_reprojection_v1"


@dataclass(frozen=True, slots=True)
class FootballCapabilities:
    """Properties are code-owned, never accepted from artifact-supplied booleans."""

    role_components: bool = False
    eligibility_included: Literal["none", "first_week", "all_weeks"] = "none"
    clean_sheet_law: Literal["single_rate", "score_process"] = "single_rate"
    requires_ready_bundle: bool = False
    requires_reprojection: bool = False

    def includes_eligibility(self, gameweek: int, first_gameweek: int) -> bool:
        return self.eligibility_included == "all_weeks" or (
            self.eligibility_included == "first_week" and gameweek == first_gameweek
        )


def football_capabilities(model_version: object) -> FootballCapabilities:
    """Describe dispatch semantics; version admission remains each reader's job."""
    if model_version == COMPOSITE_MODEL_VERSION:
        return FootballCapabilities(True, "all_weeks", "score_process", True, True)
    if model_version == JOINT_ROLE_FLAG_MODEL_VERSION:
        return FootballCapabilities(True, "first_week", "single_rate", True, False)
    if model_version in JOINT_ROLE_COMPONENT_MODEL_VERSIONS:
        return FootballCapabilities(True, "none", "single_rate", True, False)
    return FootballCapabilities()

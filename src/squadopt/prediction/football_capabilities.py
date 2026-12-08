"""Trusted runtime semantics of known football model versions."""

from __future__ import annotations

from squadopt.contracts.football_capabilities import (
    COMPOSITE_MODEL_VERSION as COMPOSITE_MODEL_VERSION,
)
from squadopt.contracts.football_capabilities import (
    COMPOSITE_REPROJECTION_VERSION as COMPOSITE_REPROJECTION_VERSION,
)
from squadopt.contracts.football_capabilities import FootballCapabilities as FootballCapabilities
from squadopt.contracts.football_capabilities import football_capabilities as football_capabilities

COMPOSITE_FEATURE_VERSION = "football_composite_features_v1"
COMPOSITE_AVAILABILITY_POLICY = "final_joint_week_law_once_v1"
COMPOSITE_ACTIVE_HEADS = (
    "retained_flags_minutes",
    "observed_competition_load",
    "pooled_fm_unit_rates",
    "score_state_survival",
    "observed_tactical_recipients",
    "phase_duties",
)

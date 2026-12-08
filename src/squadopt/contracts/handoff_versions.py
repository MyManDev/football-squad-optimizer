"""Model identities carried by captured projection handoffs."""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

COMPONENT_MODEL_VERSION: Final = "phase_c_control_components_v1"


COMPONENT_FEATURE_CONTRACT_VERSION: Final = "phase_c_component_form_window_v1"


ELITE_EVIDENCE_MODEL_VERSION: Final = "in-season-carry-over-elite-top100-v1"


ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION: Final = "in-season-carry-over-elite-top100-features-v1"


COMPONENT_ELITE_MODEL_VERSION: Final = "phase-c-component-elite-top100-v1"


COMPONENT_ELITE_FEATURE_CONTRACT_VERSION: Final = "phase-c-component-elite-top100-features-v1"


IN_SEASON_MODEL_VERSION: Final = "in-season-carry-over-v1"


DEFCON_SERVED_VERSIONS = MappingProxyType(
    {
        "phase_c_control_components_v1": "phase_c_control_components_defcon_return_2026_v1",
        "phase-c-component-elite-top100-v1": (
            "phase-c-component-elite-top100-defcon-return-2026-v1"
        ),
    }
)


COMPONENT_DEFCON_MODEL_VERSIONS: Final[tuple[str, ...]] = tuple(DEFCON_SERVED_VERSIONS.values())


PROJECTION_HANDOFF_CONTRACT_VERSION: Final = "projection_handoff_v1"

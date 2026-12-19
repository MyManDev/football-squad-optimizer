"""Computable member requests, shared by the producer and transport adapters.

The direct one-week producer still generates historical device fixtures. The service
advertises the pure-points plan and its switches through ``menu_capabilities``.
"""

from squadopt.contracts.advice_options import (
    MEMBER_WINDOWS as MEMBER_WINDOWS,
)
from squadopt.contracts.advice_options import (
    PREDICTION_MODELS as PREDICTION_MODELS,
)
from squadopt.contracts.advice_selection import AUTOMATIC_CHIP as AUTOMATIC_CHIP
from squadopt.contracts.advice_selection import COMPUTED_MODE as COMPUTED_MODE
from squadopt.contracts.advice_selection import COMPUTED_WINDOW as COMPUTED_WINDOW
from squadopt.contracts.advice_selection import RIVAL_STRATEGIES as RIVAL_STRATEGIES
from squadopt.contracts.advice_selection import TOP100_WEIGHTS as TOP100_WEIGHTS
from squadopt.contracts.advice_selection import AdviceCapability as AdviceCapability
from squadopt.contracts.advice_selection import advice_capabilities as advice_capabilities
from squadopt.contracts.advice_selection import menu_capabilities as menu_capabilities
from squadopt.contracts.advice_selection import (
    validate_advice_selection as validate_advice_selection,
)


#: The Top 100 settings a member may choose; zero is off. ``application/top100_weight.py``
#: owns the rule and re-exports this tuple, so the transport and the producer read one list.

#: The automatic chip strategy's request value. It is a known, well-formed choice that the
#: member menu refuses: its value for holding a chip is built from the window's own weeks,
#: so it spends a chip inside the window however many weeks the right has left (audit
#: 2026-09-25, H3). ``planning/chip_strategy.py`` keeps the planner for research. The
#: capabilities still carry ``chips.strategy``: it opens a named chip over 3 and 5 weeks and
#: a chip with a Top 100 setting, which force the named chip and carry no holding value.
#: The page never offers ``auto`` (``AUTOMATIC_CHIP_OFFERED`` in ``web/.../chipChoice.ts``).

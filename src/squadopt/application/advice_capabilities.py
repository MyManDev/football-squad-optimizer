"""Computable member requests, shared by the producer and transport adapters.

Two lists, on purpose. ``advice_capabilities`` is what ``advise_entry`` itself answers and
has not moved: the pure-points plan at every window, a rival strategy at one week.
``menu_capabilities`` is the whole member menu, which ``advise_menu_entry`` answers by
dispatching to the producer each document has: a rival strategy over a window, a Top 100
setting on all of them, the manager's word on the one-week pure-points plan. A caller that
passes neither a setting nor the word and leaves ``capabilities`` alone is validated
exactly as before.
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

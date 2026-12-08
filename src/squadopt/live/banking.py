"""The free transfers a member holds at a deadline, derived from the season history.

The public endpoints never state the banked count, so it is modelled from the history's
per-gameweek transfers and costs under the season's rules: the cap the capture states
(``free_transfer_cap`` in ``live/rules.py``) and the hit the game charges
(``TRANSFER_HIT_POINTS`` there, the same number the member planning policy charges).
Parsing that history is the data layer's job (``entry_transfer_history``); this module
is the model, and the application provider that builds a member's picks calls it.
"""

from squadopt.data.member_prices import TRANSFER_CHIPS as TRANSFER_CHIPS
from squadopt.data.member_prices import BankedFreeTransfers as BankedFreeTransfers
from squadopt.data.member_prices import banked_free_transfers as banked_free_transfers

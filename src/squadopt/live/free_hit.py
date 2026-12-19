"""The Free Hit rules that more than one path has to obey.

Two of them, both from the official Fantasy Premier League rules for 2026-27:

- "The Free Hit chip cannot be played in consecutive Gameweeks." The season grants one
  Free Hit per half (``chips`` in bootstrap-static lists it for events 2 to 19 and again
  for 20 to 38), so the only pair the rule can forbid is gameweeks 19 and 20, and it does
  forbid it. ``played_free_hit_last_week`` is that rule, read before a deadline.
- A Free Hit squad lasts its own gameweek. At the next deadline the member holds the
  fifteen, and the bank, from *before* the chip, which is the previous gameweek's squad
  unless that week was a Free Hit too. ``free_hit_basis_gameweek`` walks that back.

Both the member path (a captured entry's picks) and our own path (the season ledger) ask
the second question, of different records; ``was_free_hit`` is where each says how to read
its own. Keeping one loop here is the point: two implementations of one rule disagreed,
and the ledger's resolved to a squad that never existed.
"""

from squadopt.data.member_rules import FIRST_GAMEWEEK as FIRST_GAMEWEEK
from squadopt.data.member_rules import free_hit_basis_gameweek as free_hit_basis_gameweek
from squadopt.data.member_rules import played_free_hit_last_week as played_free_hit_last_week
from squadopt.data.payloads.fpl_live import FREE_HIT_CHIP

__all__ = [
    "FIRST_GAMEWEEK",
    "FREE_HIT_CHIP",
    "free_hit_basis_gameweek",
    "played_free_hit_last_week",
]

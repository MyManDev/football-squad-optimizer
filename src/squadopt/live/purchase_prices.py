"""The price each held player was bought for, rebuilt from the public transfers list.

The picks document publishes no purchase price, and the worth it does publish is a market
value, not a selling value: the game keeps half of every rise since a player was bought
(``planning.pricing.sell_price_tenths``). Two other public documents together state what
was paid. The opening picks (``entry/{id}/event/1/picks/``) name the fifteen a member held
at the opening deadline, and no price moves before it, so each of them was bought at his
start price. The transfers list (``entry/{id}/transfers/``) names every later transfer
with the price paid and the price the sale raised. Replaying the list over the opening
fifteen leaves the price paid for every player still held.

The replay is trusted only where it agrees with what the source states elsewhere: the
opening fifteen and bank cost exactly the season's budget, every week's transfer count and
bank match the season history, every sale whose market price is known raised what the rule
gives, and the replay ends on the squad and bank the captured picks hold. Any disagreement
returns ``known=False`` with the reason, and the provider keeps the aggregate the picks
document states. Parsing the documents is the data layer's job (``entry_transfers``,
``element_prices``, ``entry_transfer_history``); this module is the replay, and the
application provider that builds a member's picks calls it.

A sale is checked against the rule only where the market price at its moment is known.
The sale price is the rule applied to that price, and for any purchase price some market
price reproduces any sale price, so a sale alone validates nothing. The member's own list
would state the price in one case: a buy of the same element at the same instant, an
identical ``time``, whose ``element_in_cost`` is that instant's market price. Nothing wider
counts as known: the game moves prices once a day at a moment no captured document states,
so a buy a minute later may already be at another price.

In the lists FPL publishes that case does not occur. No two rows of a list share a
``time``: each row is stamped to the microsecond and the rows of one confirmation are
spread over milliseconds, and no confirmation sells and buys the same element. So the
check never runs on a member's real list, with or without the guard on repeated
elements, and it is no protection the rebuild relies on. ``sales_checked`` says how
often it ran: 0 for every member of the 7 October captures. It also counts a player not
held who is bought and then sold at one instant, a check that only compares the list
with itself.
"""

from squadopt.data.member_prices import RebuiltPurchasePrices as RebuiltPurchasePrices
from squadopt.data.member_prices import rebuild_purchase_prices as rebuild_purchase_prices

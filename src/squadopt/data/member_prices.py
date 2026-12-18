"""Rebuild a captured member's banked transfers and purchase prices."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import groupby
from types import MappingProxyType
from typing import Final

from squadopt.data.errors import format_examples
from squadopt.data.member_rules import FIRST_GAMEWEEK, TRANSFER_HIT_POINTS
from squadopt.data.payloads.fpl_live import FREE_HIT_CHIP, EntryTransfer, EntryTransferHistory
from squadopt.data.sale_price import sell_price_tenths
from squadopt.data.timestamps import as_instant

# The two chips under which transfers consume no free transfer and cost nothing. Bench
# Boost and Triple Captain change no squad, so they do not enter the banking model.
TRANSFER_CHIPS: Final = ("wildcard", FREE_HIT_CHIP)


@dataclass(frozen=True, slots=True)
class BankedFreeTransfers:
    """The free transfers a member can spend at the coming deadline, and whether that is
    derived or the rule floor. ``reason`` says why a count is unknown; the picks record
    carries only the count and the flag, so a caller wanting the reason reads this."""

    count: int
    known: bool
    reason: str | None = None


def banked_free_transfers(
    history: EntryTransferHistory,
    *,
    gameweek: int,
    max_free_transfers: int | None,
    active_chip: str | None = None,
) -> BankedFreeTransfers:
    """Derive the free transfers held at the deadline after ``gameweek`` from the history.

    The model, under the rules in force since 2024-25 (``docs/transfer_planning_spec.md``,
    ``wildcard_preserves_free_transfers``; the cap from the captured settings):

    * No free transfer exists at the gameweek 1 deadline: the opening squad is built
      with unlimited changes. From gameweek 2 on, one is added before each deadline and
      the bank is capped at ``max_free_transfers``.
    * A week's transfers consume the banked ones first; each beyond them costs
      ``TRANSFER_HIT_POINTS``. So the cost the history records must equal the hit times
      the transfers above the count this model says was available: that identity is
      checked for every week, and a week that breaks it means the model is wrong, so
      the count is reported unknown rather than trusted.
    * Under a Wildcard or Free Hit the transfers consume nothing and cost nothing, and
      the bank saved from earlier weeks is kept. That week's own free transfer is not
      kept: activating either chip uses it up, which is why a member who plays one comes
      out of the week with what they went in with rather than one more. The game states
      both halves of this, in the transfer rules ("when playing either a Wildcard or your
      Free Hit chip, any saved free transfers are retained for the following Gameweek")
      and in its own answer to a member who thinks a transfer went missing ("when either
      chip is played, the free transfer received for that Gameweek is used up as part of
      activating the chip").

    The cost identity cannot see a chip week, because a chip week is charged nothing
    whatever the bank held. So ``known`` says the history was complete and every cost it
    records agrees with this model, not that the game confirmed the number.

    A member whose rows do not start at gameweek 1 or skip a week up to ``gameweek``
    is reported unknown: a late joiner's opening week is not modelled here. The captured
    week's own chip comes in as ``active_chip``: the history lists a chip only once its
    week is over.
    """

    if gameweek < 1:
        raise ValueError(f"gameweek must be positive, got {gameweek}.")
    week = gameweek
    if max_free_transfers is None:
        return BankedFreeTransfers(1, False, "the capture states no free-transfer cap")
    missing = [w for w in range(1, week + 1) if w not in history.weeks]
    if missing:
        return BankedFreeTransfers(
            1, False, f"the history has no row for gameweek {format_examples(missing)}"
        )
    chip_weeks = {
        event
        for name, events in history.chips_used.items()
        if name in TRANSFER_CHIPS
        for event in events
    }
    if active_chip in TRANSFER_CHIPS:
        chip_weeks.add(week)
    available = 0
    for w in range(1, week + 1):
        row = history.weeks[w]
        unlimited = w == 1 or w in chip_weeks
        # The week's own free transfer: none before the first deadline, where the squad is
        # built with unlimited changes, and none in a Wildcard or Free Hit week, where
        # activating the chip uses it up. Earlier savings are untouched either way.
        available = min(max_free_transfers, available + (0 if unlimited else 1))
        consumed = 0 if unlimited else min(row.transfers, available)
        expected = 0 if unlimited else (row.transfers - consumed) * TRANSFER_HIT_POINTS
        if row.cost != expected:
            return BankedFreeTransfers(
                1,
                False,
                f"gameweek {w} recorded {row.transfers} transfers costing {row.cost} points, "
                f"but with {available} free the banking model expects {expected}",
            )
        available -= consumed
    # The coming deadline's own free transfer. No chip has been played in that week yet,
    # so it is granted here; a member who then plays a Wildcard or Free Hit spends it on
    # the chip, which the next derivation sees once the week is in the history.
    return BankedFreeTransfers(min(max_free_transfers, available + 1), True)


@dataclass(frozen=True, slots=True)
class RebuiltPurchasePrices:
    """What each held player was bought for, or why that is not known.

    ``prices`` maps the held fifteen's element ids to the tenths paid, and is empty unless
    ``known``. ``reason`` says why not, for the operator: a member's page carries the flag
    and nothing else. ``applied`` counts the rows the replay used, ``free_hit_skipped`` the
    Free Hit rows it checked on a copy and set aside, and ``pending`` the rows for a
    deadline after the captured week, which it leaves out because the captured squad does
    not hold them yet (those for the next deadline it checks on a copy first).
    ``sales_checked`` counts the sales, among the rows it checked, whose market price a buy
    at the same instant states and which were checked against the rule. It is 0 on FPL's
    own lists, whose rows never share an instant, and it also counts a player not held who
    is bought and then sold at one instant, whose check compares the list with itself.
    """

    prices: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))
    known: bool = False
    reason: str | None = None
    applied: int = 0
    free_hit_skipped: int = 0
    pending: int = 0
    sales_checked: int = 0


def _refused(reason: str) -> RebuiltPurchasePrices:
    return RebuiltPurchasePrices(MappingProxyType({}), False, reason)


def _row(transfer: EntryTransfer) -> str:
    return (
        f"the gameweek {transfer.event} transfer of element {transfer.element_out} for "
        f"element {transfer.element_in}"
    )


def _replay(
    rows: Sequence[EntryTransfer],
    prices: dict[int, int],
    bank: int,
    *,
    sell_on_fee: float,
    holder: str,
) -> tuple[int, int] | str:
    """Apply ``rows``, in time order, to ``prices`` in place and return the bank and the
    number of sales checked against the rule, or why a row cannot be applied.

    Rows made at one instant are applied in the one order what is held allows: a row goes
    once it sells a player held and buys one not held, so a player sold and bought back at
    one instant is sold first, and one bought and sold at one instant is bought first.
    ``holder`` names the squad in a refusal.
    """

    checked = 0
    for _, tied in groupby(rows, key=lambda row: as_instant(row.time_utc)):
        waiting = list(tied)
        # A buy states the market price of its own instant, so it prices a sale of the same
        # element at that instant and no other. FPL's lists never put two rows at one
        # instant, so on them this prices nothing (the module docstring says why).
        stated = {row.element_in: row.element_in_cost for row in waiting}
        while waiting:
            ready = next(
                (
                    index
                    for index, row in enumerate(waiting)
                    if row.element_out in prices and row.element_in not in prices
                ),
                None,
            )
            if ready is None:
                if waiting[0].element_out not in prices:
                    return f"{_row(waiting[0])} sells a player {holder} does not hold"
                return f"{_row(waiting[0])} buys a player {holder} already holds"
            transfer = waiting.pop(ready)
            market = stated.get(transfer.element_out)
            if market is not None:
                paid = prices[transfer.element_out]
                rule = sell_price_tenths(market, paid, sell_on_fee=sell_on_fee)
                if transfer.element_out_cost != rule:
                    return (
                        f"{_row(transfer)} raised {transfer.element_out_cost} tenths, and at "
                        f"the {market} tenths a buy of element {transfer.element_out} at the "
                        f"same instant paid, a player bought for {paid} sells for {rule}"
                    )
                checked += 1
            del prices[transfer.element_out]
            # A player bought again after a sale was bought at the new price, so the last
            # purchase is the one that stands.
            prices[transfer.element_in] = transfer.element_in_cost
            bank += transfer.element_out_cost - transfer.element_in_cost
    return bank, checked


def rebuild_purchase_prices(
    transfers: Sequence[EntryTransfer],
    *,
    history: EntryTransferHistory,
    opening_squad: Sequence[int],
    opening_bank_tenths: int,
    budget_tenths: int,
    start_prices: Mapping[int, int],
    deadlines: Mapping[int, str],
    through_gameweek: int,
    active_chip: str | None,
    held_squad: Sequence[int],
    held_bank_tenths: int,
    sell_on_fee: float,
) -> RebuiltPurchasePrices:
    """Replay the transfers over the opening fifteen and return what each held player cost.

    ``opening_squad`` and ``opening_bank_tenths`` come from the gameweek 1 picks,
    ``start_prices`` and ``deadlines`` from the capture's bootstrap (element id to start
    price, gameweek to deadline), and ``budget_tenths`` is the season's
    ``squad_total_spend``. ``through_gameweek`` is the captured picks' gameweek and
    ``active_chip`` the chip those picks report. ``held_squad`` and ``held_bank_tenths``
    are what the member holds going into the next deadline: the captured picks, or the
    picks from before a Free Hit in the captured week. ``sell_on_fee`` is the share of a
    rise the game keeps, the one the selling value is reckoned with.

    The checks, in order, each a refusal with its reason:

    * A history that does not start at gameweek 1 is a late joiner, whose opening squad was
      bought at a later deadline's prices that no captured document states. The history
      must also hold every week through the captured one, each with its bank, and its
      gameweek 1 bank must be the opening picks' bank.
    * The opening fifteen at their start prices plus the opening bank must be exactly the
      season's budget. This is the one check that touches the inferred prices: every
      later purchase price is ``element_in_cost``, which the source states.
    * Every row must lie inside its own gameweek's transfer window, after the previous
      deadline and before its own, and no row may be for gameweek 1. No element may be
      sold twice or bought twice at one instant: the replay orders an instant's rows by
      what it holds, and a repeat would leave that order to the document, which does not
      state it.
    * Rows after the captured week are pending. Rows in a Free Hit week are replayed on a
      copy of the squad and bank that is then let go, because the chip reverts both after
      its week; a Wildcard's rows are kept, because its squad persists.
    * Each week the replay must sell only players it holds and buy only players it does
      not, and a sale whose market price a buy of the same element at the same instant
      states must raise what the rule gives under ``sell_on_fee``; a Free Hit week's copy
      is held to the same. Outside a Wildcard or Free Hit week, whose history counts no
      transfers, the week's row count must be the history's ``event_transfers``; outside
      a Free Hit week the replayed bank must be the history's bank for that week. A Free
      Hit week leaves the replayed bank where it was, so comparing its own row would check
      the source rather than the replay; it is skipped, which also spares a Free Hit in
      the captured week, whose row was not among the weeks the source was read against
      (the history reported the bank from before the chip for both earlier Free Hits on
      2026-10-05).
    * The replay must end on the held squad and the held bank, and the rows for the next
      deadline, replayed on a copy of that end, are held to the same as a week's. Rows for
      a deadline after that, which a capture carries only when its picks trail its
      transfers list, were made from whatever the weeks between left (a Free Hit among
      them reverts), so they are counted and not replayed.
    """

    through = int(through_gameweek)
    if through < FIRST_GAMEWEEK:
        raise ValueError(f"through_gameweek must be positive, got {through_gameweek}.")
    weeks = history.weeks
    if not weeks:
        return _refused("the history lists no gameweek")
    opening = min(weeks)
    if opening != FIRST_GAMEWEEK:
        return _refused(
            f"the history starts at gameweek {opening}: a squad opened at a later deadline "
            "was bought at that deadline's prices, which no captured document states"
        )
    missing = [week for week in range(FIRST_GAMEWEEK, through + 1) if week not in weeks]
    if missing:
        return _refused(f"the history has no row for gameweek {format_examples(missing)}")
    unbanked = [week for week in range(FIRST_GAMEWEEK, through + 1) if weeks[week].bank is None]
    if unbanked:
        return _refused(f"the history states no bank for gameweek {format_examples(unbanked)}")
    if weeks[FIRST_GAMEWEEK].bank != opening_bank_tenths:
        return _refused(
            f"the history's gameweek 1 bank is {weeks[FIRST_GAMEWEEK].bank} tenths and the "
            f"opening picks state {opening_bank_tenths}"
        )

    unpriced = [element for element in opening_squad if element not in start_prices]
    if unpriced:
        return _refused(f"no start price for opening elements {format_examples(unpriced)}")
    opening_cost = sum(start_prices[element] for element in opening_squad)
    if opening_cost + opening_bank_tenths != budget_tenths:
        return _refused(
            f"the opening fifteen at their start prices cost {opening_cost} tenths and the "
            f"opening bank is {opening_bank_tenths}, which is not the season's budget of "
            f"{budget_tenths}: they were not bought at the start prices"
        )

    for transfer in transfers:
        if transfer.event <= FIRST_GAMEWEEK:
            return _refused(
                f"{_row(transfer)} is listed for the opening gameweek, whose squad is built "
                "without transfers"
            )
        before, until = deadlines.get(transfer.event - 1), deadlines.get(transfer.event)
        if before is None or until is None:
            return _refused(f"the capture states no deadline around {_row(transfer)}")
        if not as_instant(before) < as_instant(transfer.time_utc) < as_instant(until):
            return _refused(
                f"{_row(transfer)} was made at {transfer.time_utc}, outside its window from "
                f"{before} to {until}"
            )
    ordered = sorted(transfers, key=lambda transfer: as_instant(transfer.time_utc))
    for instant, tied in groupby(ordered, key=lambda transfer: as_instant(transfer.time_utc)):
        rows = list(tied)
        sold = [row.element_out for row in rows]
        bought = [row.element_in for row in rows]
        repeated = {element for element in sold if sold.count(element) > 1} | {
            element for element in bought if bought.count(element) > 1
        }
        if repeated:
            return _refused(
                f"transfers made at one instant ({instant.isoformat()}) sell or buy elements "
                f"{format_examples(sorted(repeated))} more than once, so what the replay holds "
                "no longer fixes the order they were made in and the document does not state it"
            )

    free_hits = set(history.chips_used.get(FREE_HIT_CHIP, ()))
    chip_weeks = {
        event
        for name, events in history.chips_used.items()
        if name in TRANSFER_CHIPS
        for event in events
    }
    if active_chip == FREE_HIT_CHIP:
        free_hits.add(through)
    if active_chip in TRANSFER_CHIPS:
        chip_weeks.add(through)

    by_week: dict[int, list[EntryTransfer]] = {}
    pending: list[EntryTransfer] = []
    for transfer in ordered:
        if transfer.event > through:
            pending.append(transfer)
        else:
            by_week.setdefault(transfer.event, []).append(transfer)

    prices = {int(element): start_prices[element] for element in opening_squad}
    bank = int(opening_bank_tenths)
    applied = skipped = checked = 0
    for week in range(FIRST_GAMEWEEK + 1, through + 1):
        rows = by_week.get(week, [])
        counted = weeks[week].transfers
        if week not in chip_weeks and len(rows) != counted:
            return _refused(
                f"gameweek {week} lists {len(rows)} transfers and the history counts {counted}"
            )
        if week in free_hits:
            # The chip week starts from the squad and bank held before it and reverts to
            # them, so its rows are checked on a copy that is then let go.
            replayed = _replay(
                rows, dict(prices), bank, sell_on_fee=sell_on_fee, holder="its Free Hit copy"
            )
            if isinstance(replayed, str):
                return _refused(replayed)
            checked += replayed[1]
            skipped += len(rows)
            continue
        replayed = _replay(rows, prices, bank, sell_on_fee=sell_on_fee, holder="the replay")
        if isinstance(replayed, str):
            return _refused(replayed)
        bank, sales = replayed
        checked += sales
        applied += len(rows)
        if bank != weeks[week].bank:
            return _refused(
                f"after gameweek {week} the replayed bank is {bank} tenths and the history "
                f"states {weeks[week].bank}"
            )

    held = {int(element) for element in held_squad}
    if set(prices) != held:
        surplus = sorted(set(prices) - held)
        absent = sorted(held - set(prices))
        return _refused(
            f"the replay ends holding elements {format_examples(surplus)} that the captured "
            f"squad does not, and without elements {format_examples(absent)} that it does"
        )
    if bank != held_bank_tenths:
        return _refused(
            f"the replay ends with {bank} tenths in the bank and the captured picks state "
            f"{held_bank_tenths}"
        )
    # The rows for the next deadline were made from the held squad, so they must apply to
    # it; they are checked on a copy, because the captured squad does not hold them yet.
    # A later deadline's rows were made from the squad the weeks between left, which a
    # Free Hit among them reverts, so they are only counted.
    upcoming = [transfer for transfer in pending if transfer.event == through + 1]
    replayed = _replay(
        upcoming, dict(prices), bank, sell_on_fee=sell_on_fee, holder="the held squad"
    )
    if isinstance(replayed, str):
        return _refused(replayed)
    checked += replayed[1]
    return RebuiltPurchasePrices(
        prices=MappingProxyType(dict(prices)),
        known=True,
        applied=applied,
        free_hit_skipped=skipped,
        pending=len(pending),
        sales_checked=checked,
    )

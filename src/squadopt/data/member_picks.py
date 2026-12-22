"""Read a member's held squad, captain and prices from captured documents."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, cast

from squadopt.contracts.advice_selection import EntryError
from squadopt.data.errors import DataError, format_examples
from squadopt.data.member_prices import (
    BankedFreeTransfers,
    RebuiltPurchasePrices,
    banked_free_transfers,
    rebuild_purchase_prices,
)
from squadopt.data.member_rules import (
    FIRST_GAMEWEEK,
    free_hit_basis_gameweek,
    free_transfer_cap,
    squad_budget_tenths,
    transfer_sell_on_fee,
)
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FREE_HIT_CHIP,
    EntryPicksRecord,
    element_prices,
    entry_history_payload,
    entry_picks_payload,
    entry_transfer_history,
    entry_transfers,
    entry_transfers_payload,
    fpl_entry_picks,
    gameweek_deadlines,
)
from squadopt.data.sale_price import sell_price_tenths

CAPTURED_SQUAD_BASIS = "captured"
"""``EntryPicks.squad_basis`` when the squad is the captured week's own; the data twin
declares the same literal, and the twin test keeps the two field lists identical."""


@dataclass(frozen=True, slots=True)
class EntryPicks:
    """A manager's team as the public FPL entry endpoints report it, at one gameweek.

    ``element`` ids are FPL element ids (the same ids the capture's bootstrap uses);
    ``purchase_prices`` may be empty when they could not be rebuilt from the transfers
    list, in which case the held squad prices each player at his current price and
    ``squad_sell_value_tenths`` caps what the fifteen together may raise.
    """

    entry_id: int
    season: str
    gameweek: int
    """The last gameweek whose picks are known (the squad held going into the next)."""
    squad: tuple[int, ...]
    """The fifteen held at the next deadline, as the member named them for the last known
    week: the platform's report of that week with its automatic substitutions undone
    (``named_lineup``). ``squad[11:]`` is the bench in the substitution order the platform
    walks when a starter plays no minutes (#262)."""
    starting_xi: tuple[int, ...]
    captain: int
    """The captain the member named for that week, in the starting eleven once the week's
    automatic substitutions are undone.

    The lineup is the held squad for the next decision, not a frozen pre-match decision
    suitable for replay scoring.
    """
    vice_captain: int
    """Who inherits the multiplier when the captain plays no minutes. Required rather than
    defaulted: a guessed vice hands the armband to the wrong player in exactly the weeks the
    captain blanked. Held in the squad, not necessarily in the starting eleven."""
    bank_tenths: int
    free_transfers: int
    free_transfers_known: bool = True
    """False when ``free_transfers`` is the rule-implied floor of one rather than the
    banked count. The public endpoints never state the count; a capture-built picks
    object derives it from the member's history (``live.banking.banked_free_transfers``)
    and raises this flag only when every week was present and the recorded hits agreed
    with the banking model. With the flag down, anything that
    plans transfers on it must surface that a banked second transfer is invisible."""
    chips_used: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    """Chip name -> the gameweeks it was played (what the planner's windows need)."""
    purchase_prices: Mapping[int, int] = field(default_factory=dict)
    purchase_prices_known: bool = False
    """True when ``purchase_prices`` holds what was paid for each of the fifteen. The picks
    document publishes no purchase price; a capture-built picks object rebuilds them from
    the member's transfers list and opening picks (``live.purchase_prices``) and raises
    this flag only when every check of that rebuild held. With the flag down nothing says
    what any one of the fifteen would raise on his own, and a consumer that needs the
    split, to price one named sale, has to say it does not have it."""
    squad_sell_value_tenths: int | None = None
    """What the fifteen are worth to sell, in tenths, as far as the source shows it, or
    None when it shows nothing.

    With the purchase prices known it is exact: the game's selling rule applied to each
    player at the capture's prices, the budget the planner holds a plan to. Without them
    it is the picks document's worth less its bank, which is the fifteen at the deadline's
    *market* prices: an upper bound, too high by about half of every rise since a player
    was bought, and so still the budget's cap rather than the budget. A held squad built
    without it, and without purchase prices, has no honest budget at all."""
    source_snapshot_id: str | None = None
    active_chip: str | None = None
    """The chip active in ``gameweek`` as the capture reported it, or None."""
    squad_basis: str = CAPTURED_SQUAD_BASIS
    """Which squad ``squad`` and ``bank_tenths`` describe. ``"captured"`` is the
    picks document of ``gameweek`` itself. After a Free Hit that squad is void at the
    next deadline, so the provider substitutes the squad held before the chip and says
    so here (``pre_free_hit_gw02`` for a Free Hit played in gameweek 3, see
    ``pre_free_hit_basis``), so the advice can state which squad it stands on."""

    def __post_init__(self) -> None:
        if (
            isinstance(self.entry_id, bool)
            or not isinstance(self.entry_id, int)
            or self.entry_id < 1
        ):
            raise EntryError("entry_id must be a positive integer.")
        if len(self.squad) != 15 or len(set(self.squad)) != 15:
            raise EntryError("An entry's squad has fifteen distinct players.")
        if len(self.starting_xi) != 11 or not set(self.starting_xi) <= set(self.squad):
            raise EntryError("The starting eleven must be eleven of the squad's players.")
        if self.captain not in self.squad:
            raise EntryError("The captain must be in the captured squad.")
        if self.bank_tenths < 0 or self.free_transfers < 0:
            raise EntryError("bank_tenths and free_transfers cannot be negative.")
        if self.purchase_prices and not self.purchase_prices_known:
            raise EntryError(
                "purchase_prices are present but flagged unknown; a consumer could not "
                "tell whether to trust them."
            )
        if self.squad_sell_value_tenths is not None and self.squad_sell_value_tenths < 0:
            raise EntryError("squad_sell_value_tenths must be None or a count of tenths.")
        if not isinstance(self.squad_basis, str) or not self.squad_basis.strip():
            raise EntryError("squad_basis must be non-empty text.")
        if self.active_chip is not None and (
            not isinstance(self.active_chip, str) or not self.active_chip.strip()
        ):
            raise EntryError("active_chip must be None or a chip name.")


def pre_free_hit_basis(gameweek: int) -> str:
    """The ``squad_basis`` for a squad taken from ``gameweek``'s picks before a Free Hit."""

    return f"pre_free_hit_gw{gameweek:02d}"


class EntryPicksProvider(Protocol):
    """What the data side supplies: an entry's picks for a season and gameweek."""

    def picks(self, entry_id: int, season: str, gameweek: int) -> EntryPicks: ...


def named_lineup(
    squad: tuple[int, ...], substitutions: tuple[tuple[int, int], ...]
) -> tuple[int, ...]:
    """The fifteen in the order the member named them, before the week's automatic substitutions.

    FPL scores a week with its automatic substitutions applied and reports the picks that
    way: the substitute in the starter's place in the eleven, and the starter, a captain
    included, in the substitute's place on the bench. The game keeps the member's own
    selection for the following week, so the squad held at the next deadline is the named
    one. Each ``(element_in, element_out)`` pair is undone, the last applied first, by
    swapping the two back. A pair that does not fit the order it is undone in (either player
    absent, the substitute not in the eleven or the starter not on the bench) is left as the
    platform reported it rather than guessed at.
    """

    order = list(squad)
    for element_in, element_out in reversed(substitutions):
        if element_in not in order or element_out not in order:
            continue
        index_in, index_out = order.index(element_in), order.index(element_out)
        if index_in >= 11 or index_out < 11:
            continue
        order[index_in], order[index_out] = order[index_out], order[index_in]
    return tuple(order)


def automatic_substitutions(
    picks: bytes, *, entry_id: int, gameweek: int
) -> tuple[tuple[int, int], ...]:
    """The ``(element_in, element_out)`` pairs a picks document reports for this entry and week.

    In the order the platform lists them. A row that is not a well-formed substitution of
    this entry in this week is not one of them.
    """

    try:
        document = json.loads(picks)
    except (TypeError, ValueError):
        return ()
    rows = document.get("automatic_subs") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        return ()
    pairs: list[tuple[int, int]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not all(
            type(row.get(key)) is int for key in ("entry", "event", "element_in", "element_out")
        ):
            continue
        if row["entry"] == entry_id and row["event"] == gameweek:
            pairs.append((row["element_in"], row["element_out"]))
    return tuple(pairs)


def capture_element_codes(payloads: object) -> dict[int, int]:
    """Map the capture's per-season element ids onto the codes everything else uses."""

    document = json.loads(
        cast(Mapping[str, bytes], payloads)["bootstrap-static.json"].decode("utf-8")
    )
    elements = document.get("elements")
    if not isinstance(elements, list):
        raise DataError("The capture's bootstrap payload carries no elements list.")
    return {
        int(element["id"]): int(element["code"])
        for element in elements
        if isinstance(element, dict) and "id" in element and "code" in element
    }


@dataclass(frozen=True, slots=True)
class _RebuildInputs:
    """What every member's purchase-price rebuild reads from the capture's bootstrap."""

    start_prices: Mapping[int, int]
    current_prices: Mapping[int, int]
    sell_on_fee: float
    budget_tenths: int
    deadlines: Mapping[int, str]


@dataclass(frozen=True, slots=True)
class _PricedSquad:
    """A member's rebuilt purchase prices and, where they are known, the selling value of
    the held fifteen at the capture's prices under the planner's own rule and fee."""

    rebuilt: RebuiltPurchasePrices
    squad_sell_value_tenths: int | None = None


def _unknown(reason: str) -> _PricedSquad:
    return _PricedSquad(RebuiltPurchasePrices(reason=reason))


class CapturePicksProvider:
    """Serves each member's picks from the capture's own payloads.

    Implements ``application.entries.EntryPicksProvider`` structurally: the protocol is
    declared by the application layer; this adapter only reads captured bytes.
    """

    def __init__(self, snapshot: object, snapshot_id: str) -> None:
        self._payloads = getattr(snapshot, "payloads", {})
        self._snapshot_id = snapshot_id
        self._code_by_element = capture_element_codes(self._payloads)
        # The banking cap the season's settings state; None leaves the count unknown.
        self._max_free_transfers = free_transfer_cap(self._payloads["bootstrap-static.json"])
        # Read on the first member who has both documents of a rebuild, never before: a
        # capture from before the transfers list was read, and the minimal bootstraps the
        # tests build, carry no prices this would have to parse. A string is why not.
        self._rebuild_inputs: _RebuildInputs | str | None = None
        self._priced: dict[tuple[int, str, int], _PricedSquad] = {}

    def _code(self, element: int) -> int:
        code = self._code_by_element.get(int(element))
        if code is None:
            raise DataError(
                f"The capture's bootstrap does not name element {element}, so the squad "
                "cannot be resolved to the ids the projection uses."
            )
        return code

    def _record(self, entry_id: int, season: str, gameweek: int) -> EntryPicksRecord:
        picks_name = f"entry-{entry_id}-picks-gw{gameweek:02d}.json"
        history_name = f"entry-{entry_id}-history.json"
        for name in (picks_name, history_name):
            if name not in self._payloads:
                raise DataError(f"The capture holds no {name}; re-capture with --entries.")
        return fpl_entry_picks(
            self._payloads[picks_name],
            self._payloads[history_name],
            entry_id=entry_id,
            season=season,
            gameweek=gameweek,
            source_snapshot_id=self._snapshot_id,
        )

    def holds(self, entry_id: int, gameweek: int) -> bool:
        """Whether the capture carries this entry's picks and history for ``gameweek``.

        A question rather than a caught error, so a caller can tell "this member was not
        captured" apart from every other way reading a squad can fail.
        """

        return all(
            name in self._payloads
            for name in (
                f"entry-{entry_id}-picks-gw{gameweek:02d}.json",
                f"entry-{entry_id}-history.json",
            )
        )

    def _banked(self, record: EntryPicksRecord) -> BankedFreeTransfers:
        """The free transfers the member holds at the deadline after the captured week.

        The parser reports the rule floor with the flag down; the banking model derives
        the count from the same history under the season's cap, and the captured week's
        own chip is read from the picks document because the history lists a chip only
        once its week is over.
        """

        history = self._payloads[f"entry-{record.entry_id}-history.json"]
        return banked_free_transfers(
            entry_transfer_history(history, entry_id=record.entry_id),
            gameweek=record.gameweek,
            max_free_transfers=self._max_free_transfers,
            active_chip=record.active_chip,
        )

    def _basis(self, captured: EntryPicksRecord) -> tuple[EntryPicksRecord, str]:
        """The record whose squad and bank the member actually holds after ``gameweek``.

        A Free Hit squad lasts its own week: at the next deadline the member's real
        fifteen, and bank, are the ones from before the chip, and the chip week costs
        no transfer. So a Free Hit week's basis is the previous week's picks — walked
        back once more if that week was a Free Hit too (two chip sets a season make it
        possible), never below gameweek 1. The walk itself is ``live.free_hit``'s, shared
        with the ledger path so that one rule keeps one answer. A Wildcard is the opposite
        case: its squad *is* the new base and persists, so it keeps the captured basis, as
        do Bench Boost and Triple Captain, which change no squad.

        When the earlier document is not in the capture the answer is a stated refusal,
        not the Free Hit squad: advice built on fifteen players the member does not
        hold is wrong advice wearing the same shape as right advice.
        """

        if captured.active_chip != FREE_HIT_CHIP:
            return captured, CAPTURED_SQUAD_BASIS
        entry_id, season = captured.entry_id, captured.season
        read: dict[int, EntryPicksRecord] = {}

        def was_free_hit(week: int) -> bool:
            name = f"entry-{entry_id}-picks-gw{week:02d}.json"
            if name not in self._payloads:
                raise EntryError(
                    f"Entry {entry_id} played a Free Hit in gameweek {week + 1}, so its "
                    f"squad for the coming deadline is the one held before it, but the "
                    f"capture holds no {name}. Re-capture with --entries."
                )
            read[week] = self._record(entry_id, season, week)
            return read[week].active_chip == FREE_HIT_CHIP

        week = free_hit_basis_gameweek(captured.gameweek, was_free_hit=was_free_hit)
        if week is None:
            raise EntryError(
                f"Entry {entry_id} played a Free Hit in gameweek {FIRST_GAMEWEEK} with no "
                "earlier gameweek to fall back on; its squad cannot be resolved."
            )
        return read[week], pre_free_hit_basis(week)

    def _rebuild_reads(self) -> _RebuildInputs | str:
        """The bootstrap's prices, fee, budget and deadlines, or why a rebuild cannot use them.

        The fee and the budget are the fields ``read_season_rules`` reads, so the selling
        value a member's page states is the one the planner's own rule and fee give.
        """

        if self._rebuild_inputs is None:
            bootstrap = self._payloads[BOOTSTRAP_PAYLOAD]
            fee = transfer_sell_on_fee(bootstrap)
            budget = squad_budget_tenths(bootstrap)
            try:
                prices = element_prices(bootstrap)
                deadlines = gameweek_deadlines(bootstrap)
            except DataError as error:
                self._rebuild_inputs = f"the capture's bootstrap cannot price it: {error}"
            else:
                if fee is None:
                    self._rebuild_inputs = "the capture states no sell-on fee the planner applies"
                elif budget is None:
                    self._rebuild_inputs = "the capture states no squad budget"
                else:
                    self._rebuild_inputs = _RebuildInputs(
                        start_prices={e: price.start_tenths for e, price in prices.items()},
                        current_prices={e: price.current_tenths for e, price in prices.items()},
                        sell_on_fee=fee,
                        budget_tenths=budget,
                        deadlines={week.gameweek: week.deadline_utc for week in deadlines},
                    )
        return self._rebuild_inputs

    def _priced_squad(self, record: EntryPicksRecord, basis: EntryPicksRecord) -> _PricedSquad:
        """The held squad's purchase prices, rebuilt from the transfers list, and what the
        fifteen sell for at the capture's prices.

        Every way this can fail is a fallback, never an error: a capture without the
        transfers list or the opening picks (every capture before they were read, and a
        member whose documents the capture could not fetch), an unreadable document, a
        late joiner, or a check of the replay that does not hold. The member then keeps the
        parser's aggregate, as before; the reason is for the operator
        (``purchase_prices_for``).
        """

        key = (record.entry_id, record.season, record.gameweek)
        if key not in self._priced:
            self._priced[key] = self._rebuild(record, basis)
        return self._priced[key]

    def _rebuild(self, record: EntryPicksRecord, basis: EntryPicksRecord) -> _PricedSquad:
        entry_id = record.entry_id
        transfers_name = entry_transfers_payload(entry_id)
        opening_name = entry_picks_payload(entry_id, FIRST_GAMEWEEK)
        for name in (transfers_name, opening_name):
            if name not in self._payloads:
                return _unknown(f"the capture holds no {name}")
        reads = self._rebuild_reads()
        if isinstance(reads, str):
            return _unknown(reads)
        try:
            transfers = entry_transfers(self._payloads[transfers_name], entry_id=entry_id)
            opening = self._record(entry_id, record.season, FIRST_GAMEWEEK)
            history = entry_transfer_history(
                self._payloads[entry_history_payload(entry_id)], entry_id=entry_id
            )
        except DataError as error:
            return _unknown(f"a document the rebuild reads is unusable: {error}")
        rebuilt = rebuild_purchase_prices(
            transfers,
            history=history,
            opening_squad=opening.squad,
            opening_bank_tenths=opening.bank_tenths,
            budget_tenths=reads.budget_tenths,
            start_prices=reads.start_prices,
            deadlines=reads.deadlines,
            through_gameweek=record.gameweek,
            active_chip=record.active_chip,
            held_squad=basis.squad,
            held_bank_tenths=basis.bank_tenths,
            sell_on_fee=reads.sell_on_fee,
        )
        if not rebuilt.known:
            return _PricedSquad(rebuilt)
        # The replay's squad identity already says this. It is asked again because a held
        # player without a price would not be refused downstream: ``held_squad_from_picks``
        # prices a missing one at the market, which is the overstatement this replaces.
        if set(rebuilt.prices) != set(basis.squad):
            return _unknown("the rebuilt prices do not cover exactly the held fifteen")
        unpriced = [element for element in basis.squad if element not in reads.current_prices]
        if unpriced:
            return _unknown(
                f"the capture states no current price for elements {format_examples(unpriced)}"
            )
        sell_value = sum(
            sell_price_tenths(
                reads.current_prices[element],
                rebuilt.prices[element],
                sell_on_fee=reads.sell_on_fee,
            )
            for element in basis.squad
        )
        return _PricedSquad(rebuilt, sell_value)

    def purchase_prices_for(
        self, entry_id: int, season: str, gameweek: int
    ) -> RebuiltPurchasePrices:
        """Whether this member's purchase prices were rebuilt for ``gameweek``, and if not, why.

        A question in the style of ``holds``, for the operator's line: the picks carry the
        flag only. Reading the member's picks or Free Hit basis raises exactly as ``picks``
        does; everything after that is an answer, not an error.
        """

        record = self._record(entry_id, season, gameweek)
        basis, _ = self._basis(record)
        return self._priced_squad(record, basis).rebuilt

    def picks(self, entry_id: int, season: str, gameweek: int) -> EntryPicks:
        record = self._record(entry_id, season, gameweek)
        basis, squad_basis = self._basis(record)
        banked = self._banked(record)
        priced = self._priced_squad(record, basis)
        if priced.rebuilt.known and priced.squad_sell_value_tenths is not None:
            # What was paid for each held player, so the planner applies the rule player by
            # player; and the fifteen's selling value under that rule at the capture's
            # prices, so the budget a page states is the budget the plan was held to.
            purchase_prices = {
                self._code(player): price for player, price in priced.rebuilt.prices.items()
            }
            purchase_prices_known = True
            squad_sell_value = priced.squad_sell_value_tenths
        else:
            purchase_prices = {
                self._code(player): price for player, price in basis.purchase_prices.items()
            }
            purchase_prices_known = basis.purchase_prices_known
            squad_sell_value = basis.squad_sell_value_tenths
        # The data record and the application type are twins by design: same field names,
        # no translation table, so a drift on either side is a type error rather than a
        # silently wrong squad. Identity, chips and the active chip come from the captured
        # week, and so do the free transfers, derived here rather than read off the record
        # (the bank of free transfers runs through a Free Hit week untouched, so the
        # captured week's derivation is the one for the coming deadline); the squad and
        # bank from the basis week (the same record unless a Free Hit voided the captured
        # one), and so do the purchase prices, set above in the parser's place where the
        # rebuild held, as the free transfers are.
        # The basis week as the member named it: the record keeps the platform's report of
        # that week, its automatic substitutions applied, while the squad held at the next
        # deadline is the member's own selection (``named_lineup``).
        named = named_lineup(
            basis.squad,
            automatic_substitutions(
                self._payloads[f"entry-{basis.entry_id}-picks-gw{basis.gameweek:02d}.json"],
                entry_id=basis.entry_id,
                gameweek=basis.gameweek,
            ),
        )
        return EntryPicks(
            entry_id=record.entry_id,
            season=record.season,
            gameweek=record.gameweek,
            squad=tuple(self._code(player) for player in named),
            starting_xi=tuple(self._code(player) for player in named[:11]),
            captain=self._code(basis.captain),
            vice_captain=self._code(basis.vice_captain),
            bank_tenths=basis.bank_tenths,
            # The selling value of the basis week's fifteen: after a Free Hit the squad and
            # the bank both belong to the week before the chip, so a budget taken from the
            # chip week's squad would price a squad the member does not hold. Rebuilt, it
            # is the rule's sum over that fifteen; otherwise the parser's ``value - bank``
            # from the same document as the bank, a market value that overstates it.
            squad_sell_value_tenths=squad_sell_value,
            free_transfers=banked.count,
            free_transfers_known=banked.known,
            chips_used=record.chips_used,
            purchase_prices=purchase_prices,
            purchase_prices_known=purchase_prices_known,
            source_snapshot_id=record.source_snapshot_id,
            active_chip=record.active_chip,
            squad_basis=squad_basis,
        )

"""Recommendations for anyone by FPL entry (team) id: the seam, before the data.

Phase C of the web plan lets a registered manager see what SquadOpt would do with *their*
squad. Three pieces meet here and this module fixes their shapes so each side can be
built independently:

- ``EntryPicks``: what the public FPL entry endpoints say about a team at a gameweek
  (picks, bank, chips used, transfers made). Producing it is the data role's work — a
  capture payload plus a parser in ``squadopt.data.sources`` — so this module only
  *declares* the ``EntryPicksProvider`` protocol it needs.
- ``EntryRegistry``: the list of entry ids the site precomputes for; a small JSON file
  today (``data/entries/registry.json``), a table later.
- ``held_squad_from_picks``: turns ``EntryPicks`` into the ``HeldSquad`` the transfer
  planner already understands, so the recommendation itself is the same code path as
  our own decision (``build_transfer_recommendation``).

Nothing here touches the network or the live path.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from squadopt.contracts.advice_selection import EntryError as EntryError
from squadopt.data.member_picks import CAPTURED_SQUAD_BASIS as CAPTURED_SQUAD_BASIS
from squadopt.data.member_picks import EntryPicks as EntryPicks
from squadopt.data.member_picks import EntryPicksProvider as EntryPicksProvider
from squadopt.data.member_picks import pre_free_hit_basis as pre_free_hit_basis
from squadopt.data.member_rules import CHIP_HALF_LABELS as CHIP_HALF_LABELS
from squadopt.data.member_rules import ChipWindowState as ChipWindowState
from squadopt.data.member_rules import chip_states as chip_states
from squadopt.data.payloads.fpl_live import fpl_captured_league_standings
from squadopt.live.transfers import HeldSquad

ENTRY_REGISTRY_CONTRACT_VERSION = "entry_registry_v1"


@dataclass(frozen=True, slots=True)
class EntryRegistration:
    entry_id: int
    label: str
    registered_at_utc: str


@dataclass(frozen=True, slots=True)
class EntryRegistry:
    """The entry ids the site precomputes for.

    ``data/entries/registry.json``, and it is deliberately **not** committed. The real file
    lists a live classic league's members by entry id and team name, which is third-party
    data about identifiable people, so it stays local like the captures do — the reasoning
    is in ``.gitignore`` beside the rule. ``data/sample/entry_registry_v1.example.json``
    carries the shape, and ``scripts/seed_entry_registry.py`` rebuilds the real file from a
    captured standings page.

    ``load`` returning an empty registry for a missing path is what makes that workable: a
    fresh clone has no file and must not fail for the lack of one.
    """

    entries: tuple[EntryRegistration, ...]
    contract_version: str = ENTRY_REGISTRY_CONTRACT_VERSION
    #: The leagues the seed read the members from, as it recorded them; empty for a
    #: registry written by hand or before the seed recorded its leagues.
    seeded_from: tuple[int, ...] = ()

    @classmethod
    def load(cls, path: Path) -> "EntryRegistry":
        if not Path(path).is_file():
            return cls(entries=())
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        if document.get("contract_version") != ENTRY_REGISTRY_CONTRACT_VERSION:
            raise EntryError(f"{path} is not an {ENTRY_REGISTRY_CONTRACT_VERSION} registry.")
        seen: set[int] = set()
        entries: list[EntryRegistration] = []
        for item in document.get("entries", []):
            entry_id = int(item["entry_id"])
            if entry_id in seen:
                raise EntryError(f"Entry {entry_id} is registered twice.")
            seen.add(entry_id)
            entries.append(
                EntryRegistration(
                    entry_id=entry_id,
                    label=str(item.get("label", "")),
                    registered_at_utc=str(item.get("registered_at_utc", "")),
                )
            )
        leagues = document.get("seeded_from_leagues")
        if leagues is None and "seeded_from_league" in document:
            leagues = [document["seeded_from_league"]]
        seeded: list[int] = []
        for league_id in leagues or []:
            if isinstance(league_id, bool) or not isinstance(league_id, int) or league_id < 1:
                raise EntryError(f"{path} names a seed league that is not a league id.")
            seeded.append(league_id)
        return cls(entries=tuple(entries), seeded_from=tuple(seeded))

    def ids(self) -> tuple[int, ...]:
        return tuple(sorted(e.entry_id for e in self.entries))

    def in_league(self, payloads: Mapping[str, bytes], league_id: int) -> "EntryRegistry":
        """The registered entries the league's captured standings page names.

        The registry holds every member of every league the site serves; a league's
        publication renders its own members only. A capture without the league's page
        (one taken before the league endpoint was wired in) says nothing about who is in
        the league: the registry stands for the league only when it was seeded from that
        league alone (or names no seed, as a hand-written one-league registry does).
        Otherwise the members of the other leagues would be rendered as this league's.
        """

        name = f"league-{league_id}-standings.json"
        if name not in payloads:
            if self.seeded_from in ((), (league_id,)):
                return self
            seeded = ", ".join(str(seed) for seed in self.seeded_from)
            raise EntryError(
                f"The capture holds no standings page for league {league_id}, and the "
                f"registry holds the members of leagues {seeded}: which of them are in "
                f"league {league_id} is not known."
            )
        members = {
            row.entry_id for row in fpl_captured_league_standings(payloads, league_id=league_id)
        }
        return EntryRegistry(
            entries=tuple(entry for entry in self.entries if entry.entry_id in members),
            contract_version=self.contract_version,
        )


def held_squad_from_picks(picks: EntryPicks, *, current_prices: Mapping[int, int]) -> HeldSquad:
    """The ``HeldSquad`` the transfer planner starts from, for a registered entry.

    ``current_prices`` are the capture's prices (element id -> tenths); purchase prices
    fall back to them when what was paid could not be rebuilt.

    That fallback is an upper bound, not an answer: the game sells a risen player for his
    purchase price plus half the rise, never for the market price, so a squad priced this
    way is worth more on paper than the member could raise. What stops a plan spending
    more than the source states is ``picks.squad_sell_value_tenths``, the fifteen's worth
    less the bank as the picks document gives it; it travels to the planner on the held
    squad and caps the budget there. That worth is a market value too, so the cap still
    overstates a member whose players have risen; only rebuilt purchase prices remove the
    overstatement. Without the cap, and without purchase prices, there is no honest
    budget to plan on and this refuses rather than guessing the optimistic one.
    """

    missing = [p for p in picks.squad if p not in current_prices]
    if missing:
        raise EntryError(
            f"No current price for players {missing[:5]!r}; the capture must cover the squad."
        )
    # The aggregate is the answer to the question the purchase prices cannot answer, so it
    # travels only when they are the fallback. With real purchase prices the per-player
    # rule is exact and a second, older aggregate could only fight it.
    stated_sell_value: int | None = None
    if not picks.purchase_prices_known:
        if picks.squad_sell_value_tenths is None:
            raise EntryError(
                f"Entry {picks.entry_id} has neither purchase prices nor a stated squad "
                "selling value, so what it can spend is unknown. Planning on the current "
                "prices would credit the member with the half of every price rise the "
                "game keeps."
            )
        stated_sell_value = int(picks.squad_sell_value_tenths)
    purchase = {int(p): int(picks.purchase_prices.get(p, current_prices[p])) for p in picks.squad}
    return HeldSquad(
        season=picks.season,
        decided_gameweek=picks.gameweek,
        squad_player_ids=tuple(int(p) for p in picks.squad),
        purchase_prices=purchase,
        bank_tenths=int(picks.bank_tenths),
        free_transfers=int(picks.free_transfers),
        chips_used={
            str(name): tuple(int(w) for w in weeks) for name, weeks in picks.chips_used.items()
        },
        squad_sell_value_tenths=stated_sell_value,
    )

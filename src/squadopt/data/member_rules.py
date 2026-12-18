"""Season transfer settings and chip windows from a captured bootstrap."""

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from squadopt.contracts.advice_selection import CHIP_NAMES, EntryError
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import BOOTSTRAP_PAYLOAD, FREE_HIT_CHIP
from squadopt.data.snapshots import CapturedSnapshot

SEASON_RULES_CONTRACT_VERSION: Final = "season_rules_v1"


POSITIONS: Final = ("GKP", "DEF", "MID", "FWD")


# The points the game deducts per transfer beyond the free ones (official rules,
# "Transfers"). The bootstrap publishes the free-transfer cap but not this, so it is a
# constant, and this is its one definition: the banking model that derives a member's
# free transfers checks every recorded cost against it (``live/banking.py``), and the
# member planning policy charges it (``hit_points_charged`` in ``live/transfers.py``).
TRANSFER_HIT_POINTS: Final = 4


class SeasonRulesError(DataError):
    """Raised when the capture's rules block is missing, malformed, or inconsistent."""


@dataclass(frozen=True, slots=True)
class ChipWindow:
    """One availability window of one chip: usable ``number`` times in [start, stop]."""

    name: str
    number: int
    start_event: int
    stop_event: int
    chip_type: str

    def __post_init__(self) -> None:
        if self.name not in CHIP_NAMES:
            raise SeasonRulesError(f"Unknown chip {self.name!r}.")
        if self.number < 1:
            raise SeasonRulesError(f"Chip {self.name!r} must be usable at least once.")
        if not 1 <= self.start_event <= self.stop_event <= 38:
            raise SeasonRulesError(
                f"Chip {self.name!r} window {self.start_event}-{self.stop_event} is invalid."
            )
        if self.chip_type not in ("transfer", "team"):
            raise SeasonRulesError(f"Chip {self.name!r} has unknown type {self.chip_type!r}.")

    def covers(self, gameweek: int) -> bool:
        return self.start_event <= gameweek <= self.stop_event


def _max_free_transfers(max_extra_free_transfers: int) -> int:
    """The most free transfers a manager can hold: one plus the extra bank the source
    publishes as ``max_extra_free_transfers``."""

    return 1 + max_extra_free_transfers


@dataclass(frozen=True, slots=True)
class TransferRules:
    squad_size: int
    starting_size: int
    team_limit: int
    budget_tenths: int
    max_extra_free_transfers: int
    transfers_cap: int | None
    sell_on_fee: float
    sell_at_purchase_price: bool

    def __post_init__(self) -> None:
        for name in ("squad_size", "starting_size", "team_limit", "budget_tenths"):
            if getattr(self, name) < 1:
                raise SeasonRulesError(f"{name} must be positive.")
        if self.max_extra_free_transfers < 0:
            raise SeasonRulesError("max_extra_free_transfers may not be negative.")
        if not 0.0 <= self.sell_on_fee <= 1.0:
            raise SeasonRulesError("sell_on_fee must lie in [0, 1].")

    @property
    def max_free_transfers(self) -> int:
        """The most free transfers a manager can hold: one plus the extra bank."""

        return _max_free_transfers(self.max_extra_free_transfers)


@dataclass(frozen=True, slots=True)
class ScoringRules:
    """Per-action point values, position-keyed where the source keys them."""

    long_play: int
    short_play: int
    assists: int
    saves: int
    penalties_saved: int
    penalties_missed: int
    yellow_cards: int
    red_cards: int
    own_goals: int
    bonus: int
    goals_scored: Mapping[str, int]
    clean_sheets: Mapping[str, int]
    goals_conceded: Mapping[str, int]
    defensive_contribution: Mapping[str, int]

    def __post_init__(self) -> None:
        for name in ("goals_scored", "clean_sheets", "goals_conceded", "defensive_contribution"):
            table = getattr(self, name)
            missing = [position for position in POSITIONS if position not in table]
            if missing:
                raise SeasonRulesError(f"scoring.{name} lacks positions {missing!r}.")
            object.__setattr__(self, name, MappingProxyType(dict(table)))

    @property
    def awards_defensive_contribution(self) -> bool:
        return any(value != 0 for value in self.defensive_contribution.values())


@dataclass(frozen=True, slots=True)
class SeasonRules:
    contract_version: str
    season: str
    source_snapshot_id: str
    scoring: ScoringRules
    transfers: TransferRules
    chips: tuple[ChipWindow, ...]
    diagnostics: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.contract_version != SEASON_RULES_CONTRACT_VERSION:
            raise SeasonRulesError("Unsupported season rules contract_version.")
        object.__setattr__(self, "diagnostics", MappingProxyType(dict(self.diagnostics)))

    def chips_available(self, gameweek: int) -> tuple[ChipWindow, ...]:
        """Chip windows that cover ``gameweek``, in the order the source lists them."""

        return tuple(window for window in self.chips if window.covers(gameweek))

    @property
    def fingerprint(self) -> str:
        """SHA-256 of the canonical rules payload; equal fingerprints mean equal rules."""

        return hashlib.sha256(
            json.dumps(rules_to_dict(self, include_provenance=False), sort_keys=True).encode()
        ).hexdigest()


def _int(mapping: Mapping[str, object], key: str, label: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SeasonRulesError(f"{label}.{key} is missing or not numeric.")
    if float(value) != int(value):
        raise SeasonRulesError(f"{label}.{key} must be an integer.")
    return int(value)


def _position_table(mapping: Mapping[str, object], key: str) -> dict[str, int]:
    value = mapping.get(key)
    if not isinstance(value, Mapping):
        raise SeasonRulesError(f"scoring.{key} must be a position-keyed table.")
    return {str(position): _int(value, str(position), f"scoring.{key}") for position in value}


def read_season_rules(snapshot: CapturedSnapshot, *, season: str) -> SeasonRules:
    """Read the season's rules from a capture's bootstrap payload."""

    payload = snapshot.payloads.get(BOOTSTRAP_PAYLOAD)
    if payload is None:
        raise SeasonRulesError(
            f"Snapshot {snapshot.metadata.snapshot_id!r} carries no bootstrap payload."
        )
    document = json.loads(payload.decode("utf-8"))
    config = document.get("game_config")
    if not isinstance(config, Mapping):
        raise SeasonRulesError("Bootstrap payload has no game_config block.")
    scoring_block = config.get("scoring")
    rules_block = config.get("rules")
    if not isinstance(scoring_block, Mapping) or not isinstance(rules_block, Mapping):
        raise SeasonRulesError("game_config must carry scoring and rules blocks.")

    scoring = ScoringRules(
        long_play=_int(scoring_block, "long_play", "scoring"),
        short_play=_int(scoring_block, "short_play", "scoring"),
        assists=_int(scoring_block, "assists", "scoring"),
        saves=_int(scoring_block, "saves", "scoring"),
        penalties_saved=_int(scoring_block, "penalties_saved", "scoring"),
        penalties_missed=_int(scoring_block, "penalties_missed", "scoring"),
        yellow_cards=_int(scoring_block, "yellow_cards", "scoring"),
        red_cards=_int(scoring_block, "red_cards", "scoring"),
        own_goals=_int(scoring_block, "own_goals", "scoring"),
        bonus=_int(scoring_block, "bonus", "scoring"),
        goals_scored=_position_table(scoring_block, "goals_scored"),
        clean_sheets=_position_table(scoring_block, "clean_sheets"),
        goals_conceded=_position_table(scoring_block, "goals_conceded"),
        defensive_contribution=_position_table(scoring_block, "defensive_contribution"),
    )
    cap = rules_block.get("transfers_cap")
    fee = rules_block.get("transfers_sell_on_fee")
    if isinstance(fee, bool) or not isinstance(fee, int | float):
        raise SeasonRulesError("rules.transfers_sell_on_fee is missing or not numeric.")
    transfers = TransferRules(
        squad_size=_int(rules_block, "squad_squadsize", "rules"),
        starting_size=_int(rules_block, "squad_squadplay", "rules"),
        team_limit=_int(rules_block, "squad_team_limit", "rules"),
        budget_tenths=_int(rules_block, "squad_total_spend", "rules"),
        max_extra_free_transfers=_int(rules_block, "max_extra_free_transfers", "rules"),
        transfers_cap=None if cap is None else _int(rules_block, "transfers_cap", "rules"),
        sell_on_fee=float(fee),
        sell_at_purchase_price=bool(rules_block.get("element_sell_at_purchase_price", False)),
    )
    chips_block = document.get("chips")
    if not isinstance(chips_block, list) or not chips_block:
        raise SeasonRulesError("Bootstrap payload has no chips list.")
    chips: list[ChipWindow] = []
    for entry in chips_block:
        if not isinstance(entry, Mapping):
            raise SeasonRulesError("Every chip entry must be an object.")
        chips.append(
            ChipWindow(
                name=str(entry.get("name")),
                number=_int(entry, "number", "chip"),
                start_event=_int(entry, "start_event", "chip"),
                stop_event=_int(entry, "stop_event", "chip"),
                chip_type=str(entry.get("chip_type")),
            )
        )
    return SeasonRules(
        contract_version=SEASON_RULES_CONTRACT_VERSION,
        season=season,
        source_snapshot_id=snapshot.metadata.snapshot_id,
        scoring=scoring,
        transfers=transfers,
        chips=tuple(chips),
        diagnostics={
            "captured_at_utc": snapshot.metadata.captured_at_utc,
            "chip_windows": len(chips),
            "awards_defensive_contribution": scoring.awards_defensive_contribution,
        },
    )


def free_transfer_cap(bootstrap: bytes) -> int | None:
    """The most free transfers a manager can bank, read from the captured settings alone.

    ``game_config.rules.max_extra_free_transfers`` is the field ``read_season_rules``
    builds ``TransferRules.max_free_transfers`` from, and the cap is the same one plus
    the extra bank; ``game_settings`` repeats it and is the fallback. None when the
    bootstrap carries neither, so a banked count derived from it stays an honest unknown
    rather than a hard-coded season. A caller holding the full rules has the same number
    in the property; this reads the one field for a caller that does not.
    """

    document = json.loads(bootstrap.decode("utf-8"))
    config = document.get("game_config")
    rules = config.get("rules") if isinstance(config, Mapping) else None
    for block in (rules, document.get("game_settings")):
        if isinstance(block, Mapping) and "max_extra_free_transfers" in block:
            return _max_free_transfers(_int(block, "max_extra_free_transfers", "rules"))
    return None


def _rules_block(bootstrap: bytes) -> Mapping[str, object] | None:
    document = json.loads(bootstrap.decode("utf-8"))
    config = document.get("game_config") if isinstance(document, Mapping) else None
    rules = config.get("rules") if isinstance(config, Mapping) else None
    return rules if isinstance(rules, Mapping) else None


def transfer_sell_on_fee(bootstrap: bytes) -> float | None:
    """The share of a price rise the game keeps on a sale, read from the captured settings.

    ``game_config.rules.transfers_sell_on_fee`` is the field ``read_season_rules`` builds
    ``TransferRules.sell_on_fee`` from, and so the fee the planner applies; this reads that
    field alone, with no other block to fall back on, so a member's page and the plan
    behind it cannot read two different fees. None when the field is absent or is not a
    fraction, and None when ``element_sell_at_purchase_price`` is set: neither
    ``planning.pricing.sell_price_tenths`` nor the planner models that rule, so a selling
    value derived under it would be a different game's.
    """

    rules = _rules_block(bootstrap)
    if rules is None or bool(rules.get("element_sell_at_purchase_price", False)):
        return None
    fee = rules.get("transfers_sell_on_fee")
    if isinstance(fee, bool) or not isinstance(fee, int | float) or not 0.0 <= fee <= 1.0:
        return None
    return float(fee)


def squad_budget_tenths(bootstrap: bytes) -> int | None:
    """What a squad may cost at the opening deadline, read from the captured settings.

    ``game_config.rules.squad_total_spend``, the field ``read_season_rules`` builds
    ``TransferRules.budget_tenths`` from. None when the field is absent or not a whole
    number of tenths.
    """

    rules = _rules_block(bootstrap)
    if rules is None or "squad_total_spend" not in rules:
        return None
    try:
        budget = _int(rules, "squad_total_spend", "rules")
    except SeasonRulesError:
        return None
    return budget if budget > 0 else None


def rules_to_dict(rules: SeasonRules, *, include_provenance: bool = True) -> dict[str, object]:
    """Serialise the rules; without provenance the result is the fingerprint payload."""

    document: dict[str, object] = {
        "contract_version": rules.contract_version,
        "scoring": {
            "long_play": rules.scoring.long_play,
            "short_play": rules.scoring.short_play,
            "assists": rules.scoring.assists,
            "saves": rules.scoring.saves,
            "penalties_saved": rules.scoring.penalties_saved,
            "penalties_missed": rules.scoring.penalties_missed,
            "yellow_cards": rules.scoring.yellow_cards,
            "red_cards": rules.scoring.red_cards,
            "own_goals": rules.scoring.own_goals,
            "bonus": rules.scoring.bonus,
            "goals_scored": dict(rules.scoring.goals_scored),
            "clean_sheets": dict(rules.scoring.clean_sheets),
            "goals_conceded": dict(rules.scoring.goals_conceded),
            "defensive_contribution": dict(rules.scoring.defensive_contribution),
        },
        "transfers": {
            "squad_size": rules.transfers.squad_size,
            "starting_size": rules.transfers.starting_size,
            "team_limit": rules.transfers.team_limit,
            "budget_tenths": rules.transfers.budget_tenths,
            "max_extra_free_transfers": rules.transfers.max_extra_free_transfers,
            "max_free_transfers": rules.transfers.max_free_transfers,
            "transfers_cap": rules.transfers.transfers_cap,
            "sell_on_fee": rules.transfers.sell_on_fee,
            "sell_at_purchase_price": rules.transfers.sell_at_purchase_price,
        },
        "chips": [
            {
                "name": window.name,
                "number": window.number,
                "start_event": window.start_event,
                "stop_event": window.stop_event,
                "chip_type": window.chip_type,
            }
            for window in rules.chips
        ],
    }
    if include_provenance:
        document["season"] = rules.season
        document["source_snapshot_id"] = rules.source_snapshot_id
        document["fingerprint"] = rules.fingerprint
        document["diagnostics"] = dict(rules.diagnostics)
    return document


FIRST_GAMEWEEK: Final = 1
"""No squad is held before it, so a walk-back that reaches it has nowhere left to go."""


def played_free_hit_last_week(gameweek: int, weeks_played: Iterable[int]) -> bool:
    """Whether a Free Hit in the week before ``gameweek`` bars one in ``gameweek``.

    ``weeks_played`` is every week the member played the chip in, across both halves: the
    forbidden pair straddles the halves, so a check inside one window would never see it.
    """

    return int(gameweek) - 1 in {int(week) for week in weeks_played}


def free_hit_basis_gameweek(
    chip_gameweek: int, *, was_free_hit: Callable[[int], bool]
) -> int | None:
    """The gameweek whose squad is held after a Free Hit played in ``chip_gameweek``.

    Steps back while the week it lands on was also a Free Hit, and returns None when the
    walk falls below gameweek 1. The caller names that refusal in its own vocabulary,
    because a capture that lacks a document and a ledger that lacks an entry are different
    failures with different remedies. ``was_free_hit`` may raise its own error for a week
    it cannot read at all; nothing here swallows it.
    """

    week = int(chip_gameweek)
    while True:
        week -= 1
        if week < FIRST_GAMEWEEK:
            return None
        if not was_free_hit(week):
            return week


CHIP_HALF_LABELS: Final = ("first_half", "second_half")
"""The halves a chip's windows belong to, in the order the source publishes them: the
2026-27 bootstrap lists each of the four chips twice, once ending at gameweek 19 and
once starting at 20 (``live/rules.py`` reads them; nothing here fixes the boundary)."""


@dataclass(frozen=True, slots=True)
class ChipWindowState:
    """One published window of one chip, as the member stands before ``gameweek``.

    ``state`` is ``used`` (with ``gameweek`` the week it was played), ``expired`` (the
    window closed unplayed), ``not_yet`` (it cannot be played this week but can later:
    the window has not opened, or a Free Hit played last week bars this week's),
    ``available``, or ``unknown`` when the member's chip history was not captured at
    all: no history is not the same thing as no chips played.
    """

    state: str
    start_event: int
    stop_event: int
    gameweek: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "state": self.state,
            "gameweek": self.gameweek,
            "start_event": self.start_event,
            "stop_event": self.stop_event,
        }


def chip_states(
    rules: SeasonRules,
    gameweek: int,
    chips_used: Mapping[str, Sequence[int]] | None,
) -> dict[str, dict[str, ChipWindowState | None]]:
    """Each chip's windows by half, read before ``gameweek``'s deadline.

    A window counts as spent once ``number`` plays fall inside it (``chip_availability_for``
    applies the same reading to the planner's horizon); a play outside every window is a
    history the rules cannot place and is refused. A chip the season lists once carries
    ``None`` for its second half; more windows than halves is a rule set this shape
    cannot state.

    One rule the published windows do not state is applied on top of them: "The Free Hit
    chip cannot be played in consecutive Gameweeks." A member who played the first half's
    Free Hit in gameweek 19 cannot play the second half's in gameweek 20, so that window
    reads ``not_yet`` in gameweek 20 and ``available`` from gameweek 21. Calling it
    available would be advice the game refuses.
    """

    played = (
        None
        if chips_used is None
        else {name: sorted(int(week) for week in weeks) for name, weeks in chips_used.items()}
    )
    states: dict[str, dict[str, ChipWindowState | None]] = {}
    for name in CHIP_NAMES:
        windows = sorted((w for w in rules.chips if w.name == name), key=lambda w: w.start_event)
        if len(windows) > len(CHIP_HALF_LABELS):
            raise EntryError(f"Chip {name!r} has {len(windows)} windows; halves cannot name them.")
        weeks = None if played is None else played.get(name, [])
        if weeks and not all(any(w.covers(week) for w in windows) for week in weeks):
            raise EntryError(f"Chip {name!r} was played in {weeks!r}, outside every window.")
        by_half: dict[str, ChipWindowState | None] = dict.fromkeys(CHIP_HALF_LABELS)
        for half, window in zip(CHIP_HALF_LABELS, windows, strict=False):
            inside = None if weeks is None else [week for week in weeks if window.covers(week)]
            if inside is None:
                state, when = "unknown", None
            elif len(inside) >= window.number:
                state, when = "used", inside[0]
            elif gameweek > window.stop_event:
                state, when = "expired", None
            elif gameweek < window.start_event:
                state, when = "not_yet", None
            elif name == FREE_HIT_CHIP and played_free_hit_last_week(gameweek, weeks or ()):
                # Open, unspent, and still not playable this week: the chip cannot be
                # played in consecutive gameweeks. ``weeks`` is the whole season's plays
                # because the forbidden pair (19 and 20) straddles the two windows.
                state, when = "not_yet", None
            else:
                state, when = "available", None
            by_half[half] = ChipWindowState(state, window.start_event, window.stop_event, when)
        states[name] = by_half
    return states


#: Why a chip is not offered to a member this gameweek, as codes the page translates.
CHIP_ALREADY_PLAYED: Final = "already_played"


CHIP_WINDOW_NOT_OPEN: Final = "window_not_open"


CHIP_FREE_HIT_LAST_WEEK: Final = "free_hit_played_last_gameweek"


@dataclass(frozen=True, slots=True)
class MemberChipMenu:
    """The chips one member may choose this gameweek, and why not the others.

    ``known`` is false when the member's chip history was not captured; then nothing is
    held and nothing is refused by name, because no history is not the same thing as no
    chips played. ``windows`` is each chip's published windows as the member stands
    before this gameweek, the reading ``chip_states`` gives the squad page.
    """

    known: bool
    held: tuple[str, ...]
    unavailable: tuple[tuple[str, str], ...]
    windows: Mapping[str, Mapping[str, dict[str, object] | None]]


def member_chip_menu(
    rules: SeasonRules, gameweek: int, chips_used: Mapping[str, Sequence[int]] | None
) -> MemberChipMenu:
    """Which chips the member can play in ``gameweek``, from their own history."""

    states = chip_states(rules, gameweek, chips_used)
    windows = {
        name: {
            half: None if window is None else window.to_dict() for half, window in halves.items()
        }
        for name, halves in states.items()
    }
    known = chips_used is not None and all(
        window.state != "unknown"
        for halves in states.values()
        for window in halves.values()
        if window is not None
    )
    if not known:
        return MemberChipMenu(False, (), (), windows)
    held: list[str] = []
    unavailable: list[tuple[str, str]] = []
    for name in CHIP_NAMES:
        current = [
            window
            for window in states[name].values()
            if window is not None and window.start_event <= gameweek <= window.stop_event
        ]
        if any(window.state == "available" for window in current):
            held.append(name)
        elif any(window.state == "used" for window in current):
            unavailable.append((name, CHIP_ALREADY_PLAYED))
        elif any(window.state == "not_yet" for window in current):
            # Open and unspent, and still refused: only the Free Hit's consecutive-week
            # rule reads that way (``chip_states``).
            unavailable.append((name, CHIP_FREE_HIT_LAST_WEEK))
        else:
            unavailable.append((name, CHIP_WINDOW_NOT_OPEN))
    return MemberChipMenu(True, tuple(held), tuple(unavailable), windows)

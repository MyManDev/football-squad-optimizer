"""The season's rules as the source publishes them, read from a capture.

Scoring values, chip availability, and transfer limits change between seasons — 2025-26
added defensive-contribution points and 2026-27 values a goalkeeper's goal at ten — and
the source publishes the current set inside its bootstrap payload (`game_config`,
`chips`, `game_settings`). Reading them from the capture instead of hard-coding them
does two things: a decision can record which rule set it was made under, and a planner
that models chips or sell-on fees can take the season's numbers rather than last
season's.

This module reads and validates; it does not interpret. What a defensive contribution
requires (the CBIT threshold) is not in the payload, so it is not here either. The one
rule value stated rather than read is the transfer hit, which the source does not publish.
"""

from collections.abc import Mapping, Sequence

from squadopt.contracts.advice_selection import CHIP_NAMES as CHIP_NAMES
from squadopt.data.member_rules import POSITIONS as POSITIONS
from squadopt.data.member_rules import (
    SEASON_RULES_CONTRACT_VERSION as SEASON_RULES_CONTRACT_VERSION,
)
from squadopt.data.member_rules import TRANSFER_HIT_POINTS as TRANSFER_HIT_POINTS
from squadopt.data.member_rules import ChipWindow as ChipWindow
from squadopt.data.member_rules import ScoringRules as ScoringRules
from squadopt.data.member_rules import SeasonRules as SeasonRules
from squadopt.data.member_rules import SeasonRulesError as SeasonRulesError
from squadopt.data.member_rules import TransferRules as TransferRules
from squadopt.data.member_rules import free_transfer_cap as free_transfer_cap
from squadopt.data.member_rules import read_season_rules as read_season_rules
from squadopt.data.member_rules import rules_to_dict as rules_to_dict
from squadopt.data.member_rules import squad_budget_tenths as squad_budget_tenths
from squadopt.data.member_rules import transfer_sell_on_fee as transfer_sell_on_fee
from squadopt.planning import CHIP_NAMES as PLANNER_CHIP_NAMES
from squadopt.planning import ChipAvailability


def chip_availability_for(
    rules: SeasonRules,
    gameweeks: Sequence[int],
    *,
    used: Mapping[str, Sequence[int]] | None = None,
    forced: Mapping[int, str] | None = None,
) -> ChipAvailability:
    """Translate the season's chip windows into what the planner may play in a horizon.

    A chip is available in a horizon gameweek when one of its published windows covers
    that gameweek and the chip has not already been used inside that same window
    (``used`` maps chip name to the gameweeks it was played in). Chips the planner does
    not model are left out rather than mapped to something else (since contract v2 it
    models all four, free hit included). If the
    horizon crosses a window boundary the chip is available on both sides, but the
    planner plays each chip at most once per horizon; a horizon-spanning second play
    is a later concern, and it is stated here rather than silently allowed.
    """

    horizon = tuple(int(week) for week in gameweeks)
    played = {name: {int(week) for week in weeks} for name, weeks in dict(used or {}).items()}
    available: dict[str, set[int]] = {}
    for window in rules.chips:
        if window.name not in PLANNER_CHIP_NAMES:
            continue
        spent = any(window.covers(week) for week in played.get(window.name, set()))
        if spent:
            continue
        covered = {week for week in horizon if window.covers(week)}
        if window.name == "freehit":
            # Renewed rights do not waive the ban on consecutive Free Hits.
            covered = {week for week in covered if week - 1 not in played.get("freehit", set())}
        if covered:
            available.setdefault(window.name, set()).update(covered)
    return ChipAvailability(
        available={name: frozenset(weeks) for name, weeks in available.items()},
        forced=dict(forced or {}),
    )


def render_rules(rules: SeasonRules) -> str:
    """A short human-readable summary for reports."""

    lines = [
        f"Season rules {rules.season} ({rules.contract_version})",
        f"  source snapshot     {rules.source_snapshot_id}",
        f"  fingerprint         {rules.fingerprint[:16]}…",
        "  goals               "
        + ", ".join(f"{position} {rules.scoring.goals_scored[position]}" for position in POSITIONS),
        "  clean sheets        "
        + ", ".join(f"{position} {rules.scoring.clean_sheets[position]}" for position in POSITIONS),
        "  defensive contrib.  "
        + ", ".join(
            f"{position} {rules.scoring.defensive_contribution[position]}" for position in POSITIONS
        ),
        f"  free transfers      up to {rules.transfers.max_free_transfers} banked; "
        f"sell-on fee {rules.transfers.sell_on_fee:.0%}",
        "  chips               "
        + "; ".join(
            f"{window.name} GW{window.start_event}-{window.stop_event}" for window in rules.chips
        ),
    ]
    return "\n".join(lines) + "\n"


__all__ = [
    "CHIP_NAMES",
    "SEASON_RULES_CONTRACT_VERSION",
    "ChipWindow",
    "ScoringRules",
    "SeasonRules",
    "SeasonRulesError",
    "TransferRules",
    "chip_availability_for",
    "read_season_rules",
    "render_rules",
    "rules_to_dict",
]

"""Member requests and held inputs used by the read service and the planner."""

from dataclasses import dataclass

from squadopt.contracts.advice_selection import COMPUTED_MODE, COMPUTED_WINDOW, EntryError
from squadopt.data.capture_inputs import RecommendationInputs
from squadopt.data.member_picks import CapturePicksProvider as CapturePicksProvider
from squadopt.data.member_picks import EntryPicks, EntryPicksProvider
from squadopt.data.member_rules import SeasonRules as SeasonRules
from squadopt.data.member_rules import member_chip_menu
from squadopt.data.member_rules import read_season_rules as read_season_rules


@dataclass(frozen=True, slots=True)
class AdviseEntryRequest:
    """Everything a caller may say about one advice computation — primitives only."""

    season: str
    gameweek: int
    league_id: int
    entry_id: int
    strategy: str = COMPUTED_MODE
    window: int = COMPUTED_WINDOW
    rival_entry_id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.season, str) or not self.season.strip():
            raise EntryError("season must be non-empty text.")
        for name in ("gameweek", "league_id", "entry_id"):
            value = getattr(self, name)
            minimum = 0 if name == "league_id" else 1  # 0 is a standalone public team.
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise EntryError(f"{name} must be a positive integer.")
        if not isinstance(self.strategy, str) or not self.strategy.strip():
            raise EntryError("strategy must be non-empty text.")
        if isinstance(self.window, bool) or not isinstance(self.window, int):
            raise EntryError("window must be an integer.")
        if self.rival_entry_id is not None and (
            isinstance(self.rival_entry_id, bool)
            or not isinstance(self.rival_entry_id, int)
            or self.rival_entry_id < 1
        ):
            raise EntryError("rival_entry_id must be None or a positive integer.")


def requested_picks(
    request: AdviseEntryRequest,
    entry_id: int,
    *,
    provider: EntryPicksProvider,
    inputs: RecommendationInputs,
) -> EntryPicks:
    """Reject a collaborator's mismatched member or capture before any solve."""

    picks = provider.picks(entry_id, request.season, request.gameweek - 1)
    for name, expected, actual in (
        ("entry_id", entry_id, picks.entry_id),
        ("season", request.season, picks.season),
        ("gameweek", request.gameweek - 1, picks.gameweek),
    ):
        if actual != expected:
            raise EntryError(
                f"Picks {name} {actual!r} does not match requested {name} {expected!r}."
            )
    if picks.source_snapshot_id is not None and picks.source_snapshot_id != inputs.snapshot_id:
        raise EntryError(f"Picks for entry {entry_id} belong to another capture.")
    return picks


def held_member_chips(
    request: AdviseEntryRequest,
    *,
    provider: EntryPicksProvider,
    inputs: RecommendationInputs,
    rules: SeasonRules,
) -> tuple[str, ...] | None:
    """Read captured chip availability without solving; None means unknown history."""
    picks = requested_picks(request, request.entry_id, provider=provider, inputs=inputs)
    menu = member_chip_menu(rules, request.gameweek, picks.chips_used)
    return menu.held if menu.known else None


def held_member_squad(
    request: AdviseEntryRequest,
    *,
    provider: EntryPicksProvider,
    inputs: RecommendationInputs,
) -> tuple[int, ...]:
    """The fifteen codes the member holds going into the deadline, read without solving.

    The same picks, read the same way, that become the planner's held squad, so a kept
    player accepted against this is one the solver accepts too.
    """
    return requested_picks(request, request.entry_id, provider=provider, inputs=inputs).squad

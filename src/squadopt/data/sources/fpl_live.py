"""FPL capture endpoints and compatibility exports for the captured-document readers."""

from collections.abc import Mapping, Sequence
from types import MappingProxyType

from squadopt.data.errors import InvalidValueError, format_examples
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD as BOOTSTRAP_PAYLOAD,
)
from squadopt.data.payloads.fpl_live import (
    CAPTURED_SQUAD_BASIS as CAPTURED_SQUAD_BASIS,
)
from squadopt.data.payloads.fpl_live import (
    FIXTURES_PAYLOAD as FIXTURES_PAYLOAD,
)
from squadopt.data.payloads.fpl_live import (
    FPL_ELITE_PICKS_SOURCE as FPL_ELITE_PICKS_SOURCE,
)
from squadopt.data.payloads.fpl_live import (
    FPL_LIVE_SOURCE as FPL_LIVE_SOURCE,
)
from squadopt.data.payloads.fpl_live import (
    FPL_TOP100_SOURCE as FPL_TOP100_SOURCE,
)
from squadopt.data.payloads.fpl_live import (
    FPL_TOP200_SOURCE as FPL_TOP200_SOURCE,
)
from squadopt.data.payloads.fpl_live import (
    FREE_HIT_CHIP as FREE_HIT_CHIP,
)
from squadopt.data.payloads.fpl_live import (
    LIVE_OUTCOME_COLUMNS as LIVE_OUTCOME_COLUMNS,
)
from squadopt.data.payloads.fpl_live import (
    MAX_PUBLISHED_LEAGUE_MEMBERS as MAX_PUBLISHED_LEAGUE_MEMBERS,
)
from squadopt.data.payloads.fpl_live import (
    MAX_PUBLISHED_LEAGUE_PAGES as MAX_PUBLISHED_LEAGUE_PAGES,
)
from squadopt.data.payloads.fpl_live import (
    POSITION_CODES as POSITION_CODES,
)
from squadopt.data.payloads.fpl_live import (
    SCOUT_COLUMNS as SCOUT_COLUMNS,
)
from squadopt.data.payloads.fpl_live import (
    SEASON_PHASES as SEASON_PHASES,
)
from squadopt.data.payloads.fpl_live import (
    SEASON_RELATIVE_ELEMENT_FIELDS as SEASON_RELATIVE_ELEMENT_FIELDS,
)
from squadopt.data.payloads.fpl_live import (
    SHORT_NAME_COLUMNS as SHORT_NAME_COLUMNS,
)
from squadopt.data.payloads.fpl_live import (
    SNAPSHOT_COLUMNS as SNAPSHOT_COLUMNS,
)
from squadopt.data.payloads.fpl_live import (
    CaptureSeasonPhase as CaptureSeasonPhase,
)
from squadopt.data.payloads.fpl_live import (
    ElementPrice as ElementPrice,
)
from squadopt.data.payloads.fpl_live import (
    EntryGameweekPoints as EntryGameweekPoints,
)
from squadopt.data.payloads.fpl_live import (
    EntryPicksRecord as EntryPicksRecord,
)
from squadopt.data.payloads.fpl_live import (
    EntrySquad as EntrySquad,
)
from squadopt.data.payloads.fpl_live import (
    EntryTransfer as EntryTransfer,
)
from squadopt.data.payloads.fpl_live import (
    EntryTransferHistory as EntryTransferHistory,
)
from squadopt.data.payloads.fpl_live import (
    EntryTransferWeek as EntryTransferWeek,
)
from squadopt.data.payloads.fpl_live import (
    EntryWeekLineup as EntryWeekLineup,
)
from squadopt.data.payloads.fpl_live import (
    GameweekDeadline as GameweekDeadline,
)
from squadopt.data.payloads.fpl_live import (
    IncompleteLiveHistoryError as IncompleteLiveHistoryError,
)
from squadopt.data.payloads.fpl_live import (
    LeagueStanding as LeagueStanding,
)
from squadopt.data.payloads.fpl_live import (
    LeagueStandingsPage as LeagueStandingsPage,
)
from squadopt.data.payloads.fpl_live import (
    LiveEventPoints as LiveEventPoints,
)
from squadopt.data.payloads.fpl_live import (
    _positive,
)
from squadopt.data.payloads.fpl_live import (
    availability_snapshot as availability_snapshot,
)
from squadopt.data.payloads.fpl_live import (
    build_live_player_history as build_live_player_history,
)
from squadopt.data.payloads.fpl_live import (
    capture_season_phase as capture_season_phase,
)
from squadopt.data.payloads.fpl_live import (
    captured_completed_gameweeks as captured_completed_gameweeks,
)
from squadopt.data.payloads.fpl_live import (
    completed_gameweeks as completed_gameweeks,
)
from squadopt.data.payloads.fpl_live import (
    element_prices as element_prices,
)
from squadopt.data.payloads.fpl_live import (
    entry_active_chip as entry_active_chip,
)
from squadopt.data.payloads.fpl_live import (
    entry_history_payload as entry_history_payload,
)
from squadopt.data.payloads.fpl_live import (
    entry_payload as entry_payload,
)
from squadopt.data.payloads.fpl_live import (
    entry_picks_payload as entry_picks_payload,
)
from squadopt.data.payloads.fpl_live import (
    entry_squad_from_picks as entry_squad_from_picks,
)
from squadopt.data.payloads.fpl_live import (
    entry_transfer_history as entry_transfer_history,
)
from squadopt.data.payloads.fpl_live import (
    entry_transfers as entry_transfers,
)
from squadopt.data.payloads.fpl_live import (
    entry_transfers_payload as entry_transfers_payload,
)
from squadopt.data.payloads.fpl_live import (
    entry_week_lineup as entry_week_lineup,
)
from squadopt.data.payloads.fpl_live import (
    fixture_snapshot as fixture_snapshot,
)
from squadopt.data.payloads.fpl_live import (
    fpl_captured_league_standings as fpl_captured_league_standings,
)
from squadopt.data.payloads.fpl_live import (
    fpl_entry_history_points as fpl_entry_history_points,
)
from squadopt.data.payloads.fpl_live import (
    fpl_entry_picks as fpl_entry_picks,
)
from squadopt.data.payloads.fpl_live import (
    fpl_league_name as fpl_league_name,
)
from squadopt.data.payloads.fpl_live import (
    fpl_league_standings as fpl_league_standings,
)
from squadopt.data.payloads.fpl_live import (
    fpl_league_standings_page as fpl_league_standings_page,
)
from squadopt.data.payloads.fpl_live import (
    fpl_live_event_points as fpl_live_event_points,
)
from squadopt.data.payloads.fpl_live import (
    game_forecast as game_forecast,
)
from squadopt.data.payloads.fpl_live import (
    gameweek_deadlines as gameweek_deadlines,
)
from squadopt.data.payloads.fpl_live import (
    gameweek_is_checked as gameweek_is_checked,
)
from squadopt.data.payloads.fpl_live import (
    gameweek_is_finalised as gameweek_is_finalised,
)
from squadopt.data.payloads.fpl_live import (
    gameweek_is_over as gameweek_is_over,
)
from squadopt.data.payloads.fpl_live import (
    gameweek_matches_are_over as gameweek_matches_are_over,
)
from squadopt.data.payloads.fpl_live import (
    in_season_totals as in_season_totals,
)
from squadopt.data.payloads.fpl_live import (
    league_standings_page_payload as league_standings_page_payload,
)
from squadopt.data.payloads.fpl_live import (
    league_standings_payload as league_standings_payload,
)
from squadopt.data.payloads.fpl_live import (
    live_event_outcomes as live_event_outcomes,
)
from squadopt.data.payloads.fpl_live import (
    live_payload as live_payload,
)
from squadopt.data.payloads.fpl_live import (
    news_snapshot as news_snapshot,
)
from squadopt.data.payloads.fpl_live import (
    next_open_deadline as next_open_deadline,
)
from squadopt.data.payloads.fpl_live import (
    player_codes as player_codes,
)
from squadopt.data.payloads.fpl_live import (
    player_snapshot as player_snapshot,
)
from squadopt.data.payloads.fpl_live import (
    scored_gameweeks as scored_gameweeks,
)
from squadopt.data.payloads.fpl_live import (
    scout_snapshot as scout_snapshot,
)
from squadopt.data.payloads.fpl_live import (
    short_name_roster as short_name_roster,
)
from squadopt.data.payloads.fpl_live import (
    team_codes as team_codes,
)
from squadopt.data.payloads.fpl_live import (
    team_names as team_names,
)
from squadopt.data.schema import FIXTURE_COLUMNS as FIXTURE_COLUMNS
from squadopt.data.schema import MIN_GAMEWEEK as MIN_GAMEWEEK


def entry_endpoint_paths(entry_ids: Sequence[int], *, gameweek: int) -> Mapping[str, str]:
    """Payload name to API path for every registered entry at one gameweek.

    Three documents per entry, because they answer three different questions and the
    platform publishes them separately: the summary names the team, the history carries
    the chips a planner's windows need, and the picks are the squad itself. The
    transfers list and the opening picks, which the purchase prices are rebuilt from,
    are not here: the capture reads them in a later pass that may miss them without
    failing (``entry_transfers_endpoint_path``).

    The gameweek is the one whose picks are *known*. Per the time-of-knowledge rule in
    ``docs/data_contract.md``, the picks for gameweek N are only complete once N has been
    played, so the capture taken before the N+1 deadline reads ``event/N/picks``.
    """

    week = _positive(gameweek, "gameweek")
    identifiers = [_positive(entry_id, "entry id") for entry_id in entry_ids]
    duplicated = sorted({i for i in identifiers if identifiers.count(i) > 1})
    if duplicated:
        raise InvalidValueError(
            f"Entry ids must be distinct; {format_examples(duplicated)} appear more than once."
        )
    paths: dict[str, str] = {}
    for entry_id in identifiers:
        paths[entry_payload(entry_id)] = f"entry/{entry_id}/"
        paths[entry_history_payload(entry_id)] = f"entry/{entry_id}/history/"
        paths[entry_picks_payload(entry_id, week)] = entry_picks_endpoint_path(entry_id, week)
    return MappingProxyType(paths)


def league_standings_endpoint_path(league_id: int) -> Mapping[str, str]:
    """Payload name to API path for a classic league's first standings page."""

    identifier = _positive(league_id, "league id")
    return MappingProxyType(
        {league_standings_payload(identifier): f"leagues-classic/{identifier}/standings/"}
    )


def league_standings_page_endpoint_path(league_id: int, page: int) -> Mapping[str, str]:
    """Payload name to API path for one numbered classic-league standings page."""

    identifier = _positive(league_id, "league id")
    page_number = _positive(page, "standings page")
    return MappingProxyType(
        {
            league_standings_page_payload(identifier, page_number): (
                f"leagues-classic/{identifier}/standings/?page_standings={page_number}"
            )
        }
    )


def live_endpoint_path(gameweek: int) -> Mapping[str, str]:
    """Payload name to API path for one gameweek's live scoring document."""

    week = _positive(gameweek, "gameweek")
    return MappingProxyType({live_payload(week): f"event/{week}/live/"})


def entry_transfers_endpoint_path(entry_id: int) -> str:
    """API path of one entry's transfers list."""

    return f"entry/{_positive(entry_id, 'entry id')}/transfers/"


def entry_picks_endpoint_path(entry_id: int, gameweek: int) -> str:
    """API path of one entry's picks document for one gameweek."""

    identifier = _positive(entry_id, "entry id")
    week = _positive(gameweek, "gameweek")
    return f"entry/{identifier}/event/{week}/picks/"

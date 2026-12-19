"""The read side of on-demand advice: league state and pure cache lookups.

Everything here is a read. The api process serves these without importing a solver:
league connection state comes from the published league tree (the same
``members.json`` the static site serves), and an advice lookup is a cache ``get``
under the complete key. A miss is an honest absence, never a computation: the advice
GET answers it with 204 and no body. The compute path lives with the queue and the
worker; this module cannot start one.

The context provider is the seam that keeps the api stateless: which capture, which
handoff, which commit and configuration answer requests *now* is operational state
owned by the deployment, injected here, and recorded in every key. Without a context
the advice read is honestly "not ready". A backend that has never seen a capture has
no answers, and treating that as a miss would answer the advice GET with a 204, which
reads as "not computed" and is a different fact.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final, Protocol

from squadopt.contracts.advice_options import MEMBER_WINDOWS, PREDICTION_MODELS
from squadopt.contracts.advice_selection import (
    COMPUTED_MODE,
    COMPUTED_WINDOW,
    RIVAL_STRATEGIES,
    TOP100_WEIGHTS,
    AdviceCapability,
    EntryError,
    validate_advice_selection,
)
from squadopt.contracts.advice_versions import CHIP_STRATEGY_VERSION
from squadopt.contracts.league import LEAGUE_VIEW_CONTRACT_VERSION
from squadopt.contracts.league_tree import LeagueDirectoryError
from squadopt.contracts.llmopt_run import workflow_enabled
from squadopt.contracts.preference_bundle import BUNDLE_SWITCH, BUNDLE_VERSION, PreferenceBundle
from squadopt.contracts.preferences import NO_PREFERENCES, DecisionPreferences
from squadopt.platform.advice_cache import AdviceCacheRepository, advice_cache_key
from squadopt.platform.advice_documents import (
    LEAGUE_CAPABILITIES_CONTRACT_VERSION,
    LEAGUE_STATE_CONTRACT_VERSION,
    validate_advice_document,
    validate_league_capabilities,
    validate_league_state,
)
from squadopt.platform.advice_plan_cache import PlanAdviceCache
from squadopt.platform.backend.switch_identity import (
    MANAGERS_WORD_SWITCH,
    MODEL_SWITCH,
    TOP100_SWITCH,
    AdviceSwitchInputs,
    SwitchIdentity,
    SwitchInputUnavailable,
    switch_identity,
)
from squadopt.platform.storage.league_documents import find_league_tree, published_league_trees

LEAGUE_TREE_CONTRACT_VERSION: Final = LEAGUE_VIEW_CONTRACT_VERSION


class AdviceReadError(ValueError):
    """Base for read-side refusals; the api maps subclasses onto status codes."""


class LeagueNotConnectedError(AdviceReadError):
    """The league is not operator-connected here; an honest state, not a fault."""


class UnknownEntryError(AdviceReadError):
    """The entry (or requested rival) is not in the connected league's members."""


class UnknownStrategyError(AdviceReadError):
    """The strategy slug is not one this deployment computes."""


class AdviceNotComputedError(AdviceReadError):
    """Nothing cached under the complete key, and never a computation.

    The advice GET answers it with 204 and no body; any other route that meets it answers
    404 ``NOT_COMPUTED``.
    """


class AdviceBackendNotReadyError(AdviceReadError):
    """No capture context yet; readiness, not absence of an answer."""


class UnsupportedAdviceRequestError(AdviceReadError):
    """A validly encoded request is not a computable strategy/window/rival combination."""


class Top100InputsUnavailableError(AdviceReadError):
    """A Top 100 setting was asked for and this capture has no usable counts."""


class ModelInputsUnavailableError(AdviceReadError):
    """The requested model has no verified forecast for this capture."""


class ManagersWordUnavailableError(AdviceReadError):
    """The manager's word was asked for and this capture has no coded club news."""


class ChipUnavailableError(AdviceReadError):
    """A chip cannot be offered from this member's captured history."""

    def __init__(self, code: str) -> None:
        super().__init__("This chip is not available from the member's captured history.")
        self.code = code


@dataclass(frozen=True, slots=True)
class AdviceRequestContext:
    """What the deployment knows at read time; every field enters the cache key."""

    advice_contract_version: str
    capture_snapshot_id: str
    season: str
    gameweek: int
    projection_handoff_fingerprint: str
    repository_commit: str
    configuration_fingerprint: str


def advice_context_identity(context: AdviceRequestContext) -> str:
    """Opaque current-data identity, separate from request and cache identities."""
    return hashlib.sha256(
        json.dumps(asdict(context), sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class AdviceInputsNotPreparedError(AdviceNotComputedError):
    """A public entry has no pinned inputs yet; a POST can prepare them."""

    def __init__(self, context: AdviceRequestContext) -> None:
        super().__init__("This entry has not requested a computation for this capture.")
        self.context = context


class AdviceContextProvider(Protocol):
    """Where the current capture context comes from; ``None`` means not ready."""

    def current(self) -> AdviceRequestContext | None: ...


class SwitchInputsProvider(Protocol):
    """What the current context offers the switches; ``None`` when it is not current."""

    def switch_inputs(self, context: AdviceRequestContext) -> AdviceSwitchInputs | None: ...


@dataclass(frozen=True, slots=True)
class PreferencePlayers:
    """The player codes one member's preferences may name in one capture.

    ``squad`` is the fifteen the member holds going into the deadline, the only players a
    request may keep; ``roster`` is every player the capture offers, the only ones it may
    avoid. Both are the ids the solver checks the same preferences against.
    """

    squad: frozenset[int]
    roster: frozenset[int]
    clubs: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ResolvedAdviceRequest:
    """One validated request: its address, the context, and the switched-on identity."""

    key: str
    context: AdviceRequestContext
    switches: SwitchIdentity


def league_tree_matches(payload: Mapping[str, object], context: AdviceRequestContext) -> bool:
    """Whether the published member directory is for the week the capture targets.

    The tree and the capture are published separately, so one can be a week ahead of the
    other: last week's members beside this week's capture, or the reverse. Both are
    readable, which is why being readable proves nothing about this. Only what the api
    already holds is compared, the directory's own season and gameweek against the
    context's, so nothing is loaded to find out. A tree that names no gameweek is an
    older one and matches nothing.
    """

    gameweek = payload.get("gameweek")
    if isinstance(gameweek, bool) or not isinstance(gameweek, int):
        return False
    return payload.get("season") == context.season and gameweek == context.gameweek


def _tree_week(payload: Mapping[str, object]) -> str:
    gameweek = payload.get("gameweek")
    named = isinstance(gameweek, int) and not isinstance(gameweek, bool)
    week = f"gameweek {gameweek}" if named else "no gameweek"
    return f"{payload.get('season') or 'no season'} {week}"


class LeagueDirectory(Protocol):
    """What the read side may know about connected leagues."""

    def league(self, league_id: int) -> Mapping[str, object] | None: ...


class FileLeagueDirectory:
    """Reads the published league tree — the same bytes the static site serves."""

    def __init__(self, site_data_root: Path | str) -> None:
        self._root = Path(site_data_root)
        self.published_capture_unusable_reason: str | None = None

    def _trees(self, league_id: int | None = None) -> list[Path]:
        # The site's directory says where each league's tree is; a site from before the
        # directory has the one tree. A directory the site cannot read is not ready.
        try:
            if league_id is None:
                return published_league_trees(self._root)
            tree = find_league_tree(self._root, league_id)
            return [] if tree is None else [tree]
        except (LeagueDirectoryError, ValueError, OSError) as error:
            raise AdviceBackendNotReadyError(
                "The published league directory is unreadable."
            ) from error

    def _read(self, tree: Path) -> Mapping[str, object] | None:
        path = tree / "members.json"
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError) as error:
            raise AdviceBackendNotReadyError(
                "The published member directory is unreadable."
            ) from error
        try:
            document = json.loads(raw)
            payload = document.get("payload") if isinstance(document, dict) else None
            if not isinstance(payload, dict):
                raise ValueError("Missing member payload.")
            if document.get("contract_version") != LEAGUE_TREE_CONTRACT_VERSION:
                raise ValueError("Unsupported member contract.")
            for name in ("league_id", "gameweek"):
                value = payload.get(name)
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise ValueError("Invalid member publication identity.")
            for name in ("league_name", "season"):
                if not isinstance(payload.get(name), str) or not payload[name].strip():
                    raise ValueError("Missing member publication identity.")
            members = payload.get("members")
            if not isinstance(members, list):
                raise ValueError("Missing member rows.")
            seen = set()
            for member in members:
                if not isinstance(member, dict):
                    raise ValueError("Invalid member row.")
                kind, identifier = member.get("member_kind"), member.get("entry_id")
                if kind == "system" and (
                    identifier is None or (type(identifier) is int and identifier == 0)
                ):
                    continue
                if (
                    kind != "human"
                    or isinstance(identifier, bool)
                    or not isinstance(identifier, int)
                ):
                    raise ValueError("Invalid member identity.")
                if identifier < 1 or identifier in seen:
                    raise ValueError("Invalid or duplicate member identity.")
                seen.add(identifier)
        except (ValueError, TypeError) as error:
            raise AdviceBackendNotReadyError(
                "The published member directory is unreadable."
            ) from error
        return payload

    def league(self, league_id: int) -> Mapping[str, object] | None:
        trees = self._trees(league_id)
        if not trees:
            return None
        payload = self._read(trees[0])
        return payload if payload is not None and payload["league_id"] == league_id else None

    def _published(self) -> list[Mapping[str, object]]:
        """The member payload of every published tree; a listed tree with no members
        document is not published."""

        published = []
        for tree in self._trees():
            payload = self._read(tree)
            if payload is not None:
                published.append(payload)
        return published

    def readable(self) -> bool:
        try:
            return bool(self._published())
        except (AdviceBackendNotReadyError, OSError, UnicodeError):
            return False

    def published_snapshot_id(self) -> tuple[str, str, int] | None:
        """The agreed capture, season and week, or a reason the tree cannot name them."""

        self.published_capture_unusable_reason = None
        try:
            # One publication renders every league from one capture, for one week: the
            # human entries of every tree must agree on all three.
            identifiers = set()
            weeks: set[tuple[str, int]] = set()
            published = False
            for tree in self._trees():
                payload = self._read(tree)
                if payload is None:
                    continue
                published = True
                weeks.add((str(payload["season"]), int(str(payload["gameweek"]))))
                for entry_id in _member_entry_ids(payload):
                    path = tree / "entries" / f"{entry_id}.json"
                    document = json.loads(path.read_text(encoding="utf-8"))
                    identifier = document["payload"]["source_snapshot_id"]
                    if not isinstance(identifier, str) or not re.fullmatch(
                        r"fpl-live-[A-Za-z0-9_-]+", identifier
                    ):
                        raise ValueError(f"Entry {entry_id} has no usable source_snapshot_id.")
                    identifiers.add(identifier)
            if not published:
                return None
            if len(identifiers) != 1:
                raise ValueError("Published human entries are empty or disagree on the capture.")
            if len(weeks) != 1:
                raise ValueError("Published leagues disagree on the season or the gameweek.")
            ((season, gameweek),) = weeks
            return identifiers.pop(), season, gameweek
        except (
            AdviceBackendNotReadyError,
            OSError,
            UnicodeError,
            ValueError,
            KeyError,
            TypeError,
        ) as error:
            self.published_capture_unusable_reason = str(error)
            return None

    def matches(self, context: AdviceRequestContext | None) -> bool:
        """Whether the tree is there and is for ``context``'s week; never raises."""

        if context is None:
            return False
        try:
            published = self._published()
        except (AdviceBackendNotReadyError, OSError, UnicodeError):
            return False
        # One publication renders every league for one week; a tree of another week is
        # the previous publication's, whichever league it is.
        return bool(published) and all(league_tree_matches(p, context) for p in published)


def _member_entry_ids(payload: Mapping[str, object]) -> frozenset[int]:
    members = payload.get("members")
    if not isinstance(members, list):
        return frozenset()
    ids = set()
    for row in members:
        if isinstance(row, dict) and row.get("member_kind") == "human":
            ids.add(int(str(row.get("entry_id", 0))))
    return frozenset(ids)


def _preserves_required_preferences(
    main: DecisionPreferences,
    selected: DecisionPreferences,
    window: int,
    main_chip: str | None,
    selected_chip: str | None,
) -> bool:
    if (
        (main_chip is not None and selected_chip != main_chip)
        or (main.net_points_priority and not selected.net_points_priority)
        or (main.hold_opening_transfers and not selected.hold_opening_transfers)
        or (main.wildcard_week is not None and selected.wildcard_week != main.wildcard_week)
        or main.frozen_weeks != selected.frozen_weeks
        or main.scenario != selected.scenario
    ):
        return False
    if main.max_hit_points is not None and (
        selected.max_hit_points is None or selected.max_hit_points > main.max_hit_points
    ):
        return False
    if (main.min_opening_bank_tenths or 0) > (selected.min_opening_bank_tenths or 0):
        return False
    if main.min_bank is not None and (
        selected.min_bank is None
        or selected.min_bank.tenths < main.min_bank.tenths
        or selected.min_bank.week not in (None, main.min_bank.week)
    ):
        return False
    for week in range(1, window + 1):
        original, chosen = main.for_week(week), selected.for_week(week)
        if any(
            not set(getattr(original, name)) <= set(getattr(chosen, name))
            for name in (
                "keep_players",
                "include_players",
                "avoid_players",
                "buy_players",
                "club_counts",
            )
        ):
            return False
        if (original.no_hits and not chosen.no_hits) or (
            original.hold_transfers and not chosen.hold_transfers
        ):
            return False
        # Legacy optional Wildcard replaces the compiler's implicit global chip hold.
        # Explicit scoped chip holds still apply to their respective weeks.
        scoped_hold = any(row.week == week and row.rules.save_chips for row in main.week_rules)
        if (
            original.save_chips
            and not chosen.save_chips
            and (scoped_hold or (selected_chip != "wildcard" and selected.wildcard_week is None))
        ):
            return False
    return True


class AdviceReadStore:
    """League state and cached advice, composed from injected collaborators.

    ``strategies`` maps each computable slug onto whether it uses a rival — the
    forced-null rule's input. It is injected rather than imported so this module
    can run against the selections wired by the composition root. Retired rival strategies
    are refused even if an older configuration includes them.

    ``capabilities`` is the fuller statement of the same thing (windows, and which
    windows each switch may be asked at); left out, it is derived from ``strategies`` as
    it always was, with no switch offered. ``switches`` is where the current context's
    switch inputs come from; without one every switched-on request is refused by name.
    ``preference_players`` reads the member's captured squad and the capture's roster;
    without one, and for a member whose squad it cannot read, a request that keeps or
    avoids a player is refused, because its ids cannot be checked.
    ``available_windows`` limits the configured menu to the capture's calendar.
    """

    def __init__(
        self,
        directory: LeagueDirectory,
        cache: AdviceCacheRepository,
        context_provider: AdviceContextProvider,
        strategies: Mapping[str, bool],
        *,
        capabilities: Mapping[str, AdviceCapability] | None = None,
        switches: SwitchInputsProvider | None = None,
        chip_availability: Callable[
            [AdviceRequestContext, int, tuple[int, ...]], Mapping[int, tuple[str, ...] | None]
        ]
        | None = None,
        preference_players: Callable[[AdviceRequestContext, int, int], PreferencePlayers | None]
        | None = None,
        available_windows: Callable[[AdviceRequestContext], tuple[int, ...]] | None = None,
        transfer_packages: bool = False,
        three_week_paths: bool = False,
        preference_bundles: bool = False,
        verified_repairs: bool = False,
        llmopt_vnext: bool = False,
        llmopt_vnext_three_week: bool = False,
        window_context: Callable[[AdviceRequestContext, int], AdviceRequestContext] | None = None,
    ) -> None:
        self._directory = directory
        self._cache = cache
        self._context = context_provider
        self._strategies = {
            slug: rival for slug, rival in strategies.items() if slug not in RIVAL_STRATEGIES
        }
        self._capabilities = (
            {
                slug: AdviceCapability(
                    MEMBER_WINDOWS if slug == COMPUTED_MODE else (COMPUTED_WINDOW,), rival
                )
                for slug, rival in self._strategies.items()
            }
            if capabilities is None
            else {slug: capabilities[slug] for slug in self._strategies}
        )
        self._switches = switches
        self._chip_availability = chip_availability
        self._preference_players = preference_players
        self._available_windows = available_windows
        self._transfer_packages = transfer_packages
        self._three_week_paths = three_week_paths
        self._preference_bundles = preference_bundles
        self._verified_repairs = verified_repairs
        self.llmopt_vnext = llmopt_vnext
        self.llmopt_vnext_three_week = llmopt_vnext_three_week
        self._window_context = window_context

    def workflow_enabled(self, window: int) -> bool:
        return workflow_enabled(
            window, master=self.llmopt_vnext, three_week=self.llmopt_vnext_three_week
        )

    def request_context(self, context: AdviceRequestContext, window: int) -> AdviceRequestContext:
        return self._window_context(context, window) if self._window_context else context

    def current_capture_snapshot_id(self) -> str | None:
        context = self._context.current()
        return context.capture_snapshot_id if context is not None else None

    def _preference_players_of(
        self, context: AdviceRequestContext, league_id: int, entry_id: int
    ) -> PreferencePlayers | None:
        """The member's fifteen and the capture's roster, from the injected reader."""

        if self._preference_players is None:
            return None
        return self._preference_players(context, league_id, entry_id)

    def _check_preference_players(
        self,
        context: AdviceRequestContext,
        league_id: int,
        entry_id: int,
        preferences: DecisionPreferences,
    ) -> None:
        """Refuse a player or club preference the capture cannot match for this member.

        The contract accepts any positive id, and every distinct set is a distinct
        address, so ids nobody holds used to reach the queue as new work and fail only in
        the worker. The same players the solver checks are checked here, before a token
        is spent or a job exists.
        """

        rule_sets = (preferences, *(row.rules for row in preferences.week_rules))
        if (
            preferences.scenario is None
            and not preferences.frozen_weeks
            and not any(
                rules.keep_players
                or rules.avoid_players
                or rules.include_players
                or rules.buy_players
                or rules.club_counts
                for rules in rule_sets
            )
        ):
            return
        players = self._preference_players_of(context, league_id, entry_id)
        if players is None:
            raise UnsupportedAdviceRequestError(
                "This member's captured squad cannot be read, "
                "so player preferences cannot be checked."
            )
        for rules in rule_sets:
            if not set(rules.keep_players) <= players.squad:
                raise UnsupportedAdviceRequestError(
                    "Only a player the member holds in this capture can be kept."
                )
            if not set(rules.avoid_players) <= players.roster:
                raise UnsupportedAdviceRequestError(
                    "An avoided player is not in this capture's roster."
                )
            if not (set(rules.include_players) | set(rules.buy_players)) <= players.roster:
                raise UnsupportedAdviceRequestError(
                    "A required player is not in this capture's roster."
                )
            if not {rule.club for rule in rules.club_counts} <= players.clubs:
                raise UnsupportedAdviceRequestError(
                    "A requested club is not in this capture's roster."
                )
        if players.squad.intersection(preferences.for_week(1).buy_players):
            raise UnsupportedAdviceRequestError(
                "A player already in the member's squad cannot be bought in the first week."
            )
        if (
            preferences.scenario is not None
            and preferences.scenario.player_id not in players.roster
        ):
            raise UnsupportedAdviceRequestError(
                "The scenario player is not in this capture's roster."
            )
        for frozen in preferences.frozen_weeks:
            incoming, outgoing, starters = map(
                set, (frozen.transfers_in, frozen.transfers_out, frozen.starting_xi)
            )
            if not (incoming | outgoing | starters) <= players.roster:
                raise UnsupportedAdviceRequestError("A frozen week names an unknown player.")
            if frozen.week == 1 and (
                not outgoing <= players.squad
                or bool(incoming & players.squad)
                or not starters <= (players.squad - outgoing) | incoming
            ):
                raise UnsupportedAdviceRequestError(
                    "The first frozen week does not match the member's captured squad."
                )

    def league_state(self, league_id: int) -> dict[str, object]:
        """Connected or not, from the published tree — never an upstream call."""

        payload = self._directory.league(league_id)
        if payload is None:
            document: dict[str, object] = {
                "contract_version": LEAGUE_STATE_CONTRACT_VERSION,
                "league_id": int(league_id),
                "connected": False,
            }
        else:
            document = {
                "contract_version": LEAGUE_STATE_CONTRACT_VERSION,
                "league_id": int(league_id),
                "connected": True,
                "league_name": payload.get("league_name"),
                "season": payload.get("season"),
                "gameweek": payload.get("gameweek"),
                "member_count": len(_member_entry_ids(payload)),
            }
        validate_league_state(document)  # the route serves only what the contract names
        return document

    def plan_data_id(self) -> str | None:
        context = self._context.current()
        return advice_context_identity(context) if context is not None else None

    def _switch_inputs(self, context: AdviceRequestContext) -> AdviceSwitchInputs:
        if self._switches is None:
            return AdviceSwitchInputs()
        return self._switches.switch_inputs(context) or AdviceSwitchInputs()

    def _capture_windows(self, context: AdviceRequestContext) -> tuple[int, ...]:
        if self._available_windows is None:
            return MEMBER_WINDOWS
        return self._available_windows(context)

    def _check_capture_window(self, context: AdviceRequestContext, window: int) -> None:
        if window not in self._capture_windows(context):
            raise UnsupportedAdviceRequestError(
                f"The capture does not have {window} consecutive gameweeks "
                f"starting at gameweek {context.gameweek}."
            )

    def _held_chips(
        self, context: AdviceRequestContext, league_id: int, entries: tuple[int, ...]
    ) -> Mapping[int, tuple[str, ...] | None]:
        if self._chip_availability is None or not any(
            c.chip_windows for c in self._capabilities.values()
        ):
            return {}
        return self._chip_availability(context, league_id, entries)

    def league_capabilities(self, league_id: int) -> dict[str, object]:
        """What may be asked for this league right now, so a page enables only that.

        The capture limits the deployment's windows to the dates it can project. A
        switch is offered when the capture has the inputs it is computed from.
        """

        league = self._directory.league(league_id)
        if league is None:
            raise LeagueNotConnectedError(f"League {league_id} is not connected here.")
        context = self._context.current()
        if context is None:
            raise AdviceBackendNotReadyError("No capture context is loaded yet.")
        return self._capabilities_document(
            league_id, context, tuple(sorted(_member_entry_ids(league)))
        )

    def _capabilities_document(
        self, league_id: int, context: AdviceRequestContext, entries: tuple[int, ...]
    ) -> dict[str, object]:
        """The capabilities document for ``entries`` under ``context``, checked.

        Shared by a league's members and a public team: the strategies and windows are the
        reader's, the switches the capture's, the held chips those of the entries named.
        """

        inputs = self._switch_inputs(context)
        chips = self._held_chips(context, league_id, entries)
        windows = set(self._capture_windows(context))
        top100 = inputs.top100_counts is not None and any(
            not windows.isdisjoint(capability.top100_windows)
            for capability in self._capabilities.values()
        )
        word = (
            inputs.manager_words is not None
            and inputs.rotation_table_sha256 is not None
            and any(
                not windows.isdisjoint(capability.managers_word_windows)
                for capability in self._capabilities.values()
            )
        )
        document: dict[str, object] = {
            "contract_version": LEAGUE_CAPABILITIES_CONTRACT_VERSION,
            "league_id": int(league_id),
            "capture_snapshot_id": context.capture_snapshot_id,
            "season": context.season,
            "gameweek": context.gameweek,
            "strategies": {
                slug: {
                    "windows": [window for window in capability.windows if window in windows],
                    "requires_rival": capability.requires_rival,
                }
                for slug, capability in sorted(self._capabilities.items())
            },
            # The settings that would be accepted now: zero is always one of them.
            "top100": {"available": top100, "weights": list(TOP100_WEIGHTS) if top100 else [0]},
            "managers_word": {"available": word},
            "preferences": {"available": True},
            "chips": {
                "strategy": {
                    "version": CHIP_STRATEGY_VERSION,
                    "windows": [window for window in MEMBER_WINDOWS if window in windows],
                },
                "held_by_entry": {
                    str(entry): list(held) for entry, held in chips.items() if held is not None
                },
            },
        }
        if self.llmopt_vnext:
            document["llmopt_vnext"] = True
            document["plan_data_id"] = advice_context_identity(context)
        if self.workflow_enabled(3):
            document["llmopt_vnext_three_week"] = True
        if self.llmopt_vnext and self._preference_bundles:
            document["preference_bundles"] = {"version": BUNDLE_VERSION}
        if self.llmopt_vnext and self._verified_repairs:
            document["verified_repairs"] = True
        if inputs.football is not None:
            document["models"] = list(PREDICTION_MODELS)
            document["decision_information"] = inputs.decision_information(
                context.capture_snapshot_id
            )
        if self.llmopt_vnext and self._transfer_packages:
            document["transfer_packages"] = True
        if self.workflow_enabled(3) and self._three_week_paths:
            document["three_week_paths"] = True
        validate_league_capabilities(document)
        return document

    def _check_selection(
        self,
        *,
        strategy: str,
        window: int,
        entry_id: int,
        rival_entry_id: int | None,
        top100_weight: int,
        managers_word: bool,
        chip: str | None,
        model: str,
        preferences: DecisionPreferences,
    ) -> None:
        """Refuse a selection this deployment does not compute, before any league is read.

        The same checks serve a league's member and a public team: the strategies and
        windows are the deployment's, and so are the windows each switch may be asked at.
        """

        try:
            preferences.validate_selection(
                strategy, managers_word, chip, top100_weight=top100_weight
            )
            preferences.validate_window(window)
        except ValueError as error:
            raise UnsupportedAdviceRequestError(str(error)) from error
        if strategy in RIVAL_STRATEGIES:
            raise UnsupportedAdviceRequestError(f"Strategy {strategy!r} is no longer offered.")
        if model not in PREDICTION_MODELS:
            raise UnsupportedAdviceRequestError("Unknown prediction model.")
        if strategy not in self._strategies:
            raise UnknownStrategyError(f"Strategy {strategy!r} is not computed here.")
        try:
            validate_advice_selection(
                strategy=strategy,
                window=window,
                entry_id=entry_id,
                rival_entry_id=rival_entry_id,
                capabilities=self._capabilities,
                top100_weight=top100_weight,
                managers_word=managers_word,
                chip="wildcard" if preferences.wildcard_week is not None else chip,
            )
        except EntryError as error:
            raise UnsupportedAdviceRequestError(str(error)) from error

    def _switch_inputs_identity(
        self,
        context: AdviceRequestContext,
        *,
        top100_weight: int,
        managers_word: bool,
        chip: str | None,
        model: str,
        preferences: DecisionPreferences,
    ) -> SwitchIdentity:
        """The switches' identity under this capture's inputs, or the refusal by name.

        Refused here, before a job exists: a switch whose input this capture does not
        have can never be computed, and a queued job would only say so later.
        """

        try:
            return switch_identity(
                self._switch_inputs(context)
                if top100_weight or managers_word or model != "current"
                else AdviceSwitchInputs(),
                top100_weight=top100_weight,
                managers_word=managers_word,
                chip=chip,
                model=model,
                preferences=preferences,
            )
        except SwitchInputUnavailable as error:
            if error.switch == MODEL_SWITCH:
                raise ModelInputsUnavailableError(str(error)) from error
            if error.switch == TOP100_SWITCH:
                raise Top100InputsUnavailableError(str(error)) from error
            assert error.switch == MANAGERS_WORD_SWITCH
            raise ManagersWordUnavailableError(str(error)) from error

    def _switches_for(
        self,
        context: AdviceRequestContext,
        league_id: int,
        entry_id: int,
        *,
        top100_weight: int,
        managers_word: bool,
        chip: str | None,
        model: str,
        preferences: DecisionPreferences,
    ) -> SwitchIdentity:
        """The request's switches once the member's own facts allow them.

        A chip must be held, a kept or avoided player must be in the member's captured
        squad or the capture's roster, and each switch's input must be in this capture.
        """

        if chip is not None or preferences.wildcard_week is not None:
            held = self._held_chips(context, league_id, (entry_id,)).get(entry_id)
            # A future date may renew the chip. The solver checks the requested date
            # against the season's rights using this same captured usage history.
            if held is None or (chip is not None and chip != "auto" and chip not in held):
                raise ChipUnavailableError(
                    "CHIP_HISTORY_UNKNOWN" if held is None else "CHIP_NOT_HELD"
                )
        self._check_preference_players(context, league_id, entry_id, preferences)
        if not (
            top100_weight
            or managers_word
            or chip is not None
            or model != "current"
            or preferences.active
        ):
            return {}
        return self._switch_inputs_identity(
            context,
            top100_weight=top100_weight,
            managers_word=managers_word,
            chip=chip,
            model=model,
            preferences=preferences,
        )

    def _bundle_request(
        self,
        bundle: PreferenceBundle,
        select: Callable[[DecisionPreferences, str | None], ResolvedAdviceRequest],
        *,
        main: DecisionPreferences,
        chip: str | None,
        league_id: int,
        entry_id: int,
        strategy: str,
        window: int,
        rival_entry_id: int | None,
        top100_weight: int,
        managers_word: bool,
    ) -> ResolvedAdviceRequest:
        if (
            not self._preference_bundles
            or window not in (1, 3)
            or strategy != "saf-puan"
            or managers_word
            or top100_weight
            or not main.net_points_priority
            or main.scenario is not None
        ):
            raise UnsupportedAdviceRequestError("This preference execution is not supported.")
        base = select(main, chip)
        for selection in bundle.selections():
            preferences = selection.expand(main)
            if not _preserves_required_preferences(main, preferences, window, chip, selection.chip):
                raise UnsupportedAdviceRequestError(
                    "A preference component cannot remove required rules."
                )
            child = select(preferences, selection.chip)
            if child.context != base.context:
                raise AdviceBackendNotReadyError("Planning inputs changed during validation.")
        if bundle.program is not None:
            for rule in bundle.program.preferences:
                rule.rules.validate_window(window)
                self._check_preference_players(base.context, league_id, entry_id, rule.rules)
        switches: SwitchIdentity = {
            **base.switches,
            BUNDLE_SWITCH: {
                "version": BUNDLE_VERSION,
                "request": bundle.canonical(),
                "base_key": base.key,
            },
        }
        context = base.context
        key = advice_cache_key(
            advice_contract_version=context.advice_contract_version,
            capture_snapshot_id=context.capture_snapshot_id,
            season=context.season,
            gameweek=context.gameweek,
            league_id=league_id,
            entry_id=entry_id,
            strategy=strategy,
            window=window,
            projection_handoff_fingerprint=context.projection_handoff_fingerprint,
            repository_commit=context.repository_commit,
            configuration_fingerprint=context.configuration_fingerprint,
            rival_entry_id=rival_entry_id,
            strategy_uses_rival=self._strategies[strategy],
            switches=switches,
        )
        return ResolvedAdviceRequest(key, context, switches)

    def resolve(
        self,
        *,
        league_id: int,
        entry_id: int,
        strategy: str,
        window: int,
        rival_entry_id: int | None = None,
        top100_weight: int = 0,
        managers_word: bool = False,
        chip: str | None = None,
        model: str = "current",
        preferences: DecisionPreferences = NO_PREFERENCES,
        preference_bundle: PreferenceBundle | None = None,
    ) -> ResolvedAdviceRequest:
        """Validate one request against what this deployment knows and address it.

        The same validation and the same key serve the GET and the POST: a request the
        reader would refuse is a request the writer must refuse, or the two sides of
        the cache disagree about what exists.
        """

        if preference_bundle is not None:
            return self._bundle_request(
                preference_bundle,
                lambda selected, selected_chip: self.resolve(
                    league_id=league_id,
                    entry_id=entry_id,
                    strategy=strategy,
                    window=window,
                    rival_entry_id=rival_entry_id,
                    top100_weight=top100_weight,
                    managers_word=managers_word,
                    chip=selected_chip,
                    model=model,
                    preferences=selected,
                ),
                main=preferences,
                chip=chip,
                league_id=league_id,
                entry_id=entry_id,
                strategy=strategy,
                window=window,
                rival_entry_id=rival_entry_id,
                top100_weight=top100_weight,
                managers_word=managers_word,
            )
        self._check_selection(
            strategy=strategy,
            window=window,
            entry_id=entry_id,
            rival_entry_id=rival_entry_id,
            top100_weight=top100_weight,
            managers_word=managers_word,
            chip=chip,
            model=model,
            preferences=preferences,
        )
        payload = self._directory.league(league_id)
        if payload is None:
            raise LeagueNotConnectedError(f"League {league_id} is not connected here.")
        members = _member_entry_ids(payload)
        if int(entry_id) not in members:
            raise UnknownEntryError(f"Entry {entry_id} is not in league {league_id}.")
        if rival_entry_id is not None and int(rival_entry_id) not in members:
            raise UnknownEntryError(f"Rival {rival_entry_id} is not in league {league_id}.")
        context = self._context.current()
        if context is None:
            raise AdviceBackendNotReadyError("No capture context is loaded yet.")
        if not league_tree_matches(payload, context):
            # Readiness, like the missing context: the members just checked are another
            # week's, and an answer computed for this capture would be filed beside a
            # league page that is not about it. Both weeks are named so the operator
            # knows which of the two publications is behind.
            raise AdviceBackendNotReadyError(
                f"The published league tree is for {_tree_week(payload)}, and the current "
                f"capture is for {context.season} gameweek {context.gameweek}; advice "
                "waits until the two are for the same week."
            )
        self._check_capture_window(context, window)
        switches = self._switches_for(
            context,
            league_id,
            entry_id,
            top100_weight=top100_weight,
            managers_word=managers_word,
            chip=chip,
            model=model,
            preferences=preferences,
        )
        context = self.request_context(context, window)
        key = advice_cache_key(
            advice_contract_version=context.advice_contract_version,
            capture_snapshot_id=context.capture_snapshot_id,
            season=context.season,
            gameweek=context.gameweek,
            league_id=int(league_id),
            entry_id=int(entry_id),
            strategy=strategy,
            window=int(window),
            projection_handoff_fingerprint=context.projection_handoff_fingerprint,
            repository_commit=context.repository_commit,
            configuration_fingerprint=context.configuration_fingerprint,
            rival_entry_id=rival_entry_id,
            strategy_uses_rival=self._strategies[strategy],
            switches=switches,
        )
        return ResolvedAdviceRequest(key=key, context=context, switches=switches)

    def resolve_key(
        self,
        *,
        league_id: int,
        entry_id: int,
        strategy: str,
        window: int,
        rival_entry_id: int | None = None,
        top100_weight: int = 0,
        managers_word: bool = False,
        chip: str | None = None,
        model: str = "current",
        preferences: DecisionPreferences = NO_PREFERENCES,
        preference_bundle: PreferenceBundle | None = None,
    ) -> tuple[str, AdviceRequestContext]:
        """``resolve`` for a caller that needs only the address and its context."""

        resolved = self.resolve(
            league_id=league_id,
            entry_id=entry_id,
            strategy=strategy,
            window=window,
            rival_entry_id=rival_entry_id,
            top100_weight=top100_weight,
            managers_word=managers_word,
            chip=chip,
            model=model,
            preferences=preferences,
            preference_bundle=preference_bundle,
        )
        return resolved.key, resolved.context

    def strategy_uses_rival(self, strategy: str) -> bool:
        """Whether a rival is part of this strategy's identity, or dropped before hashing.

        The same fact ``advice_cache_key`` applies, exposed so a caller that has to record
        a request *beside* the key normalizes it the same way. Two requests that reach one
        key must describe one question.
        """

        if strategy not in self._strategies:
            raise UnknownStrategyError(f"Strategy {strategy!r} is not computed here.")
        return self._strategies[strategy]

    def cached(self, key: str, *, repair_witness: bool = False) -> bytes | None:
        """GET and POST share the same validation of exact cached bytes."""

        cached = (
            self._cache.repair_witness(key)
            if repair_witness and isinstance(self._cache, PlanAdviceCache)
            else self._cache.get(key)
        )
        if cached is not None:
            validate_advice_document(cached)
        return cached

    def read_advice(
        self,
        *,
        league_id: int,
        entry_id: int,
        strategy: str,
        window: int,
        rival_entry_id: int | None = None,
        top100_weight: int = 0,
        managers_word: bool = False,
        chip: str | None = None,
        model: str = "current",
        preferences: DecisionPreferences = NO_PREFERENCES,
        preference_bundle: PreferenceBundle | None = None,
    ) -> bytes:
        """The cached answer under the complete key, or a typed refusal."""

        key, _context = self.resolve_key(
            league_id=league_id,
            entry_id=entry_id,
            strategy=strategy,
            window=window,
            rival_entry_id=rival_entry_id,
            top100_weight=top100_weight,
            managers_word=managers_word,
            chip=chip,
            model=model,
            preferences=preferences,
            preference_bundle=preference_bundle,
        )
        cached = self.cached(key)
        if cached is None:
            raise AdviceNotComputedError(
                f"No advice computed for entry {entry_id} under {strategy}/{window}."
            )
        # The route serves these bytes verbatim under a versioned claim, so bytes that
        # do not carry the version are an internal error, never a published document.
        return cached

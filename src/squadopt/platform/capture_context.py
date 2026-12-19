"""The backend's view of one capture: everything an advice computation needs.

The API and the worker both answer questions *about a capture*: which players exist,
what they cost, what the season's rules are, what each member holds. Building those four
collaborators together rather than per request is not an optimization — ``advise_entry``
refuses a rules object, a projection or a squad that came from a different capture than
its inputs, so they are either built from one capture or they cannot be built correctly
at all.

One translation lives here and it is load-bearing: the FPL entry endpoints name a player
by **element** id, which is a per-season number, while the projection, the prices and the
ledger name them by **code**, the identifier that survives a transfer window. Handing
element ids to a consumer that means codes does not fail loudly; it silently finds none
of the squad, which is exactly how this surfaced when the league site first rendered
(fifteen members, "no current price", zero rendered). ``scripts/build_league_site.py``
owned this class privately; application.capture_entries now owns the offline adapter.

Serving advice needs a **projection handoff**. The opening gameweek's archive-panel route
exists in the decision path and is deliberately not offered here: a backend that answered
from an archive nobody fingerprinted would put an unidentifiable projection into the cache
key. No handoff for the capture means no context, and no context means the backend reports
itself unready rather than answering from whatever it can find.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from squadopt.application.advice import HorizonBuilder, member_horizon_builder
from squadopt.application.capture_entries import CapturePicksProvider
from squadopt.application.chip_forecast_publication import ForecastSource, forecast_source
from squadopt.application.manager_words import ManagerWords
from squadopt.application.player_names import GameName, game_names
from squadopt.application.top100_weight import Top100Counts
from squadopt.data.payloads.fpl_live import BOOTSTRAP_PAYLOAD
from squadopt.live import (
    Projection,
    RecommendationInputs,
    SeasonRules,
    project,
    read_season_rules,
)
from squadopt.platform.advice_read import AdviceRequestContext
from squadopt.platform.advice_switches import AdviceSwitchInputs
from squadopt.platform.backend.capture_identity import CaptureIdentity as CaptureIdentity
from squadopt.platform.backend.capture_identity import (
    handoff_fingerprint_for as handoff_fingerprint_for,
)
from squadopt.platform.backend.capture_identity import latest_snapshot_id as latest_snapshot_id
from squadopt.platform.backend.capture_identity import (
    load_capture_identity as load_capture_identity,
)

__all__ = [
    "AdviceCaptureContext",
    "CaptureIdentity",
    "handoff_fingerprint_for",
    "latest_snapshot_id",
    "load_capture_context",
    "load_capture_identity",
]


@dataclass(frozen=True, slots=True)
class AdviceCaptureContext:
    """One capture, read once, as the collaborators ``advise_entry`` requires: the four
    every request needs, and the horizon builder a multi-week window needs.

    ``switches`` holds what the member menu's switches are computed from for this capture
    (the Top 100 counts, the manager's words). Both are optional, and both are absent
    unless the deployment names an artifact root: a backend configured as it always was
    answers exactly what it always did. They are not read here. The context provider
    fills them in, and reads them again when an export lands, because they can change
    within one capture while the projection cannot.
    """

    context: AdviceRequestContext
    inputs: RecommendationInputs
    projection: Projection
    rules: SeasonRules
    provider: CapturePicksProvider
    horizon_builder: HorizonBuilder
    switches: AdviceSwitchInputs = field(default_factory=AdviceSwitchInputs)
    chip_forecast_source: ForecastSource | None = None
    transfer_packages: bool = False
    package_gate: bool = False
    short_names: Mapping[int, GameName] = field(default_factory=dict)
    """The game's own name for each rostered player (``player_names.game_names``): the
    worker sets every answer's ``short_name`` to it, as the publication does, so a plan the
    service computes names Ezri Konsa Ngoyo "Konsa" and not the last word of his name."""

    @property
    def top100_counts(self) -> Top100Counts | None:
        return self.switches.top100_counts

    @property
    def manager_words(self) -> ManagerWords | None:
        return self.switches.manager_words


def load_capture_context(identity: CaptureIdentity) -> AdviceCaptureContext:
    """Project the capture, completing the four collaborators ``advise_entry`` needs.

    Separated from the identity because this is the expensive half and only the worker
    runs it; separated *from* rather than duplicated so the api and the worker cannot
    disagree about which capture an answer belongs to. The one exception is a deployment
    that configures an artifact root: there the api projects too, once per context and
    only when a request first asks about a switch, because the Top 100 gate is the
    handoff's own and needs the projected table.
    """

    inputs = identity.inputs
    # ``project`` refuses a handoff taken from another capture, so this is the second
    # place the capture and its projection are proved to be one question's two halves.
    projection = project(inputs, in_season=identity.handoff)
    rules = read_season_rules(identity.snapshot, season=inputs.season)
    return AdviceCaptureContext(
        context=identity.context,
        inputs=inputs,
        projection=projection,
        rules=rules,
        provider=CapturePicksProvider(identity.snapshot, inputs.snapshot_id),
        chip_forecast_source=forecast_source(identity.snapshot),
        # The same capture and handoff, as the multi-week windows read them; built once
        # per window for the life of this context and shared by every request.
        horizon_builder=member_horizon_builder(
            identity.snapshot, season=inputs.season, in_season=identity.handoff
        ),
        short_names=_game_names(identity, inputs),
    )


def _game_names(identity: CaptureIdentity, inputs: RecommendationInputs) -> Mapping[int, GameName]:
    """The capture's names for its roster, or none where the capture holds no bootstrap."""

    bootstrap = identity.snapshot.payloads.get(BOOTSTRAP_PAYLOAD)
    return {} if bootstrap is None else game_names(bootstrap, inputs.players)

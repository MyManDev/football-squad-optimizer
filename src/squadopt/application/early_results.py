"""A member's gameweek scored from the lineup they named, before the game's own check.

A week is over twice. Its fixtures finish first, each with its bonus in. The game's event
flags (``finished`` and ``data_checked``) turn true many hours later, after the game's own
check. The published points, league table and history move to a week once its matches are
over and do not wait for the check. A figure published in between can change by a few
points when the check lands, and the next publication carries the checked one.

Until the game finalises a week it has not applied its automatic substitutions or handed
the armband to a vice-captain, so a member's own history row is short for anyone whose
starter did not play. The week is therefore scored here from the lineup the member named
and the week's live outcomes with the official rules: substitutions in bench order into a
legal formation, captain or vice-captain, and the chip's multipliers. It is the scorer the
recorded advice and the season ledger use. Once the game has checked the week, every
reader goes back to the member's history, which is then final.

This module reads no capture and writes nothing. ``capture_entries`` reads the lineup and
the season ledger still settles on the check.
"""

from collections.abc import Sequence
from typing import Final, Protocol

import pandas as pd

from squadopt.data.errors import DataError
from squadopt.evaluation.models import EvaluationValidationError, FrozenSquadDecision
from squadopt.evaluation.scoring import score_frozen_squad_decision

#: The chips a lineup can name. A name outside these is a rule this scorer does not know,
#: so the week is left for the game's own figure.
KNOWN_CHIPS: Final = (None, "wildcard", "freehit", "bboost", "3xc")

#: The size of the named eleven; the rest of the fifteen is the bench in substitution order.
_STARTERS: Final = 11

#: What a failed early score raises. Each one leaves the week for the game's check and is
#: never a reason to stop a publication.
EARLY_SCORE_ERRORS: Final = (
    DataError,
    EvaluationValidationError,
    ValueError,
    TypeError,
    KeyError,
)


class NamedLineup(Protocol):
    """The lineup a member named for one gameweek, by persistent player code."""

    @property
    def squad(self) -> Sequence[int]:
        """The fifteen in the game's order: the eleven, then the bench as it substitutes."""

    @property
    def positions(self) -> Sequence[str]:
        """Each of the fifteen's position, in the same order."""

    @property
    def captain(self) -> int: ...

    @property
    def vice_captain(self) -> int: ...

    @property
    def chip(self) -> str | None: ...


def official_week_points(lineup: NamedLineup, outcomes: pd.DataFrame) -> int:
    """The week's gross points for a named lineup under the official rules.

    ``outcomes`` is the week's per-player outcome keyed on the persistent code, with
    ``minutes`` and ``total_points``. A bench boost counts all fifteen and a triple captain
    counts the armband once more. The transfer cost is not taken off: this is the gross
    figure a member's history row calls ``points``.
    """

    if lineup.chip not in KNOWN_CHIPS:
        raise DataError(f"The lineup names an unknown chip {lineup.chip!r}.")
    squad = tuple(int(player) for player in lineup.squad)
    frame = pd.DataFrame({"player_id": list(squad), "position": list(lineup.positions)})
    scored = score_frozen_squad_decision(
        FrozenSquadDecision(
            frame,
            squad[:_STARTERS],
            squad[_STARTERS:],
            int(lineup.captain),
            int(lineup.vice_captain),
        ),
        outcomes,
    )
    gross = scored.total_points
    if lineup.chip == "3xc":
        gross += scored.captain_bonus_points
    elif lineup.chip == "bboost":
        realized = outcomes.set_index("player_id")["total_points"]
        gross = float(sum(float(realized.loc[player]) for player in squad))
        gross += scored.captain_bonus_points
    if gross != int(gross):
        raise DataError(f"The week scores {gross!r}, which is not a whole number of points.")
    return int(gross)

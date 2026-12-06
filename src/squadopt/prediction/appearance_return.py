"""Give a club's fit players the appearances its flagged players will not make.

The component model states a chance of appearing from recent minutes, points and price.
It never sees who is injured, suspended or gone, so its chance for a player is an average
over fit and unfit players with the same recent record. The captured availability rule
then removes the unfit ones: a flagged player's chance and points are scaled down, which
is right about them. Nothing was returned to the others. The fit players kept a chance
that had been averaged down by the very players the rule had just removed, and the club's
expected number of players on the pitch fell with every flag.

Measured on gameweeks 6 to 13 of 2026-27 (``docs/research/forecast_level_repair.md``):
the players the rule left alone were stated 2,058 appearances and made 2,374, and their
points ran 6 percent under without the defensive contribution award on either side. Before
the rule the same model was level on those weeks, and it is level on its training seasons.

So the mass the rule removes from a club is returned inside that club. A match is still
played by the same number of people when one of them is injured: the minutes go to a club
mate. Goalkeepers and outfield players are two groups, because a reserve keeper takes a
keeper's place and nobody else does. Within a group every fit player's chance moves by one
shared step on the log-odds scale, the smallest change to the stated chances that restores
the group's total. A step on that scale moves a chance of one half the most and a chance
near zero or one the least, which is where the missing appearances were measured: players
with partial recent minutes, not the established starters and not the players who never
play.

Points move with the chance. A producer that composes ``expected_points`` as the chance
times the points of an appearance keeps that identity through this step, as it does
through the availability rule itself.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

import numpy as np
import pandas as pd

from squadopt.prediction.config import PredictionConfigurationError

APPEARANCE_RETURN_CONTRACT_VERSION: Final = "club_appearance_return_v1"
GOALKEEPER: Final = "GK"

_REQUIRED: Final = ("player_id", "team_id", "position", "expected_points")
_CHANCE: Final = "appearance_probability"
# Sixty halvings of a bracket forty log-odds wide leave it narrower than one unit in the
# last place of a double, so the step is the same number on every machine.
_BRACKET: Final = 40.0
_HALVINGS: Final = 60


@dataclass(frozen=True, slots=True)
class AppearanceReturn:
    """A decided projection after the removed appearances were returned.

    ``raised`` maps each player whose chance moved to the factor it moved by, so a reader
    can tell a forecast the model made from one this step lifted.
    """

    table: pd.DataFrame
    raised: Mapping[int, float]
    diagnostics: Mapping[str, object]


def _shared_step(chances: np.ndarray, target: float) -> np.ndarray:
    """Move every chance by one log-odds step so that they sum to ``target``."""

    logits = np.log(chances) - np.log1p(-chances)
    low, high = 0.0, _BRACKET
    for _ in range(_HALVINGS):
        middle = (low + high) / 2.0
        if float((1.0 / (1.0 + np.exp(-(logits + middle)))).sum()) < target:
            low = middle
        else:
            high = middle
    return np.asarray(1.0 / (1.0 + np.exp(-(logits + high))), dtype="float64")


def return_removed_appearances(
    stated: pd.DataFrame,
    decided: pd.DataFrame,
    multiplier: pd.Series,
) -> AppearanceReturn:
    """Return what the availability rule removed to the same club's fit players.

    ``stated`` is the projection before the rule and ``decided`` the same rows after it,
    in the same order; ``multiplier`` is what the rule applied to each row. A row whose
    producer stated no chance is left exactly as it is and gives nothing back: nobody
    modelled that player's appearance, so there is no stated mass to move. A group whose
    fit players cannot hold everything that was removed keeps what it can and the rest is
    reported, never spread to another club.

    Returns an independent copy; the inputs are never modified.
    """

    for label, frame in (("Stated projection", stated), ("Decided projection", decided)):
        if not isinstance(frame, pd.DataFrame):
            raise PredictionConfigurationError(f"{label} must be a pandas DataFrame.")
        missing = [column for column in (*_REQUIRED, _CHANCE) if column not in frame.columns]
        if missing:
            raise PredictionConfigurationError(f"{label} is missing columns {missing!r}.")
    if len(stated) != len(decided) or len(multiplier) != len(decided):
        raise PredictionConfigurationError(
            "The stated projection, the decided projection and the multiplier must "
            "describe the same rows."
        )
    if stated["player_id"].tolist() != decided["player_id"].tolist():
        raise PredictionConfigurationError(
            "The stated and decided projections must list the same players in one order."
        )

    table = decided.copy(deep=True)
    before = pd.to_numeric(stated[_CHANCE], errors="coerce").to_numpy(dtype="float64")
    after = pd.to_numeric(decided[_CHANCE], errors="coerce").to_numpy(dtype="float64")
    points = pd.to_numeric(decided["expected_points"], errors="coerce").to_numpy(dtype="float64")
    scale = multiplier.to_numpy(dtype="float64")
    modelled = np.isfinite(before)
    if bool(((before[modelled] < 0.0) | (before[modelled] > 1.0)).any()):
        raise PredictionConfigurationError("A stated appearance chance is outside [0, 1].")

    keeper = decided["position"].astype("string").eq(GOALKEEPER).to_numpy()
    # A club is whatever the roster calls it, a name in a capture and a number elsewhere.
    clubs = decided["team_id"].astype("string").to_numpy(dtype="object")
    flagged = modelled & (scale < 1.0)
    fit = modelled & (scale >= 1.0) & (before > 0.0) & (before < 1.0)

    new_chance = after.copy()
    new_points = points.copy()
    removed_total = 0.0
    returned_total = 0.0
    groups_raised = 0
    raised: dict[int, float] = {}
    codes = [int(value) for value in decided["player_id"].tolist()]
    for club in sorted({str(value) for value in clubs.tolist()}):
        for is_keeper in (True, False):
            group = (clubs == club) & (keeper == is_keeper)
            removed = float((before[group & flagged] * (1.0 - scale[group & flagged])).sum())
            removed_total += removed
            rows = np.flatnonzero(group & fit)
            if removed <= 0.0 or rows.size == 0:
                continue
            chances = before[rows]
            room = float((1.0 - chances).sum())
            # Whatever the fit players can hold at most is everyone at a certain start.
            # A shared step reaches that only in the limit, so a group asked for all of
            # its room is given the bracket's end and not an endless search.
            target = float(chances.sum()) + min(removed, room)
            lifted = _shared_step(chances, target)
            returned_total += float((lifted - chances).sum())
            groups_raised += 1
            factor = lifted / chances
            new_chance[rows] = lifted
            new_points[rows] = points[rows] * factor
            for row, value in zip(rows.tolist(), factor.tolist(), strict=True):
                raised[codes[row]] = float(value)

    table[_CHANCE] = new_chance
    table["expected_points"] = new_points
    largest = max(raised.values(), default=1.0)
    return AppearanceReturn(
        table=table,
        raised=MappingProxyType(raised),
        diagnostics=MappingProxyType(
            {
                "appearance_return_contract_version": APPEARANCE_RETURN_CONTRACT_VERSION,
                "appearance_return_removed": removed_total,
                "appearance_return_returned": returned_total,
                "appearance_return_groups": groups_raised,
                "appearance_return_players": len(raised),
                "appearance_return_largest_factor": float(largest),
            }
        ),
    )

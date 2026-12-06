"""Inputs for one inherited-squad decision. Settlement stays outside the market."""

from dataclasses import dataclass

import pandas as pd

from squadopt.evaluation.models import FrozenSquadDecision


@dataclass(frozen=True)
class InheritedFold:
    season: str
    gameweek: int
    market: pd.DataFrame
    outcomes: pd.DataFrame
    opening: FrozenSquadDecision
    opening_score: int

"""A club's attack and defence, estimated from the goals its matches ended with.

The model is Dixon and Coles's. Home goals are Poisson with rate ``exp(home + attack_home -
defence_away)``, away goals with ``exp(attack_away - defence_home)``, and a correction lifts
the dependence between the four low scorelines that an independent Poisson pair gets wrong.
Matches are weighted by an exponential decay in days, and a ridge penalty pulls every club
toward its prior mean, which makes the fit identifiable and keeps a club with three matches
played from being rated on three matches.

A fit reads only matches that kicked off before ``as_of``, so a rating for a decision never
knows a result from after it. ``experiments/team_rating.py`` judged the rating on goals,
clean sheets and players, and ``docs/research/chip_week_choice.md`` judged what the served
chip calendar takes from it. The module reads no file: the caller hands the matches in.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from squadopt.prediction.config import PredictionConfigurationError, PredictionError

#: Scorelines beyond this are negligible and truncating them keeps the joint distribution
#: a fixed-size matrix rather than an open sum.
MAXIMUM_GOALS: Final = 10


@dataclass(frozen=True, slots=True)
class DixonColesConfig:
    """How the rating is fitted: how fast the past fades, and how hard it is shrunk."""

    half_life_days: float = 180.0
    ridge: float = 2.0
    """Penalty pulling every club's parameters toward its prior mean.

    It does two jobs. It makes the fit identifiable without a hard sum-to-zero constraint,
    and it keeps a club with three matches played from being rated on three matches."""
    rho_grid: tuple[float, ...] = tuple(float(value) for value in np.linspace(-0.25, 0.15, 41))
    maximum_iterations: int = 400

    def __post_init__(self) -> None:
        if self.half_life_days <= 0.0:
            raise PredictionConfigurationError("half_life_days must be positive.")
        if self.ridge < 0.0:
            raise PredictionConfigurationError("ridge must not be negative.")
        if not self.rho_grid:
            raise PredictionConfigurationError("rho_grid must hold at least one value.")

    @property
    def decay_per_day(self) -> float:
        return math.log(2.0) / self.half_life_days


@dataclass(frozen=True, slots=True)
class TeamRating:
    """One fitted rating: what each club does to goals, and when it was fitted."""

    as_of: pd.Timestamp
    attack: Mapping[int, float]
    defence: Mapping[int, float]
    home_advantage: float
    rho: float
    matches_used: int
    promoted_attack_prior: float
    promoted_defence_prior: float

    def attack_of(self, club: int) -> float:
        """A club's attacking rating, falling back to the promoted prior when unseen."""

        return float(self.attack.get(int(club), self.promoted_attack_prior))

    def defence_of(self, club: int) -> float:
        """A club's defensive rating; higher keeps more out."""

        return float(self.defence.get(int(club), self.promoted_defence_prior))

    def expected_goals(self, home_club: int, away_club: int) -> tuple[float, float]:
        """The two Poisson rates for one fixture, home side first."""

        home = math.exp(
            self.home_advantage + self.attack_of(home_club) - self.defence_of(away_club)
        )
        away = math.exp(self.attack_of(away_club) - self.defence_of(home_club))
        return home, away

    def score_matrix(self, home_club: int, away_club: int) -> np.ndarray:
        """The joint distribution over scorelines, with the Dixon-Coles correction applied."""

        home_rate, away_rate = self.expected_goals(home_club, away_club)
        goals = np.arange(MAXIMUM_GOALS + 1)
        home_marginal = _poisson_pmf(goals, home_rate)
        away_marginal = _poisson_pmf(goals, away_rate)
        matrix = np.outer(home_marginal, away_marginal)
        matrix[0, 0] *= 1.0 - home_rate * away_rate * self.rho
        matrix[0, 1] *= 1.0 + home_rate * self.rho
        matrix[1, 0] *= 1.0 + away_rate * self.rho
        matrix[1, 1] *= 1.0 - self.rho
        total = float(matrix.sum())
        if total <= 0.0:
            raise PredictionError("The scoreline distribution has no mass.")
        return matrix / total

    def clean_sheet_probability(self, club: int, opponent: int, *, is_home: bool) -> float:
        """The chance ``club`` concedes nothing, under the fitted joint distribution."""

        home_club, away_club = (club, opponent) if is_home else (opponent, club)
        matrix = self.score_matrix(home_club, away_club)
        # A clean sheet for the home side means the away column is zero, and the reverse.
        return float(matrix[:, 0].sum()) if is_home else float(matrix[0, :].sum())


def _poisson_pmf(goals: np.ndarray, rate: float) -> np.ndarray:
    logs = (
        goals * math.log(max(rate, 1e-12))
        - rate
        - np.array([math.lgamma(int(value) + 1) for value in goals])
    )
    return np.asarray(np.exp(logs), dtype="float64")


def _observations(matches: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Split each match into the two scoring observations a log-linear fit needs."""

    scorer = np.concatenate(
        [matches["home_club"].to_numpy(dtype="int64"), matches["away_club"].to_numpy(dtype="int64")]
    )
    conceder = np.concatenate(
        [matches["away_club"].to_numpy(dtype="int64"), matches["home_club"].to_numpy(dtype="int64")]
    )
    goals = np.concatenate(
        [
            matches["home_goals"].to_numpy(dtype="float64"),
            matches["away_goals"].to_numpy(dtype="float64"),
        ]
    )
    at_home = np.concatenate([np.ones(len(matches)), np.zeros(len(matches))])
    return scorer, conceder, goals, at_home


def fit_dixon_coles(
    matches: pd.DataFrame,
    *,
    as_of: pd.Timestamp,
    config: DixonColesConfig | None = None,
    promoted_prior: tuple[float, float] = (0.0, 0.0),
    newly_promoted: Sequence[int] = (),
) -> TeamRating:
    """Fit attack, defence, home advantage and the low-score correction on past matches only.

    ``newly_promoted`` names the clubs whose ridge penalty pulls toward the promoted prior
    rather than toward the league average. A club three matches into its first top-flight
    season is shrunk toward what promoted clubs look like, which is the honest place to
    start; every other club is shrunk toward the middle.
    """

    settings = DixonColesConfig() if config is None else config
    history = matches.loc[matches["kickoff"] < as_of]
    if history.empty:
        raise PredictionError(f"No match kicked off before {as_of!s}.")
    clubs = sorted(
        {int(value) for value in history["home_club"]}
        | {int(value) for value in history["away_club"]}
    )
    index = {club: position for position, club in enumerate(clubs)}
    count = len(clubs)
    scorer, conceder, goals, at_home = _observations(history)
    scorer_index = np.array([index[int(value)] for value in scorer], dtype="int64")
    conceder_index = np.array([index[int(value)] for value in conceder], dtype="int64")
    age_days = (
        as_of - pd.concat([history["kickoff"], history["kickoff"]], ignore_index=True)
    ).dt.total_seconds().to_numpy(dtype="float64") / 86400.0
    weights = np.exp(-settings.decay_per_day * np.clip(age_days, 0.0, None))
    prior_attack = np.zeros(count, dtype="float64")
    prior_defence = np.zeros(count, dtype="float64")
    for club in newly_promoted:
        position = index.get(int(club))
        if position is not None:
            prior_attack[position] = promoted_prior[0]
            prior_defence[position] = promoted_prior[1]

    def negative_log_likelihood(theta: np.ndarray) -> tuple[float, np.ndarray]:
        attack = theta[:count]
        defence = theta[count : 2 * count]
        home = float(theta[-1])
        eta = attack[scorer_index] - defence[conceder_index] + home * at_home
        rate = np.exp(np.clip(eta, -20.0, 20.0))
        value = float(np.sum(weights * (rate - goals * eta)))
        attack_gap = attack - prior_attack
        defence_gap = defence - prior_defence
        value += settings.ridge * float(np.sum(attack_gap**2) + np.sum(defence_gap**2))
        residual = weights * (rate - goals)
        gradient = np.zeros_like(theta)
        gradient[:count] = np.bincount(scorer_index, weights=residual, minlength=count)
        gradient[count : 2 * count] = -np.bincount(
            conceder_index, weights=residual, minlength=count
        )
        gradient[:count] += 2.0 * settings.ridge * attack_gap
        gradient[count : 2 * count] += 2.0 * settings.ridge * defence_gap
        gradient[-1] = float(np.sum(residual * at_home))
        return value, gradient

    start = np.zeros(2 * count + 1, dtype="float64")
    start[-1] = 0.25
    solution = minimize(
        negative_log_likelihood,
        start,
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": settings.maximum_iterations},
    )
    theta = np.asarray(solution.x, dtype="float64")
    attack = {club: float(theta[index[club]]) for club in clubs}
    defence = {club: float(theta[count + index[club]]) for club in clubs}
    home_advantage = float(theta[-1])
    rho = _fit_rho(history, attack, defence, home_advantage, weights[: len(history)], settings)
    return TeamRating(
        as_of=as_of,
        attack=attack,
        defence=defence,
        home_advantage=home_advantage,
        rho=rho,
        matches_used=len(history),
        promoted_attack_prior=float(promoted_prior[0]),
        promoted_defence_prior=float(promoted_prior[1]),
    )


def _fit_rho(
    history: pd.DataFrame,
    attack: Mapping[int, float],
    defence: Mapping[int, float],
    home_advantage: float,
    weights: np.ndarray,
    config: DixonColesConfig,
) -> float:
    """Choose the low-score correction by weighted likelihood, holding the rates fixed.

    Separating this from the main fit costs a little statistical efficiency and buys an
    exact gradient for the part with hundreds of parameters, which is the part that has to
    be refitted at every judged gameweek.
    """

    home_rate = np.exp(
        np.array(
            [
                home_advantage + attack[int(h)] - defence[int(a)]
                for h, a in zip(history["home_club"], history["away_club"], strict=True)
            ]
        )
    )
    away_rate = np.exp(
        np.array(
            [
                attack[int(a)] - defence[int(h)]
                for h, a in zip(history["home_club"], history["away_club"], strict=True)
            ]
        )
    )
    home_goals = history["home_goals"].to_numpy(dtype="int64")
    away_goals = history["away_goals"].to_numpy(dtype="int64")
    best_rho = 0.0
    best_value = -math.inf
    for rho in config.rho_grid:
        tau = _tau(home_goals, away_goals, home_rate, away_rate, rho)
        if np.any(tau <= 0.0):
            continue
        value = float(np.sum(weights * np.log(tau)))
        if value > best_value:
            best_value = value
            best_rho = float(rho)
    return best_rho


def _tau(
    home_goals: np.ndarray,
    away_goals: np.ndarray,
    home_rate: np.ndarray,
    away_rate: np.ndarray,
    rho: float,
) -> np.ndarray:
    """The Dixon-Coles correction, one factor per match."""

    tau = np.ones_like(home_rate, dtype="float64")
    zero_zero = (home_goals == 0) & (away_goals == 0)
    zero_one = (home_goals == 0) & (away_goals == 1)
    one_zero = (home_goals == 1) & (away_goals == 0)
    one_one = (home_goals == 1) & (away_goals == 1)
    tau[zero_zero] = 1.0 - home_rate[zero_zero] * away_rate[zero_zero] * rho
    tau[zero_one] = 1.0 + home_rate[zero_one] * rho
    tau[one_zero] = 1.0 + away_rate[one_zero] * rho
    tau[one_one] = 1.0 - rho
    return tau

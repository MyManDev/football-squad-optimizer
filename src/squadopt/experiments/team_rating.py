"""A team rating estimated from goals, and whether it beats the rating the platform ships.

The schedule signal study found that scaling a projection by the platform's published
difficulty rating improves error slightly and loses points at the decision level. That
rating is an opaque integer from one to five, fixed for a season and never explained. This
module builds the alternative on its own terms — a Dixon-Coles attack and defence rating
fitted to goals actually scored — and judges it on what a rating is *for* before anything
is allowed to consume it:

1. **Goals.** Out-of-sample log-likelihood of the scorelines it did not see, against a
   constant-rate baseline that knows only the league's home and away averages.
2. **Clean sheets.** The Brier score of the clean-sheet probabilities it implies, against a
   logistic fitted on the published difficulty rating — the defensive half of a fantasy
   squad is paid in clean sheets, so this is the calibration that matters most.
3. **Players.** Whether the rating orders player outcomes at least as well as the published
   one does: an opponent's defence against attackers' points, an implied clean-sheet
   probability against goalkeepers' and defenders' points.

The model is the standard one. Home goals are Poisson with rate ``exp(home + attack_home -
defence_away)``, away goals with ``exp(attack_away - defence_home)``, and the Dixon-Coles
tau correction lifts the dependence between the four low scorelines that an independent
Poisson pair gets wrong. Matches are weighted by an exponential decay in days, which is
also what carries a club's rating across a season boundary — a club starts a season where
last season left it, pulled toward the league mean by the weight its old matches have lost.

A promoted club has no top-flight matches at all, so it cannot be fitted. It is given the
average rating that promoted clubs earned in earlier seasons, each of those seasons fitted
on its own matches so a club promoted three years ago does not contribute its later,
established form. That prior is the mean the club's ridge penalty pulls toward, so it also
governs how a promoted club is rated three matches into a season. It is measured, not
assumed.

Fitting is refit at every judged gameweek on matches that kicked off before it, which is
the only timing that makes the evaluation honest. The locked holdout season is refused.

The fit itself is ``squadopt.prediction.team_rating``: the weekly publication reads a rating
too, and the product does not import the laboratory.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

from squadopt.data.sources.vaastav import build_fixture_panel, build_panel, load_team_codes
from squadopt.evaluation.promotion import (
    ExperimentConfigurationError,
    ExperimentExecutionError,
)
from squadopt.prediction.team_rating import (
    MAXIMUM_GOALS,
    DixonColesConfig,
    TeamRating,
    fit_dixon_coles,
)

TEAM_RATING_STUDY_CONTRACT_VERSION: Final = "team_rating_study_v1"
LOCKED_HOLDOUT_SEASON: Final = "2025-26"
ATTACKING_POSITIONS: Final = ("MID", "FWD")
DEFENSIVE_POSITIONS: Final = ("GK", "DEF")


# --- matches ------------------------------------------------------------------


def load_match_results(archive_root: Path | str, seasons: Sequence[str]) -> pd.DataFrame:
    """Every completed fixture with its scoreline, keyed by persistent club codes.

    The fixture panel the rest of the repository uses deliberately carries no goals — it
    describes who plays whom and when. Goals live only in the archive's own fixture file, so
    they are read here, in the study that needs them, rather than widened into a contract
    nothing else consumes.
    """

    root = Path(archive_root)
    if LOCKED_HOLDOUT_SEASON in set(seasons):
        raise ExperimentConfigurationError(
            f"{LOCKED_HOLDOUT_SEASON} is the locked holdout and may not be read."
        )
    pieces: list[pd.DataFrame] = []
    for season in seasons:
        path = root / "data" / season / "fixtures.csv"
        if not path.is_file():
            raise ExperimentExecutionError(f"{season}: no fixtures file at {path}.")
        table = pd.read_csv(path)
        required = ("event", "team_h", "team_a", "team_h_score", "team_a_score", "kickoff_time")
        missing = [column for column in required if column not in table.columns]
        if missing:
            raise ExperimentExecutionError(f"{season}: fixtures.csv lacks {missing!r}.")
        codes = load_team_codes(root, season).set_index("id")["code"]
        block = table.loc[
            table["event"].notna() & table["team_h_score"].notna() & table["team_a_score"].notna()
        ].copy()
        if block.empty:
            raise ExperimentExecutionError(f"{season}: no completed fixture carries a score.")
        block["season"] = season
        block["gameweek"] = block["event"].astype("int64")
        block["home_club"] = [int(codes.loc[int(value)]) for value in block["team_h"]]
        block["away_club"] = [int(codes.loc[int(value)]) for value in block["team_a"]]
        block["home_goals"] = block["team_h_score"].astype("int64")
        block["away_goals"] = block["team_a_score"].astype("int64")
        block["kickoff"] = pd.to_datetime(block["kickoff_time"], utc=True, format="mixed")
        for column, name in (
            ("team_h_difficulty", "home_difficulty"),
            ("team_a_difficulty", "away_difficulty"),
        ):
            # Some archive seasons omit the published rating entirely; a column of missing
            # values says that plainly and the comparison against it is skipped downstream.
            if column in block.columns:
                block[name] = pd.to_numeric(block[column], errors="coerce").astype("float64")
            else:
                block[name] = float("nan")
        pieces.append(
            block.loc[
                :,
                [
                    "season",
                    "gameweek",
                    "kickoff",
                    "home_club",
                    "away_club",
                    "home_goals",
                    "away_goals",
                    "home_difficulty",
                    "away_difficulty",
                ],
            ]
        )
    frame = pd.concat(pieces, ignore_index=True)
    return frame.sort_values(["kickoff", "home_club"], kind="stable").reset_index(drop=True)


def promoted_clubs(matches: pd.DataFrame) -> Mapping[str, tuple[int, ...]]:
    """Per season, the clubs that did not play in the season before it.

    The first season in the frame has no season before it, so every club in it would look
    promoted; it is excluded rather than mislabelled.
    """

    seasons = sorted({str(value) for value in matches["season"]})
    by_season = {
        season: set(
            int(value)
            for value in pd.concat(
                [
                    matches.loc[matches["season"] == season, "home_club"],
                    matches.loc[matches["season"] == season, "away_club"],
                ]
            )
        )
        for season in seasons
    }
    promoted: dict[str, tuple[int, ...]] = {}
    for index, season in enumerate(seasons):
        if index == 0:
            continue
        previous = by_season[seasons[index - 1]]
        promoted[season] = tuple(sorted(by_season[season] - previous))
    return promoted


# --- fitting ------------------------------------------------------------------


def measure_promoted_prior(
    matches: pd.DataFrame,
    seasons: Sequence[str],
    config: DixonColesConfig | None = None,
) -> tuple[float, float]:
    """What a newly promoted club's rating looks like, measured on seasons already played.

    A club arriving from the second tier has no top-flight matches, so nothing can be fitted
    for it. The honest substitute is not zero — the league average — but what promoted clubs
    have actually looked like. Each named season is fitted on its own matches so a club
    promoted three seasons ago does not contribute its later, established form, and the
    promoted clubs' parameters are averaged over the seasons given.
    """

    settings = DixonColesConfig() if config is None else config
    promoted = promoted_clubs(matches)
    attacks: list[float] = []
    defences: list[float] = []
    for season in seasons:
        arrivals = promoted.get(str(season), ())
        block = matches.loc[matches["season"] == season]
        if not arrivals or block.empty:
            continue
        end = pd.Timestamp(block["kickoff"].max()) + pd.Timedelta(days=1)
        rating = fit_dixon_coles(block, as_of=end, config=settings)
        attacks.extend(rating.attack[club] for club in arrivals if club in rating.attack)
        defences.extend(rating.defence[club] for club in arrivals if club in rating.defence)
    if not attacks or not defences:
        return (0.0, 0.0)
    return (float(np.mean(attacks)), float(np.mean(defences)))


# --- the study ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TeamRatingStudyConfig:
    """Which seasons are fitted, which gameweeks are judged, and how the rating is fitted."""

    seasons: tuple[str, ...] = ("2020-21", "2021-22", "2022-23", "2023-24", "2024-25")
    evaluated_seasons: tuple[str, ...] = ("2022-23", "2023-24", "2024-25")
    first_evaluated_gameweek: int = 6
    dixon_coles: DixonColesConfig = field(default_factory=DixonColesConfig)
    half_life_grid: tuple[float, ...] = (60.0, 120.0, 180.0, 300.0, 500.0)
    ridge_grid: tuple[float, ...] = (0.5, 1.0, 2.0, 5.0)
    bootstrap_resamples: int = 2000
    deterministic_seed: int = 0

    def __post_init__(self) -> None:
        if LOCKED_HOLDOUT_SEASON in self.seasons or LOCKED_HOLDOUT_SEASON in self.evaluated_seasons:
            raise ExperimentConfigurationError(
                f"{LOCKED_HOLDOUT_SEASON} is the locked holdout and may not be read."
            )
        if not set(self.evaluated_seasons) <= set(self.seasons):
            raise ExperimentConfigurationError("Evaluated seasons must be part of the study.")
        for season in self.evaluated_seasons:
            if season == min(self.seasons):
                raise ExperimentConfigurationError(
                    "The earliest season has nothing before it to fit on."
                )
        if self.first_evaluated_gameweek < 2:
            raise ExperimentConfigurationError(
                "A judged gameweek must have at least one completed gameweek before it."
            )
        if self.bootstrap_resamples < 100:
            raise ExperimentConfigurationError("bootstrap_resamples must be at least 100.")


def walk_forward_log_likelihood(
    matches: pd.DataFrame,
    seasons: Sequence[str],
    config: DixonColesConfig,
    *,
    first_gameweek: int,
) -> float:
    """Mean log-likelihood of scorelines the fit had not seen, over the named seasons.

    This is the quantity a rating is selected on. It is deliberately the same measure the
    study reports, computed on seasons that precede whichever season is being judged, so
    the half life and ridge are never chosen with the judged season in view.
    """

    promoted = promoted_clubs(matches)
    values: list[float] = []
    for season in seasons:
        judged = matches.loc[matches["season"] == season]
        if judged.empty:
            continue
        earlier = sorted({str(value) for value in matches["season"] if str(value) < season})
        prior = (0.0, 0.0)
        arrivals = promoted.get(str(season), ())
        gameweeks = sorted(
            int(value) for value in judged["gameweek"].unique() if int(value) >= first_gameweek
        )
        for gameweek in gameweeks:
            block = judged.loc[judged["gameweek"] == gameweek]
            as_of = pd.Timestamp(block["kickoff"].min())
            if matches.loc[matches["kickoff"] < as_of].empty:
                continue
            rating = fit_dixon_coles(
                matches,
                as_of=as_of,
                config=config,
                promoted_prior=prior,
                newly_promoted=arrivals if earlier else (),
            )
            for record in block.to_dict("records"):
                matrix = rating.score_matrix(int(record["home_club"]), int(record["away_club"]))
                observed = float(
                    matrix[
                        min(int(record["home_goals"]), MAXIMUM_GOALS),
                        min(int(record["away_goals"]), MAXIMUM_GOALS),
                    ]
                )
                values.append(math.log(max(observed, 1e-12)))
    if not values:
        raise ExperimentExecutionError("No fixture was available to select on.")
    return float(np.mean(values))


def select_dixon_coles_config(
    matches: pd.DataFrame,
    seasons: Sequence[str],
    *,
    half_life_grid: Sequence[float],
    ridge_grid: Sequence[float],
    first_gameweek: int,
    base: DixonColesConfig | None = None,
) -> DixonColesConfig:
    """Choose the half life and ridge on earlier seasons, by out-of-sample goal likelihood.

    Hard-coding a decay rate would make the rating's showing partly a matter of taste. The
    grid is searched on seasons that precede the judged one and never on the judged one, so
    the selection is part of the model rather than part of the result.
    """

    settings = DixonColesConfig() if base is None else base
    candidates = [season for season in seasons]
    if len(candidates) < 2:
        # One season cannot be walked forward, so nothing can be selected on it.
        return settings
    scored = candidates[1:]
    best = settings
    best_value = -math.inf
    for half_life in half_life_grid:
        for ridge in ridge_grid:
            candidate = DixonColesConfig(
                half_life_days=float(half_life),
                ridge=float(ridge),
                rho_grid=settings.rho_grid,
                maximum_iterations=settings.maximum_iterations,
            )
            value = walk_forward_log_likelihood(
                matches.loc[matches["season"].isin(candidates)],
                scored,
                candidate,
                first_gameweek=first_gameweek,
            )
            if value > best_value:
                best_value = value
                best = candidate
    return best


@dataclass(frozen=True, slots=True)
class SeasonScorecard:
    """One judged season, on all three of the things a rating is for."""

    season: str
    fixtures: int
    rating_log_likelihood: float
    baseline_log_likelihood: float
    rating_clean_sheet_brier: float
    uncalibrated_clean_sheet_brier: float
    published_clean_sheet_brier: float
    rating_attacking_correlation: float
    published_attacking_correlation: float
    rating_defensive_correlation: float
    published_defensive_correlation: float
    mean_clean_sheet_probability: float
    realized_clean_sheet_rate: float
    refits: int

    @property
    def log_likelihood_improvement(self) -> float:
        return self.rating_log_likelihood - self.baseline_log_likelihood

    @property
    def brier_improvement(self) -> float:
        """Positive when the rating's clean-sheet probabilities are better calibrated."""

        return self.published_clean_sheet_brier - self.rating_clean_sheet_brier


@dataclass(frozen=True, slots=True)
class TeamRatingStudy:
    contract_version: str
    config: TeamRatingStudyConfig
    seasons: tuple[SeasonScorecard, ...]
    pooled: Mapping[str, float]
    intervals: Mapping[str, tuple[float, float]]
    reliability: tuple[Mapping[str, float], ...]
    example_rating: Mapping[str, object]
    verdict: Mapping[str, object]
    diagnostics: Mapping[str, object]


def _fit_logistic(design: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Newton's method on a small logistic, with a whisper of ridge for conditioning."""

    theta = np.zeros(design.shape[1], dtype="float64")
    for _ in range(50):
        probability = 1.0 / (1.0 + np.exp(-np.clip(design @ theta, -30.0, 30.0)))
        weight = np.clip(probability * (1.0 - probability), 1e-8, None)
        gradient = design.T @ (target - probability)
        hessian = design.T @ (design * weight[:, None]) + 1e-6 * np.eye(design.shape[1])
        step = np.linalg.solve(hessian, gradient)
        theta = theta + step
        if float(np.max(np.abs(step))) < 1e-9:
            break
    return theta


def _logit(probability: np.ndarray | float) -> np.ndarray:
    clipped = np.clip(np.asarray(probability, dtype="float64"), 1e-6, 1.0 - 1e-6)
    return np.asarray(np.log(clipped / (1.0 - clipped)), dtype="float64")


def fit_clean_sheet_calibration(
    matches: pd.DataFrame,
    seasons: Sequence[str],
    config: DixonColesConfig,
    *,
    first_gameweek: int,
) -> tuple[float, float]:
    """Recalibrate the rating's clean-sheet probability on seasons already played.

    The published baseline is a logistic fitted on outcomes, so it is calibrated by
    construction. A goal model is not: it is fitted to scorelines and its clean-sheet
    probability is a by-product. Comparing an uncalibrated by-product against a fitted
    logistic would measure the fitting, not the rating, so the rating is given the same
    one-parameter-per-slope treatment on the same kind of data — walked forward over the
    seasons before the judged one, never the judged one itself.

    **What this narrows and does not close.** ``docs/opponent_rating_handoff.md`` required a
    recalibration because the **raw** probability broke at the top: over the 40 judged
    fixtures where it promised better than an even chance, the clean sheet happened a third of
    the time, 0.534 predicted against 0.325 realized. ``docs/positional_defence.json`` later
    read the **recalibrated** probability this function produces, over the highest decile of
    31,737 goalkeeper and defender rows in three judged seasons, and found 0.4623 predicted
    against 0.3763 realized on 3,173 rows.

    Those two readings are **not** a before and after of one quantity. Different object, raw
    against recalibrated, and different population, the fixtures that crossed one threshold
    against the top tenth of a row set. An arrow drawn between them would be read as a delta
    and would not be one. What the pair does establish is a direction that holds on both
    populations, each valid on its own: after this recalibration the top of the range **still**
    predicts above what it realizes, and that word is what the sentence above licenses.

    So a caller pricing something on the strength of a high probability here is being paid
    more than the outcome, and how much is measured rather than assumed.
    """

    promoted = promoted_clubs(matches)
    logits: list[float] = []
    realized: list[float] = []
    for season in seasons:
        judged = matches.loc[matches["season"] == season]
        if judged.empty:
            continue
        arrivals = promoted.get(str(season), ())
        gameweeks = sorted(
            int(value) for value in judged["gameweek"].unique() if int(value) >= first_gameweek
        )
        for gameweek in gameweeks:
            block = judged.loc[judged["gameweek"] == gameweek]
            as_of = pd.Timestamp(block["kickoff"].min())
            if matches.loc[matches["kickoff"] < as_of].empty:
                continue
            rating = fit_dixon_coles(matches, as_of=as_of, config=config, newly_promoted=arrivals)
            for record in block.to_dict("records"):
                home_club = int(record["home_club"])
                away_club = int(record["away_club"])
                for is_home, club, opponent, conceded in (
                    (True, home_club, away_club, int(record["away_goals"])),
                    (False, away_club, home_club, int(record["home_goals"])),
                ):
                    probability = rating.clean_sheet_probability(club, opponent, is_home=is_home)
                    logits.append(float(_logit(probability)))
                    realized.append(1.0 if conceded == 0 else 0.0)
    if not logits:
        return (0.0, 1.0)
    design = np.column_stack([np.ones(len(logits)), np.asarray(logits, dtype="float64")])
    theta = _fit_logistic(design, np.asarray(realized, dtype="float64"))
    return (float(theta[0]), float(theta[1]))


def _calibrated_clean_sheet(coefficients: tuple[float, float], probability: float) -> float:
    intercept, slope = coefficients
    value = intercept + slope * float(_logit(probability))
    return float(1.0 / (1.0 + math.exp(-max(min(value, 30.0), -30.0))))


def calibrated_clean_sheet(coefficients: tuple[float, float], probability: float) -> float:
    """Apply :func:`fit_clean_sheet_calibration`'s coefficients to one raw probability.

    A public name for what this module already does internally, so a study that needs a
    recalibrated clean-sheet probability reaches the same arithmetic instead of writing the
    logistic out again. The handoff records why it must not use the raw one: it promises
    better than an even chance on 40 judged fixtures where the clean sheet happened a third
    of the time, and an uncalibrated by-product may not price a defender.
    """

    return _calibrated_clean_sheet(coefficients, probability)


def _spearman(left: np.ndarray, right: np.ndarray) -> float:
    if left.size < 5 or np.unique(left).size < 2 or np.unique(right).size < 2:
        return 0.0
    frame = pd.DataFrame({"left": left, "right": right})
    value = float(str(frame.corr(method="spearman").iloc[0, 1]))
    return value if math.isfinite(value) else 0.0


def player_fixture_rows(archive_root: Path | str, seasons: Sequence[str]) -> pd.DataFrame:
    """Player-gameweek points joined to the club code and the opponent they were earned against."""

    root = Path(archive_root)
    panel = build_panel(root)
    panel = panel.loc[panel["season"].isin(list(seasons))].copy()
    fixtures = build_fixture_panel(root, seasons=tuple(seasons))
    names: list[pd.DataFrame] = []
    for season in seasons:
        codes = load_team_codes(root, season).loc[:, ["code", "name"]].copy()
        codes["season"] = season
        names.append(codes)
    bridge = pd.concat(names, ignore_index=True).rename(columns={"name": "team_id"})
    panel = panel.merge(bridge, on=["season", "team_id"], how="left")
    if bool(panel["code"].isna().any()):
        raise ExperimentExecutionError("A panel club does not resolve to a persistent code.")
    panel["club"] = panel["code"].astype("int64")
    schedule = (
        fixtures.loc[:, ["season", "gameweek", "team_id", "opponent_team_id", "is_home"]]
        .rename(columns={"team_id": "club", "opponent_team_id": "opponent"})
        .astype({"club": "int64", "opponent": "int64"})
    )
    # A double gameweek gives a player two opponent rows; the panel already summed his
    # points across both, so each row is kept and the pair share the same outcome.
    return panel.merge(schedule, on=["season", "gameweek", "club"], how="inner")


def rating_gate_verdict(
    scorecards: Sequence[SeasonScorecard],
    pooled: Mapping[str, float],
    intervals: Mapping[str, tuple[float, float]],
) -> dict[str, object]:
    """The bar, fixed before the numbers existed, applied by code rather than by hand.

    Three conditions. The rating must predict goals better than a constant-rate baseline in
    every judged season, with the pooled interval clear of zero; its clean-sheet
    probabilities must be better calibrated than a logistic on the published rating, pooled
    and in all but at most one season; and it must order player points at least as well as
    the published rating on both sides of the ball. Nothing here promotes anything — passing
    means the rating has earned the right to be measured inside a projection.
    """

    goals = bool(scorecards) and all(card.log_likelihood_improvement > 0.0 for card in scorecards)
    goals_interval = intervals["log_likelihood_improvement"][0] > 0.0
    better_seasons = sum(1 for card in scorecards if card.brier_improvement > 0.0)
    clean_sheets = pooled["brier_improvement"] > 0.0 and better_seasons >= max(
        1, len(scorecards) - 1
    )
    players = (
        pooled["rating_attacking_correlation"] >= pooled["published_attacking_correlation"]
        and pooled["rating_defensive_correlation"] >= pooled["published_defensive_correlation"]
    )
    return {
        "goals_passes": bool(goals and goals_interval),
        "goals_sign_consistent": goals,
        "goals_interval_excludes_zero": goals_interval,
        "clean_sheets_passes": bool(clean_sheets),
        "clean_sheet_seasons_better": better_seasons,
        "players_passes": bool(players),
        "passes": bool(goals and goals_interval and clean_sheets and players),
    }


def study_to_markdown(study: TeamRatingStudy) -> str:
    """The artifact a reader can check without running anything."""

    config = study.config
    lines = [
        "# A team rating from goals, against the rating the platform ships",
        "",
        f"- Contract `{study.contract_version}`; fitted on {', '.join(config.seasons)}, judged "
        f"walk-forward on {', '.join(config.evaluated_seasons)} from gameweek "
        f"{config.first_evaluated_gameweek}.",
        f"- Dixon-Coles refitted at every judged gameweek on matches that kicked off before "
        f"it ({study.diagnostics.get('refits')} fits). The half life and ridge are chosen per "
        f"judged season on the seasons before it: half lives "
        f"{study.diagnostics.get('selected_half_life_days')}, ridges "
        f"{study.diagnostics.get('selected_ridge')}.",
        f"- {config.bootstrap_resamples} bootstrap resamples, seed {config.deterministic_seed}.",
        "- Measurement only. The locked 2025-26 holdout is refused by the configuration, no "
        "model or contract changed, and the verdict was computed by `rating_gate_verdict`.",
        "",
        "## Season by season",
        "",
        "| Season | Fixtures | Rating log-lik | Baseline log-lik | Rating Brier | "
        "Uncalibrated | Published Brier | Refits |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for card in study.seasons:
        lines.append(
            f"| {card.season} | {card.fixtures} | {card.rating_log_likelihood:.4f} "
            f"| {card.baseline_log_likelihood:.4f} | {card.rating_clean_sheet_brier:.4f} "
            f"| {card.uncalibrated_clean_sheet_brier:.4f} "
            f"| {card.published_clean_sheet_brier:.4f} | {card.refits} |"
        )
    lines += [
        "",
        "| Season | Attacking (rating / published) | Defensive (rating / published) | "
        "Clean sheets predicted / realized |",
        "| --- | --- | --- | --- |",
    ]
    for card in study.seasons:
        lines.append(
            f"| {card.season} | {card.rating_attacking_correlation:+.4f} / "
            f"{card.published_attacking_correlation:+.4f} "
            f"| {card.rating_defensive_correlation:+.4f} / "
            f"{card.published_defensive_correlation:+.4f} "
            f"| {card.mean_clean_sheet_probability:.3f} / {card.realized_clean_sheet_rate:.3f} |"
        )
    likelihood = study.intervals["log_likelihood_improvement"]
    brier = study.intervals["brier_improvement"]
    lines += [
        "",
        "## Pooled",
        "",
        f"- Log-likelihood per fixture against the constant-rate baseline: "
        f"**{study.pooled['log_likelihood_improvement']:+.4f}** "
        f"[{likelihood[0]:+.4f}, {likelihood[1]:+.4f}].",
        f"- Clean-sheet Brier against a logistic on the published rating: "
        f"**{study.pooled['brier_improvement']:+.4f}** [{brier[0]:+.4f}, {brier[1]:+.4f}] "
        "(positive means the rating is better calibrated).",
        f"- Ordering player points, attacking side: rating "
        f"{study.pooled['rating_attacking_correlation']:+.4f} against published "
        f"{study.pooled['published_attacking_correlation']:+.4f}; defensive side: "
        f"{study.pooled['rating_defensive_correlation']:+.4f} against "
        f"{study.pooled['published_defensive_correlation']:+.4f}.",
        "",
        "## Clean-sheet reliability",
        "",
        "| Bin | Rows | Predicted | Published | Realized |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in study.reliability:
        lines.append(
            f"| {row['bin_low']:.1f}-{row['bin_high']:.1f} | {row['rows']:.0f} "
            f"| {row['mean_predicted']:.3f} | {row['mean_published']:.3f} "
            f"| {row['realized']:.3f} |"
        )
    verdict = study.verdict
    lines += [
        "",
        "## Verdict",
        "",
        "The gate: better than a constant-rate baseline at predicting goals in every judged "
        "season with the pooled interval clear of zero; better calibrated clean sheets than a "
        "logistic on the published rating, pooled and in all but at most one season; and an "
        "ordering of player points at least as strong as the published rating on both sides "
        "of the ball.",
        "",
        f"- Goals: {'passes' if verdict['goals_passes'] else 'fails'} "
        f"(sign consistent: {verdict['goals_sign_consistent']}; interval clears zero: "
        f"{verdict['goals_interval_excludes_zero']}).",
        f"- Clean sheets: {'passes' if verdict['clean_sheets_passes'] else 'fails'} "
        f"({verdict['clean_sheet_seasons_better']} of {len(study.seasons)} seasons better).",
        f"- Players: {'passes' if verdict['players_passes'] else 'fails'}.",
        "",
        (
            "**The rating clears its gate**, which earns it a measurement inside a "
            "projection — not a promotion."
            if verdict["passes"]
            else "**The rating does not clear its gate.**"
        ),
        "",
    ]
    return "\n".join(lines) + "\n"


__all__ = [
    "ATTACKING_POSITIONS",
    "DEFENSIVE_POSITIONS",
    "LOCKED_HOLDOUT_SEASON",
    "MAXIMUM_GOALS",
    "TEAM_RATING_STUDY_CONTRACT_VERSION",
    "DixonColesConfig",
    "SeasonScorecard",
    "TeamRating",
    "TeamRatingStudy",
    "TeamRatingStudyConfig",
    "calibrated_clean_sheet",
    "fit_clean_sheet_calibration",
    "fit_dixon_coles",
    "load_match_results",
    "measure_promoted_prior",
    "player_fixture_rows",
    "promoted_clubs",
    "rating_gate_verdict",
    "select_dixon_coles_config",
    "study_to_markdown",
    "walk_forward_log_likelihood",
]

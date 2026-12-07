"""Replay only the four named development seasons of the frozen component evaluation."""

import hashlib
import io
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from squadopt.data.sources.fpl_live import GameweekDeadline
from squadopt.data.sources.vaastav import (
    FIXTURES_FILE,
    GAMEWEEK_FILE,
    ROSTER_FILE,
    attach_player_code,
    drop_non_player_rows,
    season_directory,
)
from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision
from squadopt.experiments.config import DEFAULT_DEVELOPMENT_SEASONS
from squadopt.live.recommendation import InSeasonProjection, RecommendationInputs, project
from squadopt.prediction.component_dataset import FEATURE_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION

# Independent identities of the development tables and ordered drafting decisions used by
# the fixed-lineup study. The four seasons had no opening-week forecast or 2022-23 GW7.
FOLD_INPUTS_SHA256 = "3d0442fff00240d7306844bb625edf4afba80e9bba8eaba50975b745c3ad91ac"
OPENING_PLANS_SHA256 = "c51f4aa116ce7a878612541ba93cf435bfec6b8111683302a0dbdf5fa428ec44"
# SHA-256 of the compact JSON [[gameweek, chosen], ...] from each season's
# "Development decisions by gameweek" table in advice_regret_decomposition.md.
OPENING_SCORES_SHA256 = {
    "2021-22": "1a035d56316e7a6046f874059a029bd28e729730435ee282bbf03d7804020275",
    "2022-23": "237679172beb03315c4c2fa63a51d295c3fc849e5b1b562320f237893751ba36",
    "2023-24": "c1dd61e85392f0471ac70b45de49b4e82f44e77e2cb9c69cb5fb04da7fc241d5",
    "2024-25": "75f2ff820a45e0889eff382d8e1ee096c64256fe2cccf8e759a149b20bb1ec1c",
}
FOLDS = tuple(
    (season, gw)
    for season in DEFAULT_DEVELOPMENT_SEASONS
    for gw in range(2, 39)
    if (season, gw) != ("2022-23", 7)
)
ROSTER = ["player_id", "name", "team_id", "position", "price_tenths"]
OUTCOMES = ["player_id", "total_points", "minutes", "card_participation"]


@dataclass(frozen=True)
class InheritedFold:
    """Decision inputs and settlement for one week in the historical experiment."""

    season: str
    gameweek: int
    market: pd.DataFrame
    outcomes: pd.DataFrame
    opening: FrozenSquadDecision
    opening_score: int


class _Roles(NamedTuple):
    xi: tuple[int, ...]
    bench: tuple[int, ...]
    captain: int
    vice: int


def _archived_roles(record: Path) -> Iterator[_Roles]:
    # The committed eleven-loss record puts all 147 development decisions first. Decode only
    # that prefix. The opening role digest also checks every archived slot and armband.
    with record.open("rb") as stream:
        if not any(line.rstrip() == b'  "decisions": [' for line in stream):
            raise ValueError("Development decision prefix is missing.")
        for season, gw in FOLDS:
            lines = []
            for line in stream:
                lines.append(line)
                if line.rstrip() in {b"    },", b"    }"}:
                    break
            fields = {line.strip().removesuffix(b",") for line in lines}
            expected = {
                b'"side": "development"',
                f'"season": "{season}"'.encode(),
                f'"gameweek": {gw}'.encode(),
            }
            if not expected.issubset(fields):
                raise ValueError("The frozen development decisions are out of order.")
            row = json.loads(b"".join(lines).rstrip().removesuffix(b","))
            plan = row["witnesses"]["observed"]
            yield _Roles(
                tuple(plan["starting_xi"]),
                tuple(plan["bench"]),
                plan["captain"],
                plan["vice_captain"],
            )


def _cached_roles(directory: Path) -> Iterator[_Roles]:
    for season, gw in FOLDS:
        key = f"{season}-gw{gw:02d}"
        plan = json.loads((directory / f"{key}.json").read_bytes())
        if plan["fold"] != key:
            raise ValueError(f"Opening plan belongs to a different fold: {key}.")
        yield _Roles(tuple(plan["xi"]), tuple(plan["bench"]), plan["captain"], plan["vice"])


def _season_results(archive: Path, season: str) -> pd.DataFrame:
    """Score only settled fixture rows, deduplicating a fixture before summing doubles."""
    if season not in DEFAULT_DEVELOPMENT_SEASONS:
        raise ValueError("Outside the four development seasons.")
    directory = season_directory(archive, season)
    rows = pd.read_csv(
        directory / GAMEWEEK_FILE,
        usecols=[
            "element",
            "round",
            "fixture",
            "position",
            "minutes",
            "total_points",
            "yellow_cards",
            "red_cards",
            "value",
        ],
    )
    roster = pd.read_csv(directory / ROSTER_FILE, usecols=["id", "code"])
    rows = attach_player_code(drop_non_player_rows(rows), roster).drop_duplicates(
        ["element", "round", "fixture"]
    )
    fixtures = pd.read_csv(directory / FIXTURES_FILE, usecols=["id", "event", "finished"])
    scheduled = set(
        fixtures.loc[fixtures.finished, ["event", "id"]].itertuples(index=False, name=None)
    )
    sheets = set(rows[["round", "fixture"]].itertuples(index=False, name=None))
    if not scheduled or sheets != scheduled:
        raise ValueError(f"The official fixture sheets are incomplete in {season}.")
    required = ["total_points", "minutes", "yellow_cards", "red_cards"]
    if rows[required].isna().any().any():
        raise ValueError(f"A settled fixture is missing a score, minutes or cards in {season}.")
    rows = rows.rename(columns={"round": "gameweek", "player_code": "player_id"})
    rows["card_participation"] = (rows.yellow_cards > 0) | (rows.red_cards > 0)
    weekly = (
        rows.sort_values("fixture")
        .groupby(["gameweek", "player_id"])
        .agg(
            {"total_points": "sum", "minutes": "sum", "card_participation": "any", "value": "first"}
        )
    )
    weekly["prior_price"] = weekly.groupby(level="player_id")["value"].shift()
    return weekly


def _market(frame: pd.DataFrame, season: str, gw: int) -> pd.DataFrame:
    key = f"{season}-gw{gw:02d}"
    inputs = RecommendationInputs(
        key,
        "",
        season,
        GameweekDeadline(gw, "", False),
        frame[ROSTER].copy(),
        pd.DataFrame(columns=["player_id", "status", "chance_of_playing"]),
    )
    handoff = InSeasonProjection(
        season,
        gw,
        key,
        "phase_c_control_components",
        COMPONENT_MODEL_VERSION,
        FEATURE_CONTRACT_VERSION,
        {
            int(k): float(v)
            for k, v in frame[["player_id", "expected_points"]].itertuples(index=False, name=None)
        },
    )
    return project(inputs, in_season=handoff).table


def load_inherited_folds(
    development: Path,
    plans: Path,
    archive: Path,
    *,
    season: str | None = None,
) -> tuple[InheritedFold, ...]:
    """Return frozen inputs and independently score each historical opening-budget plan.

    `development` holds the CSVs from `scripts._advice_regret_folds`. Supply the
    committed eleven-loss record for `plans` or its original per-fold pick directory.
    Archive settlement can add outcomes for previously held players. It never adds
    candidates to the forecast or supplies a price, club, availability flag or score to it.
    """
    if season is not None and season not in DEFAULT_DEVELOPMENT_SEASONS:
        raise ValueError("Outside the four development seasons.")
    digest = hashlib.sha256()
    selected: dict[tuple[str, int], bytes] = {}
    for s, gw in FOLDS:
        key = f"{s}-gw{gw:02d}"
        raw = (development / f"{key}.csv").read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{key} {hashlib.sha256(raw).hexdigest()}\n".encode())
        if season in (None, s):
            selected[s, gw] = raw
    if digest.hexdigest() != FOLD_INPUTS_SHA256:
        raise ValueError("The prepared development markets differ from the frozen inputs.")
    roles = dict(
        zip(FOLDS, _cached_roles(plans) if plans.is_dir() else _archived_roles(plans), strict=True)
    )
    ordered = [[s, gw, *r] for (s, gw), r in roles.items()]
    if (
        hashlib.sha256(json.dumps(ordered, separators=(",", ":")).encode()).hexdigest()
        != OPENING_PLANS_SHA256
    ):
        raise ValueError("Opening plans differ from the 147 archived decisions.")

    folds = []
    for s in (season,) if season is not None else DEFAULT_DEVELOPMENT_SEASONS:
        official = _season_results(archive, s)
        seen: set[int] = set()
        season_scores = []
        for (fold_season, gw), raw in selected.items():
            if fold_season != s:
                continue
            frame = pd.read_csv(io.BytesIO(raw), float_precision="round_trip")
            market = _market(frame, s, gw)
            recorded = frame[OUTCOMES].set_index("player_id").sort_index()
            weekly = official.loc[gw].sort_index()
            prior = market.player_id.map(weekly.prior_price)
            market["price_known"] = prior.notna()
            if (prior.notna() & prior.ne(market.price_tenths)).any():
                raise ValueError(
                    f"The frozen decision prices differ from prior prices in {s} GW{gw}."
                )
            settled = weekly[OUTCOMES[1:]]
            if not recorded.equals(settled.reindex(recorded.index)):
                raise ValueError(f"Archived and official player outcomes disagree in {s} GW{gw}.")
            seen.update(market.player_id)
            # A prior holding can be absent in a blank week or after departure. All
            # finished fixtures were checked above; absence from their sheets is zero.
            settled = settled.reindex(settled.index.union(sorted(seen)), fill_value=0)
            settled["card_participation"] = settled.card_participation.astype(bool)
            outcomes = settled.rename_axis("player_id").reset_index()
            r = roles[s, gw]
            squad = market.loc[market.player_id.isin((*r.xi, *r.bench))]
            opening = FrozenSquadDecision(squad, r.xi, r.bench, r.captain, r.vice)
            score = score_frozen_squad_decision(opening, outcomes)
            folds.append(InheritedFold(s, gw, market, outcomes, opening, int(score.total_points)))
            season_scores.append([gw, int(score.total_points)])
        encoded = json.dumps(season_scores, separators=(",", ":")).encode()
        if hashlib.sha256(encoded).hexdigest() != OPENING_SCORES_SHA256[s]:
            raise ValueError(f"Re-scored opening plans differ from archived weekly scores in {s}.")
    return tuple(folds)

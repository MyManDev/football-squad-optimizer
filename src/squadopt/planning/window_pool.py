"""Whole-window dominance for a plain, frozen-price member transfer problem."""

from collections import Counter

import numpy as np
import pandas as pd

from squadopt.optimization import OptimizationConfig
from squadopt.optimization.coefficients import objective_coefficients
from squadopt.planning.models import TransferPlanningConfig


def _blocked_choices(
    choices: Counter[object], own_club: object, held_clubs: Counter[object], limit: int, budget: int
) -> int:
    """Upper bound on replacements bought or blocked by full clubs while the target is held."""
    surplus = [0] * (budget + 1)
    for club, count in choices.items():
        if club == own_club:
            continue
        cost = limit - held_clubs[club]
        # Filling this club requires 'cost' of the remaining purchases, which can
        # no longer buy choices from other clubs. Include a zero-cost club only once.
        previous = surplus.copy()
        for remaining in range(cost, budget + 1):
            surplus[remaining] = max(previous[remaining], previous[remaining - cost] + count - cost)
    return budget + surplus[budget]


def reduced_player_indices(
    players_by_week: list[pd.DataFrame],
    initial_ids: set[object],
    optimization: OptimizationConfig,
    transfers: TransferPlanningConfig,
) -> tuple[int, ...] | None:
    """Return surviving original solver indices, or abstain outside the exchange proof.

    A discarded player has an earlier-ranked replacement of the same position at
    no greater price, with no lower role coefficient in any week. The club bound
    guarantees that one such replacement is absent from the entire plan and can
    enter in every week the target is held. Copying the target's purchases, sales
    and roles preserves transfer accounting, can only increase bank and strictly
    improves an original rank tier if the primary objective ties. No full ranked
    optimum can therefore contain a discarded player, even when cuts are combined.
    The caller validates the full problem and excludes chips and additional constraints.
    """
    window = len(players_by_week)
    if (
        window not in (3, 5)
        or transfers.max_transfers_per_gameweek != 1
        or transfers.allow_two_free_transfers
        or transfers.transfer_caps_by_gameweek
        or transfers.transfer_packages
        or transfers.acquisition_sell_on_fee is None
    ):
        return None
    first = players_by_week[0]
    stable = ["player_id", "position", "team_id", "buy_price_tenths", "sell_price_tenths"]
    market = first[stable].reset_index(drop=True)
    if any(not week[stable].reset_index(drop=True).equals(market) for week in players_by_week[1:]):
        return None
    held = first["player_id"].isin(initial_ids).to_numpy(dtype=bool)
    prices = first["buy_price_tenths"].to_numpy()
    sales = first["sell_price_tenths"].to_numpy()
    if (
        int(held.sum()) != optimization.squad_size
        or (prices < 0).any()
        or (sales < 0).any()
        or (sales[~held] != prices[~held]).any()
    ):
        return None
    teams = first["team_id"].tolist()
    held_clubs = Counter(teams[i] for i in np.flatnonzero(held))
    club_limit = optimization.max_players_per_team
    if max(held_clubs.values()) > club_limit:
        return None
    positions = first["position"].to_numpy()
    coefficients = np.stack(
        [
            objective_coefficients(week["expected_points"].tolist(), optimization)
            for week in players_by_week
        ],
        axis=1,
    )
    keep: list[int] = []
    for target in range(len(first)):
        if held[target]:
            keep.append(target)
            continue
        # Earlier original index is essential: removing a later substitute on a
        # primary tie must not change the full pool's deterministic rank optimum.
        choices = (
            ~held[:target]
            & (positions[:target] == positions[target])
            & (prices[:target] <= prices[target])
            & (coefficients[:target] >= coefficients[target]).all(axis=(1, 2))
        )
        by_club = Counter(teams[i] for i in np.flatnonzero(choices))
        # At least one purchase is the target itself. The remaining H-1 purchases
        # are shared by replacement players and the clubs that might obstruct them.
        if by_club.total() <= _blocked_choices(
            by_club, teams[target], held_clubs, club_limit, window - 1
        ):
            keep.append(target)
    return tuple(keep)

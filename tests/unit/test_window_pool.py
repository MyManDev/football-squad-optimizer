"""The whole-window exchange bound counts purchases shared by players and full clubs."""

from collections import Counter
from dataclasses import replace
from itertools import combinations

import pandas as pd
import pytest

from squadopt.optimization import OptimizationConfig
from squadopt.planning.models import TransferPlanningConfig
from squadopt.planning.window_pool import _blocked_choices, reduced_player_indices

SETTINGS = OptimizationConfig()
TRANSFERS = TransferPlanningConfig(max_transfers_per_gameweek=1, acquisition_sell_on_fee=0.5)
HELD = set(range(15))


def market(window: int, alternatives: list[str]) -> list[pd.DataFrame]:
    teams = [f"held-{i % 5}" for i in range(15)] + alternatives + ["target"]
    positions = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    table = pd.DataFrame(
        {
            "player_id": range(len(teams)),
            "position": positions + ["MID"] * (len(alternatives) + 1),
            "team_id": teams,
            "buy_price_tenths": 50,
            "sell_price_tenths": [45] * 15 + [50] * (len(teams) - 15),
            "expected_points": [3.0] * (len(teams) - 1) + [2.0],
        }
    )
    return [table.copy() for _ in range(window)]


@pytest.mark.parametrize(
    ("window", "count", "drop"), [(3, 7, False), (3, 8, True), (5, 9, False), (5, 10, True)]
)
def test_purchase_and_full_club_boundary(window: int, count: int, drop: bool) -> None:
    clubs = [f"held-{i}" if i < 5 else f"choice-{i}" for i in range(count)]
    weeks = market(window, clubs)
    indices = reduced_player_indices(weeks, HELD, SETTINGS, TRANSFERS)
    assert indices is not None and set(indices).issuperset(HELD)
    assert (len(weeks[0]) - 1 not in indices) == drop


@pytest.mark.parametrize("budget", [2, 4])
def test_club_bound_matches_all_possible_full_club_sets(budget: int) -> None:
    held_clubs = Counter({"full": 3, "two": 2, "one": 1, "own": 2})
    choices = Counter({"full": 5, "two": 3, "one": 4, "new": 1, "own": 6})
    clubs = [name for name in choices if name != "own"]
    blocked = []
    for n in range(len(clubs) + 1):
        for group in combinations(clubs, n):
            purchases = sum(3 - held_clubs[name] for name in group)
            if purchases <= budget:
                blocked.append(sum(choices[name] for name in group) + budget - purchases)
    assert _blocked_choices(choices, "own", held_clubs, 3, budget) == max(blocked)


def test_one_replacement_must_dominate_in_every_week_and_be_earlier() -> None:
    weeks = market(3, ["target"] * 3)
    target = len(weeks[0]) - 1
    kept = reduced_player_indices(weeks, HELD, SETTINGS, TRANSFERS)
    assert kept is not None and target not in kept
    weeks[-1].loc[target - 1, "expected_points"] = 1.99
    kept = reduced_player_indices(weeks, HELD, SETTINGS, TRANSFERS)
    assert kept is not None and target in kept
    # Even all other players in the same club cannot remove the first unheld
    # player at equal points. A later original rank cannot justify an exchange.
    for week in weeks:
        week["expected_points"] = 2.0
    kept = reduced_player_indices(weeks, HELD, SETTINGS, TRANSFERS)
    assert kept is not None and 15 in kept


@pytest.mark.parametrize(
    ("column", "index", "value", "all_weeks"),
    [
        ("team_id", 14, "held-0", True),
        ("team_id", 20, "new", False),
        ("position", 20, "DEF", False),
        ("buy_price_tenths", 20, 40, False),
        ("sell_price_tenths", 20, 40, True),
        ("sell_price_tenths", 0, -1, True),
    ],
)
def test_abstains_on_unproved_markets(
    column: str, index: int, value: object, all_weeks: bool
) -> None:
    weeks = market(3, ["target"] * 8)
    for week in weeks if all_weeks else weeks[1:2]:
        week.loc[index, column] = value
    assert reduced_player_indices(weeks, HELD, SETTINGS, TRANSFERS) is None


@pytest.mark.parametrize(
    "transfers",
    [
        replace(TRANSFERS, max_transfers_per_gameweek=None),
        replace(TRANSFERS, allow_two_free_transfers=True),
        replace(TRANSFERS, transfer_caps_by_gameweek={15: 2}),
        replace(TRANSFERS, transfer_packages=True),
        replace(TRANSFERS, acquisition_sell_on_fee=None),
    ],
)
def test_abstains_on_other_transfer_rules(transfers: TransferPlanningConfig) -> None:
    assert reduced_player_indices(market(3, ["target"] * 8), HELD, SETTINGS, transfers) is None


def test_one_week_uses_the_full_problem() -> None:
    assert reduced_player_indices(market(1, ["target"] * 8), HELD, SETTINGS, TRANSFERS) is None

"""Checks for hindsight feasibility, chip and hit scoring, and whole-week resampling."""

from dataclasses import replace

import pandas as pd
import pytest
from scripts._advice_regret import Budget, Plan, Week, measure
from scripts.measure_advice_regret_decomposition import COLUMNS, aggregate


def example() -> tuple[Week, Plan]:
    positions = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3 + ["FWD"]
    data = pd.DataFrame(
        {
            "player_id": range(16),
            "position": positions,
            "team_id": range(16),
            "price_tenths": [50] * 15 + [51],
            "expected_points": range(16),
            "total_points": [2, 4, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 0, 2, 2, 10],
            "minutes": [90] * 12 + [0, 90, 90, 90],
            "card_participation": [False] * 16,
        }
    )
    return Week(data), Plan((0, 2, 3, 4, 7, 8, 9, 10, 12, 13, 14), (1, 5, 6, 11), 12, 13)


def test_bound_respects_held_sale_budget_and_free_transfer() -> None:
    pool, plan = example()
    prices = dict.fromkeys(plan.squad, 50)
    zero = measure(pool, Budget(0, prices, 0), plan)
    bank = measure(pool, Budget(1, prices, 0), plan)
    free = measure(pool, Budget(1, prices, 1), plan)
    assert zero["chosen"] == 24
    assert zero["hindsight"] == 28  # Bench keeper scores four and takes the armband.
    assert bank["hindsight"] == 38
    assert free["hindsight"] == 42
    assert bank["transfers"] + bank["eleven"] + bank["captain"] == bank["gap"]
    assert bank["captain_only"] == bank["chosen"]
    assert zero["eleven_only"] == 26


@pytest.mark.parametrize(
    ("chip", "expected"), [("3xc", 52), ("bboost", 50), ("wildcard", 42), ("freehit", 42)]
)
def test_fixes_observed_chip_and_applies_its_hit_or_captain_rule(chip: str, expected: int) -> None:
    pool, plan = example()
    result = measure(pool, Budget(1, dict.fromkeys(plan.squad, 50), 1), replace(plan, chip=chip))
    assert result["hindsight"] == expected


def test_each_lineup_reading_reaches_its_official_score(monkeypatch: pytest.MonkeyPatch) -> None:
    pool, plan = example()
    scored: list[tuple[Plan, int]] = []
    official = pool.official

    def track(witness: Plan) -> int:
        points = official(witness)
        scored.append((witness, points))
        return points

    monkeypatch.setattr(pool, "official", track)
    readings = pool.lineup_readings(plan)
    (observed, _), (captain, c), (eleven, e), (joint, j) = scored
    assert readings == (c, e, j) == (24, 26, 28)
    assert observed == plan
    assert (captain.xi, captain.bench) == (plan.xi, plan.bench)
    assert (eleven.captain, eleven.vice) == (plan.captain, plan.vice)
    assert all(set(w.squad) == set(plan.squad) for w in (captain, eleven, joint))


def test_resampling_keeps_members_of_the_same_week_together() -> None:
    rows = []
    for gw, value in [(4, 1), (5, 9)]:
        for member in (1, 2):
            row = dict.fromkeys(COLUMNS, 0)
            row.update(captain=value, gap=value)
            rows.append({"season": "2026-27", "gameweek": gw, "member": member, **row})
    grouped = aggregate(rows)
    assert grouped["decisions"] == 4
    assert grouped["total"]["gap"] == 20
    assert grouped["interval_90_total"]["gap"] == [4, 36]

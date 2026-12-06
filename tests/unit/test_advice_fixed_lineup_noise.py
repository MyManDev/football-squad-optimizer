"""The paired estimator keeps its fifteen and resamples all members of a gameweek together."""

import pytest
from scripts._advice_fixed_lineup import SOLVER_SEEDS, fixed_plan, paired_interval, realized_score
from tests.unit.test_advice_regret_decomposition import example


@pytest.mark.parametrize("seed", SOLVER_SEEDS)
def test_solver_keeps_the_fifteen_and_scores_published_roles(seed: int) -> None:
    week, starting = example()
    market = week.frame.reset_index(drop=True).assign(name=lambda x: x.player_id.map(str))
    market.loc[market.player_id == 15, "expected_points"] = 1000
    picked = fixed_plan(market, starting.squad, "2023-24", 2, seed)
    assert set(picked.squad) == set(starting.squad)
    assert picked.captain == 14
    assert picked.vice == 13
    assert week.pos[picked.bench[0]] == "GK"
    assert picked.hit == 0 and picked.chip is None
    assert realized_score(market, market, picked) == week.official(picked)


def test_whole_week_interval_preserves_pairs_and_season_sizes() -> None:
    dates = [("2021-22", 2, 6), ("2021-22", 2, -6), ("2022-23", 2, 3)]
    assert paired_interval(dates) == (1, 1)
    assert paired_interval([(s, gw, 0.0) for s, gw, _ in dates]) == (0, 0)

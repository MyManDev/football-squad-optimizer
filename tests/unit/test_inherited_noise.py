"""The noise reading uses whole inherited weeks and keeps decision channels separate."""

from __future__ import annotations

from dataclasses import replace
from math import sqrt

import pytest
from experiments.inherited_noise import NoiseWeek, position_spread, summarize_noise
from scripts._advice_regret_folds import SEASONS

from squadopt.experiments.inherited_inputs import FOLDS


def test_closed_rule_only_reports_paired_spread_for_complete_inherited_population():
    # Only the first four paired weeks score differently. A fifth decision
    # changes roles for the same score.
    effects = [(-1, -2, -4), (1, 2, 4), (0, 2, 4), (0, 0, -4)]
    weeks = [(s, gw) for s, gw in FOLDS if gw != 2]
    points = [
        (s, gw, *values) for (s, gw), values in zip(weeks, effects + [(0, 0, 0)] * 139, strict=True)
    ]
    stats = position_spread(list(reversed(points)), changed_decisions=5)
    assert stats["decisions"] == 143
    assert stats["changed_decisions"] == 5
    assert stats["bootstrap"] == {
        "unit": "whole gameweek within season",
        "draws": 10_000,
        "seed": 20261206,
        "quantiles": [0.05, 0.95],
        "method": "linear",
        "contrast": "position adjustment minus control",
    }
    # The resampled totals have percentile pairs (-2, 2), (-4, 8), (-12, 12).
    assert stats["readings"] == {
        "transfer": {
            "nonzero_weeks": 2,
            "weekly_difference_sample_sd": pytest.approx(sqrt(2 / 142)),
            "mean_interval_half_width_90": 2 / 143,
        },
        "eleven_bench": {
            "nonzero_weeks": 3,
            "weekly_difference_sample_sd": pytest.approx(sqrt((12 - 4 / 143) / 142)),
            "mean_interval_half_width_90": 6 / 143,
        },
        "full_plan": {
            "nonzero_weeks": 4,
            "weekly_difference_sample_sd": pytest.approx(sqrt(64 / 142)),
            "mean_interval_half_width_90": 12 / 143,
        },
    }


def test_position_spread_refuses_duplicate_weeks_and_empty_calibrations():
    points = [(s, gw, 0, 0, 0) for s, gw in FOLDS if gw != 2]
    with pytest.raises(ValueError, match="every inherited"):
        position_spread([*points[:-1], points[0]], changed_decisions=1)
    with pytest.raises(ValueError, match="changed decision"):
        position_spread(points, changed_decisions=0)
    with pytest.raises(ValueError, match="no score differences"):
        position_spread(points, changed_decisions=1)


def scores(a: int = 0, b: int = 0, c: int = 0) -> dict[int, int]:
    return {0: a, 17: b, 29: c}


def weeks() -> list[NoiseWeek]:
    return [
        NoiseWeek(season, gw, gw == 2, scores(), scores(), scores())
        for season in SEASONS
        for gw in (2, 3, 4)
    ]


def test_opening_is_excluded_and_zero_noise_retains_integer_resolution():
    rows = weeks()
    rows[0] = replace(rows[0], transfer=scores(-200, 100, 200), eleven_bench={}, full_plan={})
    summary = summarize_noise(rows)
    assert summary["openings_excluded"] == dict.fromkeys(SEASONS, 2)
    assert summary["pooled"]["weeks"] == 8
    for channel in ("transfer", "eleven_bench", "full_plan"):
        assert summary["pooled"][channel]["noise_envelope_90"] == 0
        assert summary["pooled"][channel]["smallest_mean_above_noise"] == 1 / 8
        assert summary["by_season"][SEASONS[0]][channel]["smallest_mean_above_noise"] == 1 / 2


def test_whole_week_draws_are_stratified_and_weight_weeks_equally():
    rows = [r for r in weeks() if (r.season, r.gameweek) != (SEASONS[0], 4)]
    # Constant differences within each season fix every whole-week resample.
    for i, r in enumerate(rows):
        shift = 7 if r.season == SEASONS[0] else 0
        rows[i] = replace(r, transfer=scores(-2, -2, -2 + shift))
    summary = summarize_noise(rows)
    transfer = summary["pooled"]["transfer"]
    assert [p["seeds"] for p in transfer["pairwise"]] == [[0, 17], [0, 29], [17, 29]]
    assert transfer["pairwise"][0]["interval_90"] == [0.0, 0.0]
    assert transfer["pairwise"][2] == {
        "seeds": [17, 29],
        "mean": 1.0,
        "interval_90": [1.0, 1.0],
        "nonzero_weeks": 1,
    }
    assert transfer["noise_envelope_90"] == 1
    assert transfer["smallest_mean_above_noise"] == 8 / 7
    assert summary["by_season"][SEASONS[0]]["transfer"]["noise_envelope_90"] == 7
    assert summary["pooled"]["eleven_bench"]["noise_envelope_90"] == 0
    assert summary == summarize_noise(list(reversed(rows)))


def test_uses_both_tails_of_every_seed_pair_and_keeps_channel_sign():
    rows = weeks()
    rows[1] = replace(rows[1], eleven_bench=scores(10, 20, -10), full_plan=scores(1, 2, 1))
    result = summarize_noise(rows)["by_season"][SEASONS[0]]
    pair = result["eleven_bench"]["pairwise"][-1]
    assert pair["mean"] == -15
    assert pair["interval_90"] == [-30, 0]
    assert result["eleven_bench"]["noise_envelope_90"] == 30
    assert result["eleven_bench"]["smallest_mean_above_noise"] == 30.5
    assert result["full_plan"]["noise_envelope_90"] == 1


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"season": "unknown"}, "development season"),
        ({"gameweek": 38 + 1}, "gameweek"),
        ({"gameweek": 2}, "Duplicate"),
        ({"opening": True}, "one opening"),
        ({"transfer": {0: 0, 17: 0}}, "three integer"),
        ({"full_plan": {0: 0, 17: True, 29: 0}}, "three integer"),
    ],
)
def test_refuses_incomplete_or_ambiguous_pairs(change, error):
    rows = weeks()
    rows[1] = replace(rows[1], **change)
    with pytest.raises(ValueError, match=error):
        summarize_noise(rows)

"""Decision gate, paired bootstrap and secondary player readings on synthetic folds."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from scripts import measure_advice_position_levels as measurement
from scripts._advice_position_report import FOLDS, POSITIONS, SEEDS, markdown, summarize

from squadopt.live.recommendation import project


@pytest.mark.parametrize("season", ["2021-22", "2022-23", "2023-24", "2024-25"])
def test_real_project_preserves_unstated_availability_and_changes_only_two_levels(
    season: str,
) -> None:
    rows = pd.DataFrame(
        {
            "player_id": [11, 12, 13, 14],
            "name": ["G", "D", "M", "F"],
            "position": ["GK", "DEF", "MID", "FWD"],
            "team_id": [1, 2, 3, 4],
            "price_tenths": [50, 52, 65, 80],
            "expected_points": [3.0, 2.5, 5.0, 4.0],
        }
    )
    chances = {11: 0.0, 13: 0.375, 14: 1.0}
    with patch.object(measurement, "project", wraps=project) as actual_project:
        arms = measurement.handoffs(rows, season, 10, chances)
    assert actual_project.call_count == 2
    for call in actual_project.call_args_list:
        (inputs,) = call.args
        assert inputs.season == season and inputs.deadline.gameweek == 10
        assert inputs.availability.empty
        assert list(inputs.availability) == ["player_id", "status", "chance_of_playing"]
        assert dict(call.kwargs["in_season"].appearance_probability) == chances
    control = arms["control"].set_index("player_id").sort_index()
    candidate = arms["candidate"].set_index("player_id").sort_index()
    assert control.expected_points.tolist() == [3.0, 2.5, 5.0, 4.0]
    assert candidate.expected_points.tolist() == pytest.approx([3.0 * 1.033, 2.5, 5.0, 4.0 * 1.091])
    pd.testing.assert_frame_equal(
        control.drop(columns="expected_points"), candidate.drop(columns="expected_points")
    )
    assert control.appearance_probability.loc[[11, 13, 14]].tolist() == [0.0, 0.375, 1.0]
    assert pd.isna(control.at[12, "appearance_probability"])


def test_fold_reader_bounds_season_before_opening_a_file() -> None:
    assert measurement.frozen.SEASONS == ("2021-22", "2022-23", "2023-24", "2024-25")
    with (
        patch.object(pd, "read_csv", side_effect=AssertionError("unbounded read")) as read,
        pytest.raises(ValueError, match="development season"),
    ):
        measurement.fold_reading(Path("2099-00-gw02.csv"), {})
    read.assert_not_called()


def population() -> list[dict]:
    rows = []
    for season, gw in sorted(FOLDS):
        arm = {
            "score": 40,
            "expected_sum": 20.0,
            "mse": 4.0,
            "rank": {p: {"n": 5, "r": 0.5} for p in POSITIONS},
            "squad": list(range(15)),
            "xi": list(range(11)),
            "bench": list(range(11, 15)),
            "captain": 0,
            "vice": 1,
            "budget": 20.0,
            "objective": 55.1,
            "solver_status": "OPTIMAL",
            "tie_break_completed": True,
        }
        rows.append(
            {
                "season": season,
                "gameweek": gw,
                "players": 20,
                "points": 30.0,
                "input_sha256": f"{gw:064x}",
                "arms": {"control": arm, "candidate": deepcopy(arm)},
            }
        )
    return rows


def test_strata_keep_each_seasons_mass_and_every_reproducible_seed() -> None:
    rows = population()
    for r in rows:
        r["arms"]["candidate"]["score"] += 8 if r["season"] == "2022-23" else 0
    doc = summarize(list(reversed(rows)))
    gate = doc["gate"]
    expected = 8 * 36 / 147
    assert gate["gain_mean"] == expected
    assert gate["passed"] is True
    assert gate["intervals_90"] == {str(s): [expected, expected] for s in SEEDS}
    assert doc["season_gains"]["2022-23"]["decisions"] == 36
    assert (gate["won"], gate["tied"], gate["lost"]) == (36, 111, 0)
    assert doc["folds"] == rows
    assert "**Passed.**" in markdown(doc)


def test_obey_both_mean_and_strict_lower_bound() -> None:
    rows = population()
    for r in rows:
        r["arms"]["candidate"]["score"] += 1
    assert summarize(rows)["gate"]["passed"] is False
    for r in rows:
        r["arms"]["candidate"]["score"] = r["arms"]["control"]["score"]
    rows[0]["arms"]["candidate"]["score"] += 300
    doc = summarize(rows)
    assert doc["gate"]["gain_mean"] > 1.5
    assert doc["gate"]["intervals_90"][str(SEEDS[0])][0] == 0
    assert doc["gate"]["passed"] is False
    assert "served forecast stays in place" in markdown(doc)


def test_secondary_readings_weight_weeks_and_within_position_pairs_as_registered() -> None:
    rows = population()
    control = rows[0]["arms"]["control"]
    rows[0]["players"] = 25
    rows[0]["arms"]["candidate"]["rank"]["GK"]["n"] = 10
    control["mse"] = 151.0
    control["expected_sum"] = 40.0
    control["rank"]["GK"] = {"n": 10, "r": -1.0}
    rows[1]["arms"]["control"]["rank"]["GK"]["r"] = None
    rows[0]["arms"]["candidate"]["captain"] = 2
    doc = summarize(rows)
    reading = doc["arms"]["control"]
    assert reading["weekly_mean_squared_error"] == 5.0
    assert reading["scored_per_expected"] == pytest.approx(30 * 147 / (20 * 146 + 40))
    assert reading["rank"]["GK"] == {
        "defined_weeks": 146,
        "paired_players": 735,
        "spearman": (145 * 5 * 0.5 - 10) / 735,
    }
    assert doc["changed"]["captain"] == doc["changed"]["any"] == 1
    assert doc["changed"]["fifteen"] == 0


def test_incomplete_duplicate_and_unproved_decisions_cannot_pass() -> None:
    rows = population()
    for bad in (rows[1:], [*rows[1:], rows[1]]):
        with pytest.raises(ValueError, match="147"):
            summarize(bad)
    rows[0]["arms"]["candidate"]["tie_break_completed"] = False
    with pytest.raises(ValueError, match="proved"):
        summarize(rows)

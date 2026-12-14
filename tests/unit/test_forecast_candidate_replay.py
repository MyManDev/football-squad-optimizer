import json
import math
import pickle
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from scripts import _forecast_replay_provenance as provenance_helper
from scripts._advice_regret import Plan
from scripts._forecast_replay_arms import REPLAY_VERSION, compose, conditional_points
from scripts._forecast_replay_checks import ESTIMATORS, input_digests, week_digests
from scripts._forecast_replay_defcon import MINIMUM_PLAYERS, WEIGHT_BOUNDS, prior_weight
from scripts._forecast_replay_markdown import _within, markdown
from scripts._forecast_replay_prepare import (
    CANDIDATES,
    ORACLES,
    POSITION_LEVEL_PRIOR_POINTS,
    _position_factors,
)
from scripts._forecast_replay_provenance import code_without_docstrings, work_provenance
from scripts._forecast_replay_report import (
    PROSPECTIVE_WEEKS,
    Z_ONE_SIDED,
    Z_POWER_80,
    _calibration,
    _capture_priced_states,
    _qualifies,
    build,
    paired,
    reading,
    seed_invariance,
    t_quantile,
    write_record,
)
from scripts._forecast_replay_solve import KINDS, SOLVER_SEEDS, _budgeted, scoring_week
from scripts._forecast_replay_weeks import REPLAY_WEEKS
from scripts.measure_forecast_candidate_replay import tasks

from squadopt.application.entries import EntryPicks
from squadopt.live.recommendation import (
    APPEARANCE_RETURN_MODEL_VERSIONS,
    IN_SEASON_CONTROL_MODEL_VERSIONS,
    InSeasonProjection,
)
from squadopt.prediction.component_dataset import FEATURE_CONTRACT_VERSION
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS, DefconRates

RECORD = (
    Path(__file__).resolve().parents[2] / "docs" / "research" / "forecast_candidate_replay.json"
)


def base(points=None, chances=None):
    return InSeasonProjection(
        season="2026-27",
        gameweek=10,
        source_snapshot_id="capture",
        model_name="components",
        model_version=COMPONENT_MODEL_VERSION,
        feature_contract_version=FEATURE_CONTRACT_VERSION,
        expected_points=points or {1: 2.0, 2: 3.0, 3: 1.5},
        appearance_probability=chances or {1: 0.5, 2: 0.75},
    )


def picks(**changes):
    values = {
        "entry_id": 1,
        "season": "2026-27",
        "gameweek": 3,
        "squad": tuple(range(1, 16)),
        "starting_xi": tuple(range(1, 12)),
        "captain": 1,
        "vice_captain": 2,
        "bank_tenths": 5,
        "free_transfers": 1,
        "chips_used": {},
        "purchase_prices": {},
        "purchase_prices_known": False,
        "squad_sell_value_tenths": None,
        "source_snapshot_id": "capture",
    }
    values.update(changes)
    return EntryPicks(**values)


def test_the_replay_label_is_never_a_served_version():
    assert REPLAY_VERSION not in DEFCON_SERVED_VERSIONS
    assert REPLAY_VERSION not in IN_SEASON_CONTROL_MODEL_VERSIONS
    assert REPLAY_VERSION not in APPEARANCE_RETURN_MODEL_VERSIONS


def test_the_conditional_mean_comes_back_from_the_served_numbers():
    projection = base()
    recovered = conditional_points(projection)
    assert recovered == {1: 4.0, 2: 4.0}
    numbers = compose(projection, dict(projection.appearance_probability or {}), recovered)
    assert numbers.expected_points == {1: 2.0, 2: 3.0, 3: 1.5}


def test_an_arm_keeps_direct_control_rows_and_floors_negative_points():
    numbers = compose(base(), {1: 1.0, 2: 0.2}, {1: -1.0, 2: 10.0})
    assert numbers.expected_points[1] == 0.0
    assert numbers.expected_points[2] == pytest.approx(2.0)
    assert numbers.expected_points[3] == 1.5
    assert numbers.appearance_probability == {1: 1.0, 2: 0.2}


def test_an_arm_must_model_the_same_players_with_a_probability():
    with pytest.raises(ValueError, match="exactly the players"):
        compose(base(), {1: 0.5}, {1: 4.0})
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        compose(base(), {1: 1.5, 2: 0.5}, {1: 4.0, 2: 4.0})


def test_a_state_without_prices_or_value_is_planned_on_market_prices():
    prices = {player: 40 + player for player in range(1, 16)}
    planned, budget = _budgeted(picks(), prices)
    assert budget == "market_prices"
    assert planned.purchase_prices_known
    assert dict(planned.purchase_prices) == prices
    recorded = picks(squad_sell_value_tenths=990)
    assert _budgeted(recorded, prices) == (recorded, "recorded")


def test_the_walk_forward_level_starts_at_one_and_carries_its_prior():
    assert set(_position_factors([]).values()) == {1.0}
    history = pd.DataFrame(
        {
            "position": ["GK", "GK", "MID"],
            "expected_points": [10.0, 10.0, 50.0],
            "total_points": [30, 10, 30],
        }
    )
    factors = _position_factors([history])
    prior = POSITION_LEVEL_PRIOR_POINTS
    assert factors["GK"] == pytest.approx((40 + prior) / (20 + prior))
    assert factors["MID"] == pytest.approx((30 + prior) / (50 + prior))
    assert factors["DEF"] == 1.0


def rows(differences_by_week):
    return [
        {
            "gameweek": gameweek,
            "member": member,
            "candidate": 50 + difference,
            "control": 50,
            "squad_changed": difference != 0,
            "decision_changed": difference != 0,
            "captain_changed": False,
            "proved": True,
        }
        for gameweek, differences in differences_by_week.items()
        for member, difference in enumerate(differences, 1)
    ]


def test_the_reading_is_a_ratio_of_sums_over_whole_weeks():
    result = reading(rows({4: [2, 0, 0], 5: [0, -1, 0], 6: [3, 0, 0]}))
    assert result["difference"] == 4
    assert result["mean"] == pytest.approx(4 / 9)
    assert (result["wins"], result["ties"], result["losses"]) == (2, 6, 1)
    assert result["weekly_difference"] == {"4": 2, "5": -1, "6": 3}
    low, high = result["interval_90"]
    assert -1 / 3 <= low <= result["mean"] <= high <= 1.0
    spread = pd.Series([2 / 3, -1 / 3, 1.0]).std(ddof=1)
    error = spread / math.sqrt(PROSPECTIVE_WEEKS)
    for level, z in Z_ONE_SIDED.items():
        assert result["minimum_detectable_gain_10_weeks"][level] == pytest.approx(
            (z + Z_POWER_80) * error
        )


def test_a_reading_refuses_a_repeated_member_week():
    doubled = rows({4: [1]}) * 2
    with pytest.raises(ValueError, match="Duplicate"):
        reading(doubled)


def result_row(captain, points):
    return {
        "points": points,
        "xi": [1, 2],
        "bench": [3],
        "captain": captain,
        "vice": 2,
        "bought": [],
        "sold": [],
    }


def test_seed_invariance_counts_member_weeks_not_seeds():
    results = {
        (gameweek, "arm", seed, "fixed"): {1: result_row(1, 10), 2: result_row(1, 8)}
        for gameweek in REPLAY_WEEKS
        for seed in SOLVER_SEEDS
    }
    results[(REPLAY_WEEKS[0], "arm", SOLVER_SEEDS[-1], "fixed")][2] = result_row(2, 8)
    assert seed_invariance(results, "arm", "fixed") == {
        "decisions_differing": 1,
        "points_differing": 0,
    }


def test_qualification_needs_every_seed_and_seed_free_decisions():
    passing = {"mean": 0.12, "interval_90": [0.01, 0.3]}
    short = {"mean": 0.09, "interval_90": [0.01, 0.3]}
    steady = {"decisions_differing": 0}
    assert _qualifies({"0": passing, "17": passing, "29": passing}, steady)
    assert not _qualifies({"0": passing, "17": short, "29": passing}, steady)
    assert not _qualifies({"0": passing, "17": passing, "29": passing}, {"decisions_differing": 1})


def test_qualification_needs_a_lower_endpoint_above_zero_at_every_seed():
    passing = {"mean": 0.12, "interval_90": [0.01, 0.3]}
    steady = {"decisions_differing": 0}
    for lower in (0.0, -0.01):
        wide = {"mean": 0.15, "interval_90": [lower, 0.3]}
        assert not _qualifies({"0": passing, "17": wide, "29": passing}, steady)


def rates_with(awards_by_player, appearances=10):
    players = {code: appearances for code in awards_by_player}
    return DefconRates(
        player_appearances=players,
        player_awards=dict(awards_by_player),
        position_appearances={"DEF": appearances * len(players)},
        position_awards={"DEF": sum(awards_by_player.values())},
    )


def test_identical_players_keep_the_declared_weight():
    rates = rates_with({code: 3 for code in range(1, 21)})
    positions = dict.fromkeys(range(1, 21), "DEF")
    assert prior_weight(rates, positions, "DEF") == WEIGHT_BOUNDS[1]


def test_a_real_spread_of_rates_lightens_the_prior_within_its_bounds():
    awards = {code: (0 if code % 2 else 8) for code in range(1, 21)}
    rates = rates_with(awards)
    positions = dict.fromkeys(range(1, 21), "DEF")
    weight = prior_weight(rates, positions, "DEF")
    assert WEIGHT_BOUNDS[0] <= weight < WEIGHT_BOUNDS[1]
    mean = 0.4
    between = (pd.Series([a / 10 for a in awards.values()]).var(ddof=1)) - mean * (1 - mean) / 10
    assert weight == pytest.approx(max(WEIGHT_BOUNDS[0], mean * (1 - mean) / between - 1))


def test_an_interior_spread_gives_the_moment_weight():
    awards = {code: (8 if code <= 10 else 24) for code in range(1, 21)}
    rates = rates_with(awards, appearances=40)
    positions = dict.fromkeys(range(1, 21), "DEF")
    mean = 0.4
    between = pd.Series([a / 40 for a in awards.values()]).var(ddof=1) - mean * (1 - mean) / 40
    expected = mean * (1 - mean) / between - 1
    assert WEIGHT_BOUNDS[0] < expected < WEIGHT_BOUNDS[1]
    assert prior_weight(rates, positions, "DEF") == pytest.approx(expected)
    assert expected == pytest.approx(5.647, abs=5e-4)


def test_too_few_players_keep_the_declared_weight():
    awards = {code: (0 if code % 2 else 8) for code in range(1, MINIMUM_PLAYERS)}
    rates = rates_with(awards)
    positions = dict.fromkeys(awards, "DEF")
    assert prior_weight(rates, positions, "DEF") == WEIGHT_BOUNDS[1]


def test_an_unproved_pair_is_set_aside_and_counted():
    paired_rows = rows({4: [2, 0], 5: [1, 1]})
    paired_rows[0]["proved"] = False
    result = reading(paired_rows)
    assert result["unproved_pairs_set_aside"] == 1
    assert result["decisions"] == 3
    assert result["difference"] == 2


def test_the_t_interval_and_the_conservative_power_come_from_the_weekly_means():
    result = reading(rows({4: [2, 0, 0], 5: [0, -1, 0], 6: [3, 0, 0]}))
    weekly = pd.Series([2 / 3, -1 / 3, 1.0])
    half = t_quantile(0.95, 2) * weekly.std(ddof=1) / math.sqrt(3)
    low, high = result["t_interval_90"]
    assert (low, high) == pytest.approx((weekly.mean() - half, weekly.mean() + half))
    floor = pd.Series([2, 0, 0, 0, -1, 0, 3, 0, 0]).std(ddof=1) / math.sqrt(3)
    assert result["independence_floor"] == pytest.approx(floor)
    spread = max(weekly.std(ddof=1), floor) / math.sqrt(PROSPECTIVE_WEEKS)
    degrees = PROSPECTIVE_WEEKS - 1
    assert result["minimum_detectable_gain_10_weeks_conservative"]["alpha_0.05"] == pytest.approx(
        (t_quantile(0.95, degrees) + t_quantile(0.80, degrees)) * spread
    )
    assert reading(rows({4: [1, 0]}))["t_interval_90"] is None


def control_row(points=50, seed=None):
    row = {**result_row(1, points), "proved": True}
    if seed is not None:
        row["seed"] = seed
    return row


def test_pairing_refuses_other_members_a_missing_seed_and_a_row_of_another_seed():
    results = {
        (gameweek, arm, 0, "fixed"): {1: control_row(), 2: control_row()}
        for gameweek in REPLAY_WEEKS
        for arm in ("control", "arm")
    }
    assert len(paired(results, "arm", 0, "fixed")) == 2 * len(REPLAY_WEEKS)
    other = dict(results)
    other[(REPLAY_WEEKS[0], "arm", 0, "fixed")] = {1: control_row(), 3: control_row()}
    with pytest.raises(ValueError, match="other members"):
        paired(other, "arm", 0, "fixed")
    with pytest.raises(ValueError, match="no fixed decisions at seed 17"):
        paired(results, "arm", 17, "fixed")
    shifted = dict(results)
    shifted[(REPLAY_WEEKS[-1], "control", 0, "fixed")] = {1: control_row(), 2: control_row(seed=17)}
    with pytest.raises(ValueError, match="ran at another"):
        paired(shifted, "arm", 0, "fixed")


def test_scoring_counts_a_missing_outcome_as_zero_and_charges_the_hit_once():
    positions = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    market = pd.DataFrame(
        {
            "player_id": range(1, 16),
            "position": positions,
            "team_id": range(1, 16),
            "price_tenths": [50] * 15,
            "expected_points": [2.0] * 15,
        }
    )
    xi = (1, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14)
    bench = (2, 7, 12, 15)
    played = [player for player in xi if player != 14]
    outcomes = pd.DataFrame(
        {
            "player_id": played,
            "total_points": [2] * len(played),
            "minutes": [90] * len(played),
            "card_participation": [False] * len(played),
        }
    )
    week = scoring_week(market, outcomes)
    assert week.points[14] == 0 and week.minutes[14] == 0
    plan = Plan(xi, bench, captain=3, vice=4, hit=4)
    # Ten starters scored 2 each, the captain's 2 count twice, and the hit is paid once.
    assert week.official(plan) == 10 * 2 + 2 - 4


def test_the_task_list_has_three_seeds_for_candidates_and_one_for_hindsight(tmp_path):
    planned = tasks(tmp_path, tmp_path)
    assert len(planned) == 572
    assert len(set(planned)) == len(planned)
    seeds: dict[str, set[int]] = {}
    for _, _, _, arm, seed, _ in planned:
        seeds.setdefault(arm, set()).add(seed)
    assert all(seeds[arm] == set(SOLVER_SEEDS) for arm in CANDIDATES)
    assert all(seeds[arm] == {SOLVER_SEEDS[0]} for arm in ORACLES)


def test_the_report_refuses_a_work_directory_with_a_missing_task(tmp_path):
    for gameweek in REPLAY_WEEKS:
        (tmp_path / f"week-{gameweek:02d}.pkl").write_bytes(pickle.dumps({}))
    results = tmp_path / "results"
    results.mkdir()
    for _, _, gameweek, arm, seed, kind in tasks(tmp_path, tmp_path)[1:]:
        document = {"gameweek": gameweek, "arm": arm, "seed": seed, "kind": kind, "rows": []}
        (results / f"gw{gameweek:02d}-{arm}-s{seed}-{kind}.json").write_text(json.dumps(document))
    with pytest.raises(ValueError, match="1 solve results are missing"):
        build(tmp_path)


def test_an_empty_class_has_no_ratio_and_the_record_refuses_nan(tmp_path):
    empty = pd.DataFrame({"expected_points": [], "total_points": []})
    assert _calibration(empty)["realized_per_forecast"] is None
    write_record(tmp_path / "record.json", {"ratio": None})
    assert json.loads((tmp_path / "record.json").read_text()) == {"ratio": None}
    with pytest.raises(ValueError):
        write_record(tmp_path / "bad.json", {"ratio": float("nan")})


def test_budget_labels_are_counted_by_week_and_must_agree_across_arms():
    results = {
        (4, "control", 0, "transfers"): {1: {"budget": "market_prices"}, 2: {"budget": "recorded"}},
        (4, "arm", 17, "transfers"): {1: {"budget": "market_prices"}, 2: {"budget": "recorded"}},
        (4, "arm", 0, "fixed"): {1: {"budget": "recorded"}, 2: {"budget": "recorded"}},
        (5, "control", 0, "transfers"): {1: {"budget": "recorded"}},
    }
    counts = _capture_priced_states(results)
    assert counts["4"] == 1 and counts["5"] == 0
    results[(5, "arm", 0, "transfers")] = {1: {"budget": "market_prices"}}
    with pytest.raises(ValueError, match="two budgets"):
        _capture_priced_states(results)


def test_a_docstring_change_keeps_the_code_and_a_statement_change_does_not():
    before = (
        b'"""Module."""\n\nWEIGHT = 20\n"""Weight."""\n\ndef f(x):\n    """Old."""\n    return x\n'
    )
    reworded = b'"""Other words."""\n\nWEIGHT = 20\n\ndef f(x):\n    """New."""\n    return x\n'
    changed = b'"""Module."""\n\nWEIGHT = 21\n\ndef f(x):\n    return x\n'
    assert code_without_docstrings(before) == code_without_docstrings(reworded)
    assert code_without_docstrings(before) != code_without_docstrings(changed)


def test_the_committed_page_is_the_committed_record_rendered():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    page = RECORD.with_suffix(".md").read_text(encoding="utf-8")
    assert markdown(record) == page

    def reversed_keys(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: reversed_keys(value[key]) for key in reversed(list(value))}
        if isinstance(value, list):
            return [reversed_keys(item) for item in value]
        return value

    assert markdown(reversed_keys(record)) == page


def test_the_page_puts_each_seed_reading_under_its_own_seed():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    record["solver_seeds"] = [5, 17, 29]
    for entry in record["candidates"].values():
        for kind in KINDS:
            readings = entry[kind]["by_seed"]
            readings["5"] = readings.pop("0")
            # Readings that differ by seed, held in text order: 17, 29, 5.
            entry[kind]["by_seed"] = {
                seed: {
                    **readings[seed],
                    "mean": int(seed) / 1000,
                    "t_interval_90": [int(seed) / 1000 - 1, int(seed) / 1000 + 1],
                    "weekly_mean_spread": 1 + int(seed) / 1000,
                }
                for seed in sorted(readings)
            }
    page = markdown(record)
    lines = page.splitlines()
    headers = [line for line in lines if line.startswith("| Arm | Seed")]
    assert len(headers) == 2
    for header in headers:
        names = [cell.strip() for cell in header.strip("|").split("|")]
        assert names[1:5] == ["Seed 5", "Seed 17", "Seed 29", "t interval, seed 5"]
        start = lines.index(header) + 2
        for row in lines[start : start + len(record["candidates"])]:
            cells = [cell.strip() for cell in row.strip("|").split("|")]
            for cell, seed in zip(cells[1:4], (5, 17, 29), strict=True):
                assert cell.startswith(f"+{seed / 1000:.3f} ")
            assert cells[4] == "[\u22120.995, +1.005]"
    assert "## Room left by one kind of perfect information (seed 5)" in lines
    assert "- Member-weeks whose decision differs between seeds 5, 17 and 29: " in page
    ranking = next(line for line in lines if line.startswith("Ranked by the lower endpoint"))
    assert ranking.startswith("Ranked by the lower endpoint on the plan with transfers (seed 5): ")
    ranked = ranking.split(": ", 1)[1].split("]. ", 1)[0].split("; ")
    assert len(ranked) == len(record["candidates"]) - 1
    assert {entry.split(" ")[1] for entry in ranked} == {"+0.005"}
    assert "spread of weekly mean differences here (seed 5) as known" in page
    for arm in record["candidates"]:
        for kind in KINDS:
            row = next(line for line in lines if line.startswith(f"| {arm} | {kind} | "))
            assert row.split(" | ")[2] == "1.005"
    assert "Players the control's own plans with transfers chose, seed 5:" in lines
    assert "seed 0" not in page.lower() and "seeds 0" not in page.lower()


def test_a_position_or_band_without_forecast_reads_n_a_on_the_page():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    diagnosis = record["diagnosis"]
    for rows in diagnosis["calibration_by_position"]["GK"].values():
        rows["realized_per_forecast"] = None
    diagnosis["calibration_by_forecast_band"]["6+"]["realized_per_forecast"] = None
    lines = markdown(record).splitlines()
    goalkeepers = next(line for line in lines if line.startswith("| GK | "))
    band = next(line for line in lines if line.startswith("| 6+ | "))
    assert goalkeepers.count("| n/a |") == 2
    assert band.endswith("| n/a |")


def test_a_stated_bound_never_falls_below_the_measured_difference():
    assert _within(0.0) == "exactly"
    assert _within(2.4202861936828413e-14) == "to within 2.5e-14"
    assert _within(1.3988810110276972e-14) == "to within 1.4e-14"
    assert _within(9.96e-14) == "to within 1.0e-13"


def test_a_prepare_stamp_counts_only_with_the_week_files_and_models_it_stamped(
    tmp_path, monkeypatch
):
    for name in ("training.pkl", *(f"models-{estimator}.pkl" for estimator in ESTIMATORS)):
        (tmp_path / name).write_bytes(name.encode())
    for gameweek in REPLAY_WEEKS:
        (tmp_path / f"week-{gameweek:02d}.pkl").write_bytes(bytes([gameweek]))
    weeks, inputs = week_digests(tmp_path, REPLAY_WEEKS), input_digests(tmp_path)

    def stamp(name, commit, **fields):
        (tmp_path / name).write_text(json.dumps({"repository_commit": commit * 40, **fields}))

    stamp("solved-at-a.json", "a")
    stamp("checked-at-b.json", "b", week_files=weeks, inputs=inputs, weeks={})
    stamp("prepared-at-c.json", "c", week_files=weeks, inputs=inputs)
    monkeypatch.setattr(
        provenance_helper, "table_code", lambda commit: {"compared_with": commit, "modules": {}}
    )
    assert work_provenance(tmp_path, {})[0]["preparing_commits"] == ["c" * 40]

    # The models replaced after the stamped prepare and checked again: the stamp no longer
    # names what the work directory holds, whatever its week files say.
    model = tmp_path / f"models-{ESTIMATORS[0]}.pkl"
    stamped_model = model.read_bytes()
    model.write_bytes(b"refitted")
    stamp("checked-at-b.json", "b", week_files=weeks, inputs=input_digests(tmp_path), weeks={})
    with pytest.raises(ValueError, match="No prepare stamp names the week files and models"):
        work_provenance(tmp_path, {})

    # The models back as stamped and one week file replaced, checked again: the same.
    model.write_bytes(stamped_model)
    (tmp_path / f"week-{REPLAY_WEEKS[0]:02d}.pkl").write_bytes(b"rebuilt")
    rebuilt = week_digests(tmp_path, REPLAY_WEEKS)
    assert input_digests(tmp_path) == inputs and rebuilt != weeks
    stamp("checked-at-b.json", "b", week_files=rebuilt, inputs=inputs, weeks={})
    with pytest.raises(ValueError, match="No prepare stamp names the week files and models"):
        work_provenance(tmp_path, {})

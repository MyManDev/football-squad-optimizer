"""The opt-in service solve keeps a full-market decision and its original metadata."""

from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pandas as pd
import pytest
from tests.unit.test_member_windows import ENTRY, _window_world  # noqa: F401

from squadopt.application import advice
from squadopt.application.advice import solve_window_plan, window_horizon
from squadopt.application.lineup_publication import lineup_decision_fields
from squadopt.optimization import SolverStatus
from squadopt.planning import optimizer
from squadopt.planning.models import FirstWeekOverlap
from squadopt.planning.native_highs import native_window_executor
from squadopt.platform.native_windows import execute_native_window


def _problem(world: dict[str, Any], window: int) -> tuple[Any, ...]:
    inputs, rules = world["inputs"], world["rules"]
    picks = world["provider"].picks(ENTRY, inputs.season, inputs.deadline.gameweek - 1)
    horizon = window_horizon(inputs, window, world["builder"])
    # Frozen synthetic lots too expensive to buy, ranked before the original players.
    # The affordable choices and the member's original purchase bases stay unchanged.
    rows = horizon.table.loc[horizon.table.player_id == horizon.table.player_id.min()]
    extra = [
        rows.assign(player_id=100 + i, name=f"Reserve {i}", price_tenths=5000, expected_points=0.0)
        for i in range(12)
    ]
    return (
        picks,
        inputs,
        rules,
        replace(horizon, table=pd.concat([horizon.table, *extra], ignore_index=True)),
    )


@pytest.mark.parametrize("window", [3, 5])
def test_reduced_service_window_retains_proved_plan(
    window_world: dict[str, Any], window: int
) -> None:
    args = _problem(window_world, window)
    full_n = args[-1].table.player_id.nunique()
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", False):
        control = solve_window_plan(*args, window=window)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", True):
        reduced = solve_window_plan(*args, window=window)
    assert "pool_before" not in control.diagnostics
    assert reduced.diagnostics["pool_reduction_eligible"] is True
    assert reduced.diagnostics["pool_reduction_applied"] is True
    assert reduced.diagnostics["pool_reduction_seconds"] >= 0
    assert reduced.diagnostics["pool_before"] == full_n
    assert 15 <= reduced.diagnostics["pool_after"] < full_n
    assert control.solver_status is reduced.solver_status is SolverStatus.OPTIMAL
    assert (
        control.diagnostics["tiebreak_completed"]
        is reduced.diagnostics["tiebreak_completed"]
        is True
    )
    assert reduced.horizon_fingerprint == control.horizon_fingerprint
    for key in (
        "horizon_fingerprint",
        "configuration_fingerprint",
        "chip_availability_fingerprint",
    ):
        assert reduced.diagnostics[key] == control.diagnostics[key]
    assert reduced.objective_value == control.objective_value
    for original, candidate in zip(control.weeks, reduced.weeks, strict=True):
        assert lineup_decision_fields(candidate) == lineup_decision_fields(original)
        for field in ("selected_squad", "transfers_in", "transfers_out"):
            pd.testing.assert_frame_equal(getattr(candidate, field), getattr(original, field))
        for field in (
            "bank_before_tenths",
            "bank_after_tenths",
            "free_transfers_before",
            "free_transfers_unused",
            "free_transfers_for_next_gameweek",
            "transfer_count",
            "paid_transfer_count",
            "transfer_hit_points",
            "discounted_objective_contribution",
            "chip",
        ):
            assert getattr(candidate, field) == getattr(original, field)


def test_native_verifies_reduced_primary(window_world: dict[str, Any]) -> None:
    with (
        native_window_executor(execute_native_window),
        patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", True),
    ):
        plan = solve_window_plan(*_problem(window_world, 3), window=3)
    assert plan.diagnostics["pool_reduction_applied"] is True
    assert plan.diagnostics["native_window"]["selected"] is True
    assert plan.diagnostics["tiebreak_completed"] is True


def test_reducer_abstention_keeps_full_service_answer(
    window_world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    args = _problem(window_world, 3)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", False):
        control = solve_window_plan(*args, window=3)
    monkeypatch.setattr(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", True)
    monkeypatch.setattr(optimizer, "reduced_player_indices", lambda *_args, **_kwargs: None)
    fallback = solve_window_plan(*args, window=3)
    assert fallback.diagnostics["pool_reduction_eligible"] is False
    assert fallback.diagnostics["pool_reduction_applied"] is False
    assert fallback.diagnostics["pool_before"] == fallback.diagnostics["pool_after"]
    assert fallback.objective_value == control.objective_value
    for before, after in zip(control.weeks, fallback.weeks, strict=True):
        assert lineup_decision_fields(before) == lineup_decision_fields(after)
        assert before.transfers_in.equals(after.transfers_in)
        assert before.transfers_out.equals(after.transfers_out)


def test_retained_players_keep_every_full_tie_coefficient(
    window_world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshots = []
    add_tiebreak = optimizer._add_tiebreak

    def capture(artifacts: Any, *args: Any) -> None:
        add_tiebreak(artifacts, *args)
        objective = artifacts.model.proto.objective
        weights = dict(zip(objective.vars, objective.coeffs, strict=True))
        snapshots.append(
            {
                (w, player, role): weights.get(family[w][i].index, 0)
                for w, week in enumerate(artifacts.players_by_week)
                for i, player in enumerate(week.player_id)
                for role, family in (
                    ("fifteen", artifacts.squad_vars),
                    ("eleven", artifacts.starter_vars),
                    ("captain", artifacts.captain_vars),
                )
            }
        )

    monkeypatch.setattr(optimizer, "_add_tiebreak", capture)
    args = _problem(window_world, 3)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", False):
        solve_window_plan(*args, window=3)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", True):
        solve_window_plan(*args, window=3)
    full, reduced = snapshots
    assert reduced.keys() < full.keys()
    assert all(weight == full[key] for key, weight in reduced.items())


def test_variants_and_one_week_stay_on_original_path(window_world: dict[str, Any]) -> None:
    args = _problem(window_world, 3)
    first = args[-1].table
    one_week = replace(args[-1], table=first.loc[first.gameweek == first.gameweek.min()])
    rival = FirstWeekOverlap(player_ids=frozenset(args[0].starting_xi), minimum=1)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", True):
        weighted = solve_window_plan(*args, window=3, weighted_points=True)
        overlapped = solve_window_plan(*args, window=3, first_week_overlap=rival)
        short = solve_window_plan(*args[:3], one_week, window=1)
    with patch.object(advice, "SERVICE_WINDOW_POOL_REDUCTION_ENABLED", False):
        plain = solve_window_plan(*args, window=3)
    assert all(
        "pool_before" not in plan.diagnostics for plan in (weighted, overlapped, short, plain)
    )

"""A longer window under a Top 100 weight, for the device: its inputs and reference answers.

The weeks file states each week's weighted points; the references are the service's own
documents for the same member, window and weight (``advise_window_with_top100``), priced
against the member's pure-points window. Synthetic live data only.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from tests.unit.test_device_plan_fixture import _same
from tests.unit.test_device_plan_horizon import (
    SEASON,
    held_member,
    horizon_world,
    member_picks,
    moves_are_unique,
)
from tests.unit.test_league_views import _Provider

from squadopt.application import advice_variants
from squadopt.application.advice import AdviseEntryRequest, advise_entry
from squadopt.application.advice_variants import advise_window_with_top100, weighted_horizon
from squadopt.application.device_plan import (
    device_plan_entry,
    device_plan_horizon,
    device_plan_table,
)
from squadopt.application.top100_weight import TOP100_WEIGHTS, Top100Counts
from squadopt.optimization import OptimizationConfig
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.planning import optimizer as server_model

FIXTURE = Path(__file__).resolve().parents[2] / "web/src/fixtures/device-plan/horizons-top100.json"
#: The lightest setting and the heaviest.
WEIGHTS = (5, 50)
PRESENTED = (
    "window",
    "moves",
    "transfer_hit_points",
    "expected_gain_vs_hold",
    "expected_own_points",
    "expected_points_cost",
    "expected_points_cost_ceiling",
    "control_solver_status",
    "top100",
    "captain",
    "vice_captain",
    "starting_xi",
    "bench",
    "plan_weeks",
)


def top100_counts(world: dict[str, Any]) -> Top100Counts:
    """A spread of start counts: some players the cohort backs to a man, some nobody starts."""

    players = sorted(int(player) for player in world["projection"].table.player_id)
    counts = {player: (player * 37) % 101 for player in players}
    for player in players[::5]:
        counts[player] = 0
    counts.update({1010: 100, 1017: 100, 1023: 95, 1024: 0})
    return Top100Counts(
        counts={player: count for player, count in counts.items() if count > 0},
        table_sha256="synthetic-top100-counts",
        cohort_snapshot_id="synthetic-cohort",
        picks_snapshot_id=str(world["inputs"].snapshot_id),
        picks_gameweek=1,
    )


def build_top100_horizon_fixture(root: Path) -> dict[str, Any]:
    world = horizon_world(root)
    inputs, projection, rules = (world[key] for key in ("inputs", "projection", "rules"))
    counts = top100_counts(world)
    horizon = device_plan_horizon(inputs, projection, rules, world["builder"], top100=counts)
    document = device_plan_table(
        inputs, projection, rules, league_id=9, horizon=horizon, top100=counts
    )
    scale = OptimizationConfig().expected_points_scale
    members = []
    for entry_id, free in enumerate((0, 1), start=1):
        held = held_member(world, free)
        common = {
            "provider": _Provider({entry_id: member_picks(world, held, entry_id)}),
            "inputs": inputs,
            "projection": projection,
            "rules": rules,
        }
        references = {}
        for window in (3, 5):
            request = AdviseEntryRequest(
                season=SEASON, gameweek=2, league_id=9, entry_id=entry_id, window=window
            )
            control = advise_entry(request, **common, horizon_builder=world["builder"])
            for weight in WEIGHTS:
                built: list[Any] = []
                plans: list[Any] = []
                build, solve = server_model._build_model, advice_variants.solve_window_plan

                def capture_model(*args: Any, _build: Any = build, _built: Any = built, **kw: Any):
                    _built.append(_build(*args, **kw))
                    return _built[-1]

                def capture_plan(*args: Any, _solve: Any = solve, _plans: Any = plans, **kw: Any):
                    _plans.append(_solve(*args, **kw))
                    return _plans[-1]

                with (
                    patch.object(server_model, "_build_model", side_effect=capture_model),
                    patch.object(advice_variants, "solve_window_plan", side_effect=capture_plan),
                ):
                    payload = advise_window_with_top100(
                        request,
                        weight=weight,
                        counts=counts,
                        **common,
                        horizon_builder=world["builder"],
                        control_payload=control,
                    ).payload
                plan = plans[-1]
                primary = round(
                    plan.diagnostics["scaled_model_objective_value"]
                    * plan.diagnostics["objective_weight_scale"]
                    * scale
                )
                references[f"{window}:{weight}"] = {
                    "objective_scaled": primary,
                    "unique_moves": moves_are_unique(built[-1], plan, primary),
                    "tiebreak_completed": plan.diagnostics["tiebreak_completed"],
                    "solver_status": payload["solver_status"],
                    "control_plan_weeks": control["plan_weeks"],
                    "presentation": {field: payload.get(field) for field in PRESENTED},
                    "weeks": [
                        {
                            "gameweek": week.gameweek,
                            "squad": week.selected_squad.player_id.tolist(),
                            "starting_xi": week.starting_xi.player_id.tolist(),
                            "captain": int(week.captain.player_id),
                            "transfers_in": week.transfers_in.player_id.tolist(),
                            "transfers_out": week.transfers_out.player_id.tolist(),
                            "bank_after_tenths": week.bank_after_tenths,
                            "free_transfers_before": week.free_transfers_before,
                            "free_transfers_after": week.free_transfers_for_next_gameweek,
                            "transfer_hit_points": week.transfer_hit_points,
                        }
                        for week in plan.weeks
                    ],
                }
        members.append(
            {
                "entry_id": entry_id,
                "entry": device_plan_entry(
                    inputs, projection, held, rules, horizon=horizon, top100=counts
                ),
                "reference": references,
            }
        )
    return {"document": document, "members": members}


def test_every_week_states_the_points_the_weighted_window_is_solved_on(tmp_path: Path) -> None:
    world = horizon_world(tmp_path)
    inputs, projection, rules = (world[key] for key in ("inputs", "projection", "rules"))
    counts = top100_counts(world)
    plain = device_plan_horizon(inputs, projection, rules, world["builder"])
    horizon = device_plan_horizon(inputs, projection, rules, world["builder"], top100=counts)
    assert plain is not None and horizon is not None
    base = world["builder"]((2, 3, 4, 5, 6))
    table = device_plan_table(inputs, projection, rules, league_id=9, top100=counts)
    scale = OptimizationConfig().expected_points_scale
    weights = [weight for weight in TOP100_WEIGHTS if weight]
    for weight in weights:
        weighted = weighted_horizon(base, counts.counts, weight).table
        for week in horizon["weeks"]:
            rows = weighted.loc[weighted.gameweek.eq(week["gameweek"])].sort_values("player_id")
            assert [player["top100_scaled"][str(weight)] for player in week["players"]] == [
                scale_expected_points(points, scale) for points in rows.expected_points.tolist()
            ]
    # The first week's are the table's own, so a one-week and a longer choice agree on it.
    assert [player["top100_scaled"] for player in horizon["weeks"][0]["players"]] == [
        player["top100_scaled"] for player in table["players"]
    ]
    # Nothing else moves: without the weighted points the file is the plain one.
    for week in horizon["weeks"]:
        for player in week["players"]:
            assert set(player.pop("top100_scaled")) == {str(weight) for weight in weights}
    assert horizon == plain


def test_a_member_block_says_whether_its_weeks_state_the_weighted_points(tmp_path: Path) -> None:
    world = horizon_world(tmp_path)
    inputs, projection, rules = (world[key] for key in ("inputs", "projection", "rules"))
    counts = top100_counts(world)
    held = held_member(world, 1)
    plain = device_plan_horizon(inputs, projection, rules, world["builder"])
    weighted = device_plan_horizon(inputs, projection, rules, world["builder"], top100=counts)

    def block(**given: Any) -> Any:
        return device_plan_entry(inputs, projection, held, rules, **given).get("horizon")

    assert block(horizon=weighted, top100=counts) == {"windows": [3, 5], "top100": True}
    # Weeks without the weighted points, or a member without the counts, offer no weight
    # over a longer window: the page asks the service for it as before.
    assert block(horizon=plain, top100=counts) == {"windows": [3, 5]}
    assert block(horizon=weighted) == {"windows": [3, 5]}
    assert block(top100=counts) is None


def test_recorded_weighted_windows_are_the_service_documents(tmp_path: Path) -> None:
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert _same(recorded, build_top100_horizon_fixture(tmp_path)) == []


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        FIXTURE.write_text(
            json.dumps(build_top100_horizon_fixture(Path(temporary) / "reference"), indent=2)
            + "\n",
            encoding="utf-8",
        )

"""A longer window with a chip played in its first week, for the device: reference answers.

The references are the service's own documents for the same member, window and chip
(``advise_chip_strategy`` with a named chip, forced into the decided week). The weeks file
needs nothing new: a chip changes the rules of its week, not the points. Synthetic live data
only.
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

from squadopt.application import advice_chip_strategy
from squadopt.application.advice import AdviseEntryRequest
from squadopt.application.advice_chip_strategy import advise_chip_strategy
from squadopt.application.device_plan import (
    device_plan_entry,
    device_plan_horizon,
    device_plan_table,
)
from squadopt.live.transfers import member_window_policy
from squadopt.optimization import OptimizationConfig
from squadopt.planning import optimizer as server_model

FIXTURE = Path(__file__).resolve().parents[2] / "web/src/fixtures/device-plan/horizons-chip.json"
CHIPS = ("bboost", "3xc", "wildcard", "freehit")
#: Every chip once, playable from the first gameweek to the last.
CHIP_RULES = [
    {"name": name, "number": 1, "start_event": 1, "stop_event": 38, "chip_type": kind}
    for name, kind in (
        ("bboost", "team"),
        ("3xc", "team"),
        ("wildcard", "transfer"),
        ("freehit", "transfer"),
    )
]
PRESENTED = (
    "window",
    "moves",
    "transfer_hit_points",
    "expected_gain_vs_hold",
    "expected_own_points",
    "chip",
    "chip_strategy",
    "captain",
    "vice_captain",
    "starting_xi",
    "bench",
    "plan_weeks",
)
#: What a document states of the chip alone: the same in every optimal plan.
SHARED = ("window", "chip", "chip_strategy")


def build_chip_horizon_fixture(root: Path) -> dict[str, Any]:
    """The service's documents, with only what every optimal plan shares where the moves are
    not unique: two plans can then tie on the objective and on every rank sum, and which of
    them a solver returns differs between machines."""

    world = horizon_world(root, chips=CHIP_RULES)
    inputs, projection, rules = (world[key] for key in ("inputs", "projection", "rules"))
    horizon = device_plan_horizon(inputs, projection, rules, world["builder"])
    document = device_plan_table(inputs, projection, rules, league_id=9, horizon=horizon)
    scale = OptimizationConfig().expected_points_scale
    rank = {int(player["id"]): index for index, player in enumerate(document["players"])}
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
            for chip in CHIPS:
                built: list[Any] = []
                plans: list[Any] = []
                build = server_model._build_model
                solve = advice_chip_strategy.plan_transfer_horizon

                def capture_model(*args: Any, _build: Any = build, _built: Any = built, **kw: Any):
                    _built.append(_build(*args, **kw))
                    return _built[-1]

                def capture_plan(*args: Any, _solve: Any = solve, _plans: Any = plans, **kw: Any):
                    _plans.append(_solve(*args, **kw))
                    return _plans[-1]

                with (
                    patch.object(server_model, "_build_model", side_effect=capture_model),
                    patch.object(
                        advice_chip_strategy, "plan_transfer_horizon", side_effect=capture_plan
                    ),
                ):
                    payload = advise_chip_strategy(
                        request,
                        chip=chip,
                        top100_weight=0,
                        **common,
                        horizon_builder=world["builder"],
                    )
                plan, _policy = plans[-1]
                # The chip search is the last model built: the one whose first week must
                # play the chip.
                searched = next(model for model in reversed(built) if chip in model.chip_vars[0])
                primary = round(
                    plan.diagnostics["scaled_model_objective_value"]
                    * plan.diagnostics["objective_weight_scale"]
                    * scale
                )
                unique = moves_are_unique(searched, plan, primary)
                references[f"{window}:{chip}"] = {
                    "objective_scaled": primary,
                    "unique_moves": unique,
                    "tiebreak_completed": plan.diagnostics["tiebreak_completed"],
                    "solver_status": payload["solver_status"],
                    # The three tie-break sums, by each player's place in the table.
                    "tiers": [
                        sum(rank[int(week.captain.player_id)] for week in plan.weeks),
                        sum(
                            rank[int(player)]
                            for week in plan.weeks
                            for player in week.starting_xi.player_id.tolist()
                        ),
                        sum(
                            rank[int(player)]
                            for week in plan.weeks
                            for player in week.selected_squad.player_id.tolist()
                        ),
                    ],
                    "chips": [week.chip for week in plan.weeks],
                    "presentation": {
                        field: payload.get(field) for field in (PRESENTED if unique else SHARED)
                    },
                    "weeks": []
                    if not unique
                    else [
                        {
                            "gameweek": week.gameweek,
                            "chip": week.chip,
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
                "entry": device_plan_entry(inputs, projection, held, rules, horizon=horizon),
                "reference": references,
            }
        )
    return {"document": document, "members": members}


def test_a_rebuilt_week_keeps_the_free_transfers_the_device_assumes(tmp_path: Path) -> None:
    """The device's window model writes this rule in; the weeks file does not state it."""

    world = horizon_world(tmp_path, chips=CHIP_RULES)
    policy = member_window_policy(world["rules"], gameweek=2, transfer_cap=1, weeks=5)
    assert policy.wildcard_preserves_free_transfers is True


def test_recorded_chip_windows_are_the_service_documents(tmp_path: Path) -> None:
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert _same(recorded, build_chip_horizon_fixture(tmp_path)) == []


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        FIXTURE.write_text(
            json.dumps(build_chip_horizon_fixture(Path(temporary) / "reference"), indent=2) + "\n",
            encoding="utf-8",
        )

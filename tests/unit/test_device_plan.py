"""The published device-plan inputs are the inputs the server's own solver was given.

Pinned by rebuilding the problem from the two published documents alone, solving it with
the repository's planner, and comparing with the advice the same build published.
"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import tests.unit.test_live_transfers as world_module
from tests.unit.test_league_views import (
    DISCRETIONARY_SQUAD,
    _discretionary_projection,
    _legal_squad,
    _member_picks,
    _Provider,
    _world_context,
)

from squadopt.application.device_plan import (
    DEVICE_PLAN_CONTRACT_VERSION,
    DEVICE_PLAN_DOCUMENT,
    DEVICE_PLAN_TABLE_CONTRACT_VERSION,
    captured_availability,
    device_plan_capture_table,
    device_plan_entry,
    device_plan_table,
)
from squadopt.application.entries import EntryPicks, EntryRegistration, held_squad_from_picks
from squadopt.application.league_views import build_league_views
from squadopt.contracts.handoff_versions import (
    COMPONENT_FEATURE_CONTRACT_VERSION,
    DEFCON_SERVED_VERSIONS,
)
from squadopt.data.capture_inputs import InSeasonProjection
from squadopt.data.errors import DataSourceError
from squadopt.data.snapshots import read_snapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD, element_prices, player_codes
from squadopt.live.recommendation import project, read_projection_handoff
from squadopt.live.rules import rules_to_dict
from squadopt.live.transfers import (
    MEMBER_PLANNING_POLICY,
    member_planning_inputs,
    modelled_carried_transfer_values,
)
from squadopt.optimization import OptimizationConfig
from squadopt.optimization.coefficients import objective_coefficients, scale_expected_points
from squadopt.planning import (
    InitialSquadState,
    PlanningHorizon,
    TransferPlanningConfig,
    optimize_transfer_plan,
)
from squadopt.planning.pricing import sell_price_tenths
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS
from squadopt.prediction.appearance_return import return_removed_appearances


@pytest.fixture(name="world")
def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The shared world whose bootstrap carries ``cost_change_start``, as a real one does,
    so the per-capture device-plan table can read each player's start price."""

    return world_module.build_world(tmp_path, start_prices=True)


def _prices(projection: Any) -> dict[int, int]:
    return {
        int(v): int(p)
        for v, p in zip(
            projection.table["player_id"], projection.table["price_tenths"], strict=True
        )
    }


def _rebuilt_picks(world: dict[str, Any]) -> EntryPicks:
    """The fixture member with the prices paid rebuilt: 1001 bought 0.3 below its price
    now, 1013 0.3 below and 1021 0.2 above it, the rest at today's prices."""

    _, projection, _ = _world_context(world)
    prices = _prices(projection)
    picks = _member_picks(world, 101, _legal_squad(world))
    paid = {player: prices[player] for player in picks.squad}
    paid.update({1001: prices[1001] - 3, 1013: prices[1013] - 3, 1021: prices[1021] + 2})
    return replace(
        picks,
        purchase_prices=paid,
        purchase_prices_known=True,
        squad_sell_value_tenths=sum(
            sell_price_tenths(prices[player], paid[player]) for player in picks.squad
        ),
    )


def _build(
    world: dict[str, Any], out: Path, picks: EntryPicks | None = None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    inputs, projection, rules = _world_context(world)
    squad = _legal_squad(world)
    build_league_views(
        _Provider({101: picks or _member_picks(world, 101, squad)}),
        (EntryRegistration(101, "member-a", "2026-08-23T00:00:00Z"),),
        inputs,
        projection,
        rules,
        league_id=352490,
        league_name="Test League",
        out_dir=out,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
    )
    shared = json.loads((out / DEVICE_PLAN_DOCUMENT).read_text(encoding="utf-8"))
    entry = json.loads((out / "entries" / "101.json").read_text(encoding="utf-8"))
    advice = json.loads(
        (out / "advice" / "101" / "saf-puan" / "1.json").read_text(encoding="utf-8")
    )
    return shared, entry, advice


def test_the_shared_document_carries_the_table_in_solver_order_with_the_solver_s_numbers(
    world: dict[str, Any], tmp_path: Path
) -> None:
    inputs, projection, rules = _world_context(world)
    shared, entry, _ = _build(world, tmp_path / "league")

    assert shared["contract_version"] == "provisional_league_ui_v1"
    payload = shared["payload"]
    assert payload["contract_version"] == DEVICE_PLAN_CONTRACT_VERSION
    assert payload["source_snapshot_id"] == inputs.snapshot_id
    assert (payload["season"], payload["gameweek"]) == (inputs.season, 2)
    # The table, in the order the solver breaks ties by.
    assert [p["id"] for p in payload["players"]] == [
        int(v) for v in projection.table["player_id"].tolist()
    ]
    expected = objective_coefficients(
        projection.table["expected_points"].tolist(), OptimizationConfig()
    )
    assert [tuple(p["coefficients"]) for p in payload["players"]] == list(expected)
    rules_out = payload["rules"]
    settings = OptimizationConfig()
    assert rules_out["squad_size"] == settings.squad_size
    assert rules_out["expected_points_scale"] == settings.expected_points_scale
    assert rules_out["max_free_transfers"] == rules.transfers.max_free_transfers
    assert rules_out["hit_points_charged"] == 4.0
    # The caution margin, as a literal and as the planner's own scaling of the policy.
    assert rules_out["hit_cost_scaled"] == 8000
    assert rules_out["hit_cost_scaled"] == scale_expected_points(
        MEMBER_PLANNING_POLICY["transfer_hit_cost_points"], rules_out["expected_points_scale"]
    )
    # What a carried free transfer is worth to this week's decision: a point for each
    # after the first under the policy, and beside it the model's values in the same
    # shape, which no server plan is priced on.
    assert rules_out["banked_values_scaled"] == [0, 1000, 1000, 1000, 1000]
    assert rules_out["banked_values_model_scaled"] == [0, 2900, 2480, 2110, 1650]
    assert rules_out["banked_values_model_scaled"] == [
        scale_expected_points(value, rules_out["expected_points_scale"])
        for value in modelled_carried_transfer_values(2, rules.transfers.max_free_transfers)
    ]
    ids = [p["id"] for p in payload["players"]]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)

    # The member's side: the fifteen, the spending power, the free transfers, a sale
    # price for each held player and for nobody else.
    block = entry["payload"]["device_plan"]
    held = held_squad_from_picks(
        _member_picks(world, 101, _legal_squad(world)),
        current_prices={
            int(v): int(p)
            for v, p in zip(
                projection.table["player_id"], projection.table["price_tenths"], strict=True
            )
        },
    )
    prepared = member_planning_inputs(inputs, projection, held, rules)
    assert block["held"] == list(held.squad_player_ids)
    assert block["bank_tenths"] == prepared.bank_tenths
    assert block["free_transfers"] == prepared.free_transfers
    assert block["sell_tenths"] == {
        str(p): prepared.sell_prices_tenths[p] for p in held.squad_player_ids
    }


@pytest.mark.parametrize("rebuilt", [False, True])
def test_the_two_documents_alone_rebuild_the_problem_the_published_plan_solved(
    world: dict[str, Any], tmp_path: Path, rebuilt: bool
) -> None:
    """Numbers from the documents, the repository's solver, the published answer: for a
    member planned on the stated worth, and for one whose purchase prices were rebuilt."""

    picks = _rebuilt_picks(world) if rebuilt else None
    shared, entry, advice = _build(world, tmp_path / "league", picks)
    payload, block = shared["payload"], entry["payload"]["device_plan"]
    rules_out = payload["rules"]
    sell = {int(k): v for k, v in block["sell_tenths"].items()}
    horizon = PlanningHorizon(
        pd.DataFrame(
            {
                "gameweek": payload["gameweek"],
                "player_id": [p["id"] for p in payload["players"]],
                "name": [p["name"] for p in payload["players"]],
                "team_id": [p["team"] for p in payload["players"]],
                "position": [p["position"] for p in payload["players"]],
                "buy_price_tenths": [p["buy_tenths"] for p in payload["players"]],
                "sell_price_tenths": [
                    sell.get(p["id"], p["buy_tenths"]) for p in payload["players"]
                ],
                "expected_points": [p["expected_points"] for p in payload["players"]],
            }
        )
    )
    transfer = TransferPlanningConfig(
        max_free_transfers=rules_out["max_free_transfers"],
        transfer_hit_cost_points=rules_out["hit_cost_scaled"] / rules_out["expected_points_scale"],
        hit_points_charged=rules_out["hit_points_charged"],
        banked_transfer_value_points=0.0,
        horizon_discount_factor=1.0,
        chip_holding_value_points={},
    )
    plan = optimize_transfer_plan(
        horizon,
        InitialSquadState(
            tuple(block["held"]),
            bank_tenths=block["bank_tenths"],
            free_transfers=block["free_transfers"],
        ),
        OptimizationConfig(),
        transfer,
    )
    week = plan.weeks[0]
    published = advice["payload"]
    assert published["solver_status"] == "OPTIMAL"
    assert sorted(int(v) for v in week.transfers_in["player_id"]) == sorted(
        m["player_in"]["player_id"] for m in published["moves"]
    )
    assert sorted(int(v) for v in week.transfers_out["player_id"]) == sorted(
        m["player_out"]["player_id"] for m in published["moves"]
    )
    assert int(week.captain["player_id"]) == published["captain"]["player_id"]
    assert sorted(int(v) for v in week.starting_xi["player_id"]) == sorted(
        p["player_id"] for p in published["starting_xi"]
    )
    assert (
        published["transfer_hit_points"]
        == max(0, len(published["moves"]) - block["free_transfers"])
        * rules_out["hit_points_charged"]
    )


def test_the_member_block_carries_the_spending_power_not_the_raw_numbers(
    world: dict[str, Any],
) -> None:
    """A stated sale value below the priced total takes the bank first, then every price."""

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    prices = {
        int(v): int(p)
        for v, p in zip(
            projection.table["player_id"], projection.table["price_tenths"], strict=True
        )
    }
    assert picks.bank_tenths == 5 and picks.squad_sell_value_tenths is not None
    short = replace(picks, squad_sell_value_tenths=picks.squad_sell_value_tenths - 12)
    block = device_plan_entry(
        inputs, projection, held_squad_from_picks(short, current_prices=prices), rules
    )
    assert block is not None
    # Shortfall 12: the bank of 5 is withheld first, the remaining 7 comes off every price.
    assert block["bank_tenths"] == 0
    assert block["sell_tenths"] == {str(p): prices[p] - 7 for p in picks.squad}
    assert block["free_transfers"] == 1


def test_a_member_with_rebuilt_purchase_prices_gets_the_raw_bank_and_the_rules_prices(
    world: dict[str, Any], tmp_path: Path
) -> None:
    """Nothing is withheld where what was paid is known: the bank is the bank, and each
    sale price is the rule's (1001 risen 0.3 keeps 0.1 of it, 1013 the same, 1021 fell)."""

    _, projection, _ = _world_context(world)
    prices = _prices(projection)
    picks = _rebuilt_picks(world)
    _, entry, _ = _build(world, tmp_path / "league", picks)
    block = entry["payload"]["device_plan"]
    assert block["bank_tenths"] == picks.bank_tenths == 5
    assert block["sell_tenths"] == {
        str(p): sell_price_tenths(prices[p], picks.purchase_prices[p]) for p in picks.squad
    }
    assert (block["sell_tenths"]["1001"], block["sell_tenths"]["1021"]) == (
        prices[1001] - 2,
        prices[1021],
    )
    assert entry["payload"]["spendable_budget_tenths"] == 5 + sum(block["sell_tenths"].values())


def test_the_published_caution_margin_is_the_one_that_decides_the_plan(
    world: dict[str, Any], tmp_path: Path
) -> None:
    """On a squad whose second upgrade straddles the margin, 8.0 declines it and 4.0 buys it."""

    inputs, projection, rules = _world_context(world)
    tuned = _discretionary_projection(projection)
    out = tmp_path / "league"
    build_league_views(
        _Provider({101: _member_picks(world, 101, list(DISCRETIONARY_SQUAD))}),
        (EntryRegistration(101, "member-a", "2026-08-23T00:00:00Z"),),
        inputs,
        tuned,
        rules,
        league_id=352490,
        league_name="Test League",
        out_dir=out,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
    )
    shared = json.loads((out / DEVICE_PLAN_DOCUMENT).read_text(encoding="utf-8"))["payload"]
    block = json.loads((out / "entries" / "101.json").read_text(encoding="utf-8"))["payload"][
        "device_plan"
    ]
    published = json.loads(
        (out / "advice" / "101" / "saf-puan" / "1.json").read_text(encoding="utf-8")
    )["payload"]
    assert len(published["moves"]) == 1  # the free upgrade; the priced one is declined

    def solve_with(hit_cost_points: float) -> list[int]:
        sell = {int(k): v for k, v in block["sell_tenths"].items()}
        horizon = PlanningHorizon(
            pd.DataFrame(
                {
                    "gameweek": shared["gameweek"],
                    "player_id": [p["id"] for p in shared["players"]],
                    "name": [p["name"] for p in shared["players"]],
                    "team_id": [p["team"] for p in shared["players"]],
                    "position": [p["position"] for p in shared["players"]],
                    "buy_price_tenths": [p["buy_tenths"] for p in shared["players"]],
                    "sell_price_tenths": [
                        sell.get(p["id"], p["buy_tenths"]) for p in shared["players"]
                    ],
                    "expected_points": [p["expected_points"] for p in shared["players"]],
                }
            )
        )
        plan = optimize_transfer_plan(
            horizon,
            InitialSquadState(
                tuple(block["held"]),
                bank_tenths=block["bank_tenths"],
                free_transfers=block["free_transfers"],
            ),
            OptimizationConfig(),
            TransferPlanningConfig(
                max_free_transfers=shared["rules"]["max_free_transfers"],
                transfer_hit_cost_points=hit_cost_points,
                hit_points_charged=shared["rules"]["hit_points_charged"],
                banked_transfer_value_points=0.0,
                horizon_discount_factor=1.0,
                chip_holding_value_points={},
            ),
        )
        return sorted(int(v) for v in plan.weeks[0].transfers_in["player_id"])

    published_hit = shared["rules"]["hit_cost_scaled"] / shared["rules"]["expected_points_scale"]
    assert solve_with(published_hit) == sorted(
        m["player_in"]["player_id"] for m in published["moves"]
    )
    assert len(solve_with(4.0)) == 2


def test_a_member_the_live_path_refuses_publishes_no_block(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    prices = {
        int(v): int(p)
        for v, p in zip(
            projection.table["player_id"], projection.table["price_tenths"], strict=True
        )
    }
    held = held_squad_from_picks(picks, current_prices=prices)
    assert device_plan_entry(inputs, projection, held, rules) is not None
    # A squad decided for another week is not this deadline's problem.
    stale = replace(held, decided_gameweek=held.decided_gameweek - 1)
    assert device_plan_entry(inputs, projection, stale, rules) is None


@pytest.mark.parametrize("field", ["held", "bank_tenths", "free_transfers", "sell_tenths"])
def test_the_member_block_names_every_input_the_device_needs(
    world: dict[str, Any], tmp_path: Path, field: str
) -> None:
    _, entry, _ = _build(world, tmp_path / "league")
    assert field in entry["payload"]["device_plan"]


def _bootstrap_bytes(world: dict[str, Any]) -> bytes:
    return read_snapshot(world["snapshot_root"], world["gw2_id"]).payloads[BOOTSTRAP_PAYLOAD]


def test_the_per_capture_table_is_the_shared_document_without_a_league_plus_the_bootstrap_s_facts(
    world: dict[str, Any],
) -> None:
    """Contract v2 (#981 step 1): the same players, order, numbers and rules as the league
    tree's copy, no league in it, each player's element id and start price from the
    bootstrap, and the season's chip windows and weekly transfer cap beside the policy."""

    inputs, projection, rules = _world_context(world)
    bootstrap = _bootstrap_bytes(world)
    per_league = device_plan_table(inputs, projection, rules, league_id=352490)
    table = device_plan_capture_table(inputs, projection, rules, bootstrap=bootstrap)

    assert table["contract_version"] == DEVICE_PLAN_TABLE_CONTRACT_VERSION
    assert "league_id" not in table
    for field in ("season", "gameweek", "source_snapshot_id", "policy_id"):
        assert table[field] == per_league[field], field
    # The league tree's copy is unchanged by the second table.
    assert per_league["contract_version"] == DEVICE_PLAN_CONTRACT_VERSION
    assert per_league["league_id"] == 352490
    assert all("element_id" not in player for player in per_league["players"])
    assert "chips" not in per_league["rules"] and "transfers_cap" not in per_league["rules"]

    codes = player_codes(bootstrap)
    elements = {code: element for element, code in codes.items()}
    prices = element_prices(bootstrap)
    assert [p["id"] for p in table["players"]] == [p["id"] for p in per_league["players"]]
    for shared, own in zip(per_league["players"], table["players"], strict=True):
        assert own["element_id"] == elements[own["id"]]
        assert own["start_tenths"] == prices[own["element_id"]].start_tenths
        assert own["buy_tenths"] == prices[own["element_id"]].current_tenths
        assert {k: v for k, v in own.items() if k not in ("element_id", "start_tenths")} == shared
    # The start prices moved: the world shifts them down one, not at all and up one.
    assert {p["buy_tenths"] - p["start_tenths"] for p in table["players"]} == {-1, 0, 1}

    expected_rules = dict(per_league["rules"])
    expected_rules["chips"] = rules_to_dict(rules)["chips"]
    expected_rules["transfers_cap"] = rules.transfers.transfers_cap
    assert table["rules"] == expected_rules
    assert table["rules"]["chips"] and all(
        set(window) == {"name", "number", "start_event", "stop_event", "chip_type"}
        for window in table["rules"]["chips"]
    )
    assert table["rules"]["max_free_transfers"] == rules.transfers.max_free_transfers


def test_the_per_capture_table_refuses_a_player_the_bootstrap_does_not_name(
    world: dict[str, Any],
) -> None:
    inputs, projection, rules = _world_context(world)
    document = json.loads(_bootstrap_bytes(world).decode("utf-8"))
    document["elements"] = [e for e in document["elements"] if e["code"] != 1001]
    with pytest.raises(DataSourceError, match="names no element for player code 1001"):
        device_plan_capture_table(
            inputs, projection, rules, bootstrap=json.dumps(document).encode("utf-8")
        )


def test_a_member_with_rebuilt_purchase_prices_publishes_them_for_a_newer_price(
    world: dict[str, Any], tmp_path: Path
) -> None:
    """Where what was paid is known the block carries it, so a page that reads a newer
    price applies the game's selling rule to it; at the capture's price that rule gives
    exactly the published sale prices."""

    _, projection, _ = _world_context(world)
    prices = _prices(projection)
    picks = _rebuilt_picks(world)
    _, entry, _ = _build(world, tmp_path / "league", picks)
    block = entry["payload"]["device_plan"]
    assert block["purchase_tenths"] == {str(p): picks.purchase_prices[p] for p in picks.squad}
    for player in picks.squad:
        paid = block["purchase_tenths"][str(player)]
        assert block["sell_tenths"][str(player)] == sell_price_tenths(prices[player], paid)


def test_a_member_whose_purchase_prices_are_current_prices_publishes_none(
    world: dict[str, Any],
) -> None:
    """Without rebuilt purchase prices the held squad carries current prices, which no
    selling rule may be applied to: the block leaves them out."""

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    assert not picks.purchase_prices_known
    held = held_squad_from_picks(picks, current_prices=_prices(projection))
    block = device_plan_entry(inputs, projection, held, rules)
    assert block is not None
    assert "purchase_tenths" not in block


def _flagged_inputs(inputs: Any, statuses: dict[int, tuple[str, int | None]]) -> Any:
    """The world's inputs with some players' status and stated chance changed."""

    availability = inputs.availability.copy(deep=True)
    for code, (status, chance) in statuses.items():
        row = availability["player_id"].eq(code)
        assert row.sum() == 1, code
        availability.loc[row, "status"] = status
        availability.loc[row, "chance_of_playing"] = pd.NA if chance is None else chance
    return replace(inputs, availability=availability)


def _published(projection: Any) -> dict[int, float]:
    return dict(
        zip(
            (int(code) for code in projection.table["player_id"]),
            (float(points) for points in projection.table["expected_points"]),
            strict=True,
        )
    )


def _return_handoff(world: dict[str, Any]) -> InSeasonProjection:
    """The fixture's handoff as the served component model states it, appearance chances
    included, so the live path gives a club's fit players what its flagged ones lost."""

    base = read_projection_handoff(world_module._handoff(world))
    chances = {code: 0.3 + (code % 5) * 0.13 for code in base.expected_points}
    return replace(
        base,
        model_version=DEFCON_SERVED_VERSIONS["phase_c_control_components_v1"],
        feature_contract_version=COMPONENT_FEATURE_CONTRACT_VERSION,
        augmentation_fingerprint="a" * 64,
        evidence_fingerprint=None,
        appearance_probability=chances,
    )


def test_the_capture_s_availability_lists_whom_the_rule_reduced_and_every_stated_number(
    world: dict[str, Any],
) -> None:
    """Each reduced player with the rule's multiplier, and every player's points and chance as
    the producer stated them; the live path's projection of a reduced player is his stated
    points times his multiplier, so the block and the table agree."""

    inputs, _, _ = _world_context(world)
    handoff = read_projection_handoff(world_module._handoff(world))
    flagged = _flagged_inputs(
        inputs, {1012: ("d", 75), 1013: ("d", None), 1014: ("s", None), 1015: ("a", 50)}
    )
    projection = project(flagged, in_season=handoff)
    block = captured_availability(flagged, projection, handoff=handoff)
    assert block["contract_version"] == "captured_availability_rule_v1"
    assert block["gameweek"] == flagged.deadline.gameweek
    assert block["multiplier_floor"] == 0.0
    # The fixture's model states no appearance chance, so the live path returned nothing.
    assert block["appearance_return"] is False
    listed = {int(code): share for code, share in block["players"].items()}
    assert listed[1012] == 0.75
    assert listed[1013] == 0.5
    assert listed[1014] == 0.0
    # A stated chance takes precedence over the status.
    assert listed[1015] == 0.5
    # The world's injured defender is ruled out by the capture itself.
    assert listed[1005] == 0.0
    assert 1001 not in listed and 1020 not in listed
    published = _published(projection)
    stated = {int(code): row for code, row in block["stated"].items()}
    assert set(stated) == set(published)
    for code, (points, chance) in stated.items():
        assert points == float(handoff.expected_points[code])
        assert chance is None
        assert published[code] == pytest.approx(points * listed.get(code, 1.0))


def test_the_stated_numbers_and_the_capture_s_multipliers_rebuild_the_table_after_the_return(
    world: dict[str, Any],
) -> None:
    """For the served model the table's points are after the rule and after the return. The
    block alone (each player's stated points and chance, the capture's multipliers, and the
    roster's club and position) rebuilds them through the same two steps exactly, which is
    what a page applying a newer status does for the groups it changes."""

    inputs, _, _ = _world_context(world)
    handoff = _return_handoff(world)
    flagged = _flagged_inputs(inputs, {1003: ("i", 0), 1012: ("d", 75), 1014: ("s", None)})
    projection = project(flagged, in_season=handoff)
    block = captured_availability(flagged, projection, handoff=handoff)
    assert block["appearance_return"] is True
    table = projection.table
    codes = [int(code) for code in table["player_id"]]
    shares = pd.Series([block["players"].get(str(code), 1.0) for code in codes], dtype="float64")
    stated = pd.DataFrame(
        {
            "player_id": table["player_id"].to_numpy(),
            "team_id": table["team_id"].to_numpy(),
            "position": table["position"].to_numpy(),
            "expected_points": [block["stated"][str(code)][0] for code in codes],
            "appearance_probability": [block["stated"][str(code)][1] for code in codes],
        }
    )
    decided = stated.copy(deep=True)
    decided["expected_points"] = (decided["expected_points"] * shares).clip(lower=0.0)
    decided["appearance_probability"] = (decided["appearance_probability"] * shares).clip(0, 1)
    rebuilt = return_removed_appearances(stated, decided, shares).table
    assert rebuilt["expected_points"].tolist() == table["expected_points"].tolist()
    # Not vacuous: a fit club mate was lifted above his stated points.
    lifted = [
        code
        for code, after, (before, _) in zip(
            codes, table["expected_points"], (block["stated"][str(c)] for c in codes), strict=True
        )
        if after > before
    ]
    assert lifted


def test_without_a_handoff_there_are_no_stated_numbers(world: dict[str, Any]) -> None:
    """The opening week has no handoff: the multipliers alone, and no return."""

    inputs, _, _ = _world_context(world)
    handoff = read_projection_handoff(world_module._handoff(world))
    flagged = _flagged_inputs(inputs, {1012: ("d", 75)})
    projection = project(flagged, in_season=handoff)
    block = captured_availability(flagged, projection)
    assert "stated" not in block
    assert block["appearance_return"] is False
    assert block["players"]["1012"] == 0.75
    assert block["players"]["1005"] == 0.0


def test_the_per_capture_table_carries_the_capture_s_availability(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    bootstrap = _bootstrap_bytes(world)
    block = captured_availability(inputs, projection)
    table = device_plan_capture_table(
        inputs, projection, rules, bootstrap=bootstrap, availability=block
    )
    assert table["availability"] == block
    plain = device_plan_capture_table(inputs, projection, rules, bootstrap=bootstrap)
    assert "availability" not in plain
    assert {k: v for k, v in table.items() if k != "availability"} == plain


def test_the_table_carries_an_idle_club_s_next_match_and_the_number_stated_behind_it(
    world: dict[str, Any],
) -> None:
    """A club with no match this week: each of its players' next-match points, decided as this
    week's are, for the chip calendar, and as stated for a page that reads a newer status. The
    rest of the table is the table without them."""

    inputs, _, rules = _world_context(world)
    published = read_projection_handoff(world_module._handoff(world))
    # Two players whose club does not play this week: worth nothing in it.
    handoff = replace(
        published, expected_points={**published.expected_points, 1001: 0.0, 1013: 0.0}
    )
    stated = replace(
        handoff,
        next_match_expected_points={1001: 2.0, 1013: 3.0},
        next_match_appearance_probability={1001: 0.8},
    )
    flagged = _flagged_inputs(inputs, {1013: ("d", 50)})
    projection = project(flagged, in_season=stated)
    assert dict(projection.next_match_expected_points or {}) == {1001: 2.0, 1013: 1.5}

    block = captured_availability(flagged, projection, handoff=stated)
    assert block["stated_next_match"] == {"1001": [2.0, 0.8], "1013": [3.0, None]}
    bootstrap = _bootstrap_bytes(world)
    table = device_plan_capture_table(
        flagged, projection, rules, bootstrap=bootstrap, availability=block
    )
    carried = {
        player["id"]: player["next_match_expected_points"]
        for player in table["players"]
        if "next_match_expected_points" in player
    }
    assert carried == {1001: 2.0, 1013: 1.5}

    plain_projection = project(flagged, in_season=handoff)
    plain = device_plan_capture_table(flagged, plain_projection, rules, bootstrap=bootstrap)
    assert [
        {key: value for key, value in player.items() if key != "next_match_expected_points"}
        for player in table["players"]
    ] == plain["players"]
    assert "stated_next_match" not in captured_availability(
        flagged, plain_projection, handoff=handoff
    )

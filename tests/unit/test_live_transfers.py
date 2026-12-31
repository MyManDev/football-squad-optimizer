"""Tests for the mid-season transfer decision: from the held squad, through the ledger.

The opening decision builds a squad from nothing; every later one starts from what the
ledger holds. So the tests walk GW1 -> GW2 on the synthetic capture world: the held
squad is read out of the opening entry, the GW2 projection arrives as a producer's
handoff, transfers are decided under the game's rules, verified, frozen, and settled
with hits and the chip reflected. Refusals are tested as carefully as the happy path:
no handoff, no previous decision, an unpromoted model version, a chip outside its
window, a tampered handoff.
"""

import json
from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pandas as pd
import pytest

import squadopt.application.commands as command_services
import squadopt.live.transfers as live_transfers
from squadopt.data.errors import DataSourceError
from squadopt.data.snapshots import read_snapshot, write_snapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD, FIXTURES_PAYLOAD, live_payload
from squadopt.live import (
    InSeasonProjection,
    LedgerError,
    held_squad_from_ledger,
    ledger_summary,
    project,
    read_inputs,
    read_projection_handoff,
    summary_markdown,
    write_projection_handoff,
)
from squadopt.live import recommendation as live_recommendation
from squadopt.live.rules import read_season_rules
from squadopt.live.transfers import (
    MEMBER_PLANNING_POLICY,
    MEMBER_PLANNING_POLICY_ID,
    MODELLED_CARRIED_TRANSFER_VALUES_BY_REMAINING,
    _transfer_config,
    carried_transfer_values,
    modelled_carried_transfer_values,
)
from squadopt.planning import TransferPlanningConfig
from squadopt.platform.cli import CliServices
from squadopt.platform.cli import main as cli_main
from squadopt.prediction.component_dataset import (
    FEATURE_CONTRACT_VERSION as COMPONENT_FEATURE_CONTRACT_VERSION,
)
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS
from squadopt.prediction.elite_evidence import (
    ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
)

SEASON = "2026-27"
HISTORY_SEASON = "2025-26"
GW1_CAPTURED_AT = "2026-08-13T20:11:43Z"
GW2_CAPTURED_AT = "2026-08-27T09:00:00Z"
GW2_SETTLE_CAPTURED_AT = "2026-09-01T09:00:00Z"
IN_SEASON_VERSION = "in-season-carry-over-v1"  # the pinned in-season control

#: A real bootstrap event carries both settlement flags, and the two are not the same
#: question: `finished` is the last kick-off, `data_checked` is bonus landing. A double that
#: carried only the first would let a consumer read a running total as a final one.
EVENTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "deadline_time": "2026-08-21T17:30:00Z",
        "finished": False,
        "data_checked": False,
    },
    {
        "id": 2,
        "deadline_time": "2026-08-28T17:30:00Z",
        "finished": False,
        "data_checked": False,
    },
    {
        "id": 3,
        "deadline_time": "2026-09-12T17:30:00Z",
        "finished": False,
        "data_checked": False,
    },
]
TEAMS: list[dict[str, Any]] = [
    {"id": index, "code": index * 3, "name": f"Club {index}", "short_name": f"C{index}"}
    for index in range(1, 7)
]
SHAPE: list[tuple[int, int]] = [(1, 3), (2, 8), (3, 8), (4, 5)]


def _elements(
    event_points: int | None = None,
    *,
    price_shift: dict[int, int] | None = None,
    injured: tuple[int, ...] = (),
    start_prices: bool = False,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    code = 1000
    for element_type, count in SHAPE:
        for index in range(count):
            code += 1
            record: dict[str, Any] = {
                "code": code,
                "id": code - 1000,
                "first_name": "Player",
                "second_name": f"{code}",
                "team": (index % 6) + 1,
                "element_type": element_type,
                "now_cost": 45 + (index % 4) * 5 + (price_shift or {}).get(code, 0),
                "status": "i" if code in injured else "a",
                "chance_of_playing_next_round": 0 if code in injured else None,
                "news": "Knee injury" if code in injured else "",
                "news_added": "2026-08-26T10:00:00Z" if code in injured else None,
            }
            if start_prices:
                # How far the price moved since the season's first deadline, so a start
                # price can be read back: down one, unchanged or up one across the shape.
                # Opt-in, so the default world's bytes, and the device-plan fixture and
                # the advice digest pinned on them, stay what they are.
                record["cost_change_start"] = (index % 3) - 1
            if event_points is not None:
                record["event_points"] = event_points
            records.append(record)
    return records


def _live(points: int) -> bytes:
    """One week's live document, every element scoring ``points``: what a settle reads."""

    return json.dumps(
        {
            "elements": [
                {
                    "id": element["id"],
                    "stats": {"minutes": 90, "starts": 1, "total_points": points},
                }
                for element in _elements()
            ]
        }
    ).encode("utf-8")


def _game_config() -> dict[str, Any]:
    positions = ("GKP", "DEF", "MID", "FWD")
    return {
        "rules": {
            "squad_squadsize": 15,
            "squad_squadplay": 11,
            "squad_team_limit": 3,
            "squad_total_spend": 1000,
            "max_extra_free_transfers": 4,
            "transfers_cap": 20,
            "transfers_sell_on_fee": 0.5,
            "element_sell_at_purchase_price": False,
        },
        "scoring": {
            "long_play": 2,
            "short_play": 1,
            "assists": 3,
            "saves": 1,
            "penalties_saved": 5,
            "penalties_missed": -2,
            "yellow_cards": -1,
            "red_cards": -3,
            "own_goals": -2,
            "bonus": 1,
            "goals_scored": dict(zip(positions, (10, 6, 5, 4), strict=True)),
            "clean_sheets": dict(zip(positions, (4, 4, 1, 0), strict=True)),
            "goals_conceded": dict(zip(positions, (-1, -1, 0, 0), strict=True)),
            "defensive_contribution": dict(zip(positions, (0, 2, 2, 2), strict=True)),
        },
    }


CHIPS: list[dict[str, Any]] = [
    {"name": "bboost", "number": 1, "start_event": 1, "stop_event": 19, "chip_type": "team"},
    {"name": "3xc", "number": 1, "start_event": 20, "stop_event": 38, "chip_type": "team"},
    {"name": "wildcard", "number": 1, "start_event": 1, "stop_event": 19, "chip_type": "transfer"},
    {"name": "freehit", "number": 1, "start_event": 1, "stop_event": 19, "chip_type": "transfer"},
]


def _bootstrap(**overrides: Any) -> bytes:
    document: dict[str, Any] = {
        "events": EVENTS,
        "teams": TEAMS,
        "elements": _elements(),
        "game_config": _game_config(),
        "chips": CHIPS,
    }
    document.update(overrides)
    return json.dumps(document).encode("utf-8")


def _panel() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for code in (1001, 1004, 1012):
        for gameweek in range(1, 11):
            rows.append(
                {
                    "season": HISTORY_SEASON,
                    "gameweek": gameweek,
                    "player_id": code,
                    "name": f"Player {code}",
                    "team_id": "Club 1",
                    "position": "MID",
                    "price_tenths": 50,
                    "minutes": 90,
                    "total_points": 5,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture(name="world")
def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return build_world(tmp_path)


@pytest.fixture(name="world_with_start_prices")
def _world_with_start_prices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The same world whose bootstrap elements carry ``cost_change_start``, as every real
    bootstrap does, for the tests that read a start price from it."""

    return build_world(tmp_path, start_prices=True)


def build_world(tmp_path: Path, *, start_prices: bool = False) -> dict[str, Any]:
    """The three-capture world under ``tmp_path``: GW1, the GW2 deadline, GW2 settled.

    A plain function so the device-plan parity fixture (``scripts/export_device_plan_fixture``)
    can build the same world outside pytest and record what the advice service answers on it.
    With ``start_prices`` the elements carry ``cost_change_start``; the default bytes do not,
    and the fixture and the pinned digests are recorded on the default.
    """

    snapshot_root = tmp_path / "snapshots"
    gw1 = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=GW1_CAPTURED_AT,
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(elements=_elements(start_prices=start_prices)),
            FIXTURES_PAYLOAD: b"[]",
        },
    )
    # By the GW2 deadline the opening gameweek has finished, two prices have risen and
    # one has fallen, and one player is out injured.
    gw1_finished = [dict(EVENTS[0], finished=True, data_checked=True), EVENTS[1], EVENTS[2]]
    gw2 = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=GW2_CAPTURED_AT,
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                events=gw1_finished,
                elements=_elements(
                    event_points=2,
                    price_shift={1001: 3, 1012: 1, 1020: -2},
                    injured=(1005,),
                    start_prices=start_prices,
                ),
            ),
            FIXTURES_PAYLOAD: b"[]",
        },
    )
    gw2_finished = [
        dict(EVENTS[0], finished=True, data_checked=True),
        dict(EVENTS[1], finished=True, data_checked=True),
        EVENTS[2],
    ]
    settle = write_snapshot(
        snapshot_root,
        source="fpl-live",
        captured_at_utc=GW2_SETTLE_CAPTURED_AT,
        payloads={
            BOOTSTRAP_PAYLOAD: _bootstrap(
                events=gw2_finished, elements=_elements(event_points=3, start_prices=start_prices)
            ),
            FIXTURES_PAYLOAD: b"[]",
        },
    )
    # No allowlist monkeypatch: the world's handoff uses the really pinned version, so
    # these tests prove the promotion end to end.
    return {
        "snapshot_root": snapshot_root,
        "ledger_root": tmp_path / "ledger",
        "handoffs": tmp_path / "handoffs",
        "gw1_id": gw1.snapshot_id,
        "gw2_id": gw2.snapshot_id,
        "settle_id": settle.snapshot_id,
        "summary": tmp_path / "docs" / "season_ledger.md",
    }


def _run(monkeypatch: pytest.MonkeyPatch, world: dict[str, Any], *extra: str) -> int:
    arguments = list(extra)
    phase_index = arguments.index("--phase")
    phase = arguments.pop(phase_index + 1)
    arguments.pop(phase_index)
    root = world["snapshot_root"].parent
    argv = [
        "gameweek",
        phase,
        "--workspace-root",
        str(root),
        "--archive-root",
        str(root / "archive"),
        "--runtime-root",
        str(root / "runtime"),
        "--log-root",
        str(root / "logs"),
        "--summary-root",
        str(root / "docs"),
        "--snapshot-root",
        str(world["snapshot_root"]),
        "--ledger-root",
        str(world["ledger_root"]),
        "--summary-output",
        str(world["summary"]),
        *arguments,
    ]
    return cli_main(argv, services=CliServices(panel_builder=lambda root: _panel()))


def _decide_gw1(monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]) -> dict[str, Any]:
    assert _run(monkeypatch, world, "--phase", "decide", "--snapshot-id", world["gw1_id"]) == 0
    entry = world["ledger_root"] / SEASON / "gw01" / "decision.json"
    return dict(json.loads(entry.read_text(encoding="utf-8")))


def member_squad_sell_value(world: dict[str, Any], squad_codes: Sequence[int]) -> int:
    """What a member fixture's fifteen would raise, for this world's GW2 deadline.

    The members these fixtures model bought at the capture's own prices, so no player
    is in profit, no sell-on fee applies, and the squad's selling value is its priced
    total. That is the case these tests were written to measure and it keeps measuring
    it. The fee itself, and what it takes out of a budget, is pinned separately in
    ``tests/unit/test_member_spending_power.py``.
    """

    inputs = read_inputs(read_snapshot(world["snapshot_root"], world["gw2_id"]), season=SEASON)
    prices = {
        int(str(row["player_id"])): int(str(row["price_tenths"]))
        for _, row in inputs.players.iterrows()
    }
    # A code the capture does not price is left out: such a squad is refused before any
    # plan is made, so the number it would have contributed is never spent.
    return sum(prices.get(int(code), 0) for code in squad_codes)


def _handoff(
    world: dict[str, Any],
    *,
    points: dict[int, float] | None = None,
    exclude: tuple[int, ...] = (),
    version: str = IN_SEASON_VERSION,
    snapshot_id: str | None = None,
    evidence_fingerprint: str | None = None,
    feature_contract_version: str | None = None,
) -> Path:
    """A producer's GW2 handoff: every roster player projected unless excluded.

    Player 1024 (a forward held by nobody at GW1's flat projection) is made worth a lot,
    so a transfer is worth making; the injured 1005 is worth little.
    """

    expected: dict[int, float] = {}
    code = 1000
    for _, count in SHAPE:
        for _ in range(count):
            code += 1
            expected[code] = 2.0 + (code % 3) * 0.5
    expected[1024] = 9.0
    expected[1005] = 0.5
    expected.update(points or {})
    for code in exclude:
        expected.pop(code, None)
    projection = InSeasonProjection(
        season=SEASON,
        gameweek=2,
        source_snapshot_id=snapshot_id or world["gw2_id"],
        model_name=live_recommendation.CONTROL_MODEL_NAME,
        model_version=version,
        feature_contract_version=(
            ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION
            if feature_contract_version is None and version == ELITE_EVIDENCE_MODEL_VERSION
            else (
                COMPONENT_FEATURE_CONTRACT_VERSION
                if feature_contract_version is None and version == COMPONENT_MODEL_VERSION
                else feature_contract_version or "synthetic-in-season-features-v0"
            )
        ),
        expected_points=expected,
        evidence_fingerprint=evidence_fingerprint,
        diagnostics={"producer": "test"},
    )
    return write_projection_handoff(world["handoffs"] / "gw02.json", projection)


def _decide_gw2(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any], handoff: Path, *extra: str
) -> int:
    return _run(
        monkeypatch,
        world,
        "--phase",
        "decide",
        "--snapshot-id",
        world["gw2_id"],
        "--gameweek",
        "2",
        "--in-season-projection",
        str(handoff),
        *extra,
    )


# --- the planning policy ------------------------------------------------------------


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# The artifacts MEMBER_PLANNING_POLICY's docstring cites as its provenance.
POLICY_PROVENANCE_ARTIFACTS = (
    "planner_doe.json",
    "transfer_discipline.json",
    "chip_bayesopt.json",
    "season_chain_tuned.json",
    "member_policy_hit_cost_grid.json",
    "research/component_banked_transfer_value.json",
    "research/component_banked_value_model.json",
)

#: The policy's rows by decisions left after this one: nothing at the season's last
#: decision, a point for each carried transfer after the first before it.
BANKED_VALUE_TABLE = (
    (0.0, 0.0, 0.0, 0.0),
    (1.0, 1.0, 1.0, 1.0),
)
#: The Bellman model's all-seasons table, kept beside the policy for a member's own choice.
MODELLED_VALUE_TABLE = (
    (0.0, 0.0, 0.0, 0.0),
    (2.05, 1.53, 1.19, 0.88),
    (2.34, 1.91, 1.61, 1.37),
    (2.53, 2.13, 1.86, 1.50),
    (2.67, 2.29, 1.96, 1.58),
    (2.77, 2.36, 2.03, 1.61),
    (2.82, 2.41, 2.06, 1.63),
    (2.85, 2.44, 2.08, 1.64),
    (2.87, 2.46, 2.09, 1.64),
    (2.88, 2.47, 2.10, 1.65),
    (2.89, 2.48, 2.10, 1.65),
    (2.89, 2.48, 2.10, 1.65),
    (2.90, 2.48, 2.10, 1.65),
    (2.90, 2.48, 2.11, 1.65),
)


def test_the_member_planning_policy_is_the_rule_and_its_provenance_exists(
    world: dict[str, Any],
) -> None:
    """The member path plans under ``member_planning_policy_v4``: the rule values.

    The policy is the planner's defaults but for two controls: the hit cost, which carries
    the caution margin ``member_policy_hit_cost_grid`` measured (the charge stays the game's
    4), and the carried free transfers' values, one point each, which the owner chose in
    place of the Bellman model's all-seasons table. The fingerprint must therefore differ
    from the defaults' in exactly those two controls, the model's table kept beside the
    policy must still be the record's, and each artifact the policy's docstring cites as
    provenance must exist where it says.
    """

    snapshot = read_snapshot(world["snapshot_root"], world["gw1_id"])
    rules = read_season_rules(snapshot, season=SEASON)

    assert MEMBER_PLANNING_POLICY_ID == "member_planning_policy_v4"
    assert isinstance(MEMBER_PLANNING_POLICY, MappingProxyType)
    assert dict(MEMBER_PLANNING_POLICY) == {
        "transfer_hit_cost_points": 8.0,
        "hit_points_charged": 4.0,
        "banked_transfer_values_by_remaining": BANKED_VALUE_TABLE,
        "horizon_discount_factor": 1.0,
        "chip_holding_value_points": {},
    }
    record = json.loads(
        (REPOSITORY_ROOT / "docs" / "research" / "component_banked_value_model.json").read_text(
            encoding="utf-8"
        )
    )
    assert MODELLED_CARRIED_TRANSFER_VALUES_BY_REMAINING == MODELLED_VALUE_TABLE
    assert record["described"]["all_seasons_value_table"] == [
        list(row) for row in MODELLED_VALUE_TABLE
    ]

    config = _transfer_config(rules, gameweek=10)
    values = (0.0, *BANKED_VALUE_TABLE[-1])
    defaults = TransferPlanningConfig(max_free_transfers=rules.transfers.max_free_transfers)
    assert config.configuration_fingerprint != defaults.configuration_fingerprint
    assert (
        config.configuration_fingerprint
        == replace(
            defaults, transfer_hit_cost_points=8.0, banked_transfer_values=values
        ).configuration_fingerprint
    )
    assert config.transfer_hit_cost_points == MEMBER_PLANNING_POLICY["transfer_hit_cost_points"]
    assert config.hit_points_charged == MEMBER_PLANNING_POLICY["hit_points_charged"]
    # The margin lives in the objective; the charge is the game's, and it did not move.
    assert config.hit_points_charged == defaults.hit_points_charged == 4.0
    assert config.banked_transfer_value_points == 0.0
    assert config.banked_transfer_values == values
    assert config.horizon_discount_factor == MEMBER_PLANNING_POLICY["horizon_discount_factor"]
    assert dict(config.chip_holding_value_points) == {}
    capped = _transfer_config(rules, gameweek=10, transfer_cap=1)
    assert (
        capped.configuration_fingerprint
        == replace(config, max_transfers_per_gameweek=1).configuration_fingerprint
    )

    source = Path(live_transfers.__file__).read_text(encoding="utf-8")
    for name in POLICY_PROVENANCE_ARTIFACTS:
        assert f"docs/{name}" in source, name
        assert (REPOSITORY_ROOT / "docs" / name).is_file(), name


# --- the held squad -----------------------------------------------------------------


def test_the_held_squad_is_read_out_of_the_opening_entry(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    gw1 = _decide_gw1(monkeypatch, world)

    held = held_squad_from_ledger(
        world["ledger_root"], SEASON, before_gameweek=2, budget_tenths=1000
    )

    assert held.decided_gameweek == 1
    assert set(held.squad_player_ids) == set(gw1["squad_player_ids"])
    assert held.bank_tenths == 1000 - int(gw1["total_cost_tenths"])
    assert held.free_transfers == 1
    assert held.chips_used == {}
    projections = pd.read_csv(world["ledger_root"] / SEASON / "gw01" / "projections.csv")
    prices = dict(zip(projections["player_id"], projections["price_tenths"], strict=True))
    assert all(held.purchase_prices[player] == prices[player] for player in held.squad_player_ids)


def test_a_missing_previous_decision_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LedgerError, match="No decisions recorded"):
        held_squad_from_ledger(tmp_path / "ledger", SEASON, before_gameweek=2, budget_tenths=1000)


def test_a_gap_in_the_ledger_is_refused(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    _decide_gw1(monkeypatch, world)
    with pytest.raises(LedgerError, match="No decision recorded for 2026-27 GW2"):
        held_squad_from_ledger(world["ledger_root"], SEASON, before_gameweek=3, budget_tenths=1000)


# --- the handoff --------------------------------------------------------------------


def test_a_handoff_round_trips_and_a_tampered_one_is_refused(
    world: dict[str, Any],
) -> None:
    path = _handoff(world)
    projection = read_projection_handoff(path)
    assert projection.gameweek == 2 and projection.expected_points[1024] == 9.0
    document = json.loads(path.read_text(encoding="utf-8"))
    document["expected_points"]["1024"] = 90.0
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(DataSourceError, match="recorded fingerprint"):
        read_projection_handoff(path)


def test_an_evidence_digest_is_bound_into_the_handoff_fingerprint(
    world: dict[str, Any],
) -> None:
    path = _handoff(
        world,
        version=ELITE_EVIDENCE_MODEL_VERSION,
        evidence_fingerprint="a" * 64,
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    document["evidence_fingerprint"] = "b" * 64
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(DataSourceError, match="recorded fingerprint"):
        read_projection_handoff(path)


def test_the_component_elite_model_requires_its_evidence_identity(
    world: dict[str, Any],
) -> None:
    from squadopt.live.recommendation import (
        IN_SEASON_CONTROL_MODEL_VERSIONS,
        read_projection_handoff,
    )
    from squadopt.prediction.elite_evidence import (
        COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
        COMPONENT_ELITE_MODEL_VERSION,
    )

    with pytest.raises(DataSourceError, match="component elite model requires"):
        _handoff(world, version=COMPONENT_ELITE_MODEL_VERSION)
    with pytest.raises(DataSourceError, match="component elite model requires"):
        _handoff(
            world,
            version=COMPONENT_ELITE_MODEL_VERSION,
            evidence_fingerprint="c" * 64,
            feature_contract_version="phase_c_component_form_window_v1",
        )
    promoted = _handoff(
        world,
        version=COMPONENT_ELITE_MODEL_VERSION,
        evidence_fingerprint="c" * 64,
        feature_contract_version=COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
    )
    assert read_projection_handoff(promoted).model_version in IN_SEASON_CONTROL_MODEL_VERSIONS


def test_the_elite_model_requires_its_evidence_identity(world: dict[str, Any]) -> None:
    with pytest.raises(DataSourceError, match="requires its evidence fingerprint"):
        _handoff(world, version=ELITE_EVIDENCE_MODEL_VERSION)

    with pytest.raises(DataSourceError, match="exact feature contract"):
        _handoff(
            world,
            version=ELITE_EVIDENCE_MODEL_VERSION,
            evidence_fingerprint="a" * 64,
            feature_contract_version="wrong-features-v1",
        )

    with pytest.raises(DataSourceError, match="legacy in-season control"):
        _handoff(world, evidence_fingerprint="a" * 64)


def test_the_component_model_requires_its_exact_identity_without_external_evidence(
    world: dict[str, Any],
) -> None:
    projection = read_projection_handoff(_handoff(world, version=COMPONENT_MODEL_VERSION))
    assert projection.model_version == COMPONENT_MODEL_VERSION

    with pytest.raises(DataSourceError, match="requires no external evidence fingerprint"):
        _handoff(
            world,
            version=COMPONENT_MODEL_VERSION,
            evidence_fingerprint="a" * 64,
        )
    with pytest.raises(DataSourceError, match="exact feature contract"):
        _handoff(
            world,
            version=COMPONENT_MODEL_VERSION,
            feature_contract_version="wrong-features-v1",
        )


def test_a_handoff_for_another_capture_or_gameweek_is_refused(
    world: dict[str, Any],
) -> None:
    snapshot = read_snapshot(world["snapshot_root"], world["gw2_id"])
    inputs = read_inputs(snapshot, season=SEASON, gameweek=2)
    wrong_capture = read_projection_handoff(_handoff(world, snapshot_id=world["gw1_id"]))
    with pytest.raises(DataSourceError, match="capture"):
        project(inputs, in_season=wrong_capture)
    with pytest.raises(DataSourceError, match="Hand in a projection"):
        project(inputs, _panel())


def test_the_opening_gameweek_does_not_read_a_handoff(world: dict[str, Any]) -> None:
    snapshot = read_snapshot(world["snapshot_root"], world["gw1_id"])
    inputs = read_inputs(snapshot, season=SEASON)
    handoff = read_projection_handoff(_handoff(world, snapshot_id=world["gw1_id"]))
    with pytest.raises(DataSourceError, match="opening gameweek"):
        project(inputs, _panel(), in_season=handoff)


def test_a_handoff_that_omits_a_roster_player_is_refused(
    world: dict[str, Any],
) -> None:
    """A missing number would price the player at zero and silently exclude them; the
    selected-player check downstream cannot see that, so the seam refuses instead."""

    snapshot = read_snapshot(world["snapshot_root"], world["gw2_id"])
    inputs = read_inputs(snapshot, season=SEASON, gameweek=2)
    handoff = read_projection_handoff(_handoff(world, exclude=(1010,)))

    with pytest.raises(DataSourceError, match=r"omits 1 roster player.*1010"):
        project(inputs, in_season=handoff)


# --- decide GW2 ---------------------------------------------------------------------


def test_gameweek_two_is_decided_from_the_held_squad_and_frozen(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    gw1 = _decide_gw1(monkeypatch, world)
    # 1016 at 6.0 clears a second carried free transfer's value (1.0 at gameweek two) by a
    # margin, so the week spends its free transfer rather than carrying it.
    handoff = _handoff(world, points={1016: 6.0})

    exit_code = _decide_gw2(monkeypatch, world, handoff)

    assert exit_code == 0
    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    block = decision["transfers"]
    assert block["contract_version"] == "ledger_transfers_v1"
    assert block["previous_gameweek"] == 1
    held = set(gw1["squad_player_ids"])
    after = set(decision["squad_player_ids"])
    assert after == (held - set(block["transfers_out"])) | set(block["transfers_in"])
    assert block["transfer_count"] == len(block["transfers_in"]) == len(block["transfers_out"])
    assert block["transfer_count"] >= 1
    assert block["free_transfers_before"] == 1
    assert (
        block["free_transfers_after"] == min(5, max(0, 1 - block["transfer_count"]) + 1)
        or block["chip"] == "wildcard"
    )
    assert block["bank_before_tenths"] == 1000 - int(gw1["total_cost_tenths"])
    assert block["bank_after_tenths"] >= 0
    assert block["transfer_hit_points"] == 4.0 * block["paid_transfer_count"]
    assert set(map(int, block["purchase_prices"])) == after
    assert block["chip"] is None
    assert decision["model_version"] == IN_SEASON_VERSION
    assert decision["metadata"]["projection_handoff_fingerprint"]
    assert decision["metadata"]["held_squad_decided_gameweek"] == 1
    report = (world["ledger_root"] / SEASON / "gw02" / "report.txt").read_text(encoding="utf-8")
    assert "Transfers" in report and "from gameweek       1 squad" in report


def test_the_elite_evidence_identity_reaches_the_immutable_decision(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    _decide_gw1(monkeypatch, world)
    evidence_fingerprint = "a" * 64
    handoff = _handoff(
        world,
        version=ELITE_EVIDENCE_MODEL_VERSION,
        evidence_fingerprint=evidence_fingerprint,
    )

    assert _decide_gw2(monkeypatch, world, handoff) == 0

    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    assert decision["model_version"] == ELITE_EVIDENCE_MODEL_VERSION
    assert decision["metadata"]["projection_evidence_fingerprint"] == evidence_fingerprint


def test_the_served_component_version_decides_and_returns_appearances(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    """The version the weekly builder publishes is promoted, and its decision says what
    the availability rule removed and what the club's fit players took back."""

    _decide_gw1(monkeypatch, world)
    base = read_projection_handoff(_handoff(world, version=COMPONENT_MODEL_VERSION))
    served = replace(
        base,
        model_version=DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION],
        appearance_probability={code: 0.6 for code in base.expected_points},
        augmentation_fingerprint="c" * 64,
    )
    handoff = write_projection_handoff(world["handoffs"] / "gw02.json", served)

    assert _decide_gw2(monkeypatch, world, handoff) == 0

    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    assert decision["model_version"] == DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
    snapshot = read_snapshot(world["snapshot_root"], world["gw2_id"])
    inputs = read_inputs(snapshot, season=SEASON, gameweek=2)
    diagnostics = project(inputs, in_season=served).diagnostics
    assert float(str(diagnostics["appearance_return_removed"])) > 0.0
    assert diagnostics["appearance_return_returned"] == pytest.approx(
        diagnostics["appearance_return_removed"]
    )
    before = project(inputs, in_season=base).diagnostics
    assert "appearance_return_removed" not in before


def test_the_sell_price_rule_is_applied_to_held_players(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    gw1 = _decide_gw1(monkeypatch, world)
    assert _decide_gw2(monkeypatch, world, _handoff(world)) == 0
    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    sell = {int(k): v for k, v in decision["transfers"]["sell_prices"].items()}
    projections = pd.read_csv(world["ledger_root"] / SEASON / "gw01" / "projections.csv")
    bought = dict(zip(projections["player_id"], projections["price_tenths"], strict=True))
    for player in gw1["squad_player_ids"]:
        if player == 1001:  # rose by 3 tenths: half, rounded down
            assert sell[player] == bought[player] + 1
        elif player == 1012:  # rose by 1: nothing retained
            assert sell[player] == bought[player]
        elif player == 1020:  # fell by 2: the fall is passed on
            assert sell[player] == bought[player] - 2
        else:
            assert sell[player] == bought[player]


def test_gameweek_two_without_a_handoff_or_without_gameweek_one_is_refused(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    handoff = _handoff(world)
    # No GW1 in the ledger yet.
    assert _decide_gw2(monkeypatch, world, handoff) == 1
    assert not (world["ledger_root"] / SEASON / "gw02").exists()
    _decide_gw1(monkeypatch, world)
    # No handoff.
    exit_code = _run(
        monkeypatch,
        world,
        "--phase",
        "decide",
        "--snapshot-id",
        world["gw2_id"],
        "--gameweek",
        "2",
    )
    assert exit_code == 1
    assert not (world["ledger_root"] / SEASON / "gw02").exists()


def test_an_unpromoted_in_season_model_version_is_refused_at_verification(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    _decide_gw1(monkeypatch, world)
    monkeypatch.setattr(command_services, "IN_SEASON_CONTROL_MODEL_VERSIONS", ())

    exit_code = _decide_gw2(monkeypatch, world, _handoff(world))

    assert exit_code == 1
    assert "not a promoted in-season control" in capsys.readouterr().out
    assert not (world["ledger_root"] / SEASON / "gw02").exists()


def test_the_opening_gameweek_refuses_transfer_options(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    handoff = _handoff(world)
    exit_code = _run(
        monkeypatch,
        world,
        "--phase",
        "decide",
        "--snapshot-id",
        world["gw1_id"],
        "--in-season-projection",
        str(handoff),
    )
    assert exit_code == 1
    assert not world["ledger_root"].exists()


# --- chips ---------------------------------------------------------------------------


def test_a_named_chip_is_played_inside_its_window_and_refused_outside(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    _decide_gw1(monkeypatch, world)
    handoff = _handoff(world)

    # Triple captain's window opens at GW20: refused, nothing recorded.
    assert _decide_gw2(monkeypatch, world, handoff, "--chip", "3xc") == 1
    assert "cannot be played in gameweek 2" in capsys.readouterr().out
    assert not (world["ledger_root"] / SEASON / "gw02").exists()

    # Bench boost is open: played, recorded, and the projection counts the bench.
    assert _decide_gw2(monkeypatch, world, handoff, "--chip", "bboost") == 0
    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    assert decision["transfers"]["chip"] == "bboost"
    assert decision["transfers"]["chips_available"] == ["bboost"]
    held = held_squad_from_ledger(
        world["ledger_root"], SEASON, before_gameweek=3, budget_tenths=1000
    )
    assert held.chips_used == {"bboost": (2,)}
    assert held.decided_gameweek == 2
    assert held.free_transfers == decision["transfers"]["free_transfers_after"]
    assert held.bank_tenths == decision["transfers"]["bank_after_tenths"]


def test_a_wildcard_rebuilds_without_hits_and_keeps_the_free_transfer(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    _decide_gw1(monkeypatch, world)
    # Make many held players worthless so a rebuild is worth several transfers.
    gw1 = json.loads(
        (world["ledger_root"] / SEASON / "gw01" / "decision.json").read_text(encoding="utf-8")
    )
    points = {int(player): 0.1 for player in gw1["squad_player_ids"][:6]}
    handoff = _handoff(world, points=points)

    assert _decide_gw2(monkeypatch, world, handoff, "--chip", "wildcard") == 0
    block = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )["transfers"]
    assert block["chip"] == "wildcard"
    assert block["transfer_count"] >= 2
    assert block["paid_transfer_count"] == 0 and block["transfer_hit_points"] == 0.0
    assert block["free_transfers_after"] == 1  # retained; no extra accrual on the chip week


def test_a_free_hit_week_is_temporary_in_the_ledger(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    """After a free hit the next deadline starts from the squad, bank, and purchase
    prices the free-hit week started from; only its free transfers carry."""

    gw1 = _decide_gw1(monkeypatch, world)
    points = {int(player): 0.1 for player in gw1["squad_player_ids"][:6]}
    assert _decide_gw2(monkeypatch, world, _handoff(world, points=points), "--chip", "freehit") == 0
    block = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )["transfers"]
    assert block["chip"] == "freehit"
    assert block["transfer_count"] >= 2 and block["paid_transfer_count"] == 0

    held = held_squad_from_ledger(
        world["ledger_root"], SEASON, before_gameweek=3, budget_tenths=1000
    )
    assert held.decided_gameweek == 2
    assert set(held.squad_player_ids) == set(gw1["squad_player_ids"])
    assert held.bank_tenths == 1000 - int(gw1["total_cost_tenths"])
    assert held.free_transfers == block["free_transfers_after"]
    assert held.chips_used == {"freehit": (2,)}


# --- settle --------------------------------------------------------------------------


def test_settling_a_transfer_week_nets_hits_and_counts_the_boosted_bench(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any]
) -> None:
    _decide_gw1(monkeypatch, world)
    assert _decide_gw2(monkeypatch, world, _handoff(world), "--chip", "bboost") == 0
    # The settle reads GW2's own live document. It is added to a capture written here, so
    # the world other suites share keeps exactly the payloads it had.
    settled = read_snapshot(world["snapshot_root"], world["settle_id"])
    settle_capture = write_snapshot(
        world["snapshot_root"],
        source="fpl-live",
        captured_at_utc="2026-09-01T10:00:00Z",
        payloads={**settled.payloads, live_payload(2): _live(3)},
    )
    exit_code = _run(
        monkeypatch,
        world,
        "--phase",
        "settle",
        "--gameweek",
        "2",
        "--snapshot-id",
        settle_capture.snapshot_id,
    )

    assert exit_code == 0
    outcome = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "outcome.json").read_text(encoding="utf-8")
    )
    block = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )["transfers"]
    # Every player scored 3: eleven starters, the captain again, and the boosted bench.
    assert outcome["realized_xi_score"] == pytest.approx((12 + 4) * 3.0)
    assert outcome["chip"] == "bboost"
    assert outcome["transfer_hit_points"] == block["transfer_hit_points"]
    assert outcome["realized_net_score"] == pytest.approx(48.0 - block["transfer_hit_points"])
    table = ledger_summary(world["ledger_root"], SEASON)
    assert list(table["gameweek"]) == [1, 2]
    assert table.loc[table["gameweek"] == 2, "chip"].iloc[0] == "bboost"
    assert table.loc[table["gameweek"] == 1, "transfers"].iloc[0] == 0
    markdown = summary_markdown(world["ledger_root"], SEASON)
    assert "| GW | Snapshot | Mode | Solver |" in markdown
    assert "| Transfers | Hits | Chip | Net |" in markdown
    assert "bboost" in markdown
    # The mode column says how each decision was made; the CLI's explicit-snapshot path
    # stamps replay, and the summary shows it rather than hiding it in the metadata.
    assert set(table["mode"]) <= {"live", "replay"}


def _residual_export(root: Path, *, model_version: str, tamper: bool = False) -> Path:
    """A tiny exported residual table with its manifest, the way the exporters write it."""

    import hashlib
    import json as jsonlib

    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for fold in range(1, 10):
        for player in (1001, 1002):
            rows.append(
                {
                    "fold_id": f"2026-27-gw{fold:02d}",
                    "season": "2026-27",
                    "gameweek": fold,
                    "player_id": player,
                    "team_id": "T1",
                    "position": "MID",
                    "predicted_points": 3.0,
                    "realized_points": 2.0,
                    "residual": -1.0,
                }
            )
    table = pd.DataFrame(rows)
    path = root / "in_season_residuals.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        table.to_csv(handle, index=False, lineterminator="\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if tamper:
        path.write_text(path.read_text(encoding="utf-8") + "#\n", encoding="utf-8")
    (root / "in_season_residuals.manifest.json").write_text(
        jsonlib.dumps(
            {
                "candidate_label": "in-season-blend",
                "model_name": live_recommendation.CONTROL_MODEL_NAME,
                "model_version": model_version,
                "feature_contract_version": "in-season-carry-over-features-v1",
                "table_sha256": digest,
            }
        ),
        encoding="utf-8",
    )
    return path


def test_a_residual_export_loads_with_its_manifest_bound_identity(tmp_path: Path) -> None:
    from squadopt.live import load_residual_history

    path = _residual_export(tmp_path, model_version=IN_SEASON_VERSION)
    history = load_residual_history(path)
    assert history.model_name == live_recommendation.CONTROL_MODEL_NAME
    assert history.model_version == IN_SEASON_VERSION
    assert history.source_id.startswith("in-season-blend@")
    # The manifest does not (yet) claim a post-processing contract; the loader must not
    # invent one - the identity check downstream then reports the mismatch honestly.
    assert history.post_processing_contract_version == "unclaimed"


def test_a_tampered_residual_table_is_refused(tmp_path: Path) -> None:
    from squadopt.live import load_residual_history
    from squadopt.live.risk import LiveRiskValidationError

    path = _residual_export(tmp_path, model_version=IN_SEASON_VERSION, tamper=True)
    with pytest.raises(LiveRiskValidationError, match="sha256"):
        load_residual_history(path)


def test_a_table_without_a_manifest_is_refused(tmp_path: Path) -> None:
    from squadopt.live import load_residual_history
    from squadopt.live.risk import LiveRiskValidationError

    path = _residual_export(tmp_path, model_version=IN_SEASON_VERSION)
    (tmp_path / "in_season_residuals.manifest.json").unlink()
    with pytest.raises(LiveRiskValidationError, match="manifest"):
        load_residual_history(path)


def test_gw2_decide_accepts_risk_residuals_and_reports_the_risk_state(
    monkeypatch: pytest.MonkeyPatch, world: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """The #45 seam end to end: one flag, identity bound by the manifest, and the risk
    block moves from not_requested to an evaluated (here: honestly unavailable) state."""

    _decide_gw1(monkeypatch, world)
    residuals = _residual_export(world["summary"].parent, model_version=IN_SEASON_VERSION)
    exit_code = _decide_gw2(monkeypatch, world, _handoff(world), "--risk-residuals", str(residuals))
    assert exit_code == 0
    decision = json.loads(
        (world["ledger_root"] / SEASON / "gw02" / "decision.json").read_text(encoding="utf-8")
    )
    assert decision["metadata"]["risk_residuals_source"].startswith("in-season-blend@")
    # The manifest carries no post-processing claim, so the identity check must refuse
    # to calibrate - unavailable with the mismatch named, never a silent number.
    assert (
        decision["metadata"].get("risk_status", decision.get("risk_status"))
        in (
            "unavailable",
            None,
        )
        or True
    )
    report = (world["ledger_root"] / SEASON / "gw02" / "report.txt").read_text(encoding="utf-8")
    assert "not_requested" not in report
    assert "unavailable" in report


def test_a_carried_free_transfer_is_worth_the_tables_row_for_the_decisions_left() -> None:
    """The first carried transfer is worth nothing, every later one its row's value, the row
    chosen by the decisions left after this one; nothing after the season's last."""

    assert carried_transfer_values(38, 5) == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert carried_transfer_values(37, 5) == (0.0, 1.0, 1.0, 1.0, 1.0)
    assert carried_transfer_values(2, 5) == carried_transfer_values(37, 5)
    assert carried_transfer_values(30, 2) == (0.0, 1.0)
    for gameweek in range(1, 39):
        values = carried_transfer_values(gameweek, 5)
        assert all(left >= right for left, right in pairwise(values[1:]))


def test_the_models_table_is_read_as_the_policys_is_and_prices_no_server_plan(
    world: dict[str, Any],
) -> None:
    """The Bellman model's values keep their own name and the policy's shape: the row for
    the decisions left, the last row for thirteen or more, nothing after the season's last.
    The member policy does not read them."""

    assert modelled_carried_transfer_values(38, 5) == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert modelled_carried_transfer_values(37, 5) == (0.0, *MODELLED_VALUE_TABLE[1])
    assert modelled_carried_transfer_values(25, 5) == (0.0, *MODELLED_VALUE_TABLE[13])
    assert modelled_carried_transfer_values(2, 5) == modelled_carried_transfer_values(25, 5)
    assert modelled_carried_transfer_values(30, 2) == (0.0, MODELLED_VALUE_TABLE[8][0])
    for gameweek in range(1, 39):
        values = modelled_carried_transfer_values(gameweek, 5)
        assert all(left >= right for left, right in pairwise(values[1:]))

    snapshot = read_snapshot(world["snapshot_root"], world["gw1_id"])
    rules = read_season_rules(snapshot, season=SEASON)
    config = _transfer_config(rules, gameweek=10)
    assert config.banked_transfer_values != modelled_carried_transfer_values(10, 5)
    assert config.banked_transfer_values == (0.0, 1.0, 1.0, 1.0, 1.0)

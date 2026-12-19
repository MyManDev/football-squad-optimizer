"""advise_entry: a wire-shaped request, injected collaborators, the same bytes."""

import dataclasses
import json
from pathlib import Path
from typing import Any, get_type_hints

import pytest
import tests.unit.test_league_views as league_views_tests
import tests.unit.test_live_transfers as world_module
from tests.unit.test_league_views import (
    _legal_squad,
    _member_picks,
    _Provider,
    _verified_manager_word,
    _world_context,
)

from squadopt.application import advice as advice_service
from squadopt.application.advice import (
    AdviseEntryRequest,
    MemberControl,
    advise_entry,
    advise_with_managers_word,
)
from squadopt.application.entries import EntryError, EntryRegistration
from squadopt.application.league_views import build_league_views
from squadopt.application.manager_words import ManagerWords
from squadopt.live.transfers import MEMBER_PLANNING_POLICY
from squadopt.optimization import OptimizationConfig, SolverStatus
from squadopt.planning import FirstWeekExclusion
from squadopt.platform.storage.advice_records import ADVICE_RECORDS
from squadopt.platform.storage.league_documents import LEAGUE_DOCUMENTS

world = league_views_tests.world  # re-register the fixture in this module


def _request(**overrides: object) -> AdviseEntryRequest:
    fields: dict[str, object] = {
        "season": "2026-27",
        "gameweek": 2,
        "league_id": 352490,
        "entry_id": 101,
    }
    fields.update(overrides)
    return AdviseEntryRequest(**fields)  # type: ignore[arg-type]


def test_the_request_carries_no_path_anywhere() -> None:
    """DecideRequest carries filesystem paths because it is an operator command; a
    request that will travel over a network boundary must not."""

    hints = get_type_hints(AdviseEntryRequest)
    for name, annotation in hints.items():
        assert "Path" not in str(annotation), (name, annotation)
    assert not any(
        isinstance(field.default, Path) for field in dataclasses.fields(AdviseEntryRequest)
    )


def test_the_request_is_validated() -> None:
    with pytest.raises(EntryError, match="season"):
        _request(season=" ")
    with pytest.raises(EntryError, match="gameweek"):
        _request(gameweek=0)
    with pytest.raises(EntryError, match="entry_id"):
        _request(entry_id=-1)
    with pytest.raises(EntryError, match="rival_entry_id"):
        _request(rival_entry_id=0)


def test_advise_entry_produces_the_builders_bytes(world: dict[str, Any], tmp_path: Path) -> None:
    """The pure call and the batch builder agree byte for byte on the same member.

    The builder is the caller of ``advise_entry`` now, so this is close to a tautology —
    which is the point: the service path and the static path cannot drift, because they
    are one function.
    """

    import datetime

    inputs, projection, rules = _world_context(world)
    squad = _legal_squad(world)
    provider = _Provider({101: _member_picks(world, 101, squad)})
    when = datetime.datetime(2026, 8, 23, 12, 0, tzinfo=datetime.UTC)
    build_league_views(
        provider,
        (EntryRegistration(101, "member-a", "2026-08-23T00:00:00Z"),),
        inputs,
        projection,
        rules,
        league_id=352490,
        league_name="Test League",
        out_dir=tmp_path / "site",
        now=when,
        league_documents=LEAGUE_DOCUMENTS,
        advice_records=ADVICE_RECORDS,
    )
    published = json.loads(
        (tmp_path / "site" / "advice" / "101" / "saf-puan" / "1.json").read_text(encoding="utf-8")
    )["payload"]

    direct = advise_entry(
        _request(),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert direct == published


def test_uncomputed_combinations_are_refused_not_faked(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})

    def call(request: AdviseEntryRequest) -> dict[str, object]:
        return advise_entry(
            request, provider=provider, inputs=inputs, projection=projection, rules=rules
        )

    with pytest.raises(EntryError, match="needs a rival"):
        call(_request(strategy="fark-yarat"))
    with pytest.raises(EntryError, match=r"supports windows \(1, 3, 5\) only"):
        call(_request(window=2))
    # A saf-puan window is computed, but only from the capture's horizon builder.
    with pytest.raises(EntryError, match="horizon builder"):
        call(_request(window=3))
    with pytest.raises(EntryError, match=r"supports windows \(1,\) only"):
        call(_request(strategy="fark-yarat", rival_entry_id=202, window=5))
    with pytest.raises(EntryError, match="not computed on this path yet"):
        call(_request(strategy="kaptan-taklidi"))
    with pytest.raises(EntryError, match="not computed on this path yet"):
        call(_request(strategy="kaptan-ayris", rival_entry_id=202))
    with pytest.raises(EntryError, match="rival-free"):
        call(_request(rival_entry_id=202))
    with pytest.raises(EntryError, match="own rival"):
        call(_request(strategy="fark-yarat", rival_entry_id=101))
    with pytest.raises(EntryError, match="not the capture's"):
        call(_request(gameweek=7))
    with pytest.raises(EntryError, match="not the capture's"):
        call(_request(season="2025-26"))


def test_the_payload_carries_the_whole_decision(world: dict[str, Any]) -> None:
    """Transfers alone are not a gameweek: captain, vice-captain, eleven, bench order and
    chip travel with the moves, all in expected points, completed by the scorer's rule."""

    from squadopt.planning import CHIP_NAMES

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    payload = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )
    eleven = payload["starting_xi"]
    bench = payload["bench"]
    captain = payload["captain"]
    vice = payload["vice_captain"]
    assert isinstance(eleven, list) and len(eleven) == 11
    assert isinstance(bench, list) and len(bench) == 4
    assert isinstance(captain, dict) and isinstance(vice, dict)
    eleven_ids = [player["player_id"] for player in eleven]
    bench_ids = [player["player_id"] for player in bench]
    assert len(set(eleven_ids) | set(bench_ids)) == 15
    assert captain["player_id"] in eleven_ids
    assert vice["player_id"] in eleven_ids and vice["player_id"] != captain["player_id"]
    # The vice-captain is the eleven's next-highest expected points; the bench is the
    # goalkeeper first, then outfield by descending expected points — the scorer's rule.
    others = [p for p in eleven if p["player_id"] != captain["player_id"]]
    assert vice["expected_points"] == max(p["expected_points"] for p in others)
    assert bench[0]["position"] == "GK"
    outfield = [p["expected_points"] for p in bench[1:]]
    assert outfield == sorted(outfield, reverse=True)
    positions = [p["position"] for p in eleven]
    assert positions == sorted(positions, key=("GK", "DEF", "MID", "FWD").index)
    assert payload["chip"] is None or payload["chip"] in CHIP_NAMES
    assert payload["expected_own_points"] == pytest.approx(
        sum(p["expected_points"] for p in eleven) + captain["expected_points"]
    )


def test_a_rival_strategy_carries_the_decision_and_agrees_with_its_own_captain_label(
    world: dict[str, Any],
) -> None:
    inputs, projection, rules = _world_context(world)
    rival = _rival_squad(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, rival),
        }
    )
    payload = advise_entry(
        _request(strategy="fark-yarat", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    captain = payload["captain"]
    assert isinstance(captain, dict) and len(payload["starting_xi"]) == 11
    rival_captain = provider.picks(202, "2026-27", 1).captain
    assert payload["captain_agreement"] == (captain["player_id"] == rival_captain)
    assert isinstance(payload["expected_own_points"], float)


def test_a_decision_without_its_week_publishes_no_lineup(world: dict[str, Any]) -> None:
    """A menu entry handed over without its plan week gets null lineup fields, never an
    invented eleven."""

    from squadopt.application.advice import build_advice_payload
    from squadopt.application.entries import held_squad_from_picks

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    prices = {
        int(str(row["player_id"])): int(str(row["price_tenths"]))
        for _, row in inputs.players.iterrows()
    }
    held = held_squad_from_picks(picks, current_prices=prices)
    _plan, decision, _config = advice_service.plan_transfers(inputs, projection, held, rules)
    payload = build_advice_payload(
        picks, inputs, projection, rules, league_id=352490, mode="garantici", decision=decision
    )
    for name in ("expected_own_points", "captain", "vice_captain", "starting_xi", "bench", "chip"):
        assert payload[name] is None


def _rival_squad(world: dict[str, Any]) -> list[int]:
    # Only the first eleven (the public XI) matters to the band. It is arranged to
    # share exactly six players with the member's fifteen, so the differential band
    # (overlap <= 5) is one same-position swap away — reachable within the world's
    # budget and club caps, and the constraint still has to bind for the test to mean
    # anything.
    codes = [1004, 1005, 1006, 1012, 1013, 1014]  # shared with the member
    codes += [1003, 1009, 1017, 1018, 1019]  # outsiders completing the eleven
    codes += [1010, 1011, 1023, 1024]  # bench, outside the band
    return codes


def test_a_rival_strategy_computes_against_the_named_rival(world: dict[str, Any]) -> None:
    """fark-yarat with a rival: banded plan, price tag, and only publishable fields."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    payload = advise_entry(
        _request(strategy="fark-yarat", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    assert payload["mode"] == "fark-yarat"
    assert payload["rival_entry_id"] == 202
    assert payload["rival_label"] == "entry-202"
    # The applied band holds; the declared target may relax to avoid paid transfers.
    overlap = payload["overlap_count"]
    applied = payload["overlap_applied"]
    assert payload["overlap_target"] == 5
    assert isinstance(applied, int) and 5 <= applied <= 11
    assert isinstance(overlap, int) and 0 <= overlap <= applied
    chosen = {row["player_id"] for row in [*payload["starting_xi"], *payload["bench"]]}
    rival = provider.picks(202, "2026-27", 1)
    assert overlap == len(chosen & set(rival.starting_xi))
    # The price tag is the control's expected points minus the banded plan's — a
    # constraint can only cost, never pay.
    cost = payload["expected_points_cost"]
    assert isinstance(cost, float) and cost >= 0.0
    # The gap is a mean in expected points; its spread is not computed, and no
    # probability-shaped field exists anywhere in the payload.
    assert isinstance(payload["expected_gap_vs_rival"], float)
    assert isinstance(payload["captain_agreement"], bool)
    assert payload["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert not any("probab" in key or key.startswith("p_") for key in payload)


def test_a_rival_missing_from_the_projection_is_refused_not_scored_as_zero(
    world: dict[str, Any],
) -> None:
    inputs, projection, rules = _world_context(world)
    rival = _rival_squad(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, rival),
        }
    )
    incomplete = dataclasses.replace(
        projection,
        table=projection.table.loc[projection.table["player_id"] != rival[0]].reset_index(
            drop=True
        ),
    )

    with pytest.raises(EntryError, match="cannot treat missing players as zero"):
        advise_entry(
            _request(strategy="fark-yarat", rival_entry_id=202),
            provider=provider,
            inputs=inputs,
            projection=incomplete,
            rules=rules,
        )


def test_an_unproven_control_is_published_with_its_own_account(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A control the solver found but could not prove still anchors the price tag —
    the tag then carries the control's status and bound gap beside it, instead of the
    member vanishing from the rival strategies."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    original = advice_service.plan_transfers

    def feasible_control(*args: Any, **kwargs: Any) -> tuple[Any, ...]:
        plan, decision, config = original(*args, **kwargs)
        return (
            dataclasses.replace(
                plan,
                solver_status=SolverStatus.FEASIBLE,
                diagnostics={**dict(plan.diagnostics), "absolute_optimality_gap": 0.75},
            ),
            decision,
            config,
        )

    monkeypatch.setattr(advice_service, "plan_transfers", feasible_control)

    payload = advise_entry(
        _request(strategy="fark-yarat", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    assert payload["control_solver_status"] == "FEASIBLE"
    assert payload["control_optimality_gap"] == 0.75
    assert isinstance(payload["expected_points_cost"], float)


def test_a_precomputed_control_gives_the_same_bytes(world: dict[str, Any]) -> None:
    """The batch solves each member's control once and renders the whole rival menu
    from it; the answer must be byte-identical to the per-request solve."""

    from squadopt.application.advice import solve_member_control

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    provider = _Provider({101: picks, 202: _member_picks(world, 202, _rival_squad(world))})
    control = solve_member_control(picks, inputs, projection, rules)
    for request in (_request(), _request(strategy="fark-yarat", rival_entry_id=202)):
        direct = advise_entry(
            request, provider=provider, inputs=inputs, projection=projection, rules=rules
        )
        reused = advise_entry(
            request,
            provider=provider,
            inputs=inputs,
            projection=projection,
            rules=rules,
            control=control,
        )
        assert json.dumps(reused, sort_keys=True) == json.dumps(direct, sort_keys=True)
    # Another member's control is refused, not silently used.
    other = dataclasses.replace(control, picks=dataclasses.replace(picks, entry_id=202))
    with pytest.raises(EntryError, match="solved for entry 202"):
        advise_entry(
            _request(),
            provider=provider,
            inputs=inputs,
            projection=projection,
            rules=rules,
            control=other,
        )


@pytest.mark.parametrize("paid_candidate", ["alternative", "chosen"])
def test_the_price_tag_and_the_gap_are_net_of_hits(
    world: dict[str, Any], paid_candidate: str
) -> None:
    """The target band's paid plan is priced net of hits wherever it is published.

    A cheap relaxed hold wins in one case; a band buying the high-scoring forwards wins
    in the other. The gap always subtracts the chosen plan's own charge.
    """

    from squadopt.application.advice import (
        net_expected_points,
        solve_member_control,
        solve_pricing_control,
    )
    from squadopt.application.entries import held_squad_from_picks
    from squadopt.live import plan_transfers_with_overlap
    from squadopt.planning import FirstWeekOverlap

    if paid_candidate == "chosen":
        inputs, projection, rules = _margin_split_context(world)
        squad, rival_squad = _MARGIN_SPLIT_MEMBER, _MARGIN_SPLIT_RIVAL
        strategy, minimum, maximum = "ortak-koru", 9, None
    else:
        inputs, projection, rules = _world_context(world)
        squad, rival_squad = _legal_squad(world), _rival_squad(world)
        strategy, minimum, maximum = "fark-yarat", None, 5
    picks = _member_picks(world, 101, squad)
    rival = _member_picks(world, 202, rival_squad)
    provider = _Provider({101: picks, 202: rival})
    payload = advise_entry(
        _request(strategy=strategy, rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    control = solve_member_control(picks, inputs, projection, rules)
    prices = {
        int(str(row["player_id"])): int(str(row["price_tenths"]))
        for _, row in inputs.players.iterrows()
    }
    held = held_squad_from_picks(picks, current_prices=prices)
    pricing = solve_pricing_control(inputs, projection, held, rules, control)
    band = FirstWeekOverlap(
        player_ids=frozenset(rival.starting_xi), minimum=minimum, maximum=maximum
    )
    plan, _decision, _config = plan_transfers_with_overlap(inputs, projection, held, rules, band)
    assert float(plan.total_transfer_hit_points or 0.0) > 0.0
    if paid_candidate == "chosen":
        assert payload["plan_kind"] == "with_hits"
        paid = payload
    else:
        assert payload["plan_kind"] == "within_free_transfers"
        assert payload["transfer_hit_points"] == 0.0
        paid = payload["alternative_plan"]
        assert isinstance(paid, dict) and paid["kind"] == "with_hits"
    assert paid["transfer_hit_points"] == plan.total_transfer_hit_points
    assert paid["expected_points_cost"] == pytest.approx(
        net_expected_points(pricing) - net_expected_points(plan)
    )
    assert payload["expected_points_cost"] == pytest.approx(
        net_expected_points(pricing)
        - (float(str(payload["expected_own_points"])) - float(str(payload["transfer_hit_points"])))
    )
    expected = {
        int(str(row["player_id"])): float(str(row["expected_points"]))
        for _, row in projection.table.iterrows()
    }
    rival_expected = sum(expected[p] for p in rival.starting_xi) + expected[rival.captain]
    own = payload["expected_own_points"]
    assert isinstance(own, float)
    assert payload["expected_gap_vs_rival"] == pytest.approx(
        own - float(str(payload["transfer_hit_points"])) - rival_expected
    )


def test_a_member_is_shown_the_games_charge_never_the_planning_margin(
    world: dict[str, Any],
) -> None:
    """The one number a member reads about a hit is the four points the game takes.

    ``MEMBER_PLANNING_POLICY`` prices a paid transfer at 8 inside the solve — a caution
    margin on a projection that overstates transfer gains — and at the game's 4 in every
    number that leaves it. This member's plan pays one hit, so the two would differ if
    the margin leaked: through the plan, the decision the ledger records, the advice
    payload's ``transfer_hit_points``, and ``net_expected_points``, which decides
    between two solved plans and must therefore compare at what is actually docked.

    The charge is stated once, on the week. This member's plan makes two transfers and
    pays for one of them, so a per-move copy of the week's charge would show a reader
    two rows of 4 for a week the game docks 4 once.
    """

    from squadopt.application.advice import net_expected_points, solve_member_control
    from squadopt.live.transfers import MEMBER_PLANNING_POLICY

    margin = MEMBER_PLANNING_POLICY["transfer_hit_cost_points"]
    charge = MEMBER_PLANNING_POLICY["hit_points_charged"]
    assert isinstance(margin, float) and isinstance(charge, float) and margin > charge

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    control = solve_member_control(picks, inputs, projection, rules)
    week = control.plan.weeks[0]

    assert control.transfer_config.transfer_hit_cost_points == margin
    assert control.transfer_config.hit_points_charged == charge
    assert week.paid_transfer_count == 1, "the pin is vacuous unless a hit is paid"
    assert week.transfer_hit_points == charge
    assert control.plan.total_transfer_hit_points == charge
    assert control.decision.transfer_hit_points == charge
    assert control.decision.transfer_hit_cost_points == charge
    assert net_expected_points(control.plan) == pytest.approx(
        float(control.plan.total_projected_score or 0.0) - charge
    )

    payload = advise_entry(
        _request(),
        provider=_Provider({101: picks}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    moves = payload["moves"]
    assert isinstance(moves, list) and len(moves) == 2
    assert payload["transfer_hit_points"] == charge
    assert not any("expected_points_cost" in move for move in moves)


def _club_legal_squad(world: dict[str, Any]) -> list[int]:
    """A fifteen the game would accept as held: 2/5/5/3, at most three per club, nobody
    unavailable — so one free transfer is a real budget rather than an impossibility."""

    inputs, projection, _ = _world_context(world)
    unavailable = set(projection.unavailable_players)
    quotas = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
    per_club: dict[str, int] = {}
    chosen: list[int] = []
    rows = inputs.players.sort_values("player_id")
    for position, quota in quotas.items():
        taken = 0
        for _, row in rows.loc[rows["position"] == position].iterrows():
            player = int(str(row["player_id"]))
            club = str(row["team_id"])
            if player in unavailable or per_club.get(club, 0) >= 3:
                continue
            chosen.append(player)
            per_club[club] = per_club.get(club, 0) + 1
            taken += 1
            if taken == quota:
                break
        assert taken == quota, (position, taken)
    return chosen


def test_a_rival_strategy_spends_the_free_transfers_before_it_spends_hits(
    world: dict[str, Any],
) -> None:
    """Every extra transfer costs four points; a one-week band is not worth buying. The
    strategy solves the band within the free transfers (the band relaxed to what they
    reach) and again at its target with hits, keeps the higher net expected points, and
    publishes the other as the alternative with its price."""

    inputs, projection, rules = _world_context(world)
    squad = _club_legal_squad(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, squad),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    payload = advise_entry(
        _request(strategy="ortak-koru", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    assert payload["transfer_cap"] == 1  # the public endpoints show no banked transfer
    assert payload["overlap_target"] == 9
    applied = payload["overlap_applied"]
    assert isinstance(applied, int) and 1 <= applied <= 9
    assert payload["plan_kind"] in {"within_free_transfers", "with_hits"}
    hits = float(str(payload["transfer_hit_points"]))
    if payload["plan_kind"] == "within_free_transfers":
        assert len(payload["moves"]) <= 1 and hits == 0.0
        alternative = payload["alternative_plan"]
        if alternative is not None:
            assert alternative["kind"] == "with_hits"
            assert alternative["overlap_applied"] == 9
            assert alternative["transfer_hit_points"] >= 0.0
    else:
        assert applied == 9
        alternative = payload["alternative_plan"]
        assert alternative is None or alternative["kind"] == "within_free_transfers"


def test_a_grandfathered_squad_can_roll_instead_of_buying_the_target_band(
    world: dict[str, Any],
) -> None:
    """Four held from each of two clubs can roll until the next actual transfer.

    Reaching the target needs paid corrective transfers, so the better net plan keeps
    the held squad and states its relaxed band beside the paid alternative.
    """

    inputs, projection, rules = _world_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    payload = advise_entry(
        _request(strategy="fark-yarat", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    assert payload["plan_kind"] == "within_free_transfers"
    assert payload["overlap_target"] == 5
    assert payload["overlap_applied"] == payload["overlap_count"] == 6
    assert payload["moves"] == []
    assert payload["transfer_hit_points"] == 0.0
    held = {row["player_id"] for row in [*payload["starting_xi"], *payload["bench"]]}
    assert held == set(_legal_squad(world))
    alternative = payload["alternative_plan"]
    assert isinstance(alternative, dict) and alternative["kind"] == "with_hits"
    assert alternative["overlap_applied"] == 5
    assert alternative["transfer_hit_points"] > 0.0


def test_the_rival_changes_labels_not_the_baseline(world: dict[str, Any]) -> None:
    """The saf-puan answer is byte-identical whether or not a rival entry exists in the
    capture: the rival is a parameter of rival strategies, never an input to the
    baseline — the invariance rule, exercised at the seam the backend will call."""

    inputs, projection, rules = _world_context(world)
    alone = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    accompanied = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    baseline_alone = advise_entry(
        _request(), provider=alone, inputs=inputs, projection=projection, rules=rules
    )
    baseline_accompanied = advise_entry(
        _request(), provider=accompanied, inputs=inputs, projection=projection, rules=rules
    )
    assert baseline_alone == baseline_accompanied


@pytest.mark.parametrize(
    ("strategy", "entry_id"),
    [("saf-puan", 101), ("fark-yarat", 101), ("fark-yarat", 202)],
)
@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"entry_id": 303}, "Picks entry_id"),
        ({"season": "2024-25"}, "Picks season"),
        ({"gameweek": 2}, "Picks gameweek"),
        ({"source_snapshot_id": "another-capture"}, "another capture"),
    ],
)
def test_mismatched_member_or_rival_picks_are_refused_before_solving(
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    strategy: str,
    entry_id: int,
    changes: dict[str, object],
    message: str,
) -> None:
    inputs, projection, rules = _world_context(world)
    picks = {
        101: _member_picks(world, 101, _legal_squad(world)),
        202: _member_picks(world, 202, _rival_squad(world)),
    }
    picks[entry_id] = dataclasses.replace(picks[entry_id], **changes)

    def unexpected_solve(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Mismatched picks must be rejected before either planner is called.")

    monkeypatch.setattr(advice_service, "plan_transfers", unexpected_solve)
    monkeypatch.setattr(advice_service, "plan_transfers_with_overlap", unexpected_solve)
    request = _request(strategy=strategy, rival_entry_id=202 if strategy != "saf-puan" else None)

    with pytest.raises(EntryError, match=message):
        advise_entry(
            request,
            provider=_Provider(picks),
            inputs=inputs,
            projection=projection,
            rules=rules,
        )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"season": "2024-25"}, "rules belong to another season"),
        ({"source_snapshot_id": "another-capture"}, "rules belong to another capture"),
    ],
)
def test_mismatched_rules_are_refused_before_solving(
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    message: str,
) -> None:
    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})

    def unexpected_solve(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Mismatched rules must be rejected before the planner is called.")

    monkeypatch.setattr(advice_service, "plan_transfers", unexpected_solve)

    with pytest.raises(EntryError, match=message):
        advise_entry(
            _request(),
            provider=provider,
            inputs=inputs,
            projection=projection,
            rules=dataclasses.replace(rules, **changes),
        )


def test_picks_without_capture_metadata_keep_their_existing_payload(
    world: dict[str, Any],
) -> None:
    inputs, projection, rules = _world_context(world)
    picks = dataclasses.replace(
        _member_picks(world, 101, _legal_squad(world)), source_snapshot_id=None
    )

    payload = advise_entry(
        _request(),
        provider=_Provider({101: picks}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["entry_id"] == 101
    assert payload["source_snapshot_id"] is None


# --- what the published rows may say ------------------------------------------------


#: A world built so the caution margin and the game's charge disagree about the second
#: transfer. Everyone is worth 2.0; 1024 is worth 12.0 and 1023 is worth 8.0, so the free
#: transfer buys 1024 outright and the next transfer's gross gain is 6.0 — above the
#: game's charge of 4 and below MEMBER_PLANNING_POLICY's caution margin of 8, so the
#: control declines it. ``ortak-koru``'s floor of nine needs both 1023 and 1024, which is
#: two transfers on one free transfer: the band buys what the margin refused.
_MARGIN_SPLIT_MEMBER = [
    *[1001, 1002],  # GK
    *[1004, 1006, 1007, 1008, 1009],  # DEF
    *[1013, 1014, 1015, 1016, 1017],  # MID
    *[1020, 1021, 1022],  # FWD
]
_MARGIN_SPLIT_RIVAL = [
    *[1023, 1024, 1001, 1002, 1004, 1006, 1007, 1008, 1009, 1003, 1005],  # the public eleven
    *[1010, 1011, 1012, 1018],  # the bench, outside the band
]


def _margin_split_context(world: dict[str, Any]) -> tuple[Any, Any, Any]:
    """``_world_context`` with the projection above, rewritten into the same handoff."""

    from squadopt.data.snapshots import read_snapshot
    from squadopt.live import read_inputs, read_season_rules
    from squadopt.live.recommendation import project, read_projection_handoff

    points = {code: 2.0 for code in range(1001, 1025)}
    points[1024] = 12.0
    points[1023] = 8.0
    handoff_path = world_module._handoff(world, points=points)
    snapshot = read_snapshot(world["snapshot_root"], world["gw2_id"])
    inputs = read_inputs(snapshot, season=league_views_tests.SEASON, gameweek=2)
    projection = project(inputs, in_season=read_projection_handoff(handoff_path))
    rules = read_season_rules(snapshot, season=league_views_tests.SEASON)
    return inputs, projection, rules


def _margin_split_payload(world: dict[str, Any]) -> dict[str, object]:
    inputs, projection, rules = _margin_split_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _MARGIN_SPLIT_MEMBER),
            202: _member_picks(world, 202, _MARGIN_SPLIT_RIVAL),
        }
    )
    return advise_entry(
        _request(strategy="ortak-koru", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )


def test_a_strategy_is_never_published_as_giving_up_negative_points(
    world: dict[str, Any],
) -> None:
    """The price tag is a price, never a discount.

    The control and the banded candidates are all solved under the caution margin, and
    the tag compares them at the game's charge — two different objectives, so the band's
    forced paid transfer could out-net the control and the tag went negative, telling
    this member the strategy hands them two expected points. The anchor is now solved at
    the charge, so the comparison is between maximisers of the same objective, and the
    alternative carries the same guarantee.
    """

    payload = _margin_split_payload(world)

    assert payload["plan_kind"] == "with_hits"  # vacuous unless the band buys a hit
    assert payload["overlap_applied"] == 9
    cost = payload["expected_points_cost"]
    assert isinstance(cost, float) and cost >= 0.0
    alternative = payload["alternative_plan"]
    assert isinstance(alternative, dict)
    assert float(str(alternative["expected_points_cost"])) >= 0.0


def _unproven_margin_split_payload(
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    *,
    control_gap: float,
    worse_control: bool,
) -> dict[str, object]:
    """``_margin_split_payload`` with the pricing control left unproven.

    ``worse_control`` makes the anchor what a cut-off search actually hands back: a real
    feasible plan worth less than the band's — here the band solve's own first plan, a
    plan with no strategy constraint required — carrying the distance to its bound. That
    is the case where the difference of the two returned values is negative.
    """

    inputs, projection, rules = _margin_split_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _MARGIN_SPLIT_MEMBER),
            202: _member_picks(world, 202, _MARGIN_SPLIT_RIVAL),
        }
    )
    plain = advice_service.plan_transfers
    banded = advice_service.plan_transfers_with_overlap
    band_plans: list[Any] = []

    def watch_band(*args: Any, **kwargs: Any) -> tuple[Any, ...]:
        result = banded(*args, **kwargs)
        band_plans.append(result[0])
        return result

    def unproven_control(*args: Any, **kwargs: Any) -> tuple[Any, ...]:
        plan, decision, config = plain(*args, **kwargs)
        # Only the pricing anchor names the game's charge; the published saf-puan
        # control is solved by the same function and must stay as it is.
        if "transfer_hit_cost_points" not in kwargs:
            return plan, decision, config
        anchor = band_plans[0] if worse_control else plan
        return (
            dataclasses.replace(
                anchor,
                solver_status=SolverStatus.FEASIBLE,
                diagnostics={**dict(anchor.diagnostics), "absolute_optimality_gap": control_gap},
            ),
            decision,
            config,
        )

    monkeypatch.setattr(advice_service, "plan_transfers_with_overlap", watch_band)
    monkeypatch.setattr(advice_service, "plan_transfers", unproven_control)
    return advise_entry(
        _request(strategy="ortak-koru", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )


def test_a_price_against_an_unproven_control_publishes_no_ceiling(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A price measured against a plan nobody proved carries no ceiling at all.

    The solver's gap is in planner-objective units, which count a tenth of the bench, and
    a price is in net points. The rival's anchor is solved at the game's charge, so the
    bench is the whole difference here, and it is enough: an anchor scoring 50 with a
    bench of 10 has objective 51, and with a gap of 0.5 a plan scoring 51.4 with a bench
    of 0 (objective 51.4) is inside the bound and nets 1.4 above the anchor, where the
    old ceiling allowed 0.5. So the tag is published as measured, the control's status
    and gap beside it, and no ceiling, on the plan and on the alternative alike; the page
    then prints no price.
    """

    payload = _unproven_margin_split_payload(
        world, monkeypatch, control_gap=3.0, worse_control=False
    )

    assert payload["control_solver_status"] == "FEASIBLE"
    assert payload["control_optimality_gap"] == 3.0
    assert float(str(payload["expected_points_cost"])) >= 0.0
    assert "expected_points_cost_ceiling" not in payload
    alternative = payload["alternative_plan"]
    assert isinstance(alternative, dict)
    assert float(str(alternative["expected_points_cost"])) >= 0.0
    assert "expected_points_cost_ceiling" not in alternative


def test_an_anchor_the_search_left_below_the_band_plan_publishes_no_ceiling(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The case that makes the difference of two returned values negative.

    A cut-off search hands back a real plan worth less than the band's. The difference
    the tag is built from is then negative (a strategy reading as a gift), and the anchor
    is floored at the best plan solved here so the tag stays a price. That floor is a
    flat zero nobody measured as a cost, and with the anchor unproven nothing bounds the
    cost from above either, so no ceiling is published and nothing is printed as one.
    """

    payload = _unproven_margin_split_payload(
        world, monkeypatch, control_gap=3.0, worse_control=True
    )

    assert float(str(payload["expected_points_cost"])) == 0.0  # the anchor came back lower
    assert "expected_points_cost_ceiling" not in payload


def test_a_proven_price_tag_and_its_ceiling_are_the_same_number(world: dict[str, Any]) -> None:
    """Nothing a proven plan publishes moves: the ceiling meets the tag exactly.

    Under the control's proof the tag is measured against the right plan, so the most the
    band can cost is the tag, and the member reads today's sentence and today's figure.
    """

    payload = _margin_split_payload(world)

    assert payload["control_solver_status"] == "OPTIMAL"
    assert payload["control_optimality_gap"] == 0.0
    assert payload["expected_points_cost_ceiling"] == payload["expected_points_cost"]
    alternative = payload["alternative_plan"]
    assert isinstance(alternative, dict)
    assert alternative["expected_points_cost_ceiling"] == alternative["expected_points_cost"]


def test_no_published_ceiling_can_be_a_giveaway(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ceiling is never below zero, never apart from the tag, and never unproven.

    A band only removes plans, so the true cost cannot be negative. Where a ceiling is
    published it is the tag under a proven control; where the control is unproven there
    is none. Both hold on the published plan and on the alternative beside it, so no
    reader of either number is ever told a constrained plan hands them points.
    """

    payloads = [
        _margin_split_payload(world),
        _unproven_margin_split_payload(world, monkeypatch, control_gap=3.0, worse_control=False),
        _unproven_margin_split_payload(world, monkeypatch, control_gap=3.0, worse_control=True),
    ]
    for payload in payloads:
        proven = payload["control_solver_status"] == "OPTIMAL"
        alternative = payload["alternative_plan"]
        documents = [payload, *([alternative] if isinstance(alternative, dict) else [])]
        for document in documents:
            cost = float(str(document["expected_points_cost"]))
            assert cost >= 0.0
            if proven:
                assert document["expected_points_cost_ceiling"] == cost
            else:
                assert "expected_points_cost_ceiling" not in document


def test_an_unproven_control_without_a_measured_bound_publishes_no_ceiling(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unproven control with no measured bound leaves its gap and the ceiling absent.

    "The proof did not finish" and "the proof finished at zero" are different facts. The
    planner records the distance to its bound beside every plan it could not prove, so
    this shape does not arise from it; if it ever did, nothing is read off the missing
    measurement: the gap is published as null and no ceiling is published, never zero.
    """

    inputs, projection, rules = _margin_split_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _MARGIN_SPLIT_MEMBER),
            202: _member_picks(world, 202, _MARGIN_SPLIT_RIVAL),
        }
    )
    plain = advice_service.plan_transfers

    def gapless_control(*args: Any, **kwargs: Any) -> tuple[Any, ...]:
        plan, decision, config = plain(*args, **kwargs)
        if "transfer_hit_cost_points" not in kwargs:
            return plan, decision, config
        diagnostics = {k: v for k, v in plan.diagnostics.items() if k != "absolute_optimality_gap"}
        return (
            dataclasses.replace(plan, solver_status=SolverStatus.FEASIBLE, diagnostics=diagnostics),
            decision,
            config,
        )

    monkeypatch.setattr(advice_service, "plan_transfers", gapless_control)
    payload = advise_entry(
        _request(strategy="ortak-koru", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["control_solver_status"] == "FEASIBLE"
    assert payload["control_optimality_gap"] is None
    assert "expected_points_cost_ceiling" not in payload


def test_the_price_ceiling_travels_through_the_declared_envelope(world: dict[str, Any]) -> None:
    """A new published field goes through the catalogue's closed set or not at all.

    ``PUBLISHABLE_FIELDS`` is the meta-gate against a probability creeping into what a
    member reads, and it is worth nothing if the producer can add a key beside it. Every
    key this payload carries that is not request or document metadata must be one the
    strategy declares.
    """

    from squadopt.application.strategies import STRATEGY_CATALOG

    #: What every advice document carries whatever the strategy is: the request it
    #: answers, where it came from, and how complete the squad behind it was.
    envelope = {
        "season",
        "gameweek",
        "entry_id",
        "league_id",
        "mode",
        "window",
        "source_snapshot_id",
        "rival_label",
        "rival_entry_id",
        "data_quality",
        "missing_fields",
        "squad_basis",
    }
    inputs, projection, rules = _world_context(world)
    provider = _Provider(
        {
            101: _member_picks(world, 101, _legal_squad(world)),
            202: _member_picks(world, 202, _rival_squad(world)),
        }
    )
    payload = advise_entry(
        _request(strategy="fark-yarat", rival_entry_id=202),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    declared = STRATEGY_CATALOG["fark-yarat"].publishes
    assert "expected_points_cost_ceiling" in declared
    assert set(payload) - envelope <= declared


def test_the_pure_points_baseline_publishes_no_price_ceiling(world: dict[str, Any]) -> None:
    """The ceiling belongs to a price, and saf-puan is what prices are measured against.

    Publishing one there would move the bytes of every document the site already serves
    for a number that is zero by construction.
    """

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    payload = advise_entry(
        _request(),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert "expected_points_cost_ceiling" not in payload


def test_a_multi_transfer_week_states_its_hit_charge_once(world: dict[str, Any]) -> None:
    """A week's hit charge belongs to the week, not to one move.

    This plan makes two transfers and pays for one of them. Copying the week's charge
    onto every move row would show a reader two rows of 4 for a week the game docks 4,
    and nothing measures what share of a week's charge belongs to a single swap — so no
    move row carries one and the payload states the charge once.
    """

    payload = _margin_split_payload(world)
    moves = payload["moves"]

    assert isinstance(moves, list) and len(moves) == 2
    assert payload["transfer_hit_points"] == 4.0
    for move in moves:
        assert "expected_points_cost" not in move


def test_every_published_move_names_a_swap_the_game_would_accept(
    world: dict[str, Any],
) -> None:
    """Rows are paired by pitch position, not by the order of two id-sorted lists.

    The planner hands over its transfers sorted by player id, and an FPL element code
    says nothing about position, so pairing by index publishes rows the game's own
    transfer screen would refuse. The synthetic world numbers its players in position
    blocks and so cannot cross them; these are real codes and positions from the
    published pool (``web/public/data/2026-27/gw01/pool.json``), whose id order does
    cross. The row set is unchanged by the pairing.

    The four players here are not a fifteen, so the eleven behind each row cannot be
    chosen and no row carries a measured share: the rows are published without one
    rather than with the raw two-player difference they used to carry.
    """

    import pandas as pd

    pool = {
        int(str(row["player_id"])): row
        for _, row in pd.DataFrame(
            {
                "player_id": [141746, 200834, 201895, 607464],
                "name": ["A", "B", "C", "D"],
                "team_id": ["T", "T", "T", "T"],
                "position": ["MID", "DEF", "DEF", "MID"],
                "expected_points": [6.0, 3.0, 5.0, 9.0],
            }
        ).iterrows()
    }
    moves, gain = advice_service._moves(
        [141746, 200834],
        [201895, 607464],
        by_id=pool,
        pool_by_id=pool,
        held=[141746, 200834],
        gameweek=2,
        reason_code="mode_tradeoff",
    )

    assert len(moves) == 2
    for move in moves:
        assert move["player_out"]["position"] == move["player_in"]["position"]
    assert [move["expected_points_delta"] for move in moves] == [None, None]
    assert gain is None
    # The real payload agrees: nothing else re-orders the rows.
    inputs, projection, rules = _world_context(world)
    payload = advise_entry(
        _request(),
        provider=_Provider({101: _member_picks(world, 101, _legal_squad(world))}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    for move in payload["moves"]:
        assert move["player_out"]["position"] == move["player_in"]["position"]


def test_the_one_week_plan_is_not_captioned_as_a_longer_window(world: dict[str, Any]) -> None:
    """``window_value`` is a claim about a longer window; this payload has none.

    The caption was keyed on the mode, so the default one-week saf-puan advice — the page
    every member lands on — labelled each move with a sentence about a longer window
    recovering the transfer cost. The one-week plan has its own reason now, and only the
    multi-week window keeps ``window_value`` (``test_member_windows``).
    """

    inputs, projection, rules = _world_context(world)
    payload = advise_entry(
        _request(),
        provider=_Provider({101: _member_picks(world, 101, _legal_squad(world))}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["window"] == 1 and payload["mode"] == "saf-puan"
    moves = payload["moves"]
    assert isinstance(moves, list) and moves
    assert {move["reason_code"] for move in moves} == {"points_gain"}


def test_the_rows_and_the_headline_are_one_basis_and_add_up_to_the_gain(
    world: dict[str, Any],
) -> None:
    """Every points figure the card prints is the eleven with the captain doubled.

    A move row used to be the raw difference between the two players' own projections,
    which is a fifteen-man number: it counted a player leaving the bench as a loss the
    member would never have taken, and it summed to something no other figure on the page
    agreed with. A row is now that swap's share of what the plan gains against holding the
    squad, measured on the payload's own basis with the rows above it already applied, so
    the rows add up to ``expected_gain_vs_hold`` exactly and that figure is the difference
    between two totals stated in the same units as ``expected_own_points``.
    """

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    payload = advise_entry(
        _request(),
        provider=_Provider({101: picks}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    moves = payload["moves"]
    assert isinstance(moves, list) and moves
    gain = payload["expected_gain_vs_hold"]
    assert isinstance(gain, float)
    assert sum(float(str(move["expected_points_delta"])) for move in moves) == pytest.approx(gain)

    # The same arithmetic from the outside: the plan's own total, less what the member
    # would have fielded from the fifteen they already hold.
    pool = {
        int(str(row["player_id"])): (str(row["position"]), float(str(row["expected_points"])))
        for _, row in projection.table.iterrows()
    }
    hold = advice_service.best_eleven_points(pool[player] for player in picks.squad)
    assert hold is not None
    assert float(str(payload["expected_own_points"])) - hold == pytest.approx(gain)


def test_a_swap_out_of_the_bench_is_not_priced_as_a_swap_out_of_the_eleven() -> None:
    """A player who was never going to start costs nothing to sell.

    This is the reading the fifteen-man difference got wrong, and it is worth pinning on
    its own: replacing a benched player with one who does start is worth what the eleven
    gains, not the difference between two projections the member would only have scored
    one of.
    """

    held: list[tuple[str, float]] = [
        ("GK", 6.0),
        ("GK", 1.0),
        *[("DEF", 5.0)] * 5,
        *[("MID", 4.0)] * 4,
        ("MID", 1.0),
        *[("FWD", 3.0)] * 3,
    ]
    assert len(held) == 15
    before = advice_service.best_eleven_points(held)
    assert before is not None

    # The outgoing midfielder is the 1.0 on the bench; the incoming one is worth 4.5.
    swapped = [*held]
    swapped[swapped.index(("MID", 1.0))] = ("MID", 4.5)
    after = advice_service.best_eleven_points(swapped)
    assert after is not None

    # The raw two-player difference is 3.5. What the eleven gains is 0.5: the newcomer
    # displaces the weakest starting midfielder, who drops to the bench.
    assert after - before == pytest.approx(0.5)


def test_a_fifteen_with_no_legal_eleven_is_worth_nothing_measurable() -> None:
    """Absent is not zero, at the one place the arithmetic can fail."""

    assert advice_service.best_eleven_points([]) is None
    # No goalkeeper: the game has no eleven to field from this, so neither does this.
    assert advice_service.best_eleven_points([("MID", 5.0)] * 15) is None


def test_the_one_week_plan_states_that_no_chip_was_offered(world: dict[str, Any]) -> None:
    """``chip: null`` is what a plan that never weighed a chip looks like.

    The solver is handed an empty chip availability on every member path, so the one-week
    payload's null chip was not a decision. The windows already stated the limit; the
    one-week payload states the same sentence, in the same words, so the page can say so.
    """

    inputs, projection, rules = _world_context(world)
    payload = advise_entry(
        _request(),
        provider=_Provider({101: _member_picks(world, 101, _legal_squad(world))}),
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["chip"] is None
    assert payload["stated_limits"] == [advice_service.NO_CHIP_LIMIT]
    assert advice_service.NO_CHIP_LIMIT in advice_service.WINDOW_STATED_LIMITS


def _managers_word(player_id: int, disposition: str) -> ManagerWords:
    return ManagerWords(
        season="2026-27",
        gameweek=2,
        source_kind="synthetic_fixture",
        source_label="club_news_v1.fixture.json",
        evidence_table="rotation_evidence_v4_2026-27_gw02.csv",
        clubs_covered=("Club 1",),
        words=(_verified_manager_word(player_id, disposition),),
    )


def _ids(players: object) -> set[int]:
    assert isinstance(players, list)
    return {int(str(player["player_id"])) for player in players}


def test_the_managers_word_keeps_the_named_player_out_and_prices_it(
    world: dict[str, Any],
) -> None:
    """Switched on, the word is a constraint with a price: the named player is out of
    the eleven and the armband, the tag is never negative, the ceiling never below it,
    and the payload carries the words the member is being asked to weigh. The baseline's
    captain is chosen as the named player whether the member holds him or would buy him,
    because a ruled-out player must not be bought and started either."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    baseline = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )
    starter = int(str(baseline["captain"]["player_id"]))  # type: ignore[index]

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(starter, "stated_expected_absent"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["mode"] == "saf-puan" and payload["window"] == 1
    assert starter not in _ids(payload["starting_xi"])
    assert int(str(payload["captain"]["player_id"])) != starter  # type: ignore[index]
    cost = float(str(payload["expected_points_cost"]))
    assert cost >= 0.0
    assert float(str(payload["expected_points_cost_ceiling"])) >= cost
    assert payload["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    evidence = payload["evidence"]
    assert isinstance(evidence, dict)
    assert evidence["kind"] == "managers_word"
    assert evidence["source_kind"] == "synthetic_fixture"
    applied = evidence["applied"]
    assert isinstance(applied, list) and len(applied) == 1
    assert applied[0]["player_id"] == starter
    assert applied[0]["role"] == "not_starting"
    assert applied[0]["words"] == f"Player {starter} will miss the next Premier League match."
    assert applied[0]["source_url"] == "https://club.example/club-1/news"
    # A swap the pure-points control makes too keeps its own reason; the rest is there
    # because of what the page said, and at least one such swap exists here.
    control_swaps = {
        (move["player_out"]["player_id"], move["player_in"]["player_id"])  # type: ignore[index]
        for move in baseline["moves"]  # type: ignore[union-attr]
    }
    reasons = set()
    for move in payload["moves"]:  # type: ignore[union-attr]
        swap = (move["player_out"]["player_id"], move["player_in"]["player_id"])
        expected = "points_gain" if swap in control_swaps else "manager_word"
        assert move["reason_code"] == expected
        reasons.add(move["reason_code"])
    # In this world the repair transfers are the same with the rule on or off: the
    # difference is the lineup (the named player sits out and loses the armband).
    assert reasons <= {"points_gain", "manager_word"}
    assert evidence["binding"] is True


def test_a_word_that_binds_nobody_changes_nothing_and_says_so(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    baseline = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(999_999, "stated_expected_to_start"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    evidence = payload.pop("evidence")
    assert evidence["binding"] is False
    # Not binding: the control is also the best plan under the rule, so the price is zero
    # and so is its ceiling under the control's proof.
    assert payload.pop("expected_points_cost_ceiling") == 0.0
    assert payload["expected_points_cost"] == 0.0
    assert isinstance(evidence, dict) and evidence["applied"] == []
    assert payload == baseline


def test_an_unsigned_legacy_absence_cannot_constrain_the_plan(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    baseline = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )
    starter = int(str(baseline["captain"]["player_id"]))  # type: ignore[index]
    words = _managers_word(starter, "stated_expected_absent")
    unsigned = dataclasses.replace(
        words.words[0],
        words="He will not travel.",
        source_sha256=None,
        span_start=None,
        span_end=None,
        fixture_scope="unspecified",
        scope_verified=False,
        publication_verified=False,
        publication_source=None,
        publication_source_sha256=None,
    )
    legacy = dataclasses.replace(
        words, evidence_table="rotation_evidence_v2_2026-27_gw02.csv", words=(unsigned,)
    )
    assert legacy.exclusion() is None
    payload = advise_with_managers_word(
        _request(),
        words=legacy,
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )
    evidence = payload.pop("evidence")
    assert evidence["binding"] is False and evidence["applied"] == []
    assert payload.pop("expected_points_cost_ceiling") == 0.0
    assert payload == baseline


def test_the_managers_word_is_one_week_pure_points_only(world: dict[str, Any]) -> None:
    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    words = _managers_word(1001, "stated_expected_absent")
    with pytest.raises(EntryError, match="one-week pure-points"):
        advise_with_managers_word(
            _request(window=3),
            words=words,
            provider=provider,
            inputs=inputs,
            projection=projection,
            rules=rules,
        )
    with pytest.raises(EntryError, match="gameweek 2"):
        advise_with_managers_word(
            _request(),
            words=dataclasses.replace(words, gameweek=3),
            provider=provider,
            inputs=inputs,
            projection=projection,
            rules=rules,
        )


def test_a_word_about_a_held_player_the_control_benches_does_not_bind(
    world: dict[str, Any],
) -> None:
    """A held player the pure-points plan already leaves on the bench is shown to the
    member, but the plan and the price do not move."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    baseline = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )
    bench = [int(str(player["player_id"])) for player in baseline["bench"]]  # type: ignore[union-attr]
    held = set(_legal_squad(world))
    benched_and_held = next(player for player in bench if player in held)

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(benched_and_held, "stated_expected_absent"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    evidence = payload.pop("evidence")
    assert evidence["binding"] is False
    assert [item["player_id"] for item in evidence["applied"]] == [benched_and_held]
    payload.pop("expected_points_cost_ceiling")
    assert payload == baseline


def test_the_rows_of_a_switched_on_plan_are_measured_under_the_rule() -> None:
    """The hold walk benches a ruled-out starter, so selling him for a lesser player is a
    gain under the rule, as the member switched it on, not a loss."""

    held = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
    positions = ["GK", "GK"] + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    lookup: dict[int, tuple[str, float]] = {
        player: (position, 2.0) for player, position in zip(held, positions, strict=True)
    }
    lookup[8] = ("MID", 7.0)  # the ruled-out starter
    lookup[99] = ("MID", 6.0)  # the replacement
    exclusion = FirstWeekExclusion(not_starting=frozenset({8}))

    unconstrained = advice_service._attributed_gains([(8, 99)], held=held, lookup=lookup)
    constrained = advice_service._attributed_gains(
        [(8, 99)], held=held, lookup=lookup, exclusion=exclusion
    )

    assert unconstrained is not None and unconstrained[0] < 0
    assert constrained is not None and constrained[0] > 0


def test_a_player_barred_from_the_armband_is_not_the_vice_captain(world: dict[str, Any]) -> None:
    """The vice-captain wears the armband when the captain does not play, so the rule that
    bars a player from the armband bars him from the vice-captaincy too; the rest of the
    plan stays the control's when the rule binds nothing else."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    baseline = advise_entry(
        _request(), provider=provider, inputs=inputs, projection=projection, rules=rules
    )
    vice = int(str(baseline["vice_captain"]["player_id"]))  # type: ignore[index]

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(vice, "stated_rotation_risk"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
    )

    assert payload["evidence"]["binding"] is False  # type: ignore[index]
    new_vice = payload["vice_captain"]
    assert isinstance(new_vice, dict) and int(str(new_vice["player_id"])) != vice
    assert int(str(new_vice["player_id"])) != int(str(baseline["captain"]["player_id"]))  # type: ignore[index]
    assert payload["starting_xi"] == baseline["starting_xi"]
    assert payload["captain"] == baseline["captain"]


def test_a_binding_word_is_priced_against_the_control_under_one_policy(
    world: dict[str, Any],
) -> None:
    """The tag is the control's net minus the constrained plan's net, both solved under the
    member planning policy, floored at zero, and the ceiling is never below it."""

    inputs, projection, rules = _world_context(world)
    provider = _Provider({101: _member_picks(world, 101, _legal_squad(world))})
    control = advice_service.solve_member_control(
        _member_picks(world, 101, _legal_squad(world)), inputs, projection, rules
    )
    captain = int(str(control.plan.weeks[0].captain["player_id"]))

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(captain, "stated_expected_absent"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
        control=control,
    )

    assert payload["evidence"]["binding"] is True  # type: ignore[index]
    cost = float(str(payload["expected_points_cost"]))
    assert cost >= 0.0
    # This world's control is proven, so the ceiling is the price itself.
    assert control.plan.solver_status is SolverStatus.OPTIMAL
    assert payload["expected_points_cost_ceiling"] == cost
    assert payload["control_solver_status"] == control.plan.solver_status.name


def _unproven(control: MemberControl, gap: float) -> MemberControl:
    """``control`` as a search that stopped before its proof would hand it back."""

    plan = dataclasses.replace(
        control.plan,
        solver_status=SolverStatus.FEASIBLE,
        diagnostics={**dict(control.plan.diagnostics), "absolute_optimality_gap": gap},
    )
    return dataclasses.replace(control, plan=plan)


def test_an_objective_gap_is_not_a_bound_on_the_price() -> None:
    """Why no ceiling is built from an unproven control's gap.

    The gap is on the planner's objective: the eleven with the captain doubled, plus the
    bench at the bench weight, less each paid transfer at the planning charge. A price is
    in net points, hits at the game's charge. With the member policy's own numbers, a
    plan the search did not reach sits inside the control's bound and still nets far
    more than the control plus the gap, because it carries a thinner bench and pays two
    hits the planning charge prices at twice what the game takes.
    """

    bench_weight = OptimizationConfig().bench_weight
    margin = float(str(MEMBER_PLANNING_POLICY["transfer_hit_cost_points"]))
    charge = float(str(MEMBER_PLANNING_POLICY["hit_points_charged"]))

    def objective(score: float, bench: float, paid: int) -> float:
        return score + bench_weight * bench - margin * paid

    def net(score: float, paid: int) -> float:
        return score - charge * paid

    control, gap = (50.0, 10.0, 0), 2.0
    missed = (68.0, 1.0, 2)
    assert objective(*control) < objective(*missed) <= objective(*control) + gap
    assert net(missed[0], missed[2]) - net(control[0], control[2]) > gap
    # The excess is the bench term plus (margin - charge) per extra paid transfer, which
    # nothing but the squad size bounds on an uncapped week.
    assert net(missed[0], missed[2]) - net(control[0], control[2]) - gap <= (
        bench_weight * control[1] + (margin - charge) * (missed[2] - control[2]) + 1e-9
    )


@pytest.mark.parametrize("binding", [True, False])
def test_a_word_priced_against_an_unproven_control_publishes_no_ceiling(
    world: dict[str, Any], binding: bool
) -> None:
    """Binding or not, the word's price has no ceiling when its control is unproven.

    Not binding, the document is the control's own plan at a price of zero, and zero is
    exact only under the control's proof: a plan the search did not reach could break the
    rule and cost it. Binding, the tag is measured against a plan nobody proved. Either
    way the gap is on the objective and bounds no price, so the key is absent (never 0)
    and the page prints no price.
    """

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    provider = _Provider({101: picks})
    proven = advice_service.solve_member_control(picks, inputs, projection, rules)
    player = (
        int(str(proven.plan.weeks[0].captain["player_id"]))
        if binding
        else 999_999  # nobody in the pool
    )

    payload = advise_with_managers_word(
        _request(),
        words=_managers_word(player, "stated_expected_absent"),
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
        control=_unproven(proven, 2.0),
    )

    assert payload["evidence"]["binding"] is binding  # type: ignore[index]
    assert float(str(payload["expected_points_cost"])) >= 0.0
    assert "expected_points_cost_ceiling" not in payload
    status = payload["control_solver_status"] if binding else payload["solver_status"]
    assert status == "FEASIBLE"


def test_the_one_week_plan_says_whether_the_clock_stopped_its_search(
    world: dict[str, Any],
) -> None:
    """`solver_status` says whether a proof finished; it does not say what stopped it.

    The two are different facts. A search its deterministic budget ended is reproducible:
    the same capture under the same budget returns the same plan. A search the wall clock
    ended is a property of what else the machine was doing that minute, and
    `member_plan_determinism` measured five of fifteen members reading a different plan
    where the ceiling bound, with nothing in the published document to show it.

    The work spent is deliberately not published beside this flag, and the reason is
    reproducibility rather than path. Two runs of the same publish disagree on it in the
    last decimal digit, measured against the committed `member_plan_determinism` record,
    and a capture's record must rebuild to the same bytes. What ended the search is a
    category and does not wobble.
    """

    from squadopt.application.advice import build_advice_payload

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))

    payload = build_advice_payload(picks, inputs, projection, rules, league_id=352490)

    assert payload["wall_clock_stopped_the_search"] is False
    assert payload["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert "deterministic_time_used" not in payload
    assert not any("probab" in key or key.startswith("p_") for key in payload)


def test_a_payload_that_solved_nothing_leaves_the_clock_flag_absent(
    world: dict[str, Any],
) -> None:
    """Absent is not false, for a caller that does not state what stopped its search.

    This payload solves nothing: it is handed a decision and publishes it. Whether the
    caller happens to hold diagnostics is the caller's business, and the ones that do now
    pass them. What is pinned here is the default: a caller that says nothing produces a
    document that says nothing, and `false` would be the claim that the wall clock did not
    stop a search this payload never ran.
    """

    from squadopt.application.advice import build_advice_payload
    from squadopt.application.entries import held_squad_from_picks

    inputs, projection, rules = _world_context(world)
    picks = _member_picks(world, 101, _legal_squad(world))
    prices = {
        int(str(row["player_id"])): int(str(row["price_tenths"]))
        for _, row in inputs.players.iterrows()
    }
    held = held_squad_from_picks(picks, current_prices=prices)
    _plan, decision, _config = advice_service.plan_transfers(inputs, projection, held, rules)

    payload = build_advice_payload(
        picks, inputs, projection, rules, league_id=352490, mode="garantici", decision=decision
    )

    assert payload["wall_clock_stopped_the_search"] is None

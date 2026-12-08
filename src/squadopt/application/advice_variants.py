"""Weighted pure-points windows and the one-week rival device fixture producer.

The rules are the ones the one-week menu already keeps (``advise_with_top100``). The
setting moves the points a plan is *chosen* on and nothing else; every number published is
the base model's; and the price is the base-model difference against the member's own
pure-points plan for the same window at setting 0, floored at zero. The ceiling beside it
is the price itself when that control is proven, which the page reads as "at most" when
the priced window's own proof is missing; when the control is not proven, no ceiling is
published and the page prints no price, because the control's bound gap is on the
planner's objective and bounds no price (``publish_price_ceiling``).

The Top 100 counts are the previous gameweek's. A window repeats them over its later weeks
exactly as it repeats the first week's projection, and says so; they are read again when
the next gameweek's selections are in.

"""

import math
from collections.abc import Mapping
from dataclasses import replace
from typing import Final

from squadopt.application.advice import (
    COMPUTED_MODE,
    COMPUTED_WINDOW,
    TOP100_LIMIT,
    AdviseEntryRequest,
    HorizonBuilder,
    MemberControl,
    Top100Advice,
    _advise_against_rival,
    _requested_picks,
    _setting_rows,
    publish_price_ceiling,
    solve_window_plan,
    window_horizon,
    window_payload,
)
from squadopt.application.entries import EntryError, EntryPicksProvider
from squadopt.application.lineup_publication import expected_week_points
from squadopt.application.strategies import STRATEGY_CATALOG
from squadopt.application.top100_weight import (
    TOP100_PRICE_BASIS,
    Top100Counts,
    base_points,
    rebased_week,
    validate_top100_weight,
    weighted_projection,
)
from squadopt.live import Projection, RecommendationInputs, SeasonRules
from squadopt.planning import (
    PlanningWeekResult,
    ProjectionHorizon,
    TransferPlanResult,
)
from squadopt.prediction.elite_evidence import ELITE_COHORT_SIZE

#: What a window chosen under the Top 100 influence assumes about the counts.
TOP100_WINDOW_LIMIT: Final = (
    "The Top 100 counts are the previous gameweek's and are repeated over every week of "
    "the window; they are read again when the next gameweek's selections are in."
)


def weighted_horizon(
    horizon: ProjectionHorizon, counts: Mapping[int, int], weight: int
) -> ProjectionHorizon:
    """``horizon`` with every week's points scaled by the setting and the player's count.

    The same factor in every week, as the window repeats the first week's projection. A
    blank week's zero stays zero.
    """

    weight = validate_top100_weight(weight)
    table = horizon.table.copy(deep=True)
    if weight:
        support = (
            table["player_id"]
            .map(lambda player: counts.get(int(player), 0))
            .astype("float64")
            .div(float(ELITE_COHORT_SIZE))
        )
        table["expected_points"] = table["expected_points"].astype("float64") * (
            1.0 + weight / 100.0 * support
        )
    return replace(horizon, table=table)


def _points_by_week(horizon: ProjectionHorizon) -> dict[int, dict[int, float]]:
    points: dict[int, dict[int, float]] = {}
    for gameweek, player, value in zip(
        horizon.table["gameweek"].tolist(),
        horizon.table["player_id"].tolist(),
        horizon.table["expected_points"].tolist(),
        strict=True,
    ):
        points.setdefault(int(gameweek), {})[int(str(player))] = float(str(value))
    return points


def _rebased_weeks(
    plan: TransferPlanResult, base: ProjectionHorizon
) -> tuple[PlanningWeekResult, ...]:
    by_week = _points_by_week(base)
    return tuple(rebased_week(week, by_week[int(week.gameweek)]) for week in plan.weeks)


def _window_total(weeks: tuple[PlanningWeekResult, ...]) -> float:
    total = math.fsum(
        expected_week_points(week) - float(week.transfer_hit_points) for week in weeks
    )
    if not math.isfinite(total):
        raise EntryError("A window must score to finite base points.")
    return total


def _control_reading(control_payload: Mapping[str, object]) -> tuple[float, bool]:
    """The pure-points window's own total, and whether it was proven, from what it published."""

    rows = control_payload.get("plan_weeks")
    if not isinstance(rows, list) or not rows:
        raise EntryError(
            "The pure-points window publishes no plan weeks; nothing to price against."
        )
    total = math.fsum(
        float(str(row["expected_points"])) - float(str(row["transfer_hit_points"]))
        for row in rows
        if isinstance(row, Mapping)
    )
    return total, control_payload.get("solver_status") == "OPTIMAL"


def _signature(payload: Mapping[str, object]) -> tuple[object, ...]:
    """What makes two documents the same plan: every week's moves, the eleven, the armband."""

    def ids(players: object) -> tuple[int, ...]:
        return tuple(
            sorted(
                int(str(player["player_id"]))
                for player in (players if isinstance(players, list) else [])
                if isinstance(player, Mapping)
            )
        )

    rows = payload.get("plan_weeks")
    # A later week can differ in its eleven or armband alone (a double gameweek under a
    # setting), and only its total shows it, so the total is part of what a week is.
    weeks = tuple(
        (
            ids(row.get("transfers_out")),
            ids(row.get("transfers_in")),
            round(float(str(row.get("expected_points", 0.0))), 6),
        )
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, Mapping)
    )
    moves = payload.get("moves")
    first = tuple(
        sorted(
            (
                int(str(move["player_out"]["player_id"])),
                int(str(move["player_in"]["player_id"])),
            )
            for move in (moves if isinstance(moves, list) else [])
            if isinstance(move, Mapping)
            and isinstance(move.get("player_out"), Mapping)
            and isinstance(move.get("player_in"), Mapping)
        )
    )
    captain = payload.get("captain")
    return (
        weeks,
        first,
        ids(payload.get("starting_xi")),
        int(str(captain["player_id"])) if isinstance(captain, Mapping) else None,
    )


def _first_week_moves(payload: Mapping[str, object]) -> set[tuple[int, int]]:
    first = _signature(payload)[1]
    return set(first) if isinstance(first, tuple) else set()


def _price(
    payload: dict[str, object],
    *,
    control_payload: Mapping[str, object],
    selected_total: float,
) -> str:
    """Price a window document against the pure-points window; returns an operator note."""

    control_total, control_proven = _control_reading(control_payload)
    cost = max(control_total, selected_total) - selected_total
    payload["expected_points_cost"] = cost
    # A document restated from another window may carry that window's ceiling; this one
    # sets its own or removes it.
    publish_price_ceiling(payload, cost, anchor_proven=control_proven)
    payload["control_solver_status"] = control_payload.get("solver_status")
    payload["control_optimality_gap"] = control_payload.get("optimality_gap")
    if selected_total > control_total:
        return f"price floored at 0, the plan scores {selected_total - control_total:.3f} above"
    return ""


def _top100_block(weight: int, changed: bool, counts: Top100Counts) -> dict[str, object]:
    return {
        "weight": weight,
        "changed": changed,
        "price_basis": TOP100_PRICE_BASIS,
        **counts.source_record(),
    }


def _relabel_moves(
    payload: dict[str, object], reference: Mapping[str, object] | None, *, kept: str
) -> None:
    """A move the setting-0 document also makes keeps its reason; the rest are the setting's."""

    if reference is not None:
        shared = _first_week_moves(reference)
        moves = payload.get("moves")
        for move in moves if isinstance(moves, list) else []:
            out, into = move.get("player_out"), move.get("player_in")
            if not isinstance(out, Mapping) or not isinstance(into, Mapping):
                continue
            pair = (int(str(out["player_id"])), int(str(into["player_id"])))
            move["reason_code"] = kept if pair in shared else "top100_preference"
    _setting_rows(payload)


def _limits(payload: dict[str, object], *sentences: str) -> None:
    current = payload.get("stated_limits")
    payload["stated_limits"] = [*(current if isinstance(current, list) else []), *sentences]


def advise_window_with_top100(
    request: AdviseEntryRequest,
    *,
    weight: int,
    counts: Top100Counts,
    provider: EntryPicksProvider,
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    horizon_builder: HorizonBuilder | None,
    control_payload: Mapping[str, object],
) -> Top100Advice:
    """A pure-points window chosen on Top 100 weighted points, stated and priced on base ones.

    ``control_payload`` is the member's own pure-points document for the same window at
    setting 0, as published: the price is measured against it and ``changed`` compares
    with it.
    """

    if request.strategy != COMPUTED_MODE or request.window == COMPUTED_WINDOW:
        raise EntryError("This path is the pure-points window under the Top 100 influence.")
    weight = validate_top100_weight(weight)
    if weight == 0:
        raise EntryError("Setting 0 is the published window; it has no document of its own.")
    picks = _requested_picks(request, request.entry_id, provider=provider, inputs=inputs)
    base = window_horizon(inputs, request.window, horizon_builder)
    plan = solve_window_plan(
        picks,
        inputs,
        rules,
        weighted_horizon(base, counts.counts, weight),
        window=request.window,
        weighted_points=True,
    )
    weeks = _rebased_weeks(plan, base)
    payload = window_payload(
        picks,
        projection,
        plan,
        league_id=request.league_id,
        window=request.window,
        weeks=weeks,
        optimality_gap_published=False,
        choice_points=base_points(weighted_projection(projection, counts.counts, weight)),
        base_horizon=base,
    )
    _limits(payload, TOP100_LIMIT.format(weight=weight), TOP100_WINDOW_LIMIT)
    note = _price(payload, control_payload=control_payload, selected_total=_window_total(weeks))
    _relabel_moves(payload, control_payload, kept="window_value")
    payload["top100"] = _top100_block(
        weight, _signature(payload) != _signature(control_payload), counts
    )
    label = f"Top 100 influence {weight}, {request.window} weeks"
    notes = [f"{label}: {note}"] if note else []
    return Top100Advice(weight, payload, notes=tuple(notes))


def _band(request: AdviseEntryRequest) -> tuple[int | None, int | None, int]:
    strategy = STRATEGY_CATALOG.get(request.strategy)
    if strategy is None:
        raise EntryError(f"Strategy {request.strategy!r} is not in the catalogue.")
    floor = strategy.constraints.overlap_floor
    ceiling = strategy.constraints.overlap_ceiling
    if floor is None and ceiling is None:
        raise EntryError(f"Strategy {request.strategy!r} carries no overlap band.")
    if request.rival_entry_id is None:
        raise EntryError(f"Strategy {request.strategy!r} needs a rival.")
    if request.rival_entry_id == request.entry_id:
        raise EntryError("A member cannot be their own rival.")
    return floor, ceiling, int(request.rival_entry_id)


def advise_rival_with_top100(
    request: AdviseEntryRequest,
    *,
    weight: int,
    counts: Top100Counts,
    provider: EntryPicksProvider,
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    control: MemberControl,
    pricing: TransferPlanResult,
    reference_payload: Mapping[str, object],
) -> Top100Advice:
    """A one-week rival strategy chosen on Top 100 weighted points.

    The band, the free-transfer cap and the two candidates are the rival path's own; only
    the points the candidates are solved and compared on carry the setting. The price is
    the strategy and the setting together, in base points, against the same pricing
    control the strategy alone is priced against. ``reference_payload`` is the same
    strategy against the same rival at setting 0.
    """

    if request.window != COMPUTED_WINDOW:
        raise EntryError("This path is the one-week rival strategy under the Top 100 influence.")
    weight = validate_top100_weight(weight)
    if weight == 0:
        raise EntryError("Setting 0 is the published strategy document.")
    floor, ceiling, rival = _band(request)
    payload = _advise_against_rival(
        request,
        rival_entry_id=rival,
        floor=floor,
        ceiling=ceiling,
        provider=provider,
        inputs=inputs,
        projection=projection,
        rules=rules,
        control=control,
        choice=weighted_projection(projection, counts.counts, weight),
        pricing=pricing,
    )
    _limits(payload, TOP100_LIMIT.format(weight=weight))
    _relabel_moves(payload, reference_payload, kept="mode_tradeoff")
    payload["top100"] = _top100_block(
        weight, _signature(payload) != _signature(reference_payload), counts
    )
    return Top100Advice(weight, payload)

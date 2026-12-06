"""Partition a fixed squad's eleven-only regret using the original decision's armbands."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import combinations, permutations
from typing import Any, cast

from scripts._advice_regret import MAXIMUM, MINIMUM, POSITIONS, Plan, Week

from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision


def _witness(week: Week, plan: Plan, expected: int) -> dict[str, Any]:
    decision = FrozenSquadDecision(
        week.frame.loc[list(plan.squad)].reset_index(drop=True),
        plan.xi,
        plan.bench,
        plan.captain,
        plan.vice,
    )
    scored = score_frozen_squad_decision(decision, week.frame.reset_index(drop=True))
    final = cast(tuple[int, ...], scored.final_xi)
    counted = plan.squad if plan.chip == "bboost" else final
    base = sum(week.points[p] for p in counted)
    bonus = int(scored.captain_bonus_points) * (2 if plan.chip == "3xc" else 1)
    if base + bonus - plan.hit != expected:
        raise ValueError("The official scoring path disagrees with the maximizing witness.")
    return {
        "starting_xi": list(plan.xi),
        "bench": list(plan.bench),
        "captain": plan.captain,
        "vice_captain": plan.vice,
        "chip": plan.chip,
        "hit": plan.hit,
        "final_xi": list(final),
        "counted": list(counted),
        "autosubs": [list(pair) for pair in scored.autosubs],
        "captain_bonus_player": scored.captain_bonus_player_id,
        "captain_bonus_points": bonus,
        "base_points": base,
        "net": expected,
    }


def _zero_replacements(
    week: Week, plan: Plan, eligible: list[int], observed: int, bonus_less_hit: int
) -> tuple[int, Plan, list[dict[str, int]]]:
    """Swap original non-playing starters into the exact bench slots their replacements vacate."""
    best = observed
    chosen = plan
    swaps: list[dict[str, int]] = []
    for count in range(1, min(len(eligible), len(plan.bench)) + 1):
        for outgoing in combinations(eligible, count):
            for incoming in permutations(plan.bench, count):
                pairs = list(zip(outgoing, incoming, strict=True))
                if any((week.pos[a] == "GK") != (week.pos[b] == "GK") for a, b in pairs):
                    continue
                changes = dict(pairs)
                xi = tuple(changes.get(p, p) for p in plan.xi)
                formation = Counter(week.pos[p] for p in xi)
                if any(
                    not MINIMUM[i] <= formation[pos] <= MAXIMUM[i]
                    for i, pos in enumerate(POSITIONS)
                ):
                    continue
                to_bench = {b: a for a, b in pairs}
                bench = tuple(to_bench.get(p, p) for p in plan.bench)
                net = week._base(xi, bench, plan.chip == "bboost") + bonus_less_hit
                if net > best:
                    best = net
                    chosen = replace(plan, xi=xi, bench=bench)
                    swaps = [{"player_out": a, "player_in": b} for a, b in pairs]
    return best, chosen, swaps


def split(week: Week, plan: Plan, hit: int = 0) -> dict[str, Any]:
    """Release bench order, zero-minute starters, then positive-minute starters.

    Both armbands remain named starters. A card-only player has zero minutes and
    can be replaced at the second step, but counts as participating for autosubs.
    The vice receives the bonus when the captain has no minutes and the vice plays.
    The fixed hit and chip are the same in all four official scores.
    """
    plan = replace(plan, hit=hit)
    named = set(plan.xi)
    armbands = {plan.captain, plan.vice}
    if not armbands <= named:
        raise ValueError("The recorded eleven must contain both fixed armbands.")
    zeros = [p for p in plan.xi if week.minutes[p] == 0]
    locked = (named - set(zeros)) | armbands
    boost = plan.chip == "bboost"
    observed = week.official(plan)
    base = week._base(plan.xi, plan.bench, boost)
    # Since both armbands stay in the eleven, their official bonus and hit stay fixed.
    bonus_less_hit = observed - base
    best: dict[str, tuple[int, int, Plan]] = dict.fromkeys(
        ("bench_order", "zero_minute_starter", "played_starter"), (observed, 11, plan)
    )

    keepers = [p for p in plan.squad if week.pos[p] == "GK"]
    outfield = [p for p in plan.squad if week.pos[p] != "GK"]
    for spares in combinations(outfield, 3):
        selected = tuple(p for p in outfield if p not in spares)
        counts = Counter(week.pos[p] for p in selected)
        if any(not MINIMUM[i] <= counts[pos] <= MAXIMUM[i] for i, pos in enumerate(POSITIONS) if i):
            continue
        for keeper, reserve in permutations(keepers):
            xi = (keeper, *selected)
            if not armbands.issubset(xi):
                continue
            # For the original eleven keep its exact slot order, as autosubs use it.
            original = named == set(xi)
            if original:
                xi = plan.xi
            rearrange = not boost and any(p not in week.played for p in selected)
            orders = permutations(spares) if rearrange else (spares,)
            bench_options = ((reserve, *order) for order in orders)
            bench = max(bench_options, key=lambda b: week._base(xi, b, boost))
            net = week._base(xi, bench, boost) + bonus_less_hit
            retained = len(named.intersection(xi))
            groups = ["played_starter"]
            if locked.issubset(xi):
                groups.append("zero_minute_starter")
            if original:
                groups.append("bench_order")
            for group in groups:
                if (net, retained) > best[group][:2]:
                    best[group] = (net, retained, replace(plan, xi=xi, bench=bench))

    stages = {"observed": _witness(week, plan, observed)}
    previous = plan
    previous_net = observed
    gains = {}
    for group, (net, _, chosen) in best.items():
        if net < previous_net:
            raise ValueError("Releasing a lineup restriction lowered the best attainable score.")
        # A tied stage keeps the previous witness instead of claiming gratuitous swaps.
        if net == previous_net:
            chosen = previous
        stages[group] = _witness(week, chosen, net)
        gains[group] = net - previous_net
        previous, previous_net = chosen, net

    before, after = stages["zero_minute_starter"], stages["played_starter"]
    independent, independent_plan, swaps = _zero_replacements(
        week, plan, [p for p in zeros if p not in armbands], observed, bonus_less_hit
    )
    stages["zero_minute_replacements_only"] = _witness(week, independent_plan, independent)
    left = set(before["counted"]) - set(after["counted"])
    entered = set(after["counted"]) - set(before["counted"])
    direct = None
    if len(left) == len(entered) == 1:
        (outgoing,), (incoming,) = left, entered
        if (
            outgoing in named
            and week.minutes[outgoing] > 0
            and incoming in plan.bench
            and week.points[incoming] > week.points[outgoing]
        ):
            direct = {"player_out": outgoing, "player_in": incoming}
    return {
        "observed": observed,
        "after_bench_order": stages["bench_order"]["net"],
        "after_zero_minute_starter": before["net"],
        "eleven_only": after["net"],
        "loss": after["net"] - observed,
        "zero_minute_replacements_only": independent,
        "zero_minute_replacements_gain": independent - observed,
        "zero_minute_swaps": swaps,
        # Sum of the two independent gains less the gain when both freedoms are available.
        "bench_order_overlap": independent - observed - gains["zero_minute_starter"],
        **gains,
        "zero_minute_starters": zeros,
        "card_only_ids": [p for p in zeros if p in week.played],
        "witnesses": stages,
        "played_stage_change": {
            "direct_played_swap": direct,
            "left_counted": [{"id": p, "points": week.points[p]} for p in sorted(left)],
            "entered_counted": [{"id": p, "points": week.points[p]} for p in sorted(entered)],
            "base_points": after["base_points"] - before["base_points"],
            "armband_points": after["captain_bonus_points"] - before["captain_bonus_points"],
        },
    }

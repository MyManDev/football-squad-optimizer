"""Exact transfer-only hindsight with the observed eleven, bench and armband roles fixed."""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scripts._advice_regret import MAXIMUM, MINIMUM, POSITIONS, Budget, Plan, Week


def _pool(week: Week, state: Budget, original: Plan) -> set[int]:
    """Three cheaper, no-worse recruits from one club can replace any dominated fourth."""
    keep = set(original.squad)
    groups: dict[tuple[object, ...], list[int]] = defaultdict(list)
    teams = week.frame.team_id.to_dict()
    for player in week.pos.keys() - keep:
        groups[
            week.pos[player],
            teams[player],
            player in week.played,
            week.minutes[player] > 0,
            player in state.sales,
        ].append(player)
    for group in groups.values():
        best: list[int] = []
        for player in sorted(
            group,
            key=lambda p: (
                state.sales.get(p, week.market[p]),
                -week.points[p],
                p,
            ),
        ):
            if len(best) < 3 or week.points[player] > best[-1]:
                keep.add(player)
                best = sorted([*best, week.points[player]], reverse=True)[:3]
    return keep


def _scoring_subs(week: Week, plan: Plan) -> set[int]:
    """The bench slots used for exactly this pattern of participating players."""
    formation = [sum(week.pos[p] == pos for p in plan.xi) for pos in POSITIONS]
    out = [p for p in plan.xi if p not in week.played]
    counted: set[int] = set()
    for slot, player in enumerate(plan.bench, 11):
        if player not in week.played:
            continue
        incoming = POSITIONS.index(week.pos[player])
        for absent in out:
            outgoing = POSITIONS.index(week.pos[absent])
            if incoming != outgoing and (
                incoming == 0
                or outgoing == 0
                or formation[outgoing] <= MINIMUM[outgoing]
                or formation[incoming] >= MAXIMUM[incoming]
            ):
                continue
            formation[outgoing] -= 1
            formation[incoming] += 1
            out.remove(absent)
            counted.add(slot)
            break
    return counted


def _solve(
    week: Week, state: Budget, original: Plan, pool: set[int], *, grouped: bool
) -> int | None:
    """Certify an attainable relaxation, adding official autosub rules for missed patterns."""
    slots = original.squad
    cap = slots.index(original.captain)
    vice = slots.index(original.vice)
    boost = original.chip == "bboost"
    multiplier = 2 if original.chip == "3xc" else 1
    charge = state.hit_price if state.sales and original.chip not in ("freehit", "wildcard") else 0
    groups: dict[tuple[str, int], list[int]] = defaultdict(list)
    for slot, occupant in enumerate(slots):
        common = grouped and slot < 11 and slot not in (cap, vice)
        groups[week.pos[occupant], -1 if common else slot].append(slot)
    options: list[tuple[list[int], int, bool]] = []
    objective: list[int] = []
    # Each choice fills a role. For a participating bench player the relaxation can
    # count or leave out the points. For a playing vice it can award or withhold the bonus.
    for (position, _), places in groups.items():
        first = places[0]
        for player in sorted(pool):
            if week.pos[player] != position or (
                player in slots and slots.index(player) not in places
            ):
                continue
            played = player in week.played
            extra = (first >= 11 and played and not boost) or (
                first == vice and week.minutes[player] > 0
            )
            for active in (False, True) if extra else (False,):
                points = week.points[player]
                base = points if boost or (first < 11 and played) or (first >= 11 and active) else 0
                bonus = (
                    multiplier * points
                    if ((first == cap and week.minutes[player] > 0) or (first == vice and active))
                    else 0
                )
                options.append((places, player, active))
                objective.append(base + bonus)

    count = len(options)
    paid = count
    empty = {pos: count + j + 1 for j, pos in enumerate(POSITIONS)}
    cost = np.array([*objective, -charge, 0, 0, 0, 0], dtype=float)
    bounds = Bounds(np.zeros(len(cost)), np.array([1] * count + [15, 1, 5, 5, 3]))
    rows: list[dict[int, float]] = []
    lows: list[float] = []
    highs: list[float] = []

    def row(terms: dict[int, float], low: float, high: float) -> None:
        rows.append(terms)
        lows.append(low)
        highs.append(high)

    by_group: dict[int, dict[int, float]] = defaultdict(dict)
    by_player: dict[int, dict[int, float]] = defaultdict(dict)
    by_team: dict[int, dict[int, float]] = defaultdict(dict)
    prices: dict[int, float] = {}
    incoming: dict[int, float] = {paid: -1}
    counted = {pos: {empty[pos]: 1.0} for pos in POSITIONS}
    missing = {pos: {empty[pos]: 1.0} for pos in POSITIONS}
    role_played: dict[int, list[int]] = defaultdict(list)
    bench_on: dict[int, list[int]] = defaultdict(list)
    captain_minutes: dict[int, float] = {}
    vice_minutes: dict[int, float] = {}
    vice_bonus: dict[int, float] = {}
    clubs = week.frame.team_id.to_dict()
    for k, (places, player, active) in enumerate(options):
        g = places[0]
        pos = week.pos[player]
        by_group[g][k] = by_player[player][k] = by_team[clubs[player]][k] = 1
        prices[k] = state.sales.get(player, week.market[player])
        if player not in state.sales:
            incoming[k] = 1
        if player in week.played:
            role_played[g].append(k)
        if g < 11 and player not in week.played:
            missing[pos][k] = -1
        elif g < 11 or active:
            counted[pos][k] = 1
        if g >= 11 and active:
            bench_on[g].append(k)
        if g == cap and week.minutes[player] > 0:
            captain_minutes[k] = 1
        if g == vice and week.minutes[player] > 0:
            vice_minutes[k] = 1
            if active:
                vice_bonus[k] = 1
    for places in groups.values():
        row(by_group[places[0]], len(places), len(places))
    for variants in by_player.values():
        row(variants, 0, 1)
    for variants in by_team.values():
        row(variants, 0, 3)
    row(prices, -np.inf, state.bank + sum(state.sales.values()))
    if charge:
        row(incoming, -np.inf, state.free)
    row({**captain_minutes, **vice_bonus}, 0, 1)
    # A playing vice must count when the captain has zero minutes.
    vice_off = {k: -1.0 for k in vice_minutes if k not in vice_bonus}
    row({**captain_minutes, **vice_off}, 0, np.inf)
    if not boost:
        for j, pos in enumerate(POSITIONS):
            row(missing[pos], -np.inf, 0)
            row(counted[pos], MINIMUM[j], MAXIMUM[j])
        row({k: v for terms in counted.values() for k, v in terms.items()}, 11, 11)
    # Among equally high integer point bounds prefer naming participating starters.
    tie = np.zeros_like(cost)
    for k, (places, player, _) in enumerate(options):
        if places[0] < 11 and player in week.played:
            tie[k] = 1 / 32
    while True:
        cells = [(i, k, v) for i, terms in enumerate(rows) for k, v in terms.items()]
        rr, cc, vv = zip(*cells, strict=True)
        model = LinearConstraint(
            coo_matrix((vv, (rr, cc)), shape=(len(rows), len(cost))).tocsc(), lows, highs
        )
        solved = milp(
            -(cost + tie),
            integrality=np.ones(len(cost)),
            bounds=bounds,
            constraints=model,
            options={"mip_rel_gap": 0.0},
        )
        if solved.status != 0:
            raise ValueError(f"Transfer-only optimization has no proof: {solved.message}")
        chosen = np.rint(solved.x).astype(int)
        if max(abs(solved.x - chosen)) > 1e-5:
            raise ValueError("Transfer solve returned fractional role assignments.")
        bound = round(float(cost @ chosen))
        ordered = list(slots)
        for places in groups.values():
            squad = {options[k][1] for k in by_group[places[0]] if chosen[k]}
            emptied = [slot for slot in places if slots[slot] not in squad]
            recruits = sorted(squad - set(slots))
            for slot, recruit in zip(emptied, recruits, strict=True):
                ordered[slot] = recruit
        plan = Plan(
            tuple(ordered[:11]),
            tuple(ordered[11:]),
            ordered[cap],
            ordered[vice],
            charge * chosen[paid],
            original.chip,
        )
        if week.official(plan) == bound:
            return bound
        if grouped:
            return None
        # The official order is determined by participation in the fifteen fixed roles.
        # For this pattern force each bench contribution to match that rule. These cuts
        # apply to every squad with the same pattern, regardless of prices and points.
        on = _scoring_subs(week, plan)
        mismatch: dict[int, float] = {}
        present = 0
        for slot, player in enumerate(ordered):
            sign = 1 if player not in week.played else -1
            present += player in week.played
            mismatch.update(dict.fromkeys(role_played[slot], sign))
        wrong = [
            slot
            for slot in range(11, 15)
            if bool(sum(chosen[k] for k in bench_on[slot])) != (slot in on)
        ]
        if not wrong or boost:
            raise ValueError("The transfer scorer differs from official scoring.")
        for slot in wrong:
            terms = mismatch.copy()
            delta = -1 if slot in on else 1
            for k in bench_on[slot]:
                terms[k] = terms.get(k, 0) - delta
            row(terms, (1 if slot in on else 0) - present, np.inf)


def transfer_hindsight(week: Week, state: Budget, original: Plan) -> int:
    """Optimize transfers only, retaining position, bench order and both armband roles."""
    pool = _pool(week, state, original)
    grouped = _solve(week, state, original, pool, grouped=True)
    if grouped is not None:
        return grouped
    exact = _solve(week, state, original, pool, grouped=False)
    if exact is None:
        raise ValueError("A conditional transfer optimum was not certified.")
    return exact

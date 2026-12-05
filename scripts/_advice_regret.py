"""Exact one-week hindsight bound and official-scoring counterfactuals."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations, permutations

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from squadopt.evaluation import FrozenSquadDecision, score_frozen_squad_decision
from squadopt.evaluation.scoring import (
    FPL_SQUAD_POSITION_LIMITS,
    FPL_STARTING_POSITION_MAX,
    FPL_STARTING_POSITION_MIN,
)

POSITIONS = tuple(FPL_SQUAD_POSITION_LIMITS)
QUOTA = tuple(FPL_SQUAD_POSITION_LIMITS[p] for p in POSITIONS)
MINIMUM = tuple(FPL_STARTING_POSITION_MIN[p] for p in POSITIONS)
MAXIMUM = tuple(FPL_STARTING_POSITION_MAX[p] for p in POSITIONS)


@dataclass(frozen=True)
class Plan:
    xi: tuple[int, ...]
    bench: tuple[int, ...]
    captain: int
    vice: int
    hit: int = 0
    chip: str | None = None

    @property
    def squad(self) -> tuple[int, ...]:
        return self.xi + self.bench


@dataclass(frozen=True)
class Budget:
    # A blank draft spends its opening bank and has no transfers or hits.
    bank: int
    sales: Mapping[int, int]
    free: int
    hit_price: int = 4


class Week:
    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame.set_index("player_id", drop=False)
        self.pos: dict[int, str] = {
            int(player): str(position)
            for player, position in frame[["player_id", "position"]].itertuples(
                index=False, name=None
            )
        }
        self.xp = self.frame.expected_points.to_dict()
        self.market = self.frame.price_tenths.astype(int).to_dict()
        self.points = self.frame.total_points.astype(int).to_dict()
        self.minutes = self.frame.minutes.astype(int).to_dict()
        self.played = set(
            self.frame.index[self.frame.minutes.gt(0) | self.frame.card_participation]
        )
        if not frame.player_id.is_unique or frame.isna().any().any():
            raise ValueError("Incomplete or duplicate player rows.")

    def official(self, plan: Plan) -> int:
        decision = FrozenSquadDecision(
            self.frame.loc[list(plan.squad)].reset_index(drop=True),
            plan.xi,
            plan.bench,
            plan.captain,
            plan.vice,
        )
        result = score_frozen_squad_decision(decision, self.frame.reset_index(drop=True))
        base = sum(
            self.points[p] for p in (plan.squad if plan.chip == "bboost" else result.final_xi)
        )
        return int(base + (2 if plan.chip == "3xc" else 1) * result.captain_bonus_points - plan.hit)

    def _base(self, xi: tuple[int, ...], bench: tuple[int, ...], boost: bool) -> int:
        if boost:
            return sum(self.points[p] for p in xi + bench)
        missing = [p for p in xi if p not in self.played]
        total = sum(self.points[p] for p in xi if p in self.played)
        if not missing:
            return total
        nominal = Counter(self.pos[p] for p in xi)
        for sub in bench:
            if sub not in self.played:
                continue
            incoming = self.pos[sub]
            for out in missing:
                outgoing = self.pos[out]
                if incoming != outgoing and (
                    incoming == "GK"
                    or outgoing == "GK"
                    or nominal[outgoing] <= MINIMUM[POSITIONS.index(outgoing)]
                    or nominal[incoming] >= MAXIMUM[POSITIONS.index(incoming)]
                ):
                    continue
                nominal.subtract([outgoing])
                nominal.update([incoming])
                missing.remove(out)
                total += self.points[sub]
                break
        return total

    def lineup_readings(self, plan: Plan) -> tuple[int, int, int]:
        """Captain alone, eleven/bench alone with both armbands fixed, and both jointly."""
        multiplier = 2 if plan.chip == "3xc" else 1
        boost = plan.chip == "bboost"

        def best_armbands(xi: tuple[int, ...]) -> tuple[int, int, int]:
            # A deliberate pair of absent starters can also leave the armband unscored.
            playing = [p for p in xi if self.minutes[p] > 0]
            absent = [p for p in xi if self.minutes[p] == 0]
            captain = max(playing, key=self.points.__getitem__) if playing else None
            if captain is None or (self.points[captain] < 0 and len(absent) >= 2):
                return 0, absent[0], absent[1]
            return self.points[captain] * multiplier, captain, next(p for p in xi if p != captain)

        base = self._base(plan.xi, plan.bench, boost)
        bonus, captain, vice = best_armbands(plan.xi)
        captain_only = base + bonus - plan.hit
        captain_plan = Plan(plan.xi, plan.bench, captain, vice, plan.hit, plan.chip)
        fixed_bonus = (
            next((self.points[p] for p in (plan.captain, plan.vice) if self.minutes[p] > 0), 0)
            * multiplier
        )
        if base + fixed_bonus - plan.hit != self.official(plan):
            raise ValueError("Counterfactual scorer disagrees with the official scoring path.")
        lineup_best: tuple[int, Plan] | None = None
        joint_best: tuple[int, Plan] | None = None
        gks = [p for p in plan.squad if self.pos[p] == "GK"]
        outfield = [p for p in plan.squad if self.pos[p] != "GK"]
        for spares in combinations(outfield, 3):
            selected = tuple(p for p in outfield if p not in spares)
            counts = Counter(self.pos[p] for p in selected)
            if any(
                counts[pos] < minimum
                for pos, minimum in zip(POSITIONS[1:], MINIMUM[1:], strict=True)
            ):
                continue
            for keeper, reserve in permutations(gks):
                xi = (keeper, *selected)
                orders = (
                    permutations(spares)
                    if not boost and any(p not in self.played for p in selected)
                    else (spares,)
                )
                base, bench = max(
                    (self._base(xi, (reserve, *order), boost), (reserve, *order))
                    for order in orders
                )
                bonus, captain, vice = best_armbands(xi)
                total = base + bonus - plan.hit
                if joint_best is None or total > joint_best[0]:
                    joint_best = (total, Plan(xi, bench, captain, vice, plan.hit, plan.chip))
                if plan.captain in xi and plan.vice in xi:
                    total = base + fixed_bonus - plan.hit
                    if lineup_best is None or total > lineup_best[0]:
                        lineup_best = (
                            total,
                            Plan(xi, bench, plan.captain, plan.vice, plan.hit, plan.chip),
                        )
        if lineup_best is None or joint_best is None:
            raise ValueError("No legal lineup for this squad.")
        for reading, witness in [(captain_only, captain_plan), lineup_best, joint_best]:
            if self.official(witness) != reading:
                raise ValueError("The official scorer does not attain the restricted optimum.")
        return captain_only, lineup_best[0], joint_best[0]

    def optimum(self, state: Budget, original: Plan) -> tuple[Plan, int]:
        """Maximize a nominal final eleven, then verify that official scoring attains its bound."""
        # Binary blocks select the fifteen, eleven and scoring captain. Every legal
        # autosub outcome has a legal nominal final XI, filling empty slots with absentees.
        ids = list(self.frame.index)
        n = len(ids)
        paid = 3 * n
        cost = np.zeros(paid + 1)
        cap_multiplier = 2 if original.chip == "3xc" else 1
        boost = original.chip == "bboost"
        unlimited = not state.sales or original.chip in ("freehit", "wildcard")
        lb: list[float] = []
        ub: list[float] = []
        row_numbers: list[int] = []
        columns: list[int] = []
        values: list[float] = []

        def row(terms: dict[int, float], minimum: float, maximum: float) -> None:
            row_numbers.extend([len(lb)] * len(terms))
            columns.extend(terms)
            values.extend(terms.values())
            lb.append(minimum)
            ub.append(maximum)

        bounds = np.ones(paid + 1)
        bounds[paid] = 15
        for i, p in enumerate(ids):
            row({n + i: 1, i: -1}, -np.inf, 0)
            row({2 * n + i: 1, n + i: -1}, -np.inf, 0)
            bounds[2 * n + i] = int(self.minutes[p] > 0)
            cost[(0 if boost else n) + i] = -self.points[p]
            cost[2 * n + i] = -cap_multiplier * self.points[p]
        for pos, quota, low, high in zip(POSITIONS, QUOTA, MINIMUM, MAXIMUM, strict=True):
            group = [i for i, p in enumerate(ids) if self.pos[p] == pos]
            row(dict.fromkeys(group, 1), quota, quota)
            row({n + i: 1 for i in group}, low, high)
        row({n + i: 1 for i in range(n)}, 11, 11)
        # No scoring captain is a relaxation when the best possible bonus is negative.
        row({2 * n + i: 1 for i in range(n)}, 0, 1)
        for members in self.frame.reset_index(drop=True).groupby("team_id").indices.values():
            row({int(i): 1 for i in members}, -np.inf, 3)
        row(
            {i: state.sales.get(p, self.market[p]) for i, p in enumerate(ids)},
            -np.inf,
            state.bank + sum(state.sales.values()),
        )
        if not unlimited:
            row(
                {**{i: 1 for i, p in enumerate(ids) if p not in state.sales}, paid: -1},
                -np.inf,
                state.free,
            )
            cost[paid] = state.hit_price
        constraints = LinearConstraint(
            coo_matrix((values, (row_numbers, columns)), shape=(len(lb), paid + 1)).tocsc(), lb, ub
        )
        # A secondary preference retains the observed squad at tied integer point scores.
        # At most 15/32 points, so this cannot exchange one point for retention.
        tie = np.zeros_like(cost)
        tie[:n] = [-1 / 32 if p in original.squad else 0 for p in ids]
        result = milp(
            cost + tie,
            integrality=np.ones(paid + 1),
            bounds=Bounds(0, bounds),
            constraints=constraints,
            options={"mip_rel_gap": 0.0},
        )
        if result.status != 0:
            raise ValueError(f"Hindsight solve has no proof: {result.message}")
        chosen = result.x.round().astype(int)
        if max(abs(result.x - chosen)) > 1e-5:
            raise ValueError("Fractional solver decision.")
        squad, xi, caps = [
            tuple(p for p, v in zip(ids, block, strict=True) if v)
            for block in np.split(chosen[:paid], 3)
        ]
        bench = tuple(
            sorted(set(squad) - set(xi), key=lambda p: (self.pos[p] != "GK", -self.xp[p], p))
        )
        cap = caps[0] if caps else min(xi, key=lambda p: self.minutes[p])
        vice = next(p for p in xi if p != cap)
        hit = (
            0
            if unlimited
            else state.hit_price * max(0, len(set(squad) - state.sales.keys()) - state.free)
        )
        plan = Plan(xi, bench, cap, vice, hit, original.chip)
        bound = round(float(-cost @ chosen))
        if self.official(plan) != bound:
            raise ValueError("The nominal hindsight bound was not attained by official scoring.")
        return plan, bound


def measure(week: Week, state: Budget, plan: Plan) -> dict[str, int]:
    from scripts._advice_regret_transfers import transfer_hindsight

    chosen = week.official(plan)
    captain, lineup, joint = week.lineup_readings(plan)
    _, full = week.optimum(state, plan)
    transfers = transfer_hindsight(week, state, plan)
    if transfers > full:
        raise ValueError("Restricted transfers exceed the unrestricted hindsight bound.")
    return {
        "chosen": chosen,
        "hindsight": full,
        "transfers_only": transfers,
        "eleven_only": lineup,
        "captain_only": captain,
        "eleven_and_captain": joint,
        "gap": full - chosen,
        "transfers": full - joint,
        "eleven": joint - captain,
        "captain": captain - chosen,
    }

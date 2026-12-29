"""The transfer decision for a mid-season deadline: from the held squad, not from scratch.

An opening recommendation builds a squad out of nothing. Every later deadline starts
from what the ledger says is held — the squad recorded last week, the bank, the free
transfers banked, the price each player was bought at, the chips already spent — and
decides transfers under the game's rules: a free transfer or a hit per extra move,
sales at the sell price (purchase plus half of any rise), the budget as a bank that may
not go negative, and at most one chip a week inside its published window.

The decision itself is the transfer planner with a one-week horizon: the weekly baseline
the measurements kept as the operational control. Chips are not chosen by the planner
here — the season-long chain showed a one-week horizon burns them at the first
opportunity — but played when the operator names one, inside its window, and refused
otherwise. That is the reservation rule as an operating procedure, and the ledger
records which chip was played so the season's second half knows what is left.
"""

import math
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Final, TypedDict

import pandas as pd

from squadopt.contracts.plan_infeasibility import PlanInfeasibility
from squadopt.contracts.preferences import DecisionPreferences
from squadopt.contracts.priority_preferences import PriorityProgram, PriorityReference
from squadopt.data.errors import DataSourceError
from squadopt.live.errors import LedgerError
from squadopt.live.football_observations import availability_observations
from squadopt.live.recommendation import Projection, RecommendationInputs
from squadopt.live.rules import TRANSFER_HIT_POINTS, SeasonRules, chip_availability_for
from squadopt.optimization import (
    OptimizationConfig,
    SolverExecutionError,
    SolverStatus,
    SolverWallTimeLimit,
    wall_clock_stopped_the_search,
)
from squadopt.optimization.work_budget import current_work_budget
from squadopt.planning import (
    CHIP_NAMES,
    ChipAvailability,
    FirstWeekExclusion,
    FirstWeekOverlap,
    InitialSquadState,
    PlanningHorizon,
    ProjectionHorizon,
    TransferPlanningConfig,
    TransferPlanResult,
    optimize_transfer_plan,
    sell_price_tenths,
    spending_power,
)
from squadopt.planning.chip_strategy import optimize_chip_strategy
from squadopt.planning.chip_tail import ChipTailForecast
from squadopt.planning.expected_window import optimize_expected_window
from squadopt.planning.guarded import optimize_guarded_window
from squadopt.planning.lineup_utility import improve_plan_lineups
from squadopt.planning.models import TransferPlanningError
from squadopt.planning.observed import optimize_observed_window
from squadopt.planning.optimizer import (
    diagnose_infeasible_preferences,
    optimize_priority_preferences,
)

LEDGER_TRANSFERS_CONTRACT_VERSION: Final = "ledger_transfers_v1"
# Free transfers a manager holds for the second deadline: the game grants one after the
# opening gameweek regardless of what was done at it.
FREE_TRANSFERS_AFTER_OPENING: Final = 1


@dataclass(frozen=True, slots=True)
class HeldSquad:
    """What the ledger says is held going into a deadline."""

    season: str
    decided_gameweek: int
    squad_player_ids: tuple[int, ...]
    purchase_prices: Mapping[int, int]
    bank_tenths: int
    free_transfers: int
    chips_used: Mapping[str, tuple[int, ...]]
    squad_sell_value_tenths: int | None = None
    """A cap on what the whole squad would raise if sold, when the source states one, in
    tenths.

    None for our own squad, whose purchase prices are the ledger's own and whose sell
    prices are therefore the rule's exact answer, player by player, and None for a member
    whose purchase prices were rebuilt from the transfers list, for the same reason. It is
    set for a member whose purchase prices could not be rebuilt, which leaves
    ``purchase_prices`` holding current prices: those overstate every risen player's sale
    by half his rise. The planner takes the difference back out of the budget rather than
    letting a plan spend it (``planning.pricing.spending_power``). The stated value is the
    picks document's worth less its bank, a market value at that week's deadline, so it
    takes back only the moves since that deadline and the cap still overstates.
    """

    def __post_init__(self) -> None:
        squad = tuple(int(value) for value in self.squad_player_ids)
        if len(set(squad)) != len(squad) or not squad:
            raise LedgerError("A held squad must be a non-empty set of distinct players.")
        prices = {int(player): int(price) for player, price in dict(self.purchase_prices).items()}
        missing = sorted(set(squad) - set(prices))
        if missing:
            raise LedgerError(f"Held players without a purchase price: {missing[:5]!r}.")
        if self.bank_tenths < 0:
            raise LedgerError("A held bank may not be negative.")
        if self.free_transfers < 0:
            raise LedgerError("Held free transfers may not be negative.")
        if self.squad_sell_value_tenths is not None and self.squad_sell_value_tenths < 0:
            raise LedgerError("A held squad's selling value may not be negative.")
        object.__setattr__(self, "squad_player_ids", squad)
        object.__setattr__(
            self, "purchase_prices", MappingProxyType({player: prices[player] for player in squad})
        )
        object.__setattr__(
            self,
            "chips_used",
            MappingProxyType(
                {
                    str(name): tuple(int(week) for week in weeks)
                    for name, weeks in dict(self.chips_used).items()
                }
            ),
        )


@dataclass(frozen=True, slots=True)
class TransferDecision:
    """The transfer part of a mid-season recommendation, ready for the ledger."""

    previous_gameweek: int
    transfers_in: pd.DataFrame
    transfers_out: pd.DataFrame
    transfer_count: int
    paid_transfer_count: int
    transfer_hit_points: float
    free_transfers_before: int
    free_transfers_after: int
    bank_before_tenths: int
    bank_after_tenths: int
    purchase_prices_after: Mapping[int, int]
    sell_prices: Mapping[int, int]
    squad_sell_value_tenths: int
    chip: str | None
    chips_available: tuple[str, ...]
    planner_solver_status: str
    planner_contract_version: str
    transfer_config_fingerprint: str
    max_free_transfers: int
    transfer_hit_cost_points: float
    sell_on_fee: float
    diagnostics: Mapping[str, object] = field(default_factory=dict)
    contract_version: str = LEDGER_TRANSFERS_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.chip is not None and self.chip not in CHIP_NAMES:
            raise DataSourceError(f"Unknown chip {self.chip!r} on a transfer decision.")
        if not math.isfinite(float(self.transfer_hit_points)) or self.transfer_hit_points < 0:
            raise DataSourceError("transfer_hit_points must be finite and non-negative.")
        object.__setattr__(
            self,
            "purchase_prices_after",
            MappingProxyType({int(k): int(v) for k, v in dict(self.purchase_prices_after).items()}),
        )
        object.__setattr__(
            self,
            "sell_prices",
            MappingProxyType({int(k): int(v) for k, v in dict(self.sell_prices).items()}),
        )
        object.__setattr__(self, "diagnostics", MappingProxyType(dict(self.diagnostics)))

    @property
    def transfers_in_ids(self) -> tuple[int, ...]:
        return tuple(int(value) for value in self.transfers_in["player_id"].tolist())

    @property
    def transfers_out_ids(self) -> tuple[int, ...]:
        return tuple(int(value) for value in self.transfers_out["player_id"].tolist())

    def as_record(self) -> dict[str, object]:
        """The block the ledger freezes with the decision."""

        return {
            "contract_version": self.contract_version,
            "previous_gameweek": self.previous_gameweek,
            "transfers_in": list(self.transfers_in_ids),
            "transfers_out": list(self.transfers_out_ids),
            "transfer_count": self.transfer_count,
            "paid_transfer_count": self.paid_transfer_count,
            "transfer_hit_points": float(self.transfer_hit_points),
            "free_transfers_before": self.free_transfers_before,
            "free_transfers_after": self.free_transfers_after,
            "bank_before_tenths": self.bank_before_tenths,
            "bank_after_tenths": self.bank_after_tenths,
            "purchase_prices": {
                str(player): price for player, price in sorted(self.purchase_prices_after.items())
            },
            "sell_prices": {
                str(player): price for player, price in sorted(self.sell_prices.items())
            },
            "squad_sell_value_tenths": self.squad_sell_value_tenths,
            "chip": self.chip,
            "chips_available": list(self.chips_available),
            "planner_solver_status": self.planner_solver_status,
            "planner_contract_version": self.planner_contract_version,
            "transfer_config_fingerprint": self.transfer_config_fingerprint,
            "max_free_transfers": self.max_free_transfers,
            "transfer_hit_cost_points": float(self.transfer_hit_cost_points),
            "sell_on_fee": float(self.sell_on_fee),
        }


class _MemberPlanningPolicy(TypedDict):
    """The planner controls the member path fixes; the values are MEMBER_PLANNING_POLICY."""

    transfer_hit_cost_points: float
    hit_points_charged: float
    banked_transfer_values_by_remaining: tuple[tuple[float, ...], ...]
    horizon_discount_factor: float
    chip_holding_value_points: Mapping[str, float]


MODELLED_CARRIED_TRANSFER_VALUES_BY_REMAINING: Final[tuple[tuple[float, ...], ...]] = (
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
"""What the Bellman model says the 2nd, 3rd, 4th and 5th carried free transfer is worth, by
the decisions left in the season after this one (the last row for thirteen or more).

The rows are ``all_seasons_value_table`` in ``docs/research/component_banked_value_model.json``.
They were the member policy's own values under ``member_planning_policy_v3``. The policy
now values a carried transfer at one point, and the table is kept for the member who
chooses it on their own device (``modelled_carried_transfer_values``).
"""

MEMBER_PLANNING_POLICY_ID: Final = "member_planning_policy_v4"
_MEMBER_PLANNING_POLICY_VALUES: Final[_MemberPlanningPolicy] = {
    "transfer_hit_cost_points": 8.0,
    "hit_points_charged": float(TRANSFER_HIT_POINTS),
    # The value of the 2nd, 3rd, 4th and 5th free transfer carried out of a decision, by
    # the decisions left in the season after it (the last row for one or more): a point
    # each while a decision is left, nothing after the season's last.
    "banked_transfer_values_by_remaining": (
        (0.0, 0.0, 0.0, 0.0),
        (1.0, 1.0, 1.0, 1.0),
    ),
    "horizon_discount_factor": 1.0,
    "chip_holding_value_points": MappingProxyType({}),
}
MEMBER_PLANNING_POLICY: Final[Mapping[str, object]] = MappingProxyType(
    _MEMBER_PLANNING_POLICY_VALUES
)
"""The member path's planning policy, ``member_planning_policy_v4``: the rule values.

Every mid-season member decision plans one week ahead under these five controls; the
rest of ``TransferPlanningConfig`` is the season's rules (the free-transfer cap, a
transfer cap when a caller sets one) and the planner's contract. A free transfer carried
into next week is worth one point: the first carried transfer is earned anyway and adds
nothing, and each of the second to the fifth adds 1.0 while a decision is left in the
season and nothing after its last (``carried_transfer_values``). So the week spends a
free transfer only on a move its forecast scores more than a point above holding it.

Until 2026-12-29 the value was a Bellman model's reading of the free-transfer stock over
the rest of the season: about 2.9 points for the second carried transfer, 2.5 for the
third, 2.1 for the fourth and 1.65 for the fifth. A move had to beat that to be advised,
and members reported that the system had stopped advising transfers; the provenance below
has the count. The model's table is unchanged and no longer the default: it is
``MODELLED_CARRIED_TRANSFER_VALUES_BY_REMAINING``, the rows of ``all_seasons_value_table``
in ``docs/research/component_banked_value_model.json``, and the device table publishes it
beside the policy's values (``application/device_plan.py``) so that a member can plan
under it, or under another value, on their own device.

The values price the one-week plan only: the multi-week windows
(``plan_transfer_horizon``) plan the weeks they hold explicitly and carry no terminal
value. A single week is not discounted, and no chip carries a holding value because the
member path offers no chip unless the operator names one (``_chip_availability``), which
leaves holding values inert here.

The two hit numbers are the policy's one departure from the dataclass defaults, and they
mean different things. ``hit_points_charged`` is 4.0, the points the game takes off the
sheet (``TRANSFER_HIT_POINTS`` in ``live/rules.py``, the one definition, which the
banking model that derives a member's free transfers checks recorded costs against),
and it is what every reported hit is counted at: the advice payload's
``transfer_hit_points`` (the week's charge, published once beside ``moves`` because it
belongs to the week and not to any one move), ``plan_weeks[].transfer_hit_points``,
``net_expected_points``, the decision the ledger records. ``transfer_hit_cost_points`` is
8.0 and lives only inside the solve, where it makes the planner decline a transfer whose
projected gain is marginal. It is a caution margin on a projection that overstates
transfer gains, not a rule change, and no member ever sees it.

The split also means two solved plans are not ranked the same way by the solve's objective
and by the charge. Every plan a member is *shown* is solved under the margin; the one
place that needs a plan solved at the charge is the rival price tag's anchor, which
compares two solved plans and would otherwise compare maximisers of different objectives
(``application/advice.py``). That is what ``plan_transfers``' ``transfer_hit_cost_points``
override exists for, and it is the only caller.

Because the two differ, ``configuration_fingerprint`` is no longer ``TransferPlanningConfig``'s
default one; the pins recorded under this policy are the ones this docstring's revisit
rule names.

Provenance, what each measurement said about moving them, in date order:

* ``docs/planner_doe.json`` (2026-08-15, #71): one factor at a time around the defaults
  on the windowed rehearsal; the hit cost moved the advantage only below 4, and the
  discount was dead. That removed both as search axes.
* ``docs/transfer_discipline.json`` (2026-08-17): planning hit cost {4, 6, 8} x transfer
  cap x banked-transfer value on the lookahead-1 season chain over the four development
  seasons, chips under the reservation rule. At the rule cell (no cap, banked value 0)
  hit cost 6 was -29 a season against 4 (weekly -0.79, 90% block bootstrap
  [-1.99, +0.25]) and hit cost 8 was -27 (weekly -0.73, [-1.96, +0.69]); the season
  signs disagree (2021-22 -236/-246, 2022-23 +69/+84, 2023-24 +30/+96,
  2024-25 +21/-41). A banked-transfer value was negative wherever its interval left
  zero. The note's reading: keep the rule for the weekly control.
* ``docs/chip_bayesopt.json`` (2026-08-18): the Bayesian search over chip holding
  values and the planning hit cost recommended hit cost 7 (with ``3xc=20,
  wildcard=24``): mean net 2053.8 against the hybrid reference 2035.0, ahead in all
  four seasons, most of it a smaller season spread rather than a mean shift. No
  promotion; the two follow-up searches agreed only on a hit cost of 7-8.
* ``docs/season_chain_tuned.json`` (2026-08-18): that candidate walked as the chain's
  ``tuned`` mode against ``hybrid``: +0.51 a week, 90% block bootstrap [-1.14, +2.13],
  positive-week share 0.43 -- the interval holds zero. The chips were the effect; the
  tuning was not.
* ``docs/member_policy_hit_cost_grid.json`` (2026-09-07): the hit cost measured where
  this policy lives -- {4, 5, 6, 7, 8} on the lookahead-1 chain with chips off, five
  seasons including 2025-26 as declared development data, 184 paired gameweeks. Against
  4: 5 is +1.24 a week [+0.34, +2.18], 6 is +1.08 [-0.13, +2.02], 7 is +2.11
  [+0.83, +3.44], 8 is +2.44 [+1.04, +3.94]; paid transfers fall from 193 to 37 across
  the five seasons. The rule declared before that run -- beat 4 in pooled mean, an
  interval clear of zero, worse in at most one season -- **fires for 5, 7 and 8**. The
  finding disagrees with ``transfer_discipline``, which reserved chips where this
  run turns them off, so it is a reading in the member path's own configuration rather
  than a reversal of that artifact on its terms.
* **The decision (2026-09-07, Ertugrul Soydal, owner):** act on that artifact and set
  the planning hit cost to 8.0, the best of the levels the rule passed. Mean season net
  1861 -> 1951 and season hit points 154 -> 30 across the five seasons; against 4 the
  paired weekly mean is +2.44 with a 90% season-aware block-bootstrap interval of
  [+1.04, +3.94]. What the game charges does not move: ``hit_points_charged`` stays 4.0
  and every number a member is shown, and every comparison between two solved plans, is
  counted at it. 8 is the top of the measured grid, so it sits on an edge rather than at
  an interior optimum; the next measurement should widen the range (4-12) before it is
  read as one.
* ``docs/research/component_banked_transfer_value.json`` (2026-11-27): the value of a
  carried free transfer {0, 0.5, 1, 1.5, 2, 3, 4, 6} on the lookahead-1 chain over the
  component forecast, bank cap 5, four development seasons, 147 decisions. Against 0:
  0.5 is +2.60 a week [+1.21, +4.07] (the protocol's ``move``), 1 is +0.78, 1.5 and above
  at or below 0. The path diagnostic beside it walks 1.12: +0.12 a week [-1.78, +2.12]
  against 0, below 0.5 in every season. A value computed each week from the next week's
  plan (``component_computed_banked_value``) read ``unsupported``.
* **The decision (2026-11-27, Ertugrul Soydal, owner):** set the carried free transfer's
  value to 1.12, a judgement of what a held transfer is worth rather than the measured
  best level. 2025-26 is not in the measurement: it stayed the locked season.
* ``docs/research/component_banked_value_model.json`` (2026-11-27): a Bellman model of the
  free-transfer stock, its value function built each season from the other three. Against
  1.12 it is +1.16 a week [-0.35, +3.19], ahead in three seasons of four
  (``not_separable``); against 0, +1.29 [-0.29, +3.43]; behind 0.5 in every season,
  -1.31 [-2.98, +0.75]. The table above is the same model on all four seasons' 147
  decisions (``all_seasons_value_table`` in that record).
* **The decision (2026-11-27, Ertugrul Soydal, owner):** use the model in place of the
  constant.
* Gameweek 18's capture (2026-12-29), one league of 15 members, each member's one-week
  plan under three values of a carried free transfer: the model's table advised a
  transfer to 7 of the 15, a flat 1 point to 13 and 0 to all 15. A count on one week of
  one league, taken after its members reported that the system had stopped advising
  transfers; it is not a record under ``docs/`` and says nothing about points.
* **The decision (2026-12-29, Ertugrul Soydal, owner):** the default value of a carried
  free transfer is a flat 1.0 point, for each of the second to the fifth, and a member
  may choose another value, or the model's table, on their own device. It rests on that
  count and on what members are to be advised, not on a new measurement on the season
  chain: the chain's reading of 1 is the 2026-11-27 record's, +0.78 a week against 0.

Revisit rule. These values change only in a pull request that cites a measurement on
the lookahead-1 season chain with 2025-26 included as a season, and that re-pins the
site's pinned fixture under ``web/public/data`` in the same commit, because a changed
policy changes what every member is told. The reading is re-examined at gameweek 19 from
the live scorecard (``docs/weekly_scorecard.md``): the season's own hits and what they
returned are the evidence the development seasons cannot give.

What enforces that rule in the suite, and what does not. The values are pinned literally
in ``test_the_member_planning_policy_is_the_rule_and_its_provenance_exists``
(``tests/unit/test_live_transfers.py``), so a changed or accidentally reverted value fails
loudly there. That a changed value reaches what a member is *told* is
``test_the_member_planning_hit_cost_reaches_the_published_bytes``
(``tests/unit/test_league_views.py``), which publishes one discretionary member's advice
at ``transfer_hit_cost_points`` 4.0 and again at 8.0 and requires the bytes to differ.
``IN_SEASON_MEMBER_ADVICE_SHA256`` in that same file is the member path's *replay* gate --
it notices a changed planner, projection reading, payload or rendering -- but it is not a
gate on this policy and was cited as one until 2026-09-09: its world's held fifteen breaks
the game's three-per-club rule, so both of its transfers are forced repairs and the
published bytes were measured unchanged from a hit cost of 4.0 through 400.0.

A planning hit cost above 4 is a caution margin on projected gains, not a rule
change: the ledger and the settle step charge the game's 4 regardless.
"""


SEASON_LAST_GAMEWEEK: Final = 38


def _values_for_decisions_left(
    table: tuple[tuple[float, ...], ...], gameweek: int, max_free_transfers: int
) -> tuple[float, ...]:
    """Zero for the first carried transfer, which every week earns anyway, then ``table``'s
    row for the decisions left in the season after ``gameweek``, its last row where more
    are left than it has rows."""

    remaining = max(0, SEASON_LAST_GAMEWEEK - int(gameweek))
    row = table[min(remaining, len(table) - 1)]
    return (0.0, *row)[:max_free_transfers]


def carried_transfer_values(gameweek: int, max_free_transfers: int) -> tuple[float, ...]:
    """The member policy's value of the ``k``-th free transfer carried out of the decision at
    ``gameweek``, ``k = 1..max_free_transfers``: zero for the first, which every week earns
    anyway, then the policy's row for the decisions left in the season after this one."""

    return _values_for_decisions_left(
        _MEMBER_PLANNING_POLICY_VALUES["banked_transfer_values_by_remaining"],
        gameweek,
        max_free_transfers,
    )


def modelled_carried_transfer_values(gameweek: int, max_free_transfers: int) -> tuple[float, ...]:
    """The Bellman model's value of the ``k``-th free transfer carried out of the decision at
    ``gameweek``, shaped as ``carried_transfer_values`` is. No server plan is priced on it:
    it is published for the member who chooses the model on their own device."""

    return _values_for_decisions_left(
        MODELLED_CARRIED_TRANSFER_VALUES_BY_REMAINING, gameweek, max_free_transfers
    )


def _transfer_config(
    rules: SeasonRules,
    *,
    gameweek: int,
    transfer_cap: int | None = None,
    transfer_hit_cost_points: float | None = None,
) -> TransferPlanningConfig:
    """The member planning policy under this season's rules.

    ``transfer_cap`` bounds the week's transfers (a wildcard week is exempt, as in the
    planner); ``None`` leaves the count to the objective and the policy's hit cost.
    ``transfer_hit_cost_points`` replaces the policy's caution margin inside the solve;
    ``None`` is the policy, which is what every published plan uses.
    """

    values = _MEMBER_PLANNING_POLICY_VALUES
    return TransferPlanningConfig(
        max_free_transfers=rules.transfers.max_free_transfers,
        max_transfers_per_gameweek=transfer_cap,
        transfer_hit_cost_points=(
            values["transfer_hit_cost_points"]
            if transfer_hit_cost_points is None
            else float(transfer_hit_cost_points)
        ),
        hit_points_charged=values["hit_points_charged"],
        banked_transfer_values=carried_transfer_values(
            gameweek, rules.transfers.max_free_transfers
        ),
        horizon_discount_factor=values["horizon_discount_factor"],
        chip_holding_value_points=values["chip_holding_value_points"],
    )


def _chip_availability(
    rules: SeasonRules, gameweek: int, held: HeldSquad, chip: str | None
) -> ChipAvailability | None:
    """Offer exactly the named chip, forced, when its window is open and it is unspent.

    ``chip_availability_for`` applies the published windows and drops chips already
    played inside one; a forced chip that is not available there is refused by the
    availability contract itself, which is the refusal wanted here.
    """

    if chip is None:
        return None
    if chip not in CHIP_NAMES:
        raise DataSourceError(
            f"Chip {chip!r} is not one the live path can play; it plays {CHIP_NAMES!r}."
        )
    offered = chip_availability_for(rules, (gameweek,), used=held.chips_used)
    if gameweek not in offered.gameweeks_for(chip):
        raise DataSourceError(
            f"Chip {chip!r} cannot be played in gameweek {gameweek}: its window is not "
            "open there or it was already played inside this window."
        )
    return ChipAvailability(available={chip: frozenset({gameweek})}, forced={gameweek: chip})


@dataclass(frozen=True, slots=True)
class _PreparedPlanning:
    """Everything a solve needs, built once so a menu of solves shares one setup."""

    horizon: PlanningHorizon
    state: InitialSquadState
    availability: ChipAvailability | None
    settings: OptimizationConfig
    transfer_config: TransferPlanningConfig
    sell_prices: Mapping[int, int]
    current: Mapping[int, int]
    fee: float
    gameweek: int


def _prepare_planning(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    *,
    optimization: OptimizationConfig | None,
    chip: str | None,
    transfer_cap: int | None = None,
    transfer_hit_cost_points: float | None = None,
    expected_lineups: bool = False,
) -> _PreparedPlanning:
    """Validate the held squad against the capture and build the one-week horizon.

    ``transfer_cap`` bounds the week's transfers (a wildcard is exempt, as in the
    planner); ``None`` is the historical planner, which pays for any transfer the
    objective can justify. ``transfer_hit_cost_points`` overrides the policy's caution
    margin for this solve alone; ``None`` is the policy.
    """

    settings = OptimizationConfig() if optimization is None else optimization
    gameweek = int(inputs.deadline.gameweek)
    if held.season != inputs.season:
        raise DataSourceError("The held squad belongs to another season.")
    if held.decided_gameweek != gameweek - 1:
        raise DataSourceError(
            f"The held squad was decided for GW{held.decided_gameweek}; this deadline is "
            f"GW{gameweek}."
        )
    table = projection.table.loc[
        :, ["player_id", "name", "team_id", "position", "price_tenths", "expected_points"]
    ].copy(deep=True)
    roster = {int(value) for value in table["player_id"].tolist()}
    departed = sorted(set(held.squad_player_ids) - roster)
    if departed:
        raise DataSourceError(
            f"Held players {departed[:5]!r} are not on the captured roster; the game has "
            "removed them and the squad must be resolved by hand before deciding."
        )
    fee = float(rules.transfers.sell_on_fee)
    current = dict(
        zip(
            (int(value) for value in table["player_id"].tolist()),
            (int(value) for value in table["price_tenths"].tolist()),
            strict=True,
        )
    )
    budget = spending_power(
        bank_tenths=held.bank_tenths,
        sell_prices_tenths={
            player: sell_price_tenths(
                current[player], held.purchase_prices[player], sell_on_fee=fee
            )
            for player in held.squad_player_ids
        },
        stated_squad_sell_value_tenths=held.squad_sell_value_tenths,
    )
    sell_prices = dict(budget.sell_prices_tenths)
    horizon_table = pd.DataFrame(
        {
            "gameweek": gameweek,
            "player_id": table["player_id"].astype("int64"),
            "name": table["name"],
            "team_id": table["team_id"],
            "position": table["position"],
            "buy_price_tenths": table["price_tenths"].astype("int64"),
            "sell_price_tenths": [
                sell_prices.get(int(player), int(price))
                for player, price in zip(
                    table["player_id"].tolist(), table["price_tenths"].tolist(), strict=True
                )
            ],
            "expected_points": table["expected_points"].astype("float64"),
        }
    )
    if expected_lineups:
        if "appearance_probability" not in projection.table:
            raise DataSourceError("Expected lineups require published appearance probabilities.")
        horizon_table["appearance_probability"] = projection.table[
            "appearance_probability"
        ].to_numpy()
    transfer_config = _transfer_config(
        rules,
        gameweek=gameweek,
        transfer_cap=None if transfer_cap is None else int(transfer_cap),
        transfer_hit_cost_points=transfer_hit_cost_points,
    )
    state = InitialSquadState(
        held.squad_player_ids,
        bank_tenths=budget.bank_tenths,
        free_transfers=min(held.free_transfers, transfer_config.max_free_transfers),
    )
    availability = _chip_availability(rules, gameweek, held, chip)
    return _PreparedPlanning(
        horizon=PlanningHorizon(horizon_table),
        state=state,
        availability=availability,
        settings=settings,
        transfer_config=transfer_config,
        sell_prices=sell_prices,
        current=current,
        fee=fee,
        gameweek=gameweek,
    )


@dataclass(frozen=True)
class MemberPlanningInputs:
    """What one member's one-week solve is given, as the live path builds it.

    The bank is the spending power after the stated sale value, the free transfers are
    under the season's cap, and the sale prices are the ones the horizon carries for the
    held fifteen. Published for a solve on the member's own device, which must receive
    the numbers the server's solver receives and not a description of them.
    """

    bank_tenths: int
    free_transfers: int
    sell_prices_tenths: Mapping[int, int]
    transfer_config: TransferPlanningConfig
    settings: OptimizationConfig


def member_window_policy(
    rules: SeasonRules, *, gameweek: int, transfer_cap: int | None, weeks: int
) -> TransferPlanningConfig:
    """The member planning policy as a horizon of ``weeks`` plans under it.

    The carried free transfers' values are the one-week plan's terminal term, so a one-week
    horizon from ``gameweek`` keeps them and plans what the one-week card plans. A longer
    window plans the weeks it holds explicitly, and the window solvers refuse a terminal
    value, so it carries none.
    """

    policy = _transfer_config(rules, gameweek=gameweek, transfer_cap=transfer_cap)
    return policy if weeks == 1 else replace(policy, banked_transfer_values=())


def member_planning_policy(rules: SeasonRules, gameweek: int) -> TransferPlanningConfig:
    """The member planning policy for the decision at ``gameweek``, as every published plan
    uses it."""

    return _transfer_config(rules, gameweek=gameweek)


def member_planning_inputs(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
) -> MemberPlanningInputs:
    """One member's one-week inputs, through the same preparation as ``plan_transfers``.

    Raises ``DataSourceError`` exactly where the live path would refuse to plan: a held
    squad from another season or week, or a held player the capture no longer lists.
    """

    prepared = _prepare_planning(inputs, projection, held, rules, optimization=None, chip=None)
    return MemberPlanningInputs(
        bank_tenths=int(prepared.state.bank_tenths),
        free_transfers=int(prepared.state.free_transfers),
        sell_prices_tenths=dict(prepared.sell_prices),
        transfer_config=prepared.transfer_config,
        settings=prepared.settings,
    )


def _package_decision(
    plan: TransferPlanResult,
    held: HeldSquad,
    availability: ChipAvailability | None,
    transfer_config: TransferPlanningConfig,
    sell_prices: Mapping[int, int],
    current: Mapping[int, int],
    fee: float,
) -> TransferDecision:
    """Turn the plan's opening week into the decision the ledger records."""

    week = plan.weeks[0]
    new_squad = tuple(int(value) for value in week.selected_squad["player_id"].tolist())
    purchase = dict(held.purchase_prices)
    for player in week.transfers_out["player_id"].tolist():
        purchase.pop(int(player), None)
    for player in week.transfers_in["player_id"].tolist():
        purchase[int(player)] = current[int(player)]
    purchase_after = {player: purchase[player] for player in new_squad}
    sell_value = sum(
        sell_price_tenths(current[player], purchase_after[player], sell_on_fee=fee)
        for player in new_squad
    )
    decision = TransferDecision(
        previous_gameweek=held.decided_gameweek,
        transfers_in=week.transfers_in,
        transfers_out=week.transfers_out,
        transfer_count=int(week.transfer_count),
        paid_transfer_count=int(week.paid_transfer_count),
        transfer_hit_points=float(week.transfer_hit_points),
        free_transfers_before=int(week.free_transfers_before),
        free_transfers_after=int(week.free_transfers_for_next_gameweek),
        bank_before_tenths=int(week.bank_before_tenths),
        bank_after_tenths=int(week.bank_after_tenths),
        purchase_prices_after=purchase_after,
        sell_prices=sell_prices,
        squad_sell_value_tenths=int(sell_value),
        chip=week.chip,
        chips_available=tuple(sorted(availability.available)) if availability else (),
        planner_solver_status=plan.solver_status.name,
        planner_contract_version=plan.contract_version,
        transfer_config_fingerprint=transfer_config.configuration_fingerprint,
        max_free_transfers=transfer_config.max_free_transfers,
        # What the game charges, not what the planner priced a transfer at: this is the
        # per-hit rate the ledger records and the verifier multiplies the paid transfers
        # by. The planning cost is inside ``transfer_config_fingerprint`` above.
        transfer_hit_cost_points=transfer_config.hit_points_charged,
        sell_on_fee=fee,
        diagnostics={
            "held_squad_decided_gameweek": held.decided_gameweek,
            "held_bank_tenths": held.bank_tenths,
            "held_free_transfers": held.free_transfers,
            # What the planner was allowed to raise from the held fifteen, which is the
            # source's own aggregate whenever it stated one, not the sum of their current
            # prices.
            "held_squad_sell_value_tenths": sum(sell_prices.values()),
            "stated_squad_sell_value_tenths": held.squad_sell_value_tenths,
            "chips_used_before": {name: list(weeks) for name, weeks in held.chips_used.items()},
            "planner_relative_gap": plan.diagnostics.get("relative_optimality_gap"),
        },
    )
    return decision


def plan_transfer_menu(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    *,
    optimization: OptimizationConfig | None = None,
    chip: str | None = None,
    plan_count: int = 5,
) -> tuple[tuple[TransferPlanResult, TransferDecision], ...]:
    """Up to ``plan_count`` proven plans for this deadline, best first.

    The planner returns one answer; a play mode needs alternatives to choose between, or
    every mode returns the same transfers under a different name. Each solve excludes the
    opening-week squads already produced, so entry *k* is the best plan that keeps none of
    the previous *k-1* squads intact — next-best in the objective's own terms, not a
    perturbation.

    The menu holds **proven** plans only. The first entry failing to prove optimality ends
    the menu rather than joining it: an unproven alternative is exactly the machine-load
    nondeterminism the live path refuses everywhere else, and a mode choosing from a menu
    with one arbitrary entry inherits that arbitrariness silently. A shorter menu is an
    honest one.

    The first plan must exist and be proven — the same requirement ``plan_transfers``
    enforces — because a menu with no safe default is not a decision surface.
    """

    if not isinstance(plan_count, int) or isinstance(plan_count, bool) or plan_count < 1:
        raise DataSourceError("plan_count must be a positive integer.")
    prepared = _prepare_planning(
        inputs, projection, held, rules, optimization=optimization, chip=chip
    )
    menu: list[tuple[TransferPlanResult, TransferDecision]] = []
    excluded: list[frozenset[object]] = []
    while len(menu) < plan_count:
        plan = optimize_transfer_plan(
            prepared.horizon,
            prepared.state,
            prepared.settings,
            prepared.transfer_config,
            chips=prepared.availability,
            excluded_squads=tuple(excluded),
        )
        if not plan.has_solution or not plan.weeks:
            break
        if plan.solver_status is not SolverStatus.OPTIMAL:
            break
        decision = _package_decision(
            plan,
            held,
            prepared.availability,
            prepared.transfer_config,
            prepared.sell_prices,
            prepared.current,
            prepared.fee,
        )
        menu.append((plan, decision))
        excluded.append(
            frozenset(int(value) for value in plan.weeks[0].selected_squad["player_id"].tolist())
        )
    if not menu:
        raise DataSourceError(
            f"The transfer planner produced no proven plan for {inputs.season} gameweek "
            f"{prepared.gameweek}."
        )
    return tuple(menu)


def plan_transfers(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    *,
    optimization: OptimizationConfig | None = None,
    chip: str | None = None,
    transfer_hit_cost_points: float | None = None,
    expected_lineups: bool = False,
    linearization_level: int | None = None,
) -> tuple[TransferPlanResult, TransferDecision, TransferPlanningConfig]:
    """Decide this deadline's transfers from the held squad with a one-week horizon.

    ``transfer_hit_cost_points`` replaces ``MEMBER_PLANNING_POLICY``'s caution margin
    inside this solve. It defaults to ``None``, the policy, so every call site that does
    not name it is byte-identical to before; the one caller that does is the price tag's
    anchor in ``application/advice.py``, which needs a plan that maximises what the game
    actually charges rather than what the planner is cautious about.
    """

    if not isinstance(expected_lineups, bool):
        raise DataSourceError("expected_lineups must be boolean.")
    prepared = _prepare_planning(
        inputs,
        projection,
        held,
        rules,
        optimization=optimization,
        chip=chip,
        transfer_hit_cost_points=transfer_hit_cost_points,
        expected_lineups=expected_lineups,
    )
    plan = optimize_transfer_plan(
        prepared.horizon,
        prepared.state,
        prepared.settings,
        prepared.transfer_config,
        chips=prepared.availability,
        linearization_level=linearization_level,
    )
    if not plan.has_solution or not plan.weeks:
        raise DataSourceError(
            f"The transfer planner returned {plan.solver_status.name} with no plan for "
            f"{inputs.season} gameweek {prepared.gameweek}."
        )
    if expected_lineups:
        plan = improve_plan_lineups(plan, prepared.settings, prepared.transfer_config)
    decision = _package_decision(
        plan,
        held,
        prepared.availability,
        prepared.transfer_config,
        prepared.sell_prices,
        prepared.current,
        prepared.fee,
    )
    return plan, decision, prepared.transfer_config


def plan_transfers_with_overlap(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    first_week_overlap: FirstWeekOverlap,
    *,
    optimization: OptimizationConfig | None = None,
    transfer_cap: int | None = None,
) -> tuple[TransferPlanResult, TransferDecision, TransferPlanningConfig]:
    """``plan_transfers`` under a first-week overlap band against a rival's eleven.

    Same preparation, same solver, same decision packaging — the only differences are
    the band handed to ``optimize_transfer_plan`` and, when given, a cap on the week's
    transfers (the free ones, so a band cannot buy itself with hits). Kept as its own
    entry point rather than a parameter on ``plan_transfers`` so the baseline call
    sites cannot change behavior by accident: the saf-puan path stays byte-identical
    by construction.

    As in ``plan_transfers``, an unproven plan is returned rather than raised on: a
    banded plan the solver found but could not prove is publishable **with its status**
    (the member-solver-status rule), and the caller decides. Only no solution at all,
    or a solution with no weeks, is an error. The contrast is with ``plan_menu``, which
    stops at the first non-OPTIMAL plan because a menu entry has to be proven before it
    can be offered.
    """

    prepared = _prepare_planning(
        inputs,
        projection,
        held,
        rules,
        optimization=optimization,
        chip=None,
        transfer_cap=transfer_cap,
    )
    plan = optimize_transfer_plan(
        prepared.horizon,
        prepared.state,
        prepared.settings,
        prepared.transfer_config,
        chips=prepared.availability,
        first_week_overlap=first_week_overlap,
    )
    if not plan.has_solution or not plan.weeks:
        raise DataSourceError(
            f"The banded transfer planner returned {plan.solver_status.name} with no plan "
            f"for {inputs.season} gameweek {prepared.gameweek}."
        )
    decision = _package_decision(
        plan,
        held,
        prepared.availability,
        prepared.transfer_config,
        prepared.sell_prices,
        prepared.current,
        prepared.fee,
    )
    return plan, decision, prepared.transfer_config


def plan_transfers_with_exclusion(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    first_week_exclusion: FirstWeekExclusion,
    *,
    optimization: OptimizationConfig | None = None,
    expected_lineups: bool = False,
    linearization_level: int | None = None,
) -> tuple[TransferPlanResult, TransferDecision, TransferPlanningConfig]:
    """``plan_transfers`` with named players kept out of the week's eleven or captaincy.

    Same preparation, same solver, same decision packaging; the only difference is the
    exclusion handed to ``optimize_transfer_plan``. Its own entry point for the same
    reason ``plan_transfers_with_overlap`` is one: the saf-puan baseline call sites stay
    byte-identical by construction. As there, an unproven plan is returned with its
    status rather than raised on; only no solution at all is an error.
    ``linearization_level`` is passed through as ``plan_transfers`` passes it, so a plan
    compared with a member's control can be solved at that control's level.
    """

    if not isinstance(expected_lineups, bool):
        raise DataSourceError("expected_lineups must be boolean.")
    prepared = _prepare_planning(
        inputs,
        projection,
        held,
        rules,
        optimization=optimization,
        chip=None,
        expected_lineups=expected_lineups,
    )
    plan = optimize_transfer_plan(
        prepared.horizon,
        prepared.state,
        prepared.settings,
        prepared.transfer_config,
        chips=prepared.availability,
        first_week_exclusion=first_week_exclusion,
        linearization_level=linearization_level,
    )
    if not plan.has_solution or not plan.weeks:
        raise DataSourceError(
            f"The transfer planner returned {plan.solver_status.name} with no plan under the "
            f"exclusion for {inputs.season} gameweek {prepared.gameweek}."
        )
    if expected_lineups:
        plan = improve_plan_lineups(
            plan,
            prepared.settings,
            prepared.transfer_config,
            not_starting=first_week_exclusion.not_starting,
            not_captain=first_week_exclusion.not_captain,
        )
    decision = _package_decision(
        plan,
        held,
        prepared.availability,
        prepared.transfer_config,
        prepared.sell_prices,
        prepared.current,
        prepared.fee,
    )
    return plan, decision, prepared.transfer_config


class HorizonNoSolutionError(DataSourceError):
    """A solver that finished and produced no plan, with the numbers that say how it ended.

    A subclass rather than a new exception, because every caller that already handles a
    planning failure must keep handling this one: the public side is settled (a stable code
    on the member's page, the text in the operator's log) and widening what escapes here
    would reopen it.

    ``INFEASIBLE`` proves the squad and constraints disagree. An unfinished search
    carries its status and any timings separately. Only a proven failure may carry an
    infeasibility report with verified preference changes.
    """

    def __init__(
        self,
        message: str,
        *,
        status: SolverStatus,
        deterministic_time_used: object = None,
        relative_optimality_gap: object = None,
        wall_time_exhausted: bool = False,
        infeasibility: PlanInfeasibility | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.deterministic_time_used = deterministic_time_used
        self.relative_optimality_gap = relative_optimality_gap
        self.wall_time_exhausted = wall_time_exhausted
        self.infeasibility = infeasibility


NAMED_CHIP_SEED_VERSION: Final = "named_chip_window_seed_v1"
#: Every seed below fixes the squad of every week, which leaves only the lineups, the
#: captain, the chip and the resource accounting to settle. One deterministic unit and
#: thirty seconds are the planner's own hold probe allowance for the same kind of solve.
NAMED_CHIP_SEED_UNITS: Final = 1.0
NAMED_CHIP_SEED_WALL_SECONDS: Final = 30.0


def _refuse_clock_stopped_seed(plan: TransferPlanResult, label: str) -> None:
    """A seed the clock cut is a function of the machine, and so is the plan it starts."""

    stopped = wall_clock_stopped_the_search(plan.solver_status, plan.diagnostics)
    probe = plan.diagnostics.get("hold_protection")
    if isinstance(probe, dict):
        used = float(probe.get("deterministic_time") or 0.0)
        limit = float(probe["deterministic_time_limit"])
        unfinished = probe.get("status") in {"FEASIBLE", "UNKNOWN"}
        stopped = stopped or (unfinished and used < limit - 1e-9)
    if stopped:
        raise SolverWallTimeLimit(
            f"The named chip window's {label} seed reached its wall-clock safety limit."
        )


def _plan_named_chip_window(
    horizon: PlanningHorizon,
    state: InitialSquadState,
    settings: OptimizationConfig,
    policy: TransferPlanningConfig,
    chips: ChipAvailability,
    *,
    first_week_overlap: FirstWeekOverlap | None,
    first_week_transfer_cap: int | None,
    first_week_exclusion: FirstWeekExclusion | None,
    linearization_level: int | None,
    preferences: DecisionPreferences | None,
) -> TransferPlanResult:
    """A window with a named chip, searched from the better of certified seeds.

    A named chip can make the moves the plan without it makes, so its window should not
    be served below that plan. The search alone did not ensure it. On the GW9 capture a
    five-week Wildcard search stopped at its deterministic budget on an incumbent sixteen
    points below the plan without the chip, and was served as FEASIBLE.

    The plan without the chip is solved first, by exactly the call the member's chip-less
    window makes (budget and hold probe included), so it is the plan the member is shown
    beside this one. Its weekly squads are then replayed under the chip's rights. A
    Wildcard, a Bench Boost or a Triple Captain keeps those squads as they are. A Free Hit
    squad reverts the next week, so its replay is tried twice: the same squads, which the
    week after the Free Hit admits only when its cap allows both weeks' moves at once, and
    the same moves made one week late after each Free Hit, which keeps every replayed
    week's free transfers and cap because the Free Hit keeps the free transfers it found.
    The other seed is holding the squad with the chip played, which is what the hold
    probe gave this window before.

    A replay is scored under the chip's own rules. It can fall short of the plan without
    the chip only where the rules make it: a Wildcard keeps the free transfers it found
    instead of adding one, so a plan that banks a free transfer in the chip's week may pay
    for it later. That is the game's accounting, not a search that stopped early.

    Each seed is a solve with every week's squad fixed, at the hold probe's allowance.
    The best of them by its objective starts the chip search as a certified, protected
    incumbent, and the chip search keeps the caller's budget unchanged. The certificate
    values a Bench Boost or Triple Captain seed without its boost, because the boost is a
    variable only the objective pushes up, so a stopped search that ends between that
    value and the seed's own is set aside for the seed as well. If no seed has a solution
    the chip search runs exactly as before, with the hold probe.
    """

    restrictions: dict[str, Any] = {
        "first_week_overlap": first_week_overlap,
        "first_week_transfer_cap": first_week_transfer_cap,
        "first_week_exclusion": first_week_exclusion,
        "linearization_level": linearization_level,
        "preferences": preferences,
    }
    if current_work_budget() is not None:
        # An admitted job reserves one requested model, including its hold probe,
        # native witness and CP fallback. The unbound legacy seed sequence also
        # solves a separate no-chip model and several replays; it cannot spend
        # that reservation before the requested chip search starts (ADR 0018).
        return optimize_transfer_plan(
            horizon,
            state,
            settings,
            policy,
            chips=chips,
            protect_hold=True,
            **restrictions,
        )
    without_preferences = (
        replace(preferences, wildcard_week=None)
        if preferences is not None and preferences.wildcard_week is not None
        else preferences
    )
    without_chip = optimize_transfer_plan(
        horizon,
        state,
        settings,
        policy,
        chips=ChipAvailability(),
        protect_hold=True,
        **(restrictions | {"preferences": without_preferences}),
    )
    _refuse_clock_stopped_seed(without_chip, "without_chip")
    gameweeks = horizon.gameweeks
    paths: dict[str, dict[int, tuple[object, ...]]] = {
        "hold": {week: tuple(state.squad_player_ids) for week in gameweeks}
    }
    if without_chip.has_solution:
        squads = [tuple(week.selected_squad.player_id.tolist()) for week in without_chip.weeks]
        paths["without_chip"] = dict(zip(gameweeks, squads, strict=True))
        late: dict[int, tuple[object, ...]] = {}
        delay = 0
        for index, week in enumerate(gameweeks):
            late[week] = squads[index - delay]
            if chips.forced.get(week) == "freehit":
                delay += 1
        if late != paths["without_chip"]:
            paths["without_chip_after_free_hit"] = late
    seed_settings = replace(
        settings,
        solver_deterministic_time_limit=NAMED_CHIP_SEED_UNITS,
        solver_time_limit_seconds=min(
            settings.solver_time_limit_seconds, NAMED_CHIP_SEED_WALL_SECONDS
        ),
    )
    candidates: list[dict[str, object]] = []
    best: tuple[str, TransferPlanResult, float] | None = None
    for label, path in paths.items():
        seed = optimize_transfer_plan(
            horizon,
            state,
            seed_settings,
            policy,
            chips=chips,
            fixed_week_squads=path,
            **restrictions,
        )
        _refuse_clock_stopped_seed(seed, label)
        value = None if seed.objective_value is None else float(seed.objective_value)
        candidates.append(
            {
                "seed": label,
                "status": seed.solver_status.name,
                "objective_value": value,
                "deterministic_time_used": seed.diagnostics.get("deterministic_time_used"),
            }
        )
        # Only a strictly better seed displaces an earlier one, so a tie keeps the hold.
        if value is not None and (best is None or value > best[2]):
            best = (label, seed, value)
    plan = optimize_transfer_plan(
        horizon,
        state,
        settings,
        policy,
        chips=chips,
        protect_hold=best is None,
        incumbent_plan=None if best is None else best[1],
        protect_incumbent=best is not None,
        **restrictions,
    )
    # A proved optimum stands: it is at least the seed on the solver's own scale, and the
    # unrounded totals compared here may differ from it by rounding alone.
    retained = (
        best is not None
        and plan.solver_status is not SolverStatus.OPTIMAL
        and plan.objective_value is not None
        and float(plan.objective_value) < best[2] - 1e-9
    )
    if retained:
        assert best is not None
        seed_plan = best[1]
        plan = replace(
            seed_plan,
            solver_status=SolverStatus.FEASIBLE,
            diagnostics={
                **plan.diagnostics,
                **{
                    key: seed_plan.diagnostics[key]
                    for key in (
                        "chips_played",
                        "scaled_model_objective_value",
                        "terminal_banked_transfer_value",
                        "terminal_chip_holding_value",
                    )
                    if key in seed_plan.diagnostics
                },
                "solver_status_name": "FEASIBLE",
                "primary_search_status": plan.diagnostics.get(
                    "primary_search_status", plan.solver_status.name
                ),
                "best_objective_bound": None,
                "absolute_optimality_gap": None,
                "relative_optimality_gap": None,
            },
        )
    probe = without_chip.diagnostics.get("hold_protection")
    return replace(
        plan,
        diagnostics={
            **plan.diagnostics,
            "named_chip_seed": {
                "version": NAMED_CHIP_SEED_VERSION,
                "selected": None if best is None else best[0],
                "seed_retained": retained,
                "without_chip": {
                    "status": without_chip.solver_status.name,
                    "objective_value": without_chip.objective_value,
                    "deterministic_time_used": without_chip.diagnostics.get(
                        "deterministic_time_used"
                    ),
                    "hold_probe_deterministic_time": (
                        probe.get("deterministic_time") if isinstance(probe, dict) else None
                    ),
                },
                "candidates": candidates,
                "seed_deterministic_time_limit": NAMED_CHIP_SEED_UNITS,
            },
        },
    )


def _priority_plan(
    horizon: PlanningHorizon,
    state: InitialSquadState,
    settings: OptimizationConfig,
    policy: TransferPlanningConfig,
    hard: DecisionPreferences,
    chips: ChipAvailability | None,
    program: PriorityProgram,
    reference: PriorityReference,
) -> TransferPlanResult:
    """Reconstruct the cached path's resources before certifying J in the tier model."""
    if len(reference.weeks) != len(horizon.gameweeks):
        raise TransferPlanningError("The reference does not cover this planning window.")
    frozen = optimize_transfer_plan(
        horizon,
        state,
        replace(settings, solver_deterministic_time_limit=1.0, solver_time_limit_seconds=30.0),
        policy,
        chips=chips,
        linearization_level=2,
        preferences=replace(hard, frozen_weeks=reference.weeks),
        protect_hold=False,
    )
    if not frozen.has_solution:
        raise TransferPlanningError("The cached reference could not be certified.")
    # Proving the fixed decision says nothing about the main search's global proof.
    frozen = replace(
        frozen, solver_status=SolverStatus.OPTIMAL if reference.proved else SolverStatus.FEASIBLE
    )
    outcome = optimize_priority_preferences(
        horizon,
        state,
        settings,
        policy,
        frozen,
        program,
        hard=hard,
        chips=chips,
    )
    return replace(
        outcome.plan,
        diagnostics={
            **outcome.plan.diagnostics,
            "priority_preferences": {
                "contract_version": "llmopt_priority_result_v1",
                "satisfied": list(outcome.satisfied),
                "left_out": list(outcome.left_out),
                "unsearched": list(outcome.unsearched),
                "total_cost": outcome.total_cost,
                "completed_priorities": list(outcome.completed_priorities),
                "reference_proved": outcome.reference_proved,
                "budget_exhausted": outcome.budget_exhausted,
            },
        },
    )


def plan_transfer_horizon(
    inputs: RecommendationInputs,
    projection_horizon: ProjectionHorizon,
    held: HeldSquad,
    rules: SeasonRules,
    *,
    optimization: OptimizationConfig | None = None,
    transfer_config: TransferPlanningConfig | None = None,
    chips: ChipAvailability | None = None,
    first_week_overlap: FirstWeekOverlap | None = None,
    first_week_transfer_cap: int | None = None,
    first_week_exclusion: FirstWeekExclusion | None = None,
    linearization_level: int | None = None,
    chip_strategy: bool = False,
    chip_tail_forecast: ChipTailForecast | None = None,
    preferences: DecisionPreferences | None = None,
    transfer_packages: bool = False,
    package_gate: bool = False,
    priority_program: PriorityProgram | None = None,
    priority_reference: PriorityReference | None = None,
    reduce_player_pool: bool = False,
) -> tuple[TransferPlanResult, TransferPlanningConfig]:
    """Plan several gameweeks from the held squad and one projection horizon.

    The first projected week must be the live decision deadline and every provenance
    boundary must name the same season and capture. Prices are frozen at the captured
    values across the horizon: the projection contract deliberately carries no price
    transition model, so accepting changing prices here would make later sale proceeds
    depend on an unversioned forecast.

    A one-week horizon reuses the uncapped operational transfer policy exactly. Longer
    horizons default to at most one transfer per gameweek. Bounded experimental
    football also admits two moves when both use banked free transfers. Plans with
    timed rules or a total hit ceiling use the ordinary game limits so a rule can
    require more than one move in its requested week. The base
    one-transfer cap is the measured rolling
    discipline in ``docs/transfer_discipline_note.md``: the uncapped rolling planner
    churned, while the cap removed the mechanism. Callers may provide another explicit
    policy. Multiweek sale accounting always uses the captured season fee, including
    with an explicit policy; the effective configuration fingerprint is in the result.

    Chips are not offered unless the caller names them in ``chips``. A finite horizon
    values a chip inside the horizon only — its option value after the last week is
    unknown to the planner — so a caller who offers chips takes on stating that limit,
    as the member window path does; the system's own horizon path offers none.

    A chip forced into a week of this horizon without the automatic strategy is a named
    chip: its search starts from the better of the plan without the chip, replayed under
    the chip, and holding the squad (``_plan_named_chip_window``). Every other call plans
    exactly as before.

    ``first_week_overlap`` and ``first_week_transfer_cap`` are handed straight to
    ``optimize_transfer_plan``: an overlap band against a rival's known players in the
    decided week, and a cap on every week after it. They go together — a rival-strategy
    band constrains the decided week, and the later weeks should not be charged for it —
    but each stands alone. Both default to ``None``, which is this function exactly as it
    was for every caller that does not name them.
    """

    net_points_priority = preferences is not None and preferences.net_points_priority
    if priority_program is not None and (not net_points_priority or priority_reference is None):
        raise DataSourceError("Priority preferences require the computed net-points reference.")
    if net_points_priority and chip_strategy:
        raise DataSourceError("Net points comparisons cannot use automatic chips.")
    if chip_tail_forecast is not None and not chip_strategy:
        raise DataSourceError("A dated chip tail requires the automatic chip strategy.")
    if chip_tail_forecast is not None:
        as_of = chip_tail_forecast.as_of
        if (
            not isinstance(as_of, datetime)
            or as_of.tzinfo is None
            or as_of.utcoffset() != UTC.utcoffset(as_of)
            or pd.Timestamp(as_of) > pd.Timestamp(inputs.captured_at_utc)
        ):
            raise DataSourceError(
                "Chip tail evidence must be UTC and known by the decision capture."
            )
        for opportunity in chip_tail_forecast.opportunities:
            deadline = opportunity.deadline
            if (
                not isinstance(deadline, datetime)
                or deadline.tzinfo is None
                or deadline.utcoffset() != UTC.utcoffset(deadline)
                or pd.Timestamp(deadline) <= pd.Timestamp(inputs.deadline.deadline_utc)
            ):
                raise DataSourceError("Chip tail dates must follow the current decision deadline.")
    if not isinstance(projection_horizon, ProjectionHorizon):
        raise DataSourceError("projection_horizon must be a ProjectionHorizon.")
    projection_horizon.assert_fingerprint()
    if not isinstance(held, HeldSquad):
        raise DataSourceError("held must be a HeldSquad.")
    first_gameweek = projection_horizon.target_gameweeks[0]
    for name, expected, actual in (
        ("season", inputs.season, projection_horizon.season),
        ("snapshot", inputs.snapshot_id, projection_horizon.source_snapshot_id),
        ("first gameweek", inputs.deadline.gameweek, first_gameweek),
        ("held season", inputs.season, held.season),
        ("rules season", inputs.season, rules.season),
        ("rules snapshot", inputs.snapshot_id, rules.source_snapshot_id),
    ):
        if expected != actual:
            raise DataSourceError(
                f"Transfer horizon {name} is {actual!r}; this decision requires {expected!r}."
            )
    if held.decided_gameweek != first_gameweek - 1:
        raise DataSourceError(
            f"The held squad was decided for GW{held.decided_gameweek}; this horizon "
            f"starts at GW{first_gameweek}."
        )

    table = projection_horizon.table
    price_counts = table.groupby("player_id", sort=False)["price_tenths"].nunique()
    changing = price_counts.loc[price_counts > 1]
    if not changing.empty:
        examples = sorted(changing.index.tolist(), key=str)[:5]
        raise DataSourceError(
            "The live multi-gameweek path has no versioned price-transition model; "
            f"captured prices must stay fixed across the horizon (players: {examples!r})."
        )

    first = table.loc[table["gameweek"] == first_gameweek]
    current = {
        int(player): int(price)
        for player, price in zip(
            first["player_id"].tolist(), first["price_tenths"].tolist(), strict=True
        )
    }
    departed = sorted(set(held.squad_player_ids) - set(current))
    if departed:
        raise DataSourceError(
            f"Held players {departed[:5]!r} are not on the projection horizon; resolve "
            "the removed players before planning."
        )
    fee = float(rules.transfers.sell_on_fee)
    budget = spending_power(
        bank_tenths=held.bank_tenths,
        sell_prices_tenths={
            player: sell_price_tenths(
                current[player], held.purchase_prices[player], sell_on_fee=fee
            )
            for player in held.squad_player_ids
        },
        stated_squad_sell_value_tenths=held.squad_sell_value_tenths,
    )
    held_sell_prices = dict(budget.sell_prices_tenths)

    planning_table = table.loc[
        :, ["gameweek", "player_id", "name", "team_id", "position", "expected_points"]
    ].copy(deep=True)
    if "appearance_probability" in table:
        planning_table["appearance_probability"] = table["appearance_probability"]
    planning_table["buy_price_tenths"] = table["price_tenths"].astype("int64")
    planning_table["sell_price_tenths"] = [
        held_sell_prices.get(int(player), int(price))
        for player, price in zip(
            table["player_id"].tolist(), table["price_tenths"].tolist(), strict=True
        )
    ]
    scenario = preferences.scenario if preferences is not None else None
    if scenario is not None:
        target = first_gameweek + scenario.week - 1
        player = scenario.player_id
        if target not in projection_horizon.target_gameweeks or player not in current:
            raise DataSourceError("The scenario week and player must be in the captured horizon.")
        rows = planning_table.player_id.eq(player)
        if scenario.kind == "price_increase":
            assert scenario.tenths is not None
            affected = rows & planning_table.gameweek.ge(target)
            planning_table.loc[affected, "buy_price_tenths"] += scenario.tenths
            if player in held_sell_prices:
                # Preserve any conservative reductions made by spending_power. Only the
                # sale uplift from the hypothetical market move is added to the old lot.
                price, purchase = current[player], held.purchase_prices[player]
                uplift = sell_price_tenths(price + scenario.tenths, purchase, sell_on_fee=fee)
                uplift -= sell_price_tenths(price, purchase, sell_on_fee=fee)
                planning_table.loc[affected, "sell_price_tenths"] += uplift
        else:
            unavailable = rows & planning_table.gameweek.eq(target)
            planning_table.loc[unavailable, "expected_points"] = 0.0
            if "appearance_probability" in planning_table:
                planning_table.loc[unavailable, "appearance_probability"] = 0.0

    settings = OptimizationConfig() if optimization is None else optimization
    game_transfer_limits = preferences is not None and preferences.uses_game_transfer_limits
    planning_policy = (
        # The same MEMBER_PLANNING_POLICY the one-week path builds from. Spelling the
        # controls out here instead would price a member's window at one hit cost and
        # their week at another the moment the policy moves. A window carries no
        # carried-transfer value (``member_window_policy``).
        member_window_policy(
            rules,
            gameweek=int(projection_horizon.target_gameweeks[0]),
            transfer_cap=None
            if len(projection_horizon.target_gameweeks) == 1 or game_transfer_limits
            else 1,
            weeks=len(projection_horizon.target_gameweeks),
        )
        if transfer_config is None
        else transfer_config
    )
    if preferences is not None and transfer_config is None and not game_transfer_limits:
        game_limit = rules.transfers.transfers_cap
        frozen_caps = {
            first_gameweek + week.week - 1: len(week.transfers_in)
            for week in preferences.frozen_weeks
            if len(week.transfers_in) > 1
            and week.chip not in ("wildcard", "freehit")
            and (game_limit is None or len(week.transfers_in) <= game_limit)
        }
        if frozen_caps:
            # A prior legal decision may predate our narrower default search policy.
            planning_policy = replace(planning_policy, transfer_caps_by_gameweek=frozen_caps)
    if transfer_packages and len(projection_horizon.target_gameweeks) == 3:
        planning_policy = replace(
            planning_policy, transfer_packages=True, package_gate=package_gate
        )
    if net_points_priority:
        planning_policy = planning_policy.for_net_points()
    if len(projection_horizon.target_gameweeks) > 1:
        # Initial lots retain the captured sell values, including unknown member
        # purchase bases. A subsequent purchase starts a new lot at its actual
        # planned buy price, even though captured market prices stay flat.
        if (
            planning_policy.acquisition_sell_on_fee is not None
            and planning_policy.acquisition_sell_on_fee != fee
        ):
            raise DataSourceError("Planning sale fee differs from captured season rules.")
        planning_policy = replace(planning_policy, acquisition_sell_on_fee=fee)
    state = InitialSquadState(
        held.squad_player_ids,
        bank_tenths=budget.bank_tenths,
        free_transfers=min(held.free_transfers, planning_policy.max_free_transfers),
    )
    if chip_strategy and (
        first_week_overlap is not None
        or first_week_transfer_cap is not None
        or first_week_exclusion is not None
    ):
        raise DataSourceError(
            "Automatic chip strategy currently supports the pure-points path only."
        )
    bounded_football = (
        projection_horizon.model_name == "fixture_football_candidate"
        and not net_points_priority
        and len(projection_horizon.target_gameweeks) in (3, 5)
        and settings.solver_deterministic_time_limit is not None
        and settings.solver_deterministic_time_limit >= 2
        and first_week_overlap is None
        and first_week_transfer_cap is None
        and first_week_exclusion is None
    )
    guarded_football = bounded_football and not chip_strategy
    if bounded_football and transfer_config is None and not game_transfer_limits:
        planning_policy = replace(planning_policy, allow_two_free_transfers=True)
    expected_lineups = (
        guarded_football
        and "appearance_probability" in planning_table
        and settings.solver_deterministic_time_limit is not None
        and settings.solver_deterministic_time_limit >= 5
    )
    information = None
    if (
        guarded_football
        and settings.solver_deterministic_time_limit is not None
        and settings.solver_deterministic_time_limit >= 5
    ):
        information = availability_observations(
            PlanningHorizon(planning_table),
            state,
            inputs.availability,
            model_version=projection_horizon.model_version,
            source_snapshot_id=inputs.snapshot_id,
            captured_at_utc=inputs.captured_at_utc,
            deadline_utc=inputs.deadline.deadline_utc,
        )
    # A forced week outside the horizon pins nothing in it, so it names no chip here.
    named_chips = (
        chips
        if chips is not None
        and any(week in projection_horizon.target_gameweeks for week in chips.forced)
        else None
    )
    planning_horizon = PlanningHorizon(planning_table)
    # The priority, observed, expected, guarded and chip-strategy solvers refuse a
    # terminal constant, so a one-week horizon routed to one of them plans without the
    # carried value; only the plain and named-chip solves carry it.
    if (
        (priority_program is not None and priority_reference is not None)
        or (information is not None and information.nodes)
        or expected_lineups
        or guarded_football
        or chip_strategy
    ):
        planning_policy = replace(planning_policy, banked_transfer_values=())
    plan = (
        _priority_plan(
            planning_horizon,
            state,
            settings,
            planning_policy,
            preferences if preferences is not None else DecisionPreferences(),
            chips,
            priority_program,
            priority_reference,
        )
        if priority_program is not None and priority_reference is not None
        else optimize_observed_window(
            planning_horizon,
            state,
            information.nodes,
            settings,
            planning_policy,
            chips=chips,
            preferences=preferences,
            expected_lineups=expected_lineups,
        )
        if information is not None and information.nodes
        else optimize_expected_window(
            planning_horizon,
            state,
            settings,
            planning_policy,
            chips=chips,
            preferences=preferences,
        )
        if expected_lineups
        else optimize_guarded_window(
            planning_horizon,
            state,
            settings,
            planning_policy,
            chips=chips,
            preferences=preferences,
        )
        if guarded_football
        else optimize_chip_strategy(
            planning_horizon,
            state,
            settings,
            planning_policy,
            chips or ChipAvailability(),
            linearization_level=linearization_level,
            preferences=preferences,
            protect_hold=True,
            expected_lineups=bounded_football and "appearance_probability" in planning_table,
            tail_forecast=chip_tail_forecast,
        )
        if chip_strategy
        else _plan_named_chip_window(
            planning_horizon,
            state,
            settings,
            planning_policy,
            named_chips,
            first_week_overlap=first_week_overlap,
            first_week_transfer_cap=first_week_transfer_cap,
            first_week_exclusion=first_week_exclusion,
            linearization_level=linearization_level,
            preferences=preferences,
        )
        if named_chips is not None
        else optimize_transfer_plan(
            planning_horizon,
            state,
            settings,
            planning_policy,
            chips=chips,
            first_week_overlap=first_week_overlap,
            first_week_transfer_cap=first_week_transfer_cap,
            first_week_exclusion=first_week_exclusion,
            linearization_level=linearization_level,
            preferences=preferences,
            protect_hold=True,
            reduce_player_pool=reduce_player_pool
            and projection_horizon.model_name != "fixture_football_candidate",
        )
    )
    if information is not None:
        plan = replace(
            plan,
            diagnostics={
                **plan.diagnostics,
                "availability_information": {
                    "version": information.contract_version,
                    "reason": information.reason,
                    "source_snapshot_id": information.source_snapshot_id,
                    "captured_at_utc": information.captured_at_utc,
                    "player_id": information.player_id,
                    "probability": information.stated_probability,
                    "gameweek": information.information_gameweek,
                },
            },
        )
    if not plan.has_solution or not plan.weeks:
        used = plan.diagnostics.get("deterministic_time_used")
        relative_gap = plan.diagnostics.get("relative_optimality_gap")
        details: PlanInfeasibility | None = None
        if (
            plan.solver_status is SolverStatus.INFEASIBLE
            and preferences is not None
            and preferences.active
        ):
            details = {"repairs": []}
            if (
                not chip_strategy
                and first_week_overlap is None
                and first_week_transfer_cap is None
                and first_week_exclusion is None
            ):
                # An auxiliary search cannot change the original proved failure.
                with suppress(SolverExecutionError, TransferPlanningError):
                    details = diagnose_infeasible_preferences(
                        planning_horizon,
                        state,
                        settings,
                        planning_policy,
                        chips or ChipAvailability(),
                        preferences,
                    )
        elapsed = plan.diagnostics.get("solve_time_seconds")
        wall_limit = plan.diagnostics.get("wall_time_limit_seconds")
        raise HorizonNoSolutionError(
            f"The transfer planner produced no {len(projection_horizon.target_gameweeks)}-"
            f"week solution; solver status was {plan.solver_status.name}, "
            f"deterministic time used was {used!r}, relative gap was {relative_gap!r}.",
            status=plan.solver_status,
            deterministic_time_used=used,
            relative_optimality_gap=relative_gap,
            wall_time_exhausted=(
                plan.solver_status is SolverStatus.UNKNOWN
                and isinstance(elapsed, (int, float))
                and isinstance(wall_limit, (int, float))
                and 0 < wall_limit <= elapsed
                and plan.diagnostics.get("deterministic_time_budget_exhausted") is False
            ),
            infeasibility=details,
        )
    return plan, planning_policy

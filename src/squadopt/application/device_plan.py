"""What a member's one-week plan needs, published so the member's own device can solve it.

The advice backend runs on one machine. The shared part of every answer, the projection
table for the capture, is produced once; the per-member part is one optimisation over it.
This module publishes exactly the inputs the live path hands its own solver, so that a page
on the member's device can state the same problem and return the same answer:

- ``device_plan_table``: the capture's table in the order the solver sees it, with the
  server's own integer objective coefficients, and the season's rules and the member
  planning policy as numbers. One document per league tree (contract v1).
- ``device_plan_capture_table``: the same table once per capture (contract v2), with no
  league in it, each player's element id and start price beside his code and price, and
  the season's chip windows and per-week transfer cap beside the policy's numbers. Written
  under ``data/device/<capture>/`` so every league of a run shares it. A republish of the
  capture replaces it, so the directory line names it with the sha256 of its bytes.
- ``device_plan_entry``: one member's fifteen, the bank after the spending-power rule, the
  free transfers under the cap, and the sale price of each held player, with each one's
  purchase price where those were rebuilt. One block per entry document, or ``None`` when
  the live path would refuse to plan for that member.
- ``captured_availability``: whom the capture's availability rule reduced, by how much, and
  his points before it, so a page that reads a newer status applies the same rule again.

Nothing here solves anything. The solve on the device restates the one-week model and is
held to the server's answer by a parity test; the numbers published here are the numbers
the server uses, not a description of them.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any, Final

import pandas as pd

from squadopt.application.strategies.catalog import STRATEGY_CATALOG
from squadopt.application.top100_weight import TOP100_WEIGHTS, Top100Counts, weighted_projection
from squadopt.contracts.league_tree import DEVICE_PLAN_FILE
from squadopt.contracts.players import sort_players_by_id
from squadopt.data.capture_inputs import InSeasonProjection
from squadopt.data.errors import DataError, DataSourceError
from squadopt.data.payloads.fpl_live import element_prices, player_codes
from squadopt.live.recommendation import (
    APPEARANCE_RETURN_MODEL_VERSIONS,
    Projection,
    RecommendationInputs,
)
from squadopt.live.rules import SeasonRules
from squadopt.live.transfers import (
    MEMBER_PLANNING_POLICY_ID,
    HeldSquad,
    MemberPlanningInputs,
    member_planning_inputs,
    member_planning_policy,
    member_window_policy,
    modelled_carried_transfer_values,
)
from squadopt.optimization import OptimizationConfig
from squadopt.optimization.coefficients import (
    objective_coefficients,
    round_half_up,
    scale_expected_points,
)
from squadopt.planning import (
    ProjectionHorizon,
    TransferPlanningError,
    TransferPlanningValidationError,
)
from squadopt.prediction.availability import (
    AVAILABILITY_RULE_CONTRACT_VERSION,
    AvailabilityRuleConfig,
    apply_availability,
)
from squadopt.prediction.elite_evidence import ELITE_COHORT_SIZE

DEVICE_PLAN_CONTRACT_VERSION: Final = "league_device_plan_v1"
#: The per-capture table: one document per capture, no league in it.
DEVICE_PLAN_TABLE_CONTRACT_VERSION: Final = "league_device_plan_v2"
DEVICE_PLAN_HORIZON_CONTRACT_VERSION: Final = "league_device_horizon_v1"
# Whether a publication writes the capture's longer windows (``device_plan_horizon``) for a
# device solve. They go in a file of their own beside the table (``device_horizon_path``),
# never into the table, which LIVE pages and the chip calendar download too: only a member
# who asks for a three- or five-week plan on the device reads them. The owner admitted both
# windows on 18 December 2026, phones included, with the service as the fallback.
PUBLISH_DEVICE_HORIZON: Final[bool] = True
DEVICE_PLAN_DOCUMENT: Final = DEVICE_PLAN_FILE
_LOG: Final = logging.getLogger(__name__)


def device_plan_table(
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    *,
    league_id: int,
    optimization: OptimizationConfig | None = None,
    top100: Top100Counts | None = None,
    horizon: Mapping[str, object] | None = None,
    club_weeks: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """The capture's table and rules, as the member path's solver receives them.

    With ``top100``, the week's Top 100 counts: each player's start count and, for every
    weight the menu offers, his weighted points on the objective's integer scale, scaled
    exactly as the server scales them (``weighted_projection`` then
    ``scale_expected_points``), so a device chooses on the same integers the server
    chooses on. The device derives the bench coefficient from the integer by the
    server's own rounding rule and never multiplies a float.

    The players are sorted by id, the order the planner sorts its own table into before
    it solves: the server breaks ties between equal plans by rank in that order, and a
    device that reorders the table would resolve the same tie differently.

    With ``club_weeks``, what each club's coming gameweeks are worth to its players against
    this week (``application.club_weeks``). No plan is chosen on it: the page's chip calendar
    compares weeks with it.

    A sale price is published for the held fifteen only; the planner fills a non-held
    player's with the buy price, which the one-week answer never uses since a player not
    held cannot be sold. No per-week transfer cap applies under the member policy.
    """

    body = _table_body(inputs, projection, rules, optimization=optimization, top100=top100)
    return {
        "contract_version": DEVICE_PLAN_CONTRACT_VERSION,
        "league_id": int(league_id),
        **body,
        **({"club_weeks": dict(club_weeks)} if club_weeks is not None else {}),
        **({"horizon": dict(horizon)} if horizon is not None else {}),
    }


def device_plan_capture_table(
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    *,
    bootstrap: bytes,
    optimization: OptimizationConfig | None = None,
    top100: Top100Counts | None = None,
    horizon: Mapping[str, object] | None = None,
    club_weeks: Mapping[str, object] | None = None,
    availability: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """The capture's table once for every league of the run (contract v2).

    Everything ``device_plan_table`` publishes except the league, so every league of a run
    shares it under ``data/device/<capture>/``. It also depends on the run's inputs (the
    handoff, the Top 100 inputs, the code), so a republish of the capture can replace it.
    Each player also carries ``element_id``, the game's per-season id the entry endpoints
    name him by, and ``start_tenths``, his price at the season's first deadline, both read
    from the capture's bootstrap; a table player the bootstrap does not name is refused.
    ``rules`` also carries ``chips``, the season's chip windows as the rules state them,
    and ``transfers_cap``, the game's cap on transfers in one week (null where it states
    none), beside the policy's cap on banked free transfers.

    With ``availability`` (``captured_availability``), the players the capture's
    availability rule reduced: a page that reads a newer status than the capture's applies
    the same rule to it before it solves.
    """

    body = _table_body(inputs, projection, rules, optimization=optimization, top100=top100)
    codes = player_codes(bootstrap)
    elements = {code: element for element, code in codes.items()}
    prices = element_prices(bootstrap)
    players: list[dict[str, object]] = []
    for row in body["players"]:
        code = int(str(row["id"]))
        element = elements.get(code)
        if element is None:
            raise DataSourceError(
                f"The capture's bootstrap names no element for player code {code}; the table "
                "cannot carry his element id or start price."
            )
        players.append(
            {
                "id": row["id"],
                "element_id": int(element),
                "name": row["name"],
                "short_name": row["short_name"],
                "team": row["team"],
                "position": row["position"],
                "buy_tenths": row["buy_tenths"],
                "start_tenths": int(prices[element].start_tenths),
                **{key: value for key, value in row.items() if key not in _V1_PLAYER_KEYS},
            }
        )
    body_rules = dict(body["rules"])
    body_rules["transfers_cap"] = (
        None if rules.transfers.transfers_cap is None else int(rules.transfers.transfers_cap)
    )
    body_rules["chips"] = [
        {
            "name": window.name,
            "number": window.number,
            "start_event": window.start_event,
            "stop_event": window.stop_event,
            "chip_type": window.chip_type,
        }
        for window in rules.chips
    ]
    return {
        "contract_version": DEVICE_PLAN_TABLE_CONTRACT_VERSION,
        **{key: value for key, value in body.items() if key not in ("rules", "players")},
        "rules": body_rules,
        "players": players,
        **({"club_weeks": dict(club_weeks)} if club_weeks is not None else {}),
        **({"availability": dict(availability)} if availability is not None else {}),
        **({"horizon": dict(horizon)} if horizon is not None else {}),
    }


def captured_availability(
    inputs: RecommendationInputs,
    projection: Projection,
    *,
    handoff: InSeasonProjection | None = None,
) -> dict[str, object]:
    """Whom the capture's availability rule reduced, and the numbers to apply it again.

    The table's expected points are the projection after the availability rule
    (``prediction.availability``): a stated chance of playing scales a player's points, and
    with none his status keeps all of them, half or none. For a handoff whose model returns
    removed appearances (``APPEARANCE_RETURN_MODEL_VERSIONS``) they are also after the return
    (``prediction.appearance_return``): a club's goalkeepers and its outfield players are two
    groups, and within a group the fit players are given, by one shared step of their
    appearance chances, what its flagged players lost. A page that reads a newer status
    applies both steps again to each group the newer status changes, and to do that it needs
    every player's numbers from before them: a player the capture ruled out carries 0, which
    no multiplier raises again, and a club mate the return lifted carries a lift that is no
    longer his once the flagged player is fit.

    - ``players``: the multiplier of each player the rule reduced; a player not listed kept
      all his points.
    - ``stated``: with a handoff, every player's points and appearance chance as the producer
      stated them, the chance null where it modelled none.
    - ``stated_next_match``: with a handoff that values a club with no match this week at its
      next match, the same pair for each such player's next-match points; absent otherwise.
    - ``appearance_return``: whether the table's points include the return, exactly when the
      live path applied it.

    Without a handoff (the opening week) there is no ``stated``: a page scales a reduced
    player's points by the ratio of the two multipliers and cannot raise a ruled-out one. The
    rule is the default configuration's, the one the publication's projection applies.
    """

    table = projection.table
    codes = [int(str(player)) for player in table["player_id"].tolist()]
    settings = AvailabilityRuleConfig()
    ones = pd.DataFrame({"player_id": pd.Series(codes, dtype="int64"), "expected_points": 1.0})
    shares = apply_availability(ones, inputs.availability, config=settings).multiplier
    players = {
        str(code): float(share)
        for code, share in zip(codes, shares.tolist(), strict=True)
        if float(share) < 1.0
    }
    returned = (
        handoff is not None
        and handoff.model_version in APPEARANCE_RETURN_MODEL_VERSIONS
        and handoff.appearance_probability is not None
    )
    block: dict[str, object] = {
        "contract_version": AVAILABILITY_RULE_CONTRACT_VERSION,
        "gameweek": int(inputs.deadline.gameweek),
        "multiplier_floor": float(settings.doubtful_multiplier_floor),
        "appearance_return": returned,
        "players": players,
    }
    if handoff is not None:
        chances = handoff.appearance_probability
        block["stated"] = {
            str(code): [
                float(handoff.expected_points[code]),
                None if chances is None or code not in chances else float(chances[code]),
            ]
            for code in codes
        }
        # A club with no match this week: its next match as the producer stated it, before
        # the same two steps, so a newer status reaches that number as it reaches this
        # week's. A key of its own, because a page from before it reads `stated` rows as
        # pairs and refuses any other length.
        next_points = handoff.next_match_expected_points
        if next_points is not None:
            next_chances = handoff.next_match_appearance_probability or {}
            block["stated_next_match"] = {
                str(code): [
                    float(next_points[code]),
                    float(next_chances[code]) if code in next_chances else None,
                ]
                for code in codes
                if code in next_points
            }
    return block


def device_plan_horizon(
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    builder: Callable[[tuple[int, ...]], ProjectionHorizon] | None,
    *,
    optimization: OptimizationConfig | None = None,
    top100: Top100Counts | None = None,
) -> dict[str, object] | None:
    """An additive, versioned horizon beside the unchanged one-week document.

    Reuse the server's captured-calendar builder, never extrapolate from the device's
    one-week points. A capture without a valid future calendar retains its one-week
    inputs. The longest complete supported window carries all shorter windows too.

    The weeks are optional, and the weekly publication builds them for every league it
    writes: a calendar, a window policy or a table the builder refuses (any data or
    planning error, or a malformed row) publishes the one-week inputs without them and
    never fails the week's publication, as the service's own window path refuses one plan.

    With ``top100``, every week also states each player's points under each Top 100 weight
    on the integer scale (``top100_scaled``), the week's points by the factor the service's
    weighted window uses (``advice_variants.weighted_horizon``): the same factor in every
    week, so the first week's are the table's own. A device then chooses a longer plan on
    them as the service does; without them the weighted window stays the service's.
    """

    try:
        return _device_plan_horizon(
            inputs, projection, rules, builder, optimization=optimization, top100=top100
        )
    except (DataError, TransferPlanningError, KeyError, ValueError) as error:
        _log_unavailable_horizon(f"it could not be built ({type(error).__name__}: {error})")
        return None


def _device_plan_horizon(
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    builder: Callable[[tuple[int, ...]], ProjectionHorizon] | None,
    *,
    optimization: OptimizationConfig | None,
    top100: Top100Counts | None = None,
) -> dict[str, object] | None:
    if builder is None:
        return None
    first = int(inputs.deadline.gameweek)
    windows = [
        length
        for length in (3, 5)
        if set(range(first, first + length)).issubset(inputs.published_gameweeks)
    ]
    if not windows:
        return None
    try:
        horizon = builder(tuple(range(first, first + windows[-1])))
        horizon.assert_fingerprint()
    except (DataSourceError, TransferPlanningValidationError):
        # A missing/invalid future calendar must not take away the published H1 plan.
        _log_unavailable_horizon("the captured calendar or projection is invalid")
        return None
    if horizon.season != inputs.season or horizon.source_snapshot_id != inputs.snapshot_id:
        _log_unavailable_horizon("the projection belongs to another season or capture")
        return None
    settings = OptimizationConfig() if optimization is None else optimization
    policy = member_window_policy(rules, gameweek=first, transfer_cap=1, weeks=windows[-1])
    initial = sort_players_by_id(projection.table)
    weeks: list[dict[str, object]] = []
    for offset, gameweek in enumerate(horizon.target_gameweeks):
        table = sort_players_by_id(horizon.table.loc[horizon.table.gameweek.eq(gameweek)])
        if table.player_id.tolist() != initial.player_id.tolist():
            _log_unavailable_horizon("the projection has a different player universe")
            return None
        for field in ("name", "team_id", "position", "price_tenths"):
            if table[field].tolist() != initial[field].tolist():
                _log_unavailable_horizon(f"the projection changes captured {field}")
                return None
        if offset == 0 and table.expected_points.tolist() != initial.expected_points.tolist():
            _log_unavailable_horizon("the projection changes the one-week points")
            return None
        coefficients = objective_coefficients(table.expected_points.tolist(), settings)
        weighted = _weighted_week(table, top100, settings)
        weeks.append(
            {
                "gameweek": gameweek,
                "discount_weight": round_half_up(
                    Decimal(str(policy.horizon_discount_factor)) ** offset
                    * policy.objective_weight_scale
                ),
                "players": [
                    {
                        "id": int(str(row.player_id)),
                        "buy_tenths": int(str(row.price_tenths)),
                        "expected_points": float(str(row.expected_points)),
                        "coefficients": list(coefficients[index]),
                        **(
                            {"appearance_probability": float(str(row.appearance_probability))}
                            if hasattr(row, "appearance_probability")
                            else {}
                        ),
                        **({} if weighted is None else {"top100_scaled": weighted[index]}),
                    }
                    for index, row in enumerate(table.itertuples(index=False))
                ],
            }
        )
    return {
        "contract_version": DEVICE_PLAN_HORIZON_CONTRACT_VERSION,
        "windows": windows,
        "projection_horizon_fingerprint": horizon.horizon_fingerprint,
        "post_processing_contract_version": horizon.post_processing_contract_version,
        "rules": {
            "max_transfers_per_gameweek": policy.max_transfers_per_gameweek,
            "free_transfer_accrual": policy.free_transfer_accrual,
            "bench_weight": settings.bench_weight,
            "objective_weight_scale": policy.objective_weight_scale,
            "horizon_discount_factor": policy.horizon_discount_factor,
            "banked_transfer_value_scaled": scale_expected_points(
                policy.banked_transfer_value_points, settings.expected_points_scale
            ),
            "acquisition_sell_on_fee": float(rules.transfers.sell_on_fee),
        },
        "weeks": weeks,
    }


def _weighted_week(
    table: pd.DataFrame,
    top100: Top100Counts | None,
    settings: OptimizationConfig,
) -> list[dict[str, int]] | None:
    """One week's points under every offered weight, scaled, in the table's row order."""

    if top100 is None:
        return None
    rows: list[dict[str, int]] = [{} for _ in range(len(table))]
    for weight in TOP100_WEIGHTS:
        if weight == 0:
            continue
        points = weighted_projection(Projection(table, (), {}), top100.counts, weight).table[
            "expected_points"
        ]
        for row, value in zip(rows, points.tolist(), strict=True):
            row[str(weight)] = scale_expected_points(value, settings.expected_points_scale)
    return rows


def _weeks_carry_weights(horizon: Mapping[str, object] | None) -> bool:
    weeks = None if horizon is None else horizon.get("weeks")
    if not isinstance(weeks, list) or not weeks:
        return False
    return all(
        isinstance(week, Mapping)
        and isinstance(week.get("players"), list)
        and all("top100_scaled" in player for player in week["players"])
        for week in weeks
    )


def _log_unavailable_horizon(reason: str) -> None:
    _LOG.warning("Skipping device horizon: %s. The one-week inputs are unchanged.", reason)


_V1_PLAYER_KEYS: Final = ("id", "name", "short_name", "team", "position", "buy_tenths")


def _table_body(
    inputs: RecommendationInputs,
    projection: Projection,
    rules: SeasonRules,
    *,
    optimization: OptimizationConfig | None,
    top100: Top100Counts | None,
) -> dict[str, Any]:
    """The fields the two table contracts share: the deadline, the policy, the rules and
    the players in solver order."""

    settings = OptimizationConfig() if optimization is None else optimization
    table = sort_players_by_id(
        projection.table.loc[
            :, ["player_id", "name", "team_id", "position", "price_tenths", "expected_points"]
        ]
    )
    coefficients = objective_coefficients(table["expected_points"].tolist(), settings)
    # A club with no match this week: what one match of its next gameweek is worth to each
    # of its players, decided as this week's points are. The chip calendar reads a later
    # week of such a club from it; no plan of this week is chosen on it.
    next_match = projection.next_match_expected_points or {}
    policy = member_planning_policy(rules, int(inputs.deadline.gameweek))
    modelled = modelled_carried_transfer_values(
        int(inputs.deadline.gameweek), policy.max_free_transfers
    )
    weights = tuple(weight for weight in TOP100_WEIGHTS if weight != 0)
    weighted_scaled: dict[int, dict[str, int]] = {}
    if top100 is not None:
        for weight in weights:
            weighted = sort_players_by_id(
                weighted_projection(projection, top100.counts, weight).table
            )
            for player, points in zip(
                weighted["player_id"].tolist(), weighted["expected_points"].tolist(), strict=True
            ):
                weighted_scaled.setdefault(int(str(player)), {})[str(weight)] = (
                    scale_expected_points(points, settings.expected_points_scale)
                )
    return {
        "season": str(inputs.season),
        "gameweek": int(inputs.deadline.gameweek),
        "source_snapshot_id": str(inputs.snapshot_id),
        "policy_id": MEMBER_PLANNING_POLICY_ID,
        "rules": {
            "squad_size": settings.squad_size,
            "starting_size": settings.starting_size,
            "squad_position_limits": dict(settings.squad_position_limits),
            "starting_position_min": dict(settings.starting_position_min),
            "starting_position_max": dict(settings.starting_position_max),
            "max_players_per_team": settings.max_players_per_team,
            "max_free_transfers": policy.max_free_transfers,
            # The planner's caution margin per paid transfer, scaled as the planner scales
            # it, so the device's objective and the server's are one integer.
            "hit_cost_scaled": scale_expected_points(
                policy.transfer_hit_cost_points, settings.expected_points_scale
            ),
            # What the game charges per paid transfer, the number the page shows, and
            # the same on the objective scale: the rival price tag's anchor is solved at
            # the charge, not at the margin.
            "hit_points_charged": float(policy.hit_points_charged),
            "hit_charged_scaled": scale_expected_points(
                policy.hit_points_charged, settings.expected_points_scale
            ),
            "expected_points_scale": settings.expected_points_scale,
            # What the k-th free transfer carried into next week is worth on the objective
            # scale, k = 1..cap, for this week's decision: the one-week plan adds the first
            # n of them when the week leaves n transfers in the bank.
            "banked_values_scaled": [
                scale_expected_points(value, settings.expected_points_scale)
                for value in policy.carried_transfer_values
            ],
            # The same list as the Bellman model values this week's decision, one value
            # for each transfer the cap allows as above. No server plan is priced on it: a
            # member may choose it on their own device in place of the policy's values.
            "banked_values_model_scaled": [
                scale_expected_points(value, settings.expected_points_scale)
                for value in (
                    *modelled,
                    *(0.0,) * (policy.max_free_transfers - len(modelled)),
                )
            ],
            # Each rival strategy's overlap band on the decided week, from the catalogue:
            # a floor is relaxed downward and a ceiling upward until the free transfers
            # reach it (``advice._solve_within_free_transfers``).
            "strategies": {
                slug: {
                    "overlap_floor": strategy.constraints.overlap_floor,
                    "overlap_ceiling": strategy.constraints.overlap_ceiling,
                }
                for slug, strategy in sorted(STRATEGY_CATALOG.items())
                if strategy.constraints.overlap_floor is not None
                or strategy.constraints.overlap_ceiling is not None
            },
            # The Top 100 influence's inputs, where the week has them: the weights the
            # menu offers, the cohort the counts are out of, and where the counts came from.
            **(
                {}
                if top100 is None
                else {
                    "top100": {
                        "weights": list(weights),
                        "cohort_size": ELITE_COHORT_SIZE,
                        **top100.source_record(),
                    }
                }
            ),
        },
        "players": [
            {
                "id": int(str(row.player_id)),
                "name": str(row.name),
                "short_name": str(row.name).rsplit(" ", 1)[-1],
                "team": str(row.team_id),
                "position": str(row.position),
                "buy_tenths": int(str(row.price_tenths)),
                "expected_points": float(str(row.expected_points)),
                # (squad, starter, captain): the server's exact integer coefficients.
                "coefficients": list(coefficients[index]),
                **(
                    {"next_match_expected_points": float(next_match[int(str(row.player_id))])}
                    if int(str(row.player_id)) in next_match
                    else {}
                ),
                **(
                    {}
                    if top100 is None
                    else {
                        "top100_count": int(top100.counts.get(int(str(row.player_id)), 0)),
                        "top100_scaled": weighted_scaled.get(int(str(row.player_id)), {}),
                    }
                ),
            }
            for index, row in enumerate(table.itertuples(index=False))
        ],
    }


def device_plan_entry(
    inputs: RecommendationInputs,
    projection: Projection,
    held: HeldSquad,
    rules: SeasonRules,
    *,
    top100: Top100Counts | None = None,
    horizon: Mapping[str, object] | None = None,
) -> dict[str, object] | None:
    """One member's side of the problem, or ``None`` where the live path would not plan.

    The bank and the sale prices are the ones the solver uses: for a member whose purchase
    prices were rebuilt, the raw bank and the rule's sale prices; otherwise the spending
    power the live path computes from the stated squad sale value. A held squad
    the live path refuses (a departed player, a squad from another week) publishes no
    block rather than a block the device would solve differently.
    """

    try:
        prepared: MemberPlanningInputs = member_planning_inputs(inputs, projection, held, rules)
    except DataSourceError:
        return None
    sell: Mapping[int, int] = prepared.sell_prices_tenths
    # The purchase prices are exact only where they were rebuilt: then no squad sale value
    # caps the sale (``HeldSquad.squad_sell_value_tenths``), and a page can apply the game's
    # selling rule to a newer price. Otherwise they are current prices and are not published.
    rebuilt = held.squad_sell_value_tenths is None
    weights = [weight for weight in TOP100_WEIGHTS if weight != 0]
    windows = None if horizon is None else horizon.get("windows")
    # Whether the weeks state the points under each weight, so a page can offer a weight
    # over a longer window before it reads them.
    weighted_weeks = top100 is not None and _weeks_carry_weights(horizon)
    return {
        # The weights the shared document carries this week, so a page can offer them
        # before it reads the document; none where the week has no counts.
        **({} if top100 is None else {"top100_weights": weights}),
        **(
            {
                "horizon": {
                    "windows": [window for window in (3, 5) if window in windows],
                    **({"top100": True} if weighted_weeks else {}),
                }
            }
            if isinstance(windows, (list, tuple))
            else {}
        ),
        "held": [int(player) for player in held.squad_player_ids],
        "bank_tenths": int(prepared.bank_tenths),
        "free_transfers": int(prepared.free_transfers),
        "sell_tenths": {
            str(int(player)): int(sell[int(player)]) for player in held.squad_player_ids
        },
        **(
            {
                "purchase_tenths": {
                    str(int(player)): int(held.purchase_prices[int(player)])
                    for player in held.squad_player_ids
                }
            }
            if rebuilt
            else {}
        ),
    }

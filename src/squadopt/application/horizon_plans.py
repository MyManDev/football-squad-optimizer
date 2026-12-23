"""Transport-neutral application command for deterministic transfer horizons.

The live and planning packages calculate a multi-gameweek plan.  This module owns the
application boundary around that calculation: resolve immutable inputs, enforce the
publishability rule, and create one replay-safe operational artifact.  CLI, worker, and
API adapters can therefore call the same operation without reimplementing it.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import pandas as pd

from squadopt.data.capture import CapturedSnapshot, CaptureReader
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import FPL_LIVE_SOURCE
from squadopt.live import (
    CONTROL_MODEL_NAME,
    IN_SEASON_CONTROL_MODEL_VERSIONS,
    HeldSquad,
    build_projection_horizon,
    held_squad_from_ledger,
    infer_season,
    plan_transfer_horizon,
    read_inputs,
    read_projection_handoff,
    read_season_rules,
)
from squadopt.optimization import OptimizationConfig, SolverStatus
from squadopt.planning import ProjectionHorizon, TransferPlanningConfig, TransferPlanResult

HORIZON_PLAN_ARTIFACT_CONTRACT_VERSION: Final = "live_transfer_horizon_v2"
SUPPORTED_HORIZON_LENGTHS: Final = frozenset({1, 3, 5})
_RUNTIME_DIAGNOSTICS: Final = frozenset(
    {
        "solve_time_seconds",
        "primary_deterministic_time",
        "deterministic_time_used",
        "tiebreak_deterministic_time",
        "tiebreak_deterministic_time_limit",
        "native_verification_deterministic_time",
    }
)


@dataclass(frozen=True, slots=True)
class HorizonPlanRequest:
    """Inputs needed to plan from the squad held before an in-season deadline."""

    snapshot_root: Path
    ledger_root: Path
    artifact_root: Path
    in_season_projection: Path
    snapshot_id: str | None = None
    season: str | None = None
    from_gameweek: int | None = None
    gameweeks: int = 3
    solver_deterministic_time_limit: float | None = None
    solver_wall_ceiling_seconds: float = 300.0
    allow_feasible_shadow: bool = False
    output_path: Path | None = None

    def __post_init__(self) -> None:
        for name in ("snapshot_root", "ledger_root", "artifact_root", "in_season_projection"):
            object.__setattr__(self, name, Path(getattr(self, name)))
        if self.output_path is not None:
            object.__setattr__(self, "output_path", Path(self.output_path))
        if (
            isinstance(self.gameweeks, bool)
            or not isinstance(self.gameweeks, int)
            or self.gameweeks not in SUPPORTED_HORIZON_LENGTHS
        ):
            raise DataError("gameweeks must be one of 1, 3, or 5.")
        if self.from_gameweek is not None and (
            isinstance(self.from_gameweek, bool)
            or not isinstance(self.from_gameweek, int)
            or self.from_gameweek < 2
        ):
            raise DataError("from_gameweek must be an integer of 2 or greater.")
        for name in ("solver_deterministic_time_limit", "solver_wall_ceiling_seconds"):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int | float) or value <= 0
            ):
                raise DataError(f"{name} must be a positive number when supplied.")
        if not isinstance(self.allow_feasible_shadow, bool):
            raise DataError("allow_feasible_shadow must be a boolean.")


@dataclass(frozen=True, slots=True)
class HorizonPlanResult:
    """A structured multi-gameweek result and its immutable artifact location."""

    season: str
    first_gameweek: int
    last_gameweek: int
    snapshot_id: str
    solver_status: SolverStatus
    publication_status: str
    artifact_path: Path
    artifact_fingerprint: str
    created: bool
    plan: TransferPlanResult
    document: Mapping[str, object]

    def __post_init__(self) -> None:
        object.__setattr__(self, "artifact_path", Path(self.artifact_path))
        object.__setattr__(self, "document", MappingProxyType(dict(self.document)))


def _resolve_snapshot(
    root: Path, requested: str | None, *, capture_reader: CaptureReader
) -> tuple[str, CapturedSnapshot]:
    """The capture a horizon plan projects from, named or chosen.

    Several collectors share this root and an identifier begins with its source, so a
    lexical listing orders by collector before capture time. A multi-week plan needs the
    prices, availability and deadline calendar that only a live capture carries, so the
    automatic pick says which source it means; a capture named outright is still checked
    against everything held.
    """

    if requested is not None:
        identifiers = capture_reader.list_snapshot_ids(root)
        if requested not in identifiers:
            raise DataError(
                f"No snapshot {requested!r} under {root}. Held: "
                f"{identifiers[-3:] if identifiers else 'none'}."
            )
        snapshot_id = requested
    else:
        live = capture_reader.list_snapshot_ids(root, source=FPL_LIVE_SOURCE)
        if not live:
            raise DataError(f"No {FPL_LIVE_SOURCE} snapshots under {root}.")
        snapshot_id = live[-1]
    return snapshot_id, capture_reader.read_snapshot(root, snapshot_id)


def _player_rows(frame: pd.DataFrame) -> list[dict[str, object]]:
    return [
        {
            "player_id": int(str(row.player_id)),
            "name": str(row.name),
            "team_id": str(row.team_id),
            "position": str(row.position),
            "price_tenths": int(str(row.price_tenths)),
            "expected_points": float(str(row.expected_points)),
        }
        for row in frame.itertuples(index=False)
    ]


def horizon_plan_document(
    horizon: ProjectionHorizon,
    plan: TransferPlanResult,
    transfer_config: TransferPlanningConfig,
    *,
    projection_handoff_fingerprint: str,
    initial_state_fingerprint: str,
) -> dict[str, object]:
    """Serialize a planner result as a deterministic operational artifact."""

    if not isinstance(horizon, ProjectionHorizon):
        raise TypeError("horizon must be a ProjectionHorizon.")
    if not isinstance(plan, TransferPlanResult):
        raise TypeError("plan must be a TransferPlanResult.")
    if not isinstance(transfer_config, TransferPlanningConfig):
        raise TypeError("transfer_config must be a TransferPlanningConfig.")
    for name, value in (
        ("projection_handoff_fingerprint", projection_handoff_fingerprint),
        ("initial_state_fingerprint", initial_state_fingerprint),
    ):
        if not isinstance(value, str) or not value.strip():
            raise TypeError(f"{name} must be non-empty text.")
    horizon_length = len(horizon.target_gameweeks)
    solver_proof_status = "proven" if plan.solver_status is SolverStatus.OPTIMAL else "unproven"
    decision_role = (
        "live_control"
        if horizon_length == 1 and plan.solver_status is SolverStatus.OPTIMAL
        else "research_shadow"
    )
    diagnostics = {
        key: value for key, value in plan.diagnostics.items() if key not in _RUNTIME_DIAGNOSTICS
    }
    # Native work counters can differ in the final floating-point bit even when
    # the solution and proof are identical. Keep them on the raw plan for runtime
    # checks, like the primary/tiebreak counters above, not in replay identity.
    hold = diagnostics.get("hold_protection")
    if isinstance(hold, Mapping):
        diagnostics["hold_protection"] = {
            key: value for key, value in hold.items() if key != "deterministic_time"
        }
    document: dict[str, object] = {
        "artifact_type": "live_transfer_horizon",
        "contract_version": HORIZON_PLAN_ARTIFACT_CONTRACT_VERSION,
        "season": horizon.season,
        "source_snapshot_id": horizon.source_snapshot_id,
        "projection_horizon_contract_version": horizon.contract_version,
        "projection_horizon_fingerprint": horizon.horizon_fingerprint,
        "projection_handoff_fingerprint": projection_handoff_fingerprint,
        "initial_state_fingerprint": initial_state_fingerprint,
        "model_name": horizon.model_name,
        "model_version": horizon.model_version,
        "feature_contract_version": horizon.feature_contract_version,
        "post_processing_contract_version": horizon.post_processing_contract_version,
        "target_gameweeks": list(horizon.target_gameweeks),
        "transfer_planning_contract_version": plan.contract_version,
        "transfer_configuration_fingerprint": transfer_config.configuration_fingerprint,
        "transfer_policy": {
            "max_transfers_per_gameweek": transfer_config.max_transfers_per_gameweek,
            # The objective's price of a paid transfer, then the game's charge. The
            # week rows below and ``total_transfer_hit_points`` count at the charge.
            "transfer_hit_cost_points": transfer_config.transfer_hit_cost_points,
            "hit_points_charged": transfer_config.hit_points_charged,
            "banked_transfer_value_points": transfer_config.banked_transfer_value_points,
            **(
                {"banked_transfer_values": list(transfer_config.banked_transfer_values)}
                if transfer_config.banked_transfer_values
                else {}
            ),
        },
        "solver_status": plan.solver_status.name,
        "decision_role": decision_role,
        "solver_proof_status": solver_proof_status,
        "publication_status": (
            "decision_eligible" if decision_role == "live_control" else "shadow_only"
        ),
        "objective_value": plan.objective_value,
        "total_projected_score": plan.total_projected_score,
        "total_projected_bench_points": plan.total_projected_bench_points,
        "total_transfer_hit_points": plan.total_transfer_hit_points,
        "diagnostics": diagnostics,
        "weeks": [
            {
                "gameweek": week.gameweek,
                "squad": _player_rows(week.selected_squad),
                "starting_xi": _player_rows(week.starting_xi),
                "bench": _player_rows(week.bench),
                "captain_player_id": int(week.captain["player_id"]),
                "transfers_in": _player_rows(week.transfers_in),
                "transfers_out": _player_rows(week.transfers_out),
                "transfer_count": week.transfer_count,
                "paid_transfer_count": week.paid_transfer_count,
                "transfer_hit_points": week.transfer_hit_points,
                "bank_before_tenths": week.bank_before_tenths,
                "bank_after_tenths": week.bank_after_tenths,
                "free_transfers_before": week.free_transfers_before,
                "free_transfers_for_next_gameweek": week.free_transfers_for_next_gameweek,
                "projected_score": week.projected_score,
                "projected_bench_points": week.projected_bench_points,
            }
            for week in plan.weeks
        ],
        "stated_limits": [
            "Player projections and availability are frozen at the first decision snapshot.",
            "Only the captured fixture calendar varies across later gameweeks.",
            "Prices are held fixed; no price-transition model is applied.",
            "This artifact contains deterministic expected-point outputs only.",
        ],
    }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    document["artifact_fingerprint"] = hashlib.sha256(encoded).hexdigest()
    return document


def write_horizon_plan(path: Path, document: Mapping[str, object]) -> bool:
    """Atomically create an immutable artifact, accepting an identical replay."""

    destination = Path(path)
    serialized = json.dumps(dict(document), indent=2, sort_keys=True) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary_path, destination)
        except FileExistsError:
            if destination.read_text(encoding="utf-8") != serialized:
                raise DataError(
                    f"Refusing to overwrite {destination}: an artifact with different "
                    "content already exists at this immutable path."
                ) from None
            return False
        return True
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _initial_state_fingerprint(held: HeldSquad) -> str:
    payload = {
        "season": held.season,
        "decided_gameweek": held.decided_gameweek,
        "squad_player_ids": list(held.squad_player_ids),
        "purchase_prices": {
            str(player): int(price) for player, price in sorted(held.purchase_prices.items())
        },
        "bank_tenths": held.bank_tenths,
        "free_transfers": held.free_transfers,
        "chips_used": {str(name): list(weeks) for name, weeks in sorted(held.chips_used.items())},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def plan_horizon(
    request: HorizonPlanRequest, *, capture_reader: CaptureReader
) -> HorizonPlanResult:
    """Plan, validate, and immutably record one deterministic transfer horizon."""

    snapshot_id, snapshot = _resolve_snapshot(
        request.snapshot_root, request.snapshot_id, capture_reader=capture_reader
    )
    season = request.season or infer_season(snapshot)
    handoff = read_projection_handoff(request.in_season_projection)
    if handoff.model_name != CONTROL_MODEL_NAME:
        raise DataError(
            f"Projection handoff model {handoff.model_name!r} is not the operational "
            f"control {CONTROL_MODEL_NAME!r}."
        )
    if handoff.model_version not in IN_SEASON_CONTROL_MODEL_VERSIONS:
        raise DataError(
            f"Projection handoff model version {handoff.model_version!r} is not a promoted "
            "in-season control."
        )
    first = request.from_gameweek or handoff.gameweek
    targets = tuple(range(first, first + request.gameweeks))
    inputs = read_inputs(snapshot, season=season, gameweek=first)
    horizon = build_projection_horizon(
        snapshot,
        targets,
        season=season,
        in_season=handoff,
    )
    held = held_squad_from_ledger(
        request.ledger_root,
        season,
        before_gameweek=first,
        budget_tenths=OptimizationConfig().budget_tenths,
    )
    rules = read_season_rules(snapshot, season=season)
    deterministic_limit = request.solver_deterministic_time_limit or 20.0 * request.gameweeks
    optimization = OptimizationConfig(
        solver_time_limit_seconds=request.solver_wall_ceiling_seconds,
        solver_deterministic_time_limit=deterministic_limit,
    )
    plan, transfer_config = plan_transfer_horizon(
        inputs,
        horizon,
        held,
        rules,
        optimization=optimization,
    )
    if plan.solver_status not in {SolverStatus.OPTIMAL, SolverStatus.FEASIBLE}:
        raise DataError(
            f"The {request.gameweeks}-week planner returned {plan.solver_status.name}; "
            "there is no complete plan artifact to record."
        )
    if plan.solver_status is SolverStatus.FEASIBLE and not request.allow_feasible_shadow:
        used = plan.diagnostics.get("deterministic_time_used")
        gap = plan.diagnostics.get("relative_optimality_gap")
        raise DataError(
            f"The {request.gameweeks}-week plan is {plan.solver_status.name}, not proven "
            f"optimal (deterministic time {used!r}, relative gap {gap!r}). It may only "
            "be written explicitly with allow_feasible_shadow=True."
        )
    document = horizon_plan_document(
        horizon,
        plan,
        transfer_config,
        projection_handoff_fingerprint=handoff.fingerprint,
        initial_state_fingerprint=_initial_state_fingerprint(held),
    )
    fingerprint = str(document["artifact_fingerprint"])
    destination = request.output_path or (
        request.artifact_root
        / season
        / f"gw{first:02d}"
        / f"h{request.gameweeks}"
        / f"transfer_horizon_{fingerprint[:16]}.json"
    )
    created = write_horizon_plan(destination, document)
    return HorizonPlanResult(
        season=season,
        first_gameweek=first,
        last_gameweek=targets[-1],
        snapshot_id=snapshot_id,
        solver_status=plan.solver_status,
        publication_status=str(document["publication_status"]),
        artifact_path=destination,
        artifact_fingerprint=fingerprint,
        created=created,
        plan=plan,
        document=document,
    )

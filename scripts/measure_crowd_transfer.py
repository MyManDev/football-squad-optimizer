"""Measure what the crowd's choices before a deadline add to an exact squad planner.

The protocol is ``docs/research/crowd_transfer_prereg.md``. Three modes:

``dry-run``
    Builds every decision of 2026-27 GW7 to GW14, and with ``--archive-root`` of the
    development folds, from decision-time inputs, and reports how often the forecast
    columns choose different players and the spread their points difference would have if
    the crowd added nothing. It never calls the scorer and never reads the outcome of a
    week it decides; earlier weeks' outcomes enter only as calibration rows.
``development``
    The exploratory reading on the 147 development folds, with the two reference planners.
``prospective``
    The registered reading, once, after GW38 is settled and checked in the public record.
    Before the first solve it checks the tree, the pinned digests, every stored file the
    public record names and the weeks the dry run bound. Its record names the commit, the
    digests of the files that loaded and, read from git, every change since the first
    amendment to a repository module the runner imports.
``verify``
    Recomputes every summary of a dry-run or development record from the rows it stores,
    without a solve, and exits 1 if any stated value differs from its recomputation.

A 2026-27 week is bound as the forecast-level study binds it: the decision capture the
public forecast record names, the handoff issued for that capture whose forecast reproduces
every published value, and, for a week served before the repair, the registered version
rebuilt from that handoff and that capture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from statistics import fmean
from typing import Any, Final

import numpy as np
import pandas as pd
from scripts._forecast_level_forward_inputs import week_outcomes
from scripts._provenance import DEFAULT_ARCHIVE_ROOT, REPOSITORY_ROOT, _git_revision, write_json

from squadopt.application.defcon_component import served_handoff
from squadopt.application.forecast_record import FORECAST_POINTS_SCALE
from squadopt.data._long_paths import addressable
from squadopt.data.atomic import write_bytes_once, write_document_once
from squadopt.data.errors import DataSourceError, SnapshotIntegrityError
from squadopt.data.snapshots import CapturedSnapshot, read_snapshot
from squadopt.data.sources.fpl_live import BOOTSTRAP_PAYLOAD
from squadopt.data.timestamps import as_instant
from squadopt.experiments.crowd_transfer import (
    BASE,
    CALIBRATED,
    CONTRACT_VERSION,
    CROWD_CALIBRATED,
    CROWD_TERMS,
    DELTA_POINTS,
    DEVELOPMENT_BURN_IN_FOLDS,
    FIRST_SCORED_GAMEWEEK,
    FIRST_TRAINING_GAMEWEEK,
    FORECAST_ARMS,
    LADDER_WALL_CAP_SECONDS,
    LAST_SCORED_GAMEWEEK,
    MIN_SCORED_WEEKS,
    POSITIONS,
    PRIMARY_CONTRAST,
    PROSPECTIVE_SEASON,
    PROTOCOL,
    REFERENCE_PLANNERS,
    SAME_WEEK_TEMPLATE,
    SECONDARY_CONTRASTS,
    SHARE_TIMINGS,
    SOLVER_LADDER,
    SWAP_CELLS,
    SWAP_PARTS,
    SWAP_PLANNERS,
    TEMPLATE,
    CrowdTransferError,
    DecisionWeek,
    DevelopmentWeeks,
    WeekDecisions,
    decide_week,
    decision_change,
    load_development_weeks,
    null_difference_variance,
    player_variance,
    power_against_delta,
    registered_reading,
    score_swap,
    score_week,
    selection_optimism,
    summarize_contrast,
    swap_parts,
    variance_table,
    walk_forward,
    weeks_for_power,
)
from squadopt.live import handoff_path_for, read_projection_handoff
from squadopt.live.recommendation import (
    InSeasonProjection,
    RecommendationInputs,
    project,
    read_inputs,
)
from squadopt.optimization.coefficients import scale_expected_points
from squadopt.platform.runs.component_handoff import read_phase_c_component_handoff
from squadopt.prediction.component_models import COMPONENT_MODEL_VERSION
from squadopt.prediction.defcon_component import DEFCON_SERVED_VERSIONS

REGISTERED_VERSION = DEFCON_SERVED_VERSIONS[COMPONENT_MODEL_VERSION]
DRY_RUN_LAST_GAMEWEEK = 14
DEFAULT_DATA = REPOSITORY_ROOT / "data"
DEFAULT_HANDOFF_DIR = REPOSITORY_ROOT / ".codex-tmp" / "phase-e-frozen-inputs"
COMPONENT_FILES = (
    "phase_c_component_oof_v1.csv",
    "phase_c_component_oof_v1.roster.csv",
    "phase_c_component_oof_v1.manifest.json",
)
#: The commit of the declaration's first amendment. The reading's record lists every change
#: since it to a repository module the runner imports, directly or not.
AMENDMENT_ONE_COMMIT: Final = "7f2cd84dfb323768fd7595402543f350605a2c44"
#: The files the declaration pins by digest.
PINNED_FILES: Final = (
    "scripts/measure_crowd_transfer.py",
    "src/squadopt/experiments/crowd_transfer.py",
    "constraints.txt",
)
#: The repository's own top-level packages, which must load from tracked files of the
#: runner's tree, as must the module run as ``__main__``, which is this runner's file.
REPOSITORY_PACKAGES: Final = ("scripts", "squadopt")
RUNNER_FILE: Final = "scripts/measure_crowd_transfer.py"
#: The declaration. Its latest table of the code that makes the reading gives the digests
#: the pinned files must have.
DECLARATION: Final = REPOSITORY_ROOT / "docs" / "research" / "crowd_transfer_prereg.md"
#: The dry run's record as first pushed, and its SHA-256 with LF line endings.
DRY_RUN_RECORD: Final = REPOSITORY_ROOT / "docs" / "research" / "crowd_transfer_dry_run.json"
DRY_RUN_RECORD_SHA256: Final = "75604d107ad6c4c7f2e04d4726775c23be9f2b4e50c284ac1c9661024bc72480"
#: What a week's binding gives that the dry run fixed for each week it bound.
BOUND_FIELDS: Final = ("decision_snapshot_id", "issued_fingerprint", "registered_fingerprint")
#: GW6 only trains in the dry run, so its record holds no row for it. Its binding at the
#: third amendment's commit, which the declaration prints, stands in for one.
GAMEWEEK_SIX_BINDING: Final = {
    "decision_snapshot_id": "fpl-live-20261010T035732Z-c77d032165af",
    "issued_fingerprint": "7371ed36dcaf977bb5eceb07da98b3263105bd98916a84e2e209bf8c5989e1eb",
    "registered_fingerprint": "1ea466ff4c428f3946bee5a17ef971d29f3f2f603c85a0d7c731ec35462795fb",
}


class VoidWeek(Exception):
    """A week the registered reading cannot use. It neither trains nor scores, and the
    record and the report list it with the reason; the declaration's amendments list every
    failure that voids a week and the few that stop the reading instead."""


@dataclass
class Replays:
    """Every replay of a stored handoff against a week's published values.

    For each model version, the weeks a handoff of it was stored for and the weeks one of
    them reproduced every published value; and the weeks no stored handoff reproduced.
    """

    stored: dict[str, set[int]] = field(default_factory=dict)
    reproduced: dict[str, set[int]] = field(default_factory=dict)
    failed: set[int] = field(default_factory=set)

    def note(self, gameweek: int, version: str, reproduces: bool) -> None:
        self.stored.setdefault(version, set()).add(gameweek)
        if reproduces:
            self.reproduced.setdefault(version, set()).add(gameweek)

    def broken_versions(self) -> list[str]:
        """Each version that is the only one stored for a week no stored handoff
        reproduced, and that reproduces no week.

        A failed week that stores handoffs of more than one version is void: the weekly run
        keeps every handoff it builds for a capture, and one it built and did not serve
        reproduces no week by construction. A failed week that stores one version only
        points at the replay code or the data when that version reproduces no week at all,
        and the reading stops instead of voiding it.
        """

        broken: set[str] = set()
        for gameweek in self.failed:
            versions = {version for version, weeks in self.stored.items() if gameweek in weeks}
            if len(versions) == 1:
                (version,) = versions
                if not self.reproduced.get(version):
                    broken.add(version)
        return sorted(broken)

    def as_record(self) -> dict[str, object]:
        return {
            "stored": {version: sorted(weeks) for version, weeks in sorted(self.stored.items())},
            "reproduced": {
                version: sorted(weeks) for version, weeks in sorted(self.reproduced.items())
            },
            "failed": sorted(self.failed),
        }


# --- binding a 2026-27 week -------------------------------------------------------------------


@dataclass(frozen=True)
class PublicRecord:
    weeks: Mapping[int, Mapping[str, Any]]
    players: Sequence[Mapping[str, Any]]
    sha256: str


def read_public_record(path: Path) -> PublicRecord:
    raw = path.read_bytes()
    document = json.loads(raw)
    payload = document["payload"]
    if payload["season"] != PROSPECTIVE_SEASON or payload["points_scale"] != FORECAST_POINTS_SCALE:
        raise SystemExit("Expected the 2026-27 public forecast record at its published scale.")
    weeks = {int(week["gameweek"]): week for week in payload["gameweeks"]}
    return PublicRecord(weeks, payload["players"], hashlib.sha256(raw).hexdigest())


def _published(record: PublicRecord, gameweek: int, field: str) -> dict[int, int]:
    values = record.weeks[gameweek][field]
    return {
        int(player["id"]): int(value)
        for player, value in zip(record.players, values, strict=True)
        if value is not None
    }


def _issued(
    handoff_root: Path,
    inputs: RecommendationInputs,
    published: Mapping[int, int],
    replays: Replays | None = None,
) -> InSeasonProjection:
    """The one handoff issued for the capture whose forecast reproduces every published value.

    Every replay is noted in ``replays`` when one is given, including a week's that is then
    void, so the reading can tell a week's failure from a whole version's.
    """

    gameweek = inputs.deadline.gameweek
    current = handoff_path_for(handoff_root, PROSPECTIVE_SEASON, gameweek)
    archive = handoff_root / "by-capture" / inputs.snapshot_id
    candidates = ([current] if current.exists() else []) + sorted(archive.glob("*.json"))
    matches: dict[str, InSeasonProjection] = {}
    for path in candidates:
        if path.parent == archive and hashlib.sha256(path.read_bytes()).hexdigest() != path.stem:
            raise VoidWeek("an archived handoff fails its content address")
        handoff = read_projection_handoff(path)
        if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
            inputs.snapshot_id,
            PROSPECTIVE_SEASON,
            gameweek,
        ):
            continue
        table = project(inputs, in_season=handoff).table
        replayed = {
            int(code): scale_expected_points(points, FORECAST_POINTS_SCALE)
            for code, points in zip(table["player_id"], table["expected_points"], strict=True)
        }
        if replays is not None:
            replays.note(gameweek, handoff.model_version, replayed == published)
        if replayed == published:
            matches[handoff.fingerprint] = handoff
    if not matches and replays is not None:
        replays.failed.add(gameweek)
    if len(matches) != 1:
        raise VoidWeek(f"{len(matches)} issued handoffs reproduce every published value, not one")
    return next(iter(matches.values()))


def _companion(handoff_root: Path, inputs: RecommendationInputs) -> InSeasonProjection | None:
    """The registered version, or else its base, stored for the same capture beside a handoff
    of another model; None when the run stored neither.

    Each is a function of the capture and the frozen training seasons alone, so a companion
    carries no information the deciding run did not have. More than one handoff of the
    version the week would be bound through is refused rather than chosen between: of the
    registered version when the run stored it, else of its base. One registered handoff
    binds the week however many of its base the run stored.
    """

    gameweek = inputs.deadline.gameweek
    archive = handoff_root / "by-capture" / inputs.snapshot_id
    found: dict[str, dict[str, InSeasonProjection]] = {}
    for path in sorted(archive.glob("*.json")):
        if hashlib.sha256(path.read_bytes()).hexdigest() != path.stem:
            raise VoidWeek("an archived handoff fails its content address")
        handoff = read_projection_handoff(path)
        if (handoff.source_snapshot_id, handoff.season, handoff.gameweek) != (
            inputs.snapshot_id,
            PROSPECTIVE_SEASON,
            gameweek,
        ):
            continue
        if handoff.model_version in (REGISTERED_VERSION, COMPONENT_MODEL_VERSION):
            found.setdefault(handoff.model_version, {})[handoff.fingerprint] = handoff
    for model in (REGISTERED_VERSION, COMPONENT_MODEL_VERSION):
        stored = found.get(model, {})
        if len(stored) > 1:
            raise VoidWeek(f"the capture stores more than one {model} handoff")
        if stored:
            return next(iter(stored.values()))
    return None


def _registered(snapshot: CapturedSnapshot, issued: InSeasonProjection) -> InSeasonProjection:
    """The registered version: the issued handoff itself, or the repair added to its base."""

    if issued.model_version == REGISTERED_VERSION:
        served = issued
    elif issued.model_version == COMPONENT_MODEL_VERSION:
        served = served_handoff(snapshot, issued)
    else:
        raise VoidWeek(f"issued {issued.model_version}")
    status = served.diagnostics.get("defcon_component_status")
    if served.model_version != REGISTERED_VERSION or status != "added":
        raise VoidWeek(f"registered term {status}")
    return served


def crowd_fields(snapshot: CapturedSnapshot) -> pd.DataFrame:
    """Holding share and net transfer share of every player in the capture, by player code."""

    bootstrap = json.loads(snapshot.payloads[BOOTSTRAP_PAYLOAD])
    managers = int(bootstrap["total_players"])
    if managers <= 0:
        raise VoidWeek("the capture states no managers")
    rows = [
        {
            "player_id": int(element["code"]),
            "ownership_share": float(element["selected_by_percent"]) / 100.0,
            "net_transfer_share": (
                int(element["transfers_in_event"]) - int(element["transfers_out_event"])
            )
            / managers,
        }
        for element in bootstrap["elements"]
    ]
    return pd.DataFrame(rows)


def _capture(snapshot_root: Path, snapshot_id: object, role: str) -> CapturedSnapshot:
    """The capture the public record names for one role of a week, or a void week when the
    record names none or the capture is missing or fails its checksums."""

    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise VoidWeek(f"the public record names no {role} capture")
    try:
        return read_snapshot(snapshot_root, snapshot_id)
    except (DataSourceError, SnapshotIntegrityError) as error:
        raise VoidWeek(f"the {role} capture is missing or fails its checksums") from error


def bind_week(
    record: PublicRecord,
    gameweek: int,
    snapshot_root: Path,
    handoff_root: Path,
    replays: Replays | None = None,
) -> DecisionWeek:
    """One 2026-27 decision week from the capture and handoff the public record names."""

    week = record.weeks[gameweek]
    snapshot = _capture(snapshot_root, week.get("forecast_snapshot_id"), "decision")
    inputs = read_inputs(snapshot, season=PROSPECTIVE_SEASON, gameweek=gameweek)
    deadline = as_instant(inputs.deadline.deadline_utc)
    captured = as_instant(snapshot.metadata.captured_at_utc)
    published_at = week.get("forecast_generated_at_utc")
    stated_deadline = week.get("deadline_utc")
    if not isinstance(published_at, str) or not isinstance(stated_deadline, str):
        raise VoidWeek("the public record names no publication time or deadline")
    if deadline != as_instant(stated_deadline):
        raise VoidWeek("the capture's deadline differs from the public record's")
    if captured > as_instant(published_at):
        raise VoidWeek("the capture was taken after the publication")
    if not as_instant(published_at) < deadline:
        raise VoidWeek("the publication is not before the deadline")
    issued = _issued(handoff_root, inputs, _published(record, gameweek, "expected_scaled"), replays)
    source = issued
    if issued.model_version not in (REGISTERED_VERSION, COMPONENT_MODEL_VERSION):
        companion = _companion(handoff_root, inputs)
        if companion is None:
            raise VoidWeek(f"issued {issued.model_version}, no registered or base handoff stored")
        source = companion
    registered = _registered(snapshot, source)
    table = project(inputs, in_season=registered).table
    pool = table.loc[:, ["player_id", "name", "team_id", "position", "price_tenths"]].copy()
    pool["base_points"] = table["expected_points"].astype("float64").clip(lower=0.0)
    pool = pool.merge(crowd_fields(snapshot), on="player_id", how="left", validate="one_to_one")
    if bool(pool[["ownership_share", "net_transfer_share"]].isna().any().any()):
        raise VoidWeek("a projected player is missing from the capture")
    return DecisionWeek(
        key=f"{PROSPECTIVE_SEASON}-gw{gameweek:02d}",
        season=PROSPECTIVE_SEASON,
        gameweek=gameweek,
        pool=pool,
        provenance={
            "decision_snapshot_id": snapshot.metadata.snapshot_id,
            "captured_at_utc": snapshot.metadata.captured_at_utc,
            "deadline_utc": week["deadline_utc"],
            "hours_before_deadline": round((deadline - captured).total_seconds() / 3600.0, 2),
            "issued_model_version": issued.model_version,
            "issued_fingerprint": issued.fingerprint,
            "companion_fingerprint": None if source is issued else source.fingerprint,
            "registered_fingerprint": registered.fingerprint,
            "rebuilt_from_base": source.model_version != REGISTERED_VERSION,
        },
    )


def week_realized(
    record: PublicRecord, gameweek: int, snapshot_root: Path, cache: dict[str, CapturedSnapshot]
) -> pd.DataFrame:
    """Checked official points and minutes of one settled week, by player code."""

    week = record.weeks[gameweek]
    if not week.get("actual_checked"):
        raise VoidWeek("the public outcome is not checked")
    identifier = week.get("actual_snapshot_id")
    if str(identifier) not in cache:
        cache[str(identifier)] = _capture(snapshot_root, identifier, "outcome")
    outcomes = week_outcomes(cache[str(identifier)], gameweek)
    published = _published(record, gameweek, "actual")
    if any(outcomes.get(code, {}).get("points") != points for code, points in published.items()):
        raise VoidWeek("the captured points differ from the public record")
    return pd.DataFrame(
        [
            {"player_id": code, "total_points": value["points"], "minutes": value["minutes"]}
            for code, value in sorted(outcomes.items())
        ]
    )


def bind_season(
    record: PublicRecord,
    gameweeks: Sequence[int],
    snapshot_root: Path,
    handoff_root: Path,
    replays: Replays | None = None,
) -> tuple[list[DecisionWeek], list[dict[str, object]]]:
    weeks: list[DecisionWeek] = []
    void: list[dict[str, object]] = []
    for gameweek in gameweeks:
        if gameweek not in record.weeks:
            void.append({"gameweek": gameweek, "reason": "not in the public forecast record"})
            continue
        try:
            weeks.append(bind_week(record, gameweek, snapshot_root, handoff_root, replays))
        except VoidWeek as error:
            void.append({"gameweek": gameweek, "reason": str(error)})
    return weeks, void


def settled_weeks(
    record: PublicRecord, weeks: Sequence[DecisionWeek], snapshot_root: Path
) -> tuple[list[DecisionWeek], dict[str, pd.DataFrame], list[dict[str, object]]]:
    """The bound weeks whose outcome passes its checks with their outcomes, and the rest as
    void weeks: a week whose outcome fails neither trains nor scores."""

    cache: dict[str, CapturedSnapshot] = {}
    kept: list[DecisionWeek] = []
    outcomes: dict[str, pd.DataFrame] = {}
    void: list[dict[str, object]] = []
    for week in weeks:
        try:
            outcomes[week.key] = week_realized(record, week.gameweek, snapshot_root, cache)
        except VoidWeek as error:
            void.append({"gameweek": week.gameweek, "reason": str(error)})
            continue
        kept.append(week)
    return kept, outcomes, void


# --- checks before the first solve ----------------------------------------------------------------


def _handoff_problems(handoff_root: Path, snapshot_id: str, gameweek: int) -> list[str]:
    """What is wrong with the handoffs stored for a decision capture: an archived one that
    fails its content address, or none stored at all."""

    archived = sorted((handoff_root / "by-capture" / snapshot_id).glob("*.json"))
    problems = [
        f"the archived handoff {path.name} fails its content address"
        for path in archived
        if hashlib.sha256(path.read_bytes()).hexdigest() != path.stem
    ]
    current = handoff_path_for(handoff_root, PROSPECTIVE_SEASON, gameweek)
    serves = current.exists() and read_projection_handoff(current).source_snapshot_id == snapshot_id
    if not archived and not serves:
        problems.append(f"no handoff is stored for the decision capture {snapshot_id}")
    return problems


def missing_files(
    record: PublicRecord, gameweeks: Sequence[int], snapshot_root: Path, handoff_root: Path
) -> list[str]:
    """Every file the public record points at for the weeks that the data folder lacks or
    that fails its checksums, and every week from GW15 whose outcome is not checked.

    A week the record has no row for, or names no capture for, is void, not missing; so is
    a week whose stored handoffs reproduce no published value. Only a file the record
    points at and the data folder does not hold, or holds broken, stops the reading.
    """

    readable: dict[str, bool] = {}

    def holds(snapshot_id: str) -> bool:
        if snapshot_id not in readable:
            try:
                read_snapshot(snapshot_root, snapshot_id)
            except (DataSourceError, SnapshotIntegrityError):
                readable[snapshot_id] = False
            else:
                readable[snapshot_id] = True
        return readable[snapshot_id]

    missing: list[str] = []
    for gameweek in gameweeks:
        week = record.weeks.get(gameweek)
        if week is None:
            continue
        decision = week.get("forecast_snapshot_id")
        if isinstance(decision, str) and decision:
            if not holds(decision):
                missing.append(
                    f"GW{gameweek}: the decision capture {decision} is missing or fails its "
                    "checksums"
                )
            missing.extend(
                f"GW{gameweek}: {problem}"
                for problem in _handoff_problems(handoff_root, decision, gameweek)
            )
        if gameweek >= FIRST_SCORED_GAMEWEEK and not week.get("actual_checked"):
            missing.append(f"GW{gameweek}: the outcome is not checked in the public record")
        outcome = week.get("actual_snapshot_id")
        if isinstance(outcome, str) and outcome and not holds(outcome):
            missing.append(
                f"GW{gameweek}: the outcome capture {outcome} is missing or fails its checksums"
            )
    return missing


def dry_run_bindings() -> dict[int, dict[str, object]]:
    """What the dry run bound for each week: from its record, which must be the one first
    pushed, and for GW6, which it bound only to train on, from ``GAMEWEEK_SIX_BINDING``."""

    raw = DRY_RUN_RECORD.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != DRY_RUN_RECORD_SHA256:
        raise SystemExit(
            f"{DRY_RUN_RECORD.name} is not the dry run's record as first pushed. "
            "Nothing is written."
        )
    bound = {
        int(str(row["week"]).rpartition("gw")[2]): {
            name: row["provenance"][name] for name in BOUND_FIELDS
        }
        for row in json.loads(raw)["result"]["season"]["weeks"]
    }
    bound[FIRST_TRAINING_GAMEWEEK] = dict(GAMEWEEK_SIX_BINDING)
    return bound


def dry_run_drift(
    weeks: Sequence[DecisionWeek],
    void: Sequence[Mapping[str, object]],
    bound: Mapping[int, Mapping[str, object]],
) -> list[str]:
    """Each week the dry run bound that is now void, or whose capture, issued handoff or
    registered version differs from the one the dry run bound."""

    reasons = {int(str(entry["gameweek"])): entry["reason"] for entry in void}
    found = {week.gameweek: week for week in weeks}
    drift: list[str] = []
    for gameweek, expected in sorted(bound.items()):
        if gameweek in reasons:
            drift.append(f"GW{gameweek} is void: {reasons[gameweek]}")
        elif gameweek not in found:
            drift.append(f"GW{gameweek} is not bound")
        else:
            provenance = found[gameweek].provenance
            differ = [name for name in BOUND_FIELDS if provenance.get(name) != expected[name]]
            if differ:
                drift.append(f"GW{gameweek} gives another {', '.join(differ)}")
    return drift


# --- decisions in parallel ----------------------------------------------------------------------


def _decide(task: tuple[DecisionWeek, pd.DataFrame | None, tuple[str, ...]]) -> WeekDecisions:
    week, training, planners = task
    return decide_week(week, training, reference_planners=planners)


def _decide_all(
    tasks: Sequence[tuple[DecisionWeek, pd.DataFrame | None, tuple[str, ...]]], workers: int
) -> list[WeekDecisions]:
    if workers <= 1:
        return [_decide(task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_decide, tasks))


def _steps(decisions: WeekDecisions) -> dict[str, object]:
    return {
        name: {"steps": [list(step) for step in arm.solver_steps], "proved": arm.proved}
        for name, arm in decisions.arms.items()
    }


def _proof(decisions: WeekDecisions) -> dict[str, str | None]:
    """The rung that proved each column of a week, or None where none did."""

    return {
        name: arm.solver_steps[-1][0] if arm.proved else None
        for name, arm in decisions.arms.items()
    }


def solver_block(decided: Sequence[WeekDecisions]) -> dict[str, object]:
    """The run's solves: how many proved, at which rung, which did not, and the guard.

    The budget is the ladder's work limits. The longest wall time is reported so a reader
    can see the wall-clock guard never came near binding; it is a fact about the machine and
    decides nothing.
    """

    solves = [
        (decisions.key, name, arm) for decisions in decided for name, arm in decisions.arms.items()
    ]
    proved_at = Counter(arm.solver_steps[-1][0] for _, _, arm in solves if arm.proved)
    return {
        "ladder_work_limits": list(SOLVER_LADDER),
        "wall_clock_guard_seconds": LADDER_WALL_CAP_SECONDS,
        "solves": len(solves),
        "proved": sum(1 for _, _, arm in solves if arm.proved),
        "proved_at_rung": dict(sorted(proved_at.items())),
        "unproved": [f"{key}:{name}" for key, name, arm in solves if not arm.proved],
        "longest_solve_seconds": max(
            (arm.longest_solve_seconds for _, _, arm in solves), default=0.0
        ),
        "templates": "every template is a proved optimum; the builder refuses any other",
    }


# --- dry run -----------------------------------------------------------------------------


def dry_run_rows(
    weeks: Sequence[DecisionWeek],
    outcomes: Mapping[str, pd.DataFrame],
    *,
    first_target: int,
    workers: int,
) -> list[dict[str, object]]:
    """Decisions and changes per target week, and the null variance of the primary contrast."""

    targets = list(walk_forward(weeks, outcomes, first_target=first_target))
    decided = _decide_all([(week, training, ()) for week, training in targets], workers)
    rows: list[dict[str, object]] = []
    for (week, training), decisions in zip(targets, decided, strict=True):
        arms = decisions.arms
        variances = player_variance(variance_table(training), week.pool)
        rows.append(
            {
                "week": week.key,
                "provenance": dict(week.provenance),
                "training_weeks": len(set(training["week"])),
                "calibrations": {
                    name: fit.as_record() for name, fit in decisions.calibrations.items()
                },
                "solver": _steps(decisions),
                "changes": {
                    "crowd_calibrated_vs_calibrated": decision_change(
                        arms[CROWD_CALIBRATED].decision, arms[CALIBRATED].decision
                    ),
                    "crowd_calibrated_vs_base": decision_change(
                        arms[CROWD_CALIBRATED].decision, arms[BASE].decision
                    ),
                    "calibrated_vs_base": decision_change(
                        arms[CALIBRATED].decision, arms[BASE].decision
                    ),
                    "template_vs_base": decision_change(decisions.template, arms[BASE].decision),
                },
                "null_variance_primary": null_difference_variance(
                    arms[CROWD_CALIBRATED].decision, arms[CALIBRATED].decision, variances
                ),
            }
        )
    return rows


def dry_run_summary(rows: Sequence[Mapping[str, Any]], scored_weeks: int) -> dict[str, object]:
    """How often the primary columns differ, the null spread and the power it implies."""

    primary = [row["changes"]["crowd_calibrated_vs_calibrated"] for row in rows]
    variances = [float(row["null_variance_primary"]) for row in rows]
    spread = math.sqrt(fmean(variances))
    summary: dict[str, object] = {
        "target_weeks": len(rows),
        "weeks_with_a_changed_starter": sum(1 for row in primary if row["starters_changed"] > 0),
        "weeks_with_a_changed_captain": sum(1 for row in primary if row["captain_changed"]),
        "mean_starters_changed": fmean(row["starters_changed"] for row in primary),
        "mean_squad_players_changed": fmean(row["squad_players_changed"] for row in primary),
        "null_spread_points": spread,
        "all_solves_proved": all(arm["proved"] for row in rows for arm in row["solver"].values()),
    }
    if spread > 0.0:
        summary.update(
            {
                "scored_weeks_planned": scored_weeks,
                "power_of_less_than_delta_if_no_gain": power_against_delta(spread, scored_weeks),
                "weeks_for_80_percent_power": weeks_for_power(spread),
            }
        )
    return summary


def run_dry(arguments: argparse.Namespace) -> dict[str, object]:
    record = read_public_record(arguments.forecast_record)
    gameweeks = range(FIRST_TRAINING_GAMEWEEK, DRY_RUN_LAST_GAMEWEEK + 1)
    snapshot_root = Path(addressable(arguments.data / "snapshots"))
    handoff_root = Path(addressable(arguments.data / "handoffs"))
    weeks, void = bind_season(record, gameweeks, snapshot_root, handoff_root)
    if void:
        raise SystemExit(f"A dry-run week is void: {void!r}.")
    cache: dict[str, CapturedSnapshot] = {}
    try:
        outcomes = {
            week.key: week_realized(record, week.gameweek, snapshot_root, cache)
            for week in weeks[:-1]
        }
    except VoidWeek as error:
        raise SystemExit(f"A dry-run week's outcome is void: {error}.") from error
    planned = LAST_SCORED_GAMEWEEK - FIRST_SCORED_GAMEWEEK + 1
    season_rows = dry_run_rows(weeks, outcomes, first_target=1, workers=arguments.workers)
    result: dict[str, object] = {
        "season": {
            "weeks": season_rows,
            "summary": dry_run_summary(season_rows, planned),
            "public_record_sha256": record.sha256,
        }
    }
    if arguments.archive_root is not None:
        development = _development(arguments)
        outcomes = {key: value for key, value in development.outcomes.items()}
        rows = dry_run_rows(
            development.weeks,
            outcomes,
            first_target=DEVELOPMENT_BURN_IN_FOLDS,
            workers=arguments.workers,
        )
        result["development"] = {
            "weeks": rows,
            "summary": dry_run_summary(rows, planned),
            "identity": dict(development.identity),
        }
    return result


# --- readings ------------------------------------------------------------------------------------


def _contrast_values(
    scored: Sequence[tuple[WeekDecisions, Mapping[str, float]]], first: str, second: str
) -> list[tuple[str, float]]:
    return [(decisions.season, points[first] - points[second]) for decisions, points in scored]


def scored_rows(
    weeks: Sequence[DecisionWeek],
    outcomes: Mapping[str, pd.DataFrame],
    *,
    first_target: int,
    workers: int,
    reference_planners: tuple[str, ...] = (),
) -> tuple[list[tuple[WeekDecisions, dict[str, float]]], list[dict[str, object]]]:
    """Decide every target week, then score it; the decisions never see the scorer."""

    targets = list(walk_forward(weeks, outcomes, first_target=first_target))
    tasks = [(week, training, reference_planners) for week, training in targets]
    decided = _decide_all(tasks, workers)
    scored: list[tuple[WeekDecisions, dict[str, float]]] = []
    rows: list[dict[str, object]] = []
    for (week, _), decisions in zip(targets, decided, strict=True):
        realized = outcomes[week.key]
        points = score_week(decisions, realized)
        scored.append((decisions, points))
        rows.append(
            {
                "week": week.key,
                "provenance": dict(week.provenance),
                "points": points,
                "proved_at": _proof(decisions),
                "calibrations": {
                    name: fit.as_record() for name, fit in decisions.calibrations.items()
                },
                "selection_optimism": {
                    name: selection_optimism(arm, realized) for name, arm in decisions.arms.items()
                },
                "changes": {
                    "crowd_calibrated_vs_calibrated": decision_change(
                        decisions.arms[CROWD_CALIBRATED].decision,
                        decisions.arms[CALIBRATED].decision,
                    )
                },
            }
        )
    return scored, rows


def reading(scored: Sequence[tuple[WeekDecisions, Mapping[str, float]]]) -> dict[str, object]:
    proved = [(decisions, points) for decisions, points in scored if decisions.proved]
    first, second = PRIMARY_CONTRAST
    every = _contrast_values(scored, first, second)
    return {
        "primary": {
            "contrast": [first, second],
            "summary": summarize_contrast(every),
            "summary_proved_weeks": (
                summarize_contrast(_contrast_values(proved, first, second))
                if len(proved) >= 2
                else None
            ),
            "registered_reading": registered_reading(
                every, _contrast_values(proved, first, second)
            ),
            "delta_points": DELTA_POINTS,
        },
        "secondary": {
            f"{left}_minus_{right}": summarize_contrast(_contrast_values(scored, left, right))
            for left, right in SECONDARY_CONTRASTS
        },
    }


def _development(arguments: argparse.Namespace) -> DevelopmentWeeks:
    handoff = arguments.handoff_dir
    return load_development_weeks(
        arguments.archive_root,
        *(handoff / name for name in COMPONENT_FILES),
        read_handoff=read_phase_c_component_handoff,
    )


#: The development record's per-fold columns, in order. Points and the crossed swap squads
#: are official points; a column a burn-in fold has no decision for is null there.
DECIDED: Final = (*FORECAST_ARMS, *REFERENCE_PLANNERS)
POINT_COLUMNS: Final = (*DECIDED, TEMPLATE, SAME_WEEK_TEMPLATE)
CROSSED: Final = SWAP_CELLS[1:3]


def fold_columns() -> list[str]:
    return [
        "week",
        "players_without_earlier_round",
        *(f"points.{name}" for name in POINT_COLUMNS),
        *(
            f"swap.{planner}.{timing}.{cell}"
            for planner in SWAP_PLANNERS
            for timing in SHARE_TIMINGS
            for cell in CROSSED
        ),
        *(f"optimism.{name}.{kind}" for name in DECIDED for kind in ("per_starter", "captain")),
        *(f"proved_at.{name}" for name in DECIDED),
        "crowd_terms_changed.squad_players",
        "crowd_terms_changed.starters",
        "crowd_terms_changed.captain",
        *(f"refit.{CALIBRATED}.{term}" for term in (*POSITIONS, "slope")),
        *(f"refit.{CROWD_CALIBRATED}.{term}" for term in (*POSITIONS, "slope", *CROWD_TERMS)),
    ]


def _refit(decisions: WeekDecisions, name: str, terms: Sequence[str]) -> list[float | None]:
    fit = decisions.calibrations.get(name)
    if fit is None:
        return [None] * len(terms)
    values = {**fit.intercepts, "slope": fit.slope, **fit.crowd}
    return [round(float(values[term]), 6) for term in terms]


def fold_row(
    week: DecisionWeek,
    decisions: WeekDecisions,
    points: Mapping[str, float],
    swap: Mapping[str, Mapping[str, Sequence[float]]],
    realized: pd.DataFrame,
) -> list[object]:
    """One fold of the development record, in `fold_columns` order."""

    arms = decisions.arms
    optimism: list[float | None] = []
    for name in DECIDED:
        if name in arms:
            values = selection_optimism(arms[name], realized)
            optimism += [values["per_starter"], values["captain"]]
        else:
            optimism += [None, None]
    if CROWD_CALIBRATED in arms:
        change = decision_change(arms[CROWD_CALIBRATED].decision, arms[CALIBRATED].decision)
        changed: list[object] = [
            change["squad_players_changed"],
            change["starters_changed"],
            change["captain_changed"],
        ]
    else:
        changed = [None, None, None]
    return [
        week.key,
        week.provenance["players_without_earlier_round"],
        *(points.get(name) for name in POINT_COLUMNS),
        *(
            swap[planner][timing][index]
            for planner in SWAP_PLANNERS
            for timing in SHARE_TIMINGS
            for index in (1, 2)
        ),
        *optimism,
        *(
            (arms[name].solver_steps[-1][0] if arms[name].proved else "unproved")
            if name in arms
            else None
            for name in DECIDED
        ),
        *changed,
        *_refit(decisions, CALIBRATED, (*POSITIONS, "slope")),
        *_refit(decisions, CROWD_CALIBRATED, (*POSITIONS, "slope", *CROWD_TERMS)),
    ]


def _swap_values(
    every_fold: Sequence[tuple[WeekDecisions, Mapping[str, float]]],
    swaps: Mapping[str, Mapping[str, Mapping[str, Sequence[float]]]],
    planner: str,
    timing: str,
    part: str,
) -> list[tuple[str, float]]:
    return [
        (decisions.season, swap_parts(swaps[decisions.key][planner][timing])[part])
        for decisions, _ in every_fold
    ]


def run_development(arguments: argparse.Namespace) -> dict[str, object]:
    """The exploratory reading: the arms from fold nine on, the planners and the swap on
    every fold, all under the one ladder."""

    development = _development(arguments)
    weeks = {week.key: week for week in development.weeks}
    outcomes = development.outcomes
    burn_in = development.weeks[:DEVELOPMENT_BURN_IN_FOLDS]
    planners_only = _decide_all(
        [(week, None, REFERENCE_PLANNERS) for week in burn_in], arguments.workers
    )
    scored, _ = scored_rows(
        development.weeks,
        outcomes,
        first_target=DEVELOPMENT_BURN_IN_FOLDS,
        workers=arguments.workers,
        reference_planners=REFERENCE_PLANNERS,
    )
    every_fold = [
        (decisions, score_week(decisions, outcomes[decisions.key])) for decisions in planners_only
    ] + list(scored)
    swaps = {
        decisions.key: score_swap(decisions, weeks[decisions.key].pool, outcomes[decisions.key])
        for decisions, _ in every_fold
    }
    for decisions, points in every_fold:
        for planner in SWAP_PLANNERS:
            for timing, template in zip(SHARE_TIMINGS, (TEMPLATE, SAME_WEEK_TEMPLATE), strict=True):
                cells = swaps[decisions.key][planner][timing]
                if (cells[0], cells[3]) != (points[planner], points[template]):
                    raise CrowdTransferError(f"{decisions.key}: a swap squad is not its source.")
    optimism = {
        name: [
            selection_optimism(decisions.arms[name], outcomes[decisions.key])
            for decisions, _ in every_fold
            if name in decisions.arms
        ]
        for name in DECIDED
    }
    return {
        "identity": dict(development.identity),
        "burn_in_folds": DEVELOPMENT_BURN_IN_FOLDS,
        "solver": solver_block([decisions for decisions, _ in every_fold]),
        "reading": reading(scored),
        "selection_optimism": {
            name: {
                "folds": len(values),
                "per_starter": fmean(row["per_starter"] for row in values),
                "captain": fmean(row["captain"] for row in values),
            }
            for name, values in optimism.items()
        },
        "swap": {
            planner: {
                timing: {
                    part: summarize_contrast(_swap_values(every_fold, swaps, planner, timing, part))
                    for part in SWAP_PARTS
                }
                for timing in SHARE_TIMINGS
            }
            for planner in SWAP_PLANNERS
        },
        "folds": {
            "columns": fold_columns(),
            "rows": [
                fold_row(
                    weeks[decisions.key],
                    decisions,
                    points,
                    swaps[decisions.key],
                    outcomes[decisions.key],
                )
                for decisions, points in every_fold
            ],
        },
    }


def run_prospective(arguments: argparse.Namespace) -> dict[str, object]:
    """The registered reading. Every week is bound and settled before the first solve, and
    the setup errors the declaration's amendments name stop the run there, with nothing
    written: a file the public record points at that the data folder lacks, a week from
    GW15 not checked, replay that fails for a whole model version, a week the dry run bound
    that no longer binds as it did, and no week to score."""

    record = read_public_record(arguments.forecast_record)
    last = record.weeks.get(LAST_SCORED_GAMEWEEK)
    if last is None or not last["actual_checked"]:
        raise SystemExit("The registered reading waits for GW38 to be settled and checked.")
    snapshot_root = Path(addressable(arguments.data / "snapshots"))
    handoff_root = Path(addressable(arguments.data / "handoffs"))
    gameweeks = range(FIRST_TRAINING_GAMEWEEK, LAST_SCORED_GAMEWEEK + 1)
    missing = missing_files(record, gameweeks, snapshot_root, handoff_root)
    if missing:
        raise SystemExit(
            "The data folder lacks what the public record points at, or a week is not "
            "checked yet; nothing is written:\n" + "\n".join(f"- {item}" for item in missing)
        )
    replays = Replays()
    bound, void_bindings = bind_season(record, gameweeks, snapshot_root, handoff_root, replays)
    broken = replays.broken_versions()
    if broken:
        raise SystemExit(
            f"No stored handoff of {', '.join(broken)} reproduces the published values of any "
            "week: the replay code or the data path is wrong. Nothing is written."
        )
    weeks, outcomes, void_outcomes = settled_weeks(record, bound, snapshot_root)
    void = sorted([*void_bindings, *void_outcomes], key=lambda entry: int(str(entry["gameweek"])))
    drift = dry_run_drift(weeks, void, dry_run_bindings())
    if drift:
        raise SystemExit(
            "A week the dry run bound no longer binds as it did: the code that binds or "
            "rebuilds the forecasts has changed. Nothing is written:\n"
            + "\n".join(f"- {item}" for item in drift)
        )
    first = next(
        (index for index, week in enumerate(weeks) if week.gameweek >= FIRST_SCORED_GAMEWEEK),
        len(weeks),
    )
    unscored: list[dict[str, object]] = []
    if first == 0 and weeks:
        # No earlier week to refit on: the week trains the later ones and is not scored.
        unscored.append({"gameweek": weeks[0].gameweek, "reason": "no earlier week to refit on"})
        first = 1
    if first >= len(weeks):
        raise SystemExit(
            f"No week can be scored: {len(void)} of the {len(gameweeks)} weeks are void, and "
            "no week from GW15 is left with an earlier week to refit on. The data path or the "
            "setup is wrong. Nothing is written."
        )
    scored, rows = scored_rows(weeks, outcomes, first_target=first, workers=arguments.workers)
    result: dict[str, object] = {
        "void_weeks": void,
        "unscored_weeks": unscored,
        "scored_weeks": len(scored),
        "minimum_scored_weeks": MIN_SCORED_WEEKS,
        "public_record_sha256": record.sha256,
        "replays": replays.as_record(),
        "solver": solver_block([decisions for decisions, _ in scored]),
        "weeks": rows,
    }
    if len(scored) >= 2:
        result["reading"] = reading(scored)
    else:
        result["reading"] = {"primary": {"registered_reading": registered_reading([], [])}}
    return result


# --- record --------------------------------------------------------------------------------------


def _markdown(mode: str, result: Mapping[str, Any]) -> str:
    lines = [f"# Crowd transfer, {mode}", "", f"Protocol: `{PROTOCOL}`.", ""]
    if mode == "dry-run":
        for population in ("season", "development"):
            if population not in result:
                continue
            summary = result[population]["summary"]
            lines += [
                f"## {population.title()} weeks",
                "",
                "| Quantity | Value |",
                "| --- | ---: |",
            ]
            lines += [f"| {key} | {_cell(value)} |" for key, value in sorted(summary.items())]
            lines.append("")
        return "\n".join(lines)
    if mode == "development":
        return "\n".join(lines + _development_markdown(result)) + "\n"
    verdict = result["reading"]["primary"]["registered_reading"]
    reason = f" ({verdict['reason']})" if verdict.get("reason") else ""
    lines += [
        f"Registered reading: **{verdict['reading']}**{reason}.",
        "",
        f"Scored weeks: {result['scored_weeks']}; the rule needs at least "
        f"{result['minimum_scored_weeks']}.",
        "",
    ]
    summary = result["reading"]["primary"].get("summary")
    if summary is not None:
        lines += ["| Quantity | Value |", "| --- | ---: |"]
        for key in ("weeks", "mean", "median", "standard_deviation"):
            lines.append(f"| {key} | {_cell(summary[key])} |")
        for seed, interval in summary["interval_90_by_seed"].items():
            lines.append(
                f"| 90% interval, seed {seed} | {interval[0]:+.3f} to {interval[1]:+.3f} |"
            )
        lines.append("")
    lines += _week_list("Void weeks", result["void_weeks"])
    lines += _week_list("Unscored weeks", result["unscored_weeks"])
    return "\n".join(lines).rstrip("\n") + "\n"


def _week_list(title: str, entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """A report section listing the weeks of one kind, each with its reason."""

    lines = [f"## {title}", ""]
    if not entries:
        return [*lines, "None.", ""]
    lines += ["| Gameweek | Reason |", "| ---: | --- |"]
    lines += [f"| {entry['gameweek']} | {entry['reason']} |" for entry in entries]
    return [*lines, ""]


def _interval_text(summary: Mapping[str, Any], seed: str = "0") -> str:
    low, high = summary["interval_90_by_seed"][seed]
    return f"{summary['mean']:+.2f} [{low:+.2f}, {high:+.2f}]"


def _development_markdown(result: Mapping[str, Any]) -> list[str]:
    primary = result["reading"]["primary"]
    contrasts = {"crowd_calibrated_minus_calibrated": primary["summary"]}
    contrasts.update(result["reading"]["secondary"])
    lines = [
        "Exploratory. The development folds' crowd fields carry no timestamp, so this reading "
        "decides nothing; the shares are the latest earlier round's.",
        "",
        "## Transfer test, folds 9 to 147",
        "",
        "| Contrast | Folds | Mean [90% interval], seed 0 | Seed 1 | Seed 2 |",
        "| --- | ---: | --- | --- | --- |",
    ]
    for name, summary in contrasts.items():
        seeds = [summary["interval_90_by_seed"][seed] for seed in ("1", "2")]
        lines.append(
            f"| {name} | {summary['weeks']} | {_interval_text(summary)} | "
            + " | ".join(f"[{low:+.2f}, {high:+.2f}]" for low, high in seeds)
            + " |"
        )
    lines += [
        "",
        "The season reading's rule applied to these folds: "
        f"`{primary['registered_reading']['reading']}`.",
        "",
        "## Swap, all 147 folds",
        "",
        "| Planner | Shares | Crowd minus planner | Eleven | Captain |",
        "| --- | --- | --- | --- | --- |",
    ]
    for planner, timings in result["swap"].items():
        for timing, parts in timings.items():
            cells = " | ".join(_interval_text(parts[part]) for part in SWAP_PARTS)
            lines.append(f"| {planner} | {timing} | {cells} |")
    lines += [
        "",
        "## Selection optimism, forecast minus realized",
        "",
        "| Column | Folds | Per starter | Captain |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, values in result["selection_optimism"].items():
        lines.append(
            f"| {name} | {values['folds']} | {values['per_starter']:+.3f} | "
            f"{values['captain']:+.3f} |"
        )
    solver = result["solver"]
    unproved = ", ".join(solver["unproved"]) or "none"
    correlation = result["identity"]["holding_change_correlation"]
    lines += [
        "",
        f"Solves: {solver['proved']} of {solver['solves']} proved, unproved: {unproved}; "
        f"longest single solve {solver['longest_solve_seconds']:.1f} s against a guard of "
        f"{solver['wall_clock_guard_seconds']:.0f} s.",
        "",
        "Change in holdings between consecutive rounds against the later round's net "
        "transfers, correlation by season: "
        + ", ".join(f"{season} {value:.3f}" for season, value in correlation.items())
        + ".",
    ]
    return lines


# --- verification -------------------------------------------------------------------------------


def _differences(stated: object, computed: object, path: str) -> list[str]:
    """Every place where ``stated`` differs from ``computed``; keys only ``stated`` holds are
    not compared."""

    if isinstance(computed, Mapping):
        if not isinstance(stated, Mapping):
            return [f"{path}: stated {stated!r}, recomputed a mapping"]
        found: list[str] = []
        for key, value in computed.items():
            if key not in stated:
                found.append(f"{path}/{key}: missing from the record")
            else:
                found += _differences(stated[key], value, f"{path}/{key}")
        return found
    if isinstance(computed, list):
        if not isinstance(stated, list) or len(stated) != len(computed):
            return [f"{path}: stated {stated!r}, recomputed {computed!r}"]
        found = []
        for index, (left, right) in enumerate(zip(stated, computed, strict=True)):
            found += _differences(left, right, f"{path}/{index}")
        return found
    numbers = (int, float)
    if (
        isinstance(stated, numbers)
        and isinstance(computed, numbers)
        and not isinstance(stated, bool)
        and not isinstance(computed, bool)
    ):
        if math.isclose(float(stated), float(computed), rel_tol=0.0, abs_tol=1e-9):
            return []
    elif stated == computed:
        return []
    return [f"{path}: stated {stated!r}, recomputed {computed!r}"]


def _fold_season(row: Mapping[str, Any]) -> str:
    return str(row["week"]).rpartition("-gw")[0]


def _row_contrast(
    rows: Sequence[Mapping[str, Any]], first: str, second: str
) -> list[tuple[str, float]]:
    return [
        (_fold_season(row), float(row[f"points.{first}"]) - float(row[f"points.{second}"]))
        for row in rows
    ]


def verify_development(result: Mapping[str, Any]) -> dict[str, object]:
    """The reading, the swap, the selection optimism and the solves' proof counts of a
    development record, recomputed from its fold rows alone."""

    columns = list(result["folds"]["columns"])
    if columns != fold_columns():
        raise CrowdTransferError("The record's fold columns are not this runner's.")
    rows = [dict(zip(columns, row, strict=True)) for row in result["folds"]["rows"]]
    scored = [row for row in rows if row[f"points.{CROWD_CALIBRATED}"] is not None]
    proved = [
        row
        for row in scored
        if all(row[f"proved_at.{name}"] != "unproved" for name in FORECAST_ARMS)
    ]
    first, second = PRIMARY_CONTRAST
    every = _row_contrast(scored, first, second)
    proved_values = _row_contrast(proved, first, second)
    templates = dict(zip(SHARE_TIMINGS, (TEMPLATE, SAME_WEEK_TEMPLATE), strict=True))

    def swap_values(planner: str, timing: str, part: str) -> list[tuple[str, float]]:
        values = []
        for row in rows:
            cells = [
                row[f"points.{planner}"],
                *(row[f"swap.{planner}.{timing}.{cell}"] for cell in CROSSED),
                row[f"points.{templates[timing]}"],
            ]
            values.append((_fold_season(row), swap_parts(cells)[part]))
        return values

    optimism: dict[str, object] = {}
    for name in DECIDED:
        kept = [row for row in rows if row[f"optimism.{name}.per_starter"] is not None]
        optimism[name] = {
            "folds": len(kept),
            "per_starter": fmean(float(row[f"optimism.{name}.per_starter"]) for row in kept),
            "captain": fmean(float(row[f"optimism.{name}.captain"]) for row in kept),
        }
    proofs = [
        (str(row["week"]), name, row[f"proved_at.{name}"])
        for row in rows
        for name in DECIDED
        if row[f"proved_at.{name}"] is not None
    ]
    rungs = Counter(rung for _, _, rung in proofs if rung != "unproved")
    return {
        "reading": {
            "primary": {
                "contrast": [first, second],
                "summary": summarize_contrast(every),
                "summary_proved_weeks": (
                    summarize_contrast(proved_values) if len(proved_values) >= 2 else None
                ),
                "registered_reading": registered_reading(every, proved_values),
                "delta_points": DELTA_POINTS,
            },
            "secondary": {
                f"{left}_minus_{right}": summarize_contrast(_row_contrast(scored, left, right))
                for left, right in SECONDARY_CONTRASTS
            },
        },
        "selection_optimism": optimism,
        "swap": {
            planner: {
                timing: {
                    part: summarize_contrast(swap_values(planner, timing, part))
                    for part in SWAP_PARTS
                }
                for timing in SHARE_TIMINGS
            }
            for planner in SWAP_PLANNERS
        },
        "solver": {
            "solves": len(proofs),
            "proved": sum(rungs.values()),
            "proved_at_rung": dict(sorted(rungs.items())),
            "unproved": [f"{week}:{name}" for week, name, rung in proofs if rung == "unproved"],
        },
    }


def verify_dry_run(result: Mapping[str, Any]) -> dict[str, object]:
    """Each population's summary of a dry-run record, recomputed from its week rows."""

    planned = LAST_SCORED_GAMEWEEK - FIRST_SCORED_GAMEWEEK + 1
    return {
        population: {"summary": dry_run_summary(result[population]["weeks"], planned)}
        for population in ("season", "development")
        if population in result
    }


def verify(path: Path) -> int:
    """Recompute a record's summaries from its rows and report every difference."""

    record = json.loads(path.read_text(encoding="utf-8"))
    builders = {"dry-run": verify_dry_run, "development": verify_development}
    mode = record.get("mode")
    if mode not in builders:
        raise SystemExit(f"Only dry-run and development records are verified, not {mode!r}.")
    recomputed = plain_json(builders[mode](record["result"]))
    problems = _differences(record["result"], recomputed, "/result")
    for problem in problems:
        print(problem)
    if problems:
        print(f"{path}: {len(problems)} stated values differ from their recomputation.")
        return 1
    print(f"{path}: every summary follows from the stored rows.")
    return 0


def _cell(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("dry-run", "development", "prospective", "verify"))
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--forecast-record", type=Path)
    parser.add_argument("--archive-root", type=Path)
    parser.add_argument("--handoff-dir", type=Path, default=DEFAULT_HANDOFF_DIR)
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--markdown-output", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--record", type=Path, help="the record the verify mode reads")
    arguments = parser.parse_args(argv)
    if arguments.mode == "verify":
        if arguments.record is None:
            parser.error("the verify mode reads --record")
        return arguments
    if arguments.json_output is None or arguments.markdown_output is None:
        parser.error("this mode writes --json-output and --markdown-output")
    if arguments.mode in ("dry-run", "prospective") and arguments.forecast_record is None:
        parser.error("this mode reads the public forecast record")
    if arguments.mode == "development" and arguments.archive_root is None:
        arguments.archive_root = DEFAULT_ARCHIVE_ROOT
    return arguments


def plain_json(value: object) -> object:
    """The value with every numpy scalar replaced by the Python value it holds.

    A record is written once, after every week is decided; a numpy scalar left in it would
    stop the write and lose the run. Mappings become dicts and tuples lists, as JSON writes
    them anyway.
    """

    if isinstance(value, Mapping):
        return {key: plain_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain_json(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def plain_record(record: Mapping[str, object]) -> dict[str, object]:
    """`plain_json` of a record, which stays a mapping."""

    return {key: plain_json(value) for key, value in record.items()}


def environment() -> dict[str, object]:
    """The software and machine a record was made on. The solver's work limits do not depend
    on the machine; its version does matter, so it is named."""

    return {
        "platform": platform.platform(),
        "processor": platform.processor() or "unknown",
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "ortools": version("ortools"),
    }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# --- the reading's code --------------------------------------------------------------------------


def _git(*arguments: str) -> str:
    """The output of one git command run in the repository; a failure stops the run."""

    try:
        return subprocess.run(
            ["git", *arguments],
            cwd=REPOSITORY_ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"git {arguments[0]} failed: {error}") from error


def _repository_path(module: object) -> str | None:
    """The module's file as a path inside the repository, or None when it lies outside."""

    location = getattr(module, "__file__", None)
    if not isinstance(location, str):
        return None
    try:
        return Path(location).resolve().relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return None


def _loaded(modules: Mapping[str, object] | None) -> dict[str, object]:
    return dict(sys.modules if modules is None else modules)


def _tracked() -> set[str]:
    return set(_git("ls-files", "-z").split("\0"))


def check_tree(modules: Mapping[str, object] | None = None) -> None:
    """Stop unless the repository is complete, its packages and the runner load from
    tracked files of this tree, and git holds the first amendment's commit.

    A shallow repository lists the wrong commits since that commit. Code from another
    checkout, or from a worktree nested in this one, is code the record cannot name; the
    runner itself must be this tree's ``scripts/measure_crowd_transfer.py``.
    """

    if _git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise SystemExit(
            "The repository is shallow, so git cannot list every commit since the first "
            "amendment: run `git fetch --unshallow`, and `git fetch origin pull/1650/head` "
            "for the commits only the pull request holds, then run again."
        )
    loaded = _loaded(modules)
    tracked = _tracked()
    foreign = sorted(
        name
        for name, module in loaded.items()
        if (name == "__main__" or name.partition(".")[0] in REPOSITORY_PACKAGES)
        and isinstance(getattr(module, "__file__", None), str)
        and _repository_path(module) not in tracked
    )
    if foreign:
        raise SystemExit(
            f"Modules load from files that are not tracked in the runner's tree: "
            f"{', '.join(foreign)}."
        )
    if _repository_path(loaded.get("__main__")) != RUNNER_FILE:
        raise SystemExit(
            f"Run the reading as `python -m scripts.measure_crowd_transfer` in the tree that "
            f"holds it: the module run is not this tree's {RUNNER_FILE}."
        )
    try:
        _git("cat-file", "-e", f"{AMENDMENT_ONE_COMMIT}^{{commit}}")
    except SystemExit as error:
        raise SystemExit(
            f"The repository does not hold {AMENDMENT_ONE_COMMIT}, the first amendment's "
            "commit: fetch it, then run again."
        ) from error


def _digest(path: str) -> str:
    """The SHA-256 of a file of the tree, over its bytes with LF line endings."""

    return hashlib.sha256((REPOSITORY_ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def pinned_digests() -> dict[str, str]:
    """The SHA-256 of each pinned file in the tree, over its bytes with LF line endings."""

    return {path: _digest(path) for path in PINNED_FILES}


def registered_digests(declaration: str) -> dict[str, str]:
    """The digests in the declaration's latest table of the code that makes the reading."""

    table = declaration.rpartition("### The code that makes the reading")[2]
    return dict(re.findall(r"^\| `([^`]+)` \| `([0-9a-f]{64})` \|$", table, flags=re.MULTILINE))


def check_digests(pinned: Mapping[str, str]) -> None:
    """Stop unless the pinned files' digests equal the latest amendment's table exactly."""

    registered = registered_digests(DECLARATION.read_text(encoding="utf-8"))
    if dict(pinned) != registered:
        differ = sorted(
            path for path in {*pinned, *registered} if pinned.get(path) != registered.get(path)
        )
        raise SystemExit(
            "The pinned files differ from the declaration's latest table: "
            f"{', '.join(differ)}. Nothing is written."
        )


def imported_files(
    tracked: Collection[str], modules: Mapping[str, object] | None = None
) -> list[str]:
    """Every tracked file of the repository loaded as a module in this process: what the
    runner imports, directly or not."""

    found = {_repository_path(module) for module in _loaded(modules).values()}
    return sorted(path for path in found if path is not None and path in tracked)


def code_changes(commit: str, modules: Mapping[str, object] | None = None) -> dict[str, object]:
    """The reading's code, read from git when the reading runs.

    The commit, the pinned files' digests, the digest of every tracked file that loaded as a
    module, and every change since the first amendment's commit to one of them: the files
    that differ between that commit's tree and the reading's (``changed_files``), and every
    commit after it that changed one of them (``commits``). The commit list can also name
    commits whose change that commit already holds, when they reached the history by
    another branch.
    """

    files = imported_files(_tracked(), modules)
    wanted = set(files)
    differ = set(_git("diff", "--name-only", AMENDMENT_ONE_COMMIT, commit).splitlines())
    log = _git(
        "log", "--format=%x1e%H%x1f%cI%x1f%s", "--name-only", f"{AMENDMENT_ONE_COMMIT}..{commit}"
    )
    commits: list[dict[str, object]] = []
    for entry in log.split("\x1e")[1:]:
        header, _, names = entry.partition("\n")
        sha, committed_at, subject = header.split("\x1f", 2)
        touched = sorted(wanted & {name.strip() for name in names.splitlines()})
        if touched:
            commits.append(
                {"commit": sha, "committed_at": committed_at, "subject": subject, "files": touched}
            )
    return {
        "commit": commit,
        "pinned_files": pinned_digests(),
        "changes_since": AMENDMENT_ONE_COMMIT,
        "imported_files": files,
        "imported_digests": {path: _digest(path) for path in files},
        "changed_files": sorted(wanted & differ),
        "commits": commits,
    }


def code_after_run(commit: str, before: Mapping[str, object]) -> dict[str, object]:
    """The code block the record holds, read again once the run is over.

    The run stops, with nothing written, when HEAD has moved, the tree is no longer clean
    or no longer passes ``check_tree``, or a file that loaded before the run now differs.
    Files that loaded during the run join the block.
    """

    head, dirty = _git_revision()
    if head != commit or dirty:
        raise SystemExit(
            "HEAD moved or the tree changed while the reading ran. Nothing is written."
        )
    check_tree()
    after = code_changes(commit)
    earlier: Mapping[str, str] = before["imported_digests"]  # type: ignore[assignment]
    later: Mapping[str, str] = after["imported_digests"]  # type: ignore[assignment]
    changed = sorted(path for path, digest in earlier.items() if later.get(path) != digest)
    if changed:
        raise SystemExit(
            f"Files that loaded changed while the reading ran: {', '.join(changed)}. "
            "Nothing is written."
        )
    return after


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    if arguments.mode == "verify":
        return verify(arguments.record)
    commit, dirty = _git_revision()
    if dirty:
        raise SystemExit("Commit the runner first: a record names a clean commit.")
    code: dict[str, object] = {}
    if arguments.mode == "prospective":
        check_tree()
        code = code_changes(commit)
        check_digests(code["pinned_files"])  # type: ignore[arg-type]
    started = _now()
    runners = {"dry-run": run_dry, "development": run_development, "prospective": run_prospective}
    try:
        result = runners[arguments.mode](arguments)
    except CrowdTransferError as error:
        raise SystemExit(str(error)) from error
    fields: dict[str, object] = {
        "contract_version": CONTRACT_VERSION,
        "protocol": PROTOCOL,
        "mode": arguments.mode,
        "repository_commit": commit,
        "started_at_utc": started,
        "finished_at_utc": _now(),
        "environment": environment(),
        "workers": arguments.workers,
        "solver_ladder": list(SOLVER_LADDER),
        "forecast_arms": list(FORECAST_ARMS),
        "result": result,
    }
    if arguments.mode == "prospective":
        fields["code"] = code_after_run(commit, code)
    record = plain_record(fields)
    markdown = _markdown(arguments.mode, result).encode("utf-8")
    if arguments.mode == "prospective":
        if write_document_once(record, arguments.json_output) != "written":
            raise FileExistsError("The registered reading is already recorded.")
        if write_bytes_once(markdown, arguments.markdown_output) != "written":
            raise FileExistsError("The registered report is already recorded.")
    else:
        write_json(arguments.json_output, record)
        arguments.markdown_output.write_bytes(markdown)
    print(f"Wrote {arguments.json_output} and {arguments.markdown_output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

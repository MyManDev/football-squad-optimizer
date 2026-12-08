"""Tie a forecast replay record to the code, the files and the solves it rests on.

prepare, check and solve each leave a stamp in the work directory naming their commit. This
module reads those stamps for the report, refuses a work directory whose stamps disagree
with its files, and digests what the record names: every week file, the training frame and
the fitted models, and every arm table of every week. It also says whether the modules
that build the arm tables still carry the code of the commit that prepared or solved them.
"""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pandas as pd
from ortools.sat.python import cp_model
from scripts._experiment_cli import (
    MEASUREMENT_DETERMINISTIC_TIME_LIMIT,
    MEASUREMENT_WALL_TIME_LIMIT_SECONDS,
    measurement_optimization_config,
)
from scripts._forecast_replay_checks import input_digests, week_digests
from scripts._forecast_replay_weeks import REPLAY_WEEKS
from scripts._provenance import REPOSITORY_ROOT

from squadopt.optimization.cpsat import configure_solver

TABLE_MODULES = (
    "scripts/_forecast_replay_prepare.py",
    "scripts/_forecast_replay_arms.py",
    "scripts/_forecast_replay_defcon.py",
    "scripts/_forecast_replay_weeks.py",
)
"""The modules that build the arm tables the solves read."""
ARM_TABLE_DIGEST = (
    "sha256 of the arm's decided table as pandas to_csv writes it, without the index and "
    "with LF line ends, encoded as UTF-8"
)
ResultRows = Mapping[tuple[int, str, int, str], Mapping[int, Mapping[str, Any]]]


def table_digest(table: pd.DataFrame) -> str:
    text = table.to_csv(index=False, lineterminator="\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git_file(commit: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=REPOSITORY_ROOT, check=True, capture_output=True
    ).stdout


def code_without_docstrings(source: bytes) -> str:
    """A module's syntax tree with every bare string statement, docstrings among them, removed."""

    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        kept = [
            statement
            for statement in body
            if not (
                isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Constant)
                and isinstance(statement.value.value, str)
            )
        ]
        node.body = kept or [ast.Pass()]  # type: ignore[attr-defined]
    return ast.dump(tree)


def table_code(baseline: str) -> dict[str, Any]:
    """Whether the modules that build the arm tables still carry the baseline commit's code."""

    modules = {}
    for path in TABLE_MODULES:
        before, now = _git_file(baseline, path), _git_file("HEAD", path)
        modules[path] = {
            "bytes_identical": before == now,
            "code_identical_without_docstrings": (
                code_without_docstrings(before) == code_without_docstrings(now)
            ),
        }
    return {"compared_with": baseline, "modules": modules}


def _stamps(work: Path, pattern: str) -> list[dict[str, Any]]:
    return [json.loads(path.read_bytes()) for path in sorted(work.glob(pattern))]


def _result_links(work: Path) -> dict[tuple[int, str, int, str], str | None]:
    """The week file each result document says it was solved from, where it says one."""

    links = {}
    for path in sorted((work / "results").glob("*.json")):
        document = json.loads(path.read_bytes())
        key = (document["gameweek"], document["arm"], document["seed"], document["kind"])
        links[key] = document.get("week_sha256")
    return links


def search_workers(results: ResultRows) -> tuple[int, str]:
    """The search worker count the solves ran with: from the rows where they report it,
    otherwise read back from a solver configured as the measurement configures it."""

    reported = {row.get("search_workers") for rows in results.values() for row in rows.values()}
    if None not in reported:
        if len(reported) != 1:
            raise ValueError("The solves report more than one search worker count.")
        return int(cast(int, reported.pop())), "result rows"
    if reported != {None}:
        raise ValueError("Some result rows report their search workers and some do not.")
    solver = cp_model.CpSolver()
    configure_solver(
        solver,
        measurement_optimization_config(),
        MEASUREMENT_WALL_TIME_LIMIT_SECONDS,
        MEASUREMENT_DETERMINISTIC_TIME_LIMIT,
    )
    return int(solver.parameters.num_search_workers), "configured solver"


def work_provenance(
    work: Path, weeks: Mapping[int, Mapping[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Which commits solved, prepared and checked this work directory, and the digests that
    tie the week files, the fitted models, the arm tables and the results together."""

    solved = sorted(stamp["repository_commit"] for stamp in _stamps(work, "solved-at-*.json"))
    if len(solved) != 1:
        raise ValueError(f"The work directory was solved at {len(solved)} commits; one is needed.")
    checks = _stamps(work, "checked-at-*.json")
    if len(checks) != 1:
        raise ValueError(f"The work directory holds {len(checks)} check stamps; one is needed.")
    (checked,) = checks
    digests = week_digests(work, REPLAY_WEEKS)
    inputs = input_digests(work)
    if checked["week_files"] != digests or checked["inputs"] != inputs:
        raise ValueError("The check stamp was made on other week files or other models.")
    stamps = _stamps(work, "prepared-at-*.json")
    prepared = sorted(
        s["repository_commit"]
        for s in stamps
        if s["week_files"] == digests and s["inputs"] == inputs
    )
    if stamps and not prepared:
        raise ValueError("No prepare stamp names the week files and models in the work directory.")
    links = _result_links(work)
    stale = [key for key, digest in links.items() if digest not in (None, digests[str(key[0])])]
    if stale:
        raise ValueError(
            f"{len(stale)} results were solved from other week files, first {stale[0]}."
        )
    for gameweek, week in weeks.items():
        if week["chances_restored"] != checked["weeks"][str(gameweek)]["chances_restored"]:
            raise ValueError(f"GW{gameweek}: the week file and the retained handoff disagree.")
    provenance = {
        "solving_commit": solved[0],
        "preparing_commits": prepared,
        "checking_commit": checked["repository_commit"],
        "table_code": table_code(prepared[-1] if prepared else solved[0]),
        "week_files": digests,
        "inputs": inputs,
        "arm_table_digest": ARM_TABLE_DIGEST,
        "arm_tables": {
            str(gameweek): {arm: table_digest(table) for arm, table in week["tables"].items()}
            for gameweek, week in sorted(weeks.items())
        },
        "result_files": len(links),
        "result_files_naming_their_week_file": sum(d is not None for d in links.values()),
    }
    return provenance, checked

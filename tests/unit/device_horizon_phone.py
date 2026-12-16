"""Opt-in reading of three-week device plans on a real phone; writes no capture.

Declared in docs/research/device_window_phone_w3_prereg.md.

- ``prepare`` builds the folder a phone opens: the page and ``cells.json``, which holds the
  45 cells in their declared order and the settings the page runs them with. Beside that
  folder it writes ``prepared.json``: the answer each cell must give, the population and
  every file's SHA-256. The phone never receives it.
- ``read`` applies the declared rules to the attempts one phone stored and writes the record.

The desktop half's 30 cells and their references come from its own driver and step 0 log
(tests/unit/device_horizon_admission.py). The other 15 cells are squads of managers no
earlier reading used, in the next gameweek's document; they get their references here,
untimed, in Node. Manager ids stay in this process; cells are named by ordinal.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import threading
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from tests.unit.device_horizon_admission import population, request, worker_files
from tests.unit.device_horizon_admission_record import (
    ADMISSION_LINE_SECONDS,
    MEMBERS,
    SERVICE_AGREES,
    TIMING_CAP_SECONDS,
    WEEK,
    WINDOW,
    answer_plan,
    complete,
    final_samples,
    identity,
    population_problems,
    service_row,
    step0_summary,
)
from tests.unit.device_horizon_captured import CAPTURES, SEASON, captured_problem
from tests.unit.device_horizon_stages import (
    CONTROLLER,
    REFERENCE_CAP_SECONDS,
    ROOT,
    UNIQUENESS_CAP_SECONDS,
    build_arguments,
    node_worker,
    sha256,
)
from tests.unit.device_horizon_stages_record import four, service_identity

from squadopt.application.capture_entries import capture_element_codes
from squadopt.application.entries import EntryPicks
from squadopt.data.snapshots import CapturedSnapshot, SnapshotMetadata, read_snapshot
from squadopt.live.rules import read_season_rules

DECLARATION = "docs/research/device_window_phone_w3_prereg.md"
BUILD_NAME = "phone"
FOLDER = ROOT / ".codex-tmp" / "device-phone-w3"
PAGE_CONFIG = "src/features/league/device/benchmark/phone/vite.config.mts"
OTHER_WEEK = 16
# The desktop half's finished step 0 log: its references are the answers of its 30 cells.
DESKTOP_STEP0_SHA256 = "1d9fd4d4fa031333a5b673a872bef19440864eda018ff0d4e09815ed5734c47b"
# The squads the overall top 100 held going into that week.
OTHER_SQUADS = "fpl-elite-picks-20261216T020055Z-e0e00eb1f0cb"
OTHER_POPULATION = {
    "source_snapshot_id": CAPTURES[OTHER_WEEK],
    "projection_handoff_fingerprint": (
        "6bafd46d0119df98d221c29cd2d9121807349f76febf3265e061b8b9e1122bdf"
    ),
    "document_sha256": "d027e57f14bc88a56af11f724fabcef658f9e1d3e6b999ca96b9d48c20a150ef",
    "members_sha256": "ec2000a73b0d42d5fb7f9dc9bdc414b9a04f1af6b43acca2fc59e0d7ad8034a5",
}
# The page reads these from cells.json, so they are written down once.
SETTINGS: dict[str, Any] = {
    "window": WINDOW,
    "arm": "A",
    "budget": "transport",
    "seed": 0,
    "cap_seconds": TIMING_CAP_SECONDS,
    "rest_seconds": 10,
    "attempts": 5,
    "clock_slack_seconds": 1,
    "probe": {"count": 300_000_000, "warmup": 50_000_000},
}
# The kernel's full-rate time on the desktop half's processor, for this shorter probe.
DESKTOP_PROBE_MS = 1193.75 * SETTINGS["probe"]["count"] / 1_200_000_000
OTHERS = [f"gw{OTHER_WEEK}-other{ordinal}" for ordinal in range(1, MEMBERS + 1)]
GROUPS = {
    f"gw{WEEK}, own free transfers": [f"gw{WEEK}-member{n}-own" for n in range(1, MEMBERS + 1)],
    f"gw{WEEK}, no free transfer": [f"gw{WEEK}-member{n}-ft0" for n in range(1, MEMBERS + 1)],
    f"gw{OTHER_WEEK}, other managers": OTHERS,
}


def drawn(name: object) -> str:
    """A fixed order nobody chose: the SHA-256 of a name."""
    return sha256(f"phone:{name}".encode())


def declared_order() -> list[str]:
    """All 45 cells in a drawn order, so no group runs on a warmer phone than another."""
    return sorted((cell for cells in GROUPS.values() for cell in cells), key=drawn)


def other_managers(documents: dict[int, dict[str, Any]], codes: dict[int, int]) -> list[EntryPicks]:
    """The first managers in the drawn order who hold the squad their last week shows.

    The public document gives a squad, its bank and its value, not what each player cost,
    so the publication's own path for that case prices them: today's price for each player,
    and never more for the fifteen than the value stated. Every count of free transfers
    from 1 to 5 gives the same plans, so each manager has one.
    """
    held = [entry for entry, picks in documents.items() if picks["active_chip"] != "freehit"]
    chosen = []
    for entry in sorted(held, key=drawn)[:MEMBERS]:
        picks, history = documents[entry]["picks"], documents[entry]["entry_history"]
        squad = tuple(codes[int(pick["element"])] for pick in picks)
        chosen.append(
            EntryPicks(
                entry_id=entry,
                season=SEASON,
                gameweek=OTHER_WEEK - 1,
                squad=squad,
                starting_xi=squad[:11],
                captain=squad[[pick["is_captain"] for pick in picks].index(True)],
                vice_captain=squad[[pick["is_vice_captain"] for pick in picks].index(True)],
                bank_tenths=int(history["bank"]),
                free_transfers=1,
                squad_sell_value_tenths=int(history["value"]) - int(history["bank"]),
            )
        )
    return chosen


def other_problem(data: Path) -> tuple[dict[str, Any], dict[str, Any]]:  # pragma: no cover
    """The next gameweek's document with those managers' squads."""

    def managers(snapshot: CapturedSnapshot) -> list[EntryPicks]:
        documents = {
            int(found[1]): json.loads(payload)
            for name, payload in read_snapshot(data / "snapshots", OTHER_SQUADS).payloads.items()
            if (found := re.fullmatch(rf"entry-(\d+)-picks-gw{OTHER_WEEK - 1}\.json", name))
        }
        return other_managers(documents, capture_element_codes(snapshot.payloads))

    return captured_problem(data, OTHER_WEEK, MEMBERS, managers)


# The answer each cell must give.


def reference_of(
    plain: dict[str, Any] | None, rows: dict[str, Any] | None, service: dict[str, Any] | None
) -> tuple[dict[str, Any] | None, str | None]:
    """The desktop half's rule for a reference, on one cell: the plain model and the model
    with the budget rows are proved and give one answer, and the service does not disagree."""
    if plain is None or rows is None or not (complete(plain) and complete(rows)):
        return None, "no complete reference"
    unique = (plain.get("uniqueness") or {}).get("verdict") == "UNIQUE"
    mine, plan = four(plain.get("tiers")), answer_plan(plain)
    if mine != four(rows.get("tiers")) or (unique and plan != answer_plan(rows)):
        return None, "the model with the rows gives another answer"
    if service is not None and (
        service_identity(mine, plan, service, unique) not in SERVICE_AGREES
    ):
        return None, "the service gives another answer"
    return {"four": mine, "plan": plan, "unique": unique, "service": service}, None


def other_service_reference(data: str, member: int) -> dict[str, Any]:  # pragma: no cover
    """The unchanged service planner's answer for one of the other managers."""
    from tests.unit.device_horizon_pool_parity import rank_sums
    from tests.unit.device_horizon_reference import solve_reference

    problem, _ = other_problem(Path(data))
    capture = Path(data) / "snapshots" / CAPTURES[OTHER_WEEK]
    name = "bootstrap-static.json"
    meta = SnapshotMetadata(**json.loads((capture / "metadata.json").read_bytes()))
    payloads = {name: (capture / "payloads" / name).read_bytes()}
    rules = read_season_rules(CapturedSnapshot(meta, payloads), season="2026-27")
    entry = problem["members"][member]["entry"]
    answer = solve_reference(problem["document"], entry, rules, WINDOW)
    proved = answer["status"] == "OPTIMAL"
    tiers = rank_sums({"plan_weeks": answer["weeks"]}, problem["document"]) if proved else None
    return {"event": "service_reference", "cell": OTHERS[member], "tiers": tiers, **answer}


def other_references(
    data: Path, cells: dict[str, Any], processes: int
) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:  # pragma: no cover - opt-in
    """Untimed references of the other managers' cells, with every row they came from."""
    tasks = [
        {
            "command": {
                "command": "node-stages",
                "label": {"purpose": "reference", "cell": cell, "budget": budget},
                "run": {"request": request(cells[cell], index + 1), "arm": "A", "seed": 0}
                | {"budget": budget, "cap_seconds": REFERENCE_CAP_SECONDS},
                "uniqueness_cap_seconds": UNIQUENESS_CAP_SECONDS if budget == "plain" else None,
            }
        }
        for index, cell in enumerate(OTHERS)
        for budget in ("plain", "transport")
    ]
    log: list[dict[str, Any]] = []
    lock = threading.Lock()

    def emit(row: Any) -> None:
        with lock:
            log.append(row)

    with ThreadPoolExecutor(processes) as threads, ProcessPoolExecutor(2) as services:
        shares = [tasks[index::processes] for index in range(processes)]
        jobs = [threads.submit(node_worker, share, emit, BUILD_NAME) for share in shares]
        answers = [
            services.submit(other_service_reference, str(data), member) for member in range(MEMBERS)
        ]
        for job in jobs:
            job.result()
        log += [answer.result() for answer in answers]
    final, _ = final_samples(log)
    service = {row["cell"]: service_row(row) for row in log if row["event"] == "service_reference"}
    references, problems = {}, []
    for cell in OTHERS:
        plain, rows = (final.get(("reference", cell, budget)) for budget in ("plain", "transport"))
        references[cell], problem = reference_of(plain, rows, service.get(cell))
        if problem:
            problems.append(f"{cell}: {problem}")
    return references, problems, log


def output(*command: str, folder: Path = ROOT) -> bytes:  # pragma: no cover - opt-in
    return subprocess.run(command, cwd=folder, check=True, capture_output=True).stdout


def prepare(args: argparse.Namespace) -> None:  # pragma: no cover - opt-in
    if output("git", "status", "--porcelain").strip():
        raise ValueError("Freeze a clean source head before the page is prepared")
    head = output("git", "rev-parse", "HEAD").decode().strip()
    desktop, _, fingerprint = population(args.data)
    problems = population_problems(fingerprint)
    if sha256(args.step0.read_bytes()) != DESKTOP_STEP0_SHA256:
        problems.append("--step0 is not the desktop half's step 0 log")
    problem, provenance = other_problem(args.other_data)
    digests = "".join(member["entry_sha256"] for member in provenance["members"])
    provenance["members_sha256"] = sha256(digests.encode())
    problems += [
        f"gw{OTHER_WEEK} {key}: declared {value}, found {provenance[key]}"
        for key, value in OTHER_POPULATION.items()
        if provenance[key] != value
    ]
    if problems:
        raise ValueError("The page is not prepared:\n- " + "\n- ".join(problems))
    cells = {cell: desktop[cell] for cell in declared_order() if cell not in OTHERS}
    for cell, member in zip(OTHERS, problem["members"], strict=True):
        cells[cell] = {"document": problem["document"], "entry": member["entry"]}
    web = ROOT / "web"
    output("node", str(CONTROLLER), "build", *build_arguments(BUILD_NAME), folder=web)
    output("node", "node_modules/vite/bin/vite.js", "build", "--config", PAGE_CONFIG, folder=web)
    step0 = [json.loads(line) for line in args.step0.read_text(encoding="utf-8").splitlines()]
    references = {
        cell: reference
        for cell, reference in step0_summary(step0)["references"].items()
        if cell in cells
    }
    others, missing, log = other_references(args.other_data, cells, args.processes)
    references |= others
    (FOLDER / "references.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in log), encoding="utf-8", newline="\n"
    )
    if missing or any(references.get(cell) is None for cell in cells):
        raise ValueError("A cell has no reference:\n- " + "\n- ".join(missing))
    document = {
        "head": head,
        "settings": SETTINGS,
        "documents": {
            f"gw{WEEK}": next(iter(desktop.values()))["document"],
            f"gw{OTHER_WEEK}": problem["document"],
        },
        "cells": [
            {"cell": cell, "document": cell.split("-")[0], "entry": cells[cell]["entry"]}
            for cell in declared_order()
        ],
    }
    site = FOLDER / "site"
    if args.head:
        index = (site / "index.html").read_text(encoding="utf-8")
        head_end = args.head.read_text(encoding="utf-8") + "</head>"
        (site / "index.html").write_text(
            index.replace("</head>", head_end), encoding="utf-8", newline="\n"
        )
    (site / "cells.json").write_text(
        json.dumps(document, separators=(",", ":")), encoding="utf-8", newline="\n"
    )
    prepared = {
        "repository_commit": head,
        "declaration": DECLARATION,
        "declaration_sha256": sha256(output("git", "show", f"HEAD:{DECLARATION}")),
        "settings": SETTINGS,
        "order": declared_order(),
        "populations": {
            f"gw{WEEK}": fingerprint,
            f"gw{OTHER_WEEK}": {"squads_snapshot_id": OTHER_SQUADS, **provenance},
        },
        "references": references,
        "references_sha256": sha256((FOLDER / "references.jsonl").read_bytes()),
        "site_sha256": worker_files(site),
    }
    (FOLDER / "prepared.json").write_text(
        json.dumps(prepared, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{len(cells)} cells ready in {site}")


# The reading.


def counted(attempt: dict[str, Any]) -> bool:
    """An attempt that reported and is not void settles its cell, whatever it found."""
    return bool(attempt.get("reported_at")) and not attempt.get("void")


def faults(attempt: dict[str, Any], reference: dict[str, Any]) -> list[str]:
    """Why a counted attempt is not a pass."""
    found = []
    if not complete(attempt):
        found.append("not proved")
    elif identity(attempt, reference) != "equal":
        found.append("another answer")
    if not max(attempt["elapsed_seconds"], attempt["clock_seconds"]) < ADMISSION_LINE_SECONDS:
        found.append("not under 60 seconds")
    return found


def spread(values: Iterable[float]) -> dict[str, float] | None:
    ordered = sorted(values)
    if not ordered:
        return None
    return {"median": round(statistics.median(ordered), 2), "largest": round(ordered[-1], 2)}


def reading(prepared: dict[str, Any], attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """The declared outcome of one phone and what is reported beside it."""
    by_cell: dict[str, list[dict[str, Any]]] = {cell: [] for cell in prepared["order"]}
    for attempt in sorted(attempts, key=lambda row: int(row["attempt"])):
        if attempt.get("reported_at") and attempt["head"] != prepared["repository_commit"]:
            raise ValueError(f"{attempt['cell']} ran on another page than the prepared one")
        by_cell[attempt["cell"]].append(attempt)
    cells: dict[str, Any] = {}
    for cell, mine in by_cell.items():
        settled = next((attempt for attempt in mine if counted(attempt)), None)
        row: dict[str, Any] = {
            "verdict": "not determined",
            "set_aside": [attempt.get("void") or "lost" for attempt in mine if attempt != settled],
        }
        if settled is not None:
            found = faults(settled, prepared["references"][cell])
            probe = settled.get("probe") or {}
            row |= {
                "verdict": "fail" if found else "pass",
                "faults": found,
                "seconds": round(settled["elapsed_seconds"], 3),
                "stage_seconds": [
                    round(stage["seconds"], 3) for stage in (settled.get("records") or [])[:4]
                ],
                "probe_ms": probe.get("milliseconds"),
                "started_at": settled["started_at"],
            }
        cells[cell] = row
    verdicts = [row["verdict"] for row in cells.values()]
    outcome = "disagrees" if "fail" in verdicts else "agrees"
    if outcome == "agrees" and "not determined" in verdicts:
        outcome = "not determined"
    probes = [row["probe_ms"] for row in cells.values() if row.get("probe_ms")]
    groups = {}
    for name, members in GROUPS.items():
        rows = [cells[cell] for cell in members]
        groups[name] = {
            "passes": sum(row["verdict"] == "pass" for row in rows),
            "fails": sum(row["verdict"] == "fail" for row in rows),
            "cells": len(rows),
            "seconds": spread(row["seconds"] for row in rows if "seconds" in row),
        }
    return {
        "outcome": outcome,
        "groups": groups,
        "kernel": None
        if not probes
        else {
            "median_ms": round(statistics.median(probes), 1),
            "largest_ms": round(max(probes), 1),
            "times_the_desktop": round(statistics.median(probes) / DESKTOP_PROBE_MS, 2),
        },
        "cells": cells,
    }


def read(args: argparse.Namespace) -> None:  # pragma: no cover - opt-in record builder
    prepared = json.loads(args.prepared.read_text(encoding="utf-8"))
    attempts = [json.loads(line) for line in args.log.read_text(encoding="utf-8").splitlines()]
    record = {
        "contract_version": "device_window_phone_w3_v1",
        **{key: value for key, value in prepared.items() if key != "references"},
        "log_sha256": hashlib.sha256(args.log.read_bytes()).hexdigest(),
        "phone": json.loads(args.phone.read_text(encoding="utf-8")),
        "model": args.model,
        **reading(prepared, attempts),
    }
    args.output.write_text(
        json.dumps(record, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )
    print(record["outcome"], json.dumps(record["groups"], indent=1))


def main() -> None:  # pragma: no cover - opt-in
    parser = argparse.ArgumentParser(description=__doc__)
    plans = parser.add_subparsers(dest="plan", required=True)
    page = plans.add_parser("prepare")
    page.add_argument("--data", type=Path, required=True, help="the main checkout's data")
    page.add_argument("--other-data", type=Path, required=True, help="the next week's capture")
    page.add_argument("--step0", type=Path, required=True, help="the desktop half's step 0 log")
    page.add_argument(
        "--head", type=Path, help="what the page's host needs in its head, such as its store"
    )
    page.add_argument("--processes", type=int, default=4)
    page.set_defaults(run=prepare)
    record = plans.add_parser("read")
    record.add_argument("--prepared", type=Path, default=FOLDER / "prepared.json")
    record.add_argument("--log", type=Path, required=True, help="one stored attempt per line")
    record.add_argument("--phone", type=Path, required=True, help="what the phone said of itself")
    record.add_argument("--model", required=True, help="the phone's model, as its owner names it")
    record.add_argument("--output", type=Path, required=True)
    record.set_defaults(run=read)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()

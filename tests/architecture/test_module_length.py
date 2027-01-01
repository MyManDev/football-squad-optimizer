"""No module of the package is longer than `LIMIT` lines, beyond the ones listed.

A module that long holds more than one thing, and whoever reads it has to hold all of them.
Every Python file under `src/squadopt` is counted by its lines. A module over the limit fails
unless `LONG` names it.

`LONG` holds the modules that are over the limit today, each with a ceiling: its length when it
was listed, rounded up to the next hundred. A listed module may not pass its ceiling, so what is
long stops growing and what is added goes beside it. A listed module that is back under the
limit fails until its line is struck, so the list only shrinks. No line is added. This is the
ratchet rule of ADR 0010 (Decision 4), applied to length.
"""

from __future__ import annotations

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"

#: The most lines a module of the package holds.
LIMIT = 1000

#: The modules over the limit today, each with the length it may not pass.
LONG: dict[str, int] = {
    "squadopt/application/advice.py": 2200,
    "squadopt/application/advice_record.py": 1300,
    "squadopt/application/league_publication.py": 1200,
    "squadopt/application/league_views.py": 1800,
    "squadopt/application/scoreboard.py": 1500,
    "squadopt/application/weekly_suggestion_eval.py": 1600,
    "squadopt/data/payloads/fpl_live.py": 2600,
    "squadopt/experiments/crowd_gap_two_by_two.py": 1200,
    "squadopt/experiments/crowd_transfer.py": 1100,
    "squadopt/experiments/football_unit_experiment.py": 1100,
    "squadopt/experiments/season_chain.py": 1100,
    "squadopt/features/football_load_inputs.py": 1300,
    "squadopt/features/football_phase_inputs.py": 1100,
    "squadopt/features/football_tactical_inputs.py": 1200,
    "squadopt/features/rotation_evidence.py": 1100,
    "squadopt/live/ledger.py": 1300,
    "squadopt/live/transfers.py": 1800,
    "squadopt/planning/optimizer.py": 2500,
    "squadopt/platform/advice_read.py": 1200,
    "squadopt/platform/advice_worker.py": 1200,
    "squadopt/platform/club_news_fetch.py": 1200,
    "squadopt/platform/weekly_operations.py": 1800,
    "squadopt/platform/weekly_schedule.py": 1800,
    "squadopt/prediction/component_models.py": 1200,
    "squadopt/scenarios/components.py": 1800,
    "squadopt/scenarios/official_score_optimization.py": 1400,
}


def _lines() -> dict[str, int]:
    return {
        path.relative_to(SOURCE_ROOT).as_posix(): path.read_text(encoding="utf-8").count("\n")
        for path in sorted((SOURCE_ROOT / "squadopt").rglob("*.py"))
    }


LINES = _lines()


def test_the_modules_are_counted() -> None:
    # The count is of real files, so the empty lists below are findings.
    assert len(LINES) > 400
    assert LINES["squadopt/planning/optimizer.py"] > LIMIT


def test_no_module_is_over_the_limit_beyond_the_listed_ones() -> None:
    over = {name: lines for name, lines in LINES.items() if lines > LIMIT and name not in LONG}
    assert over == {}


def test_no_listed_module_is_back_under_the_limit_or_gone() -> None:
    short = sorted(name for name in LONG if LINES.get(name, 0) <= LIMIT)
    assert short == []


def test_no_listed_module_passes_its_ceiling() -> None:
    grown = {
        name: (LINES[name], ceiling)
        for name, ceiling in LONG.items()
        if name in LINES and LINES[name] > ceiling
    }
    assert grown == {}

"""The forecast record's backfill reads a small git history built here; no network."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from scripts.backfill_forecast_record import PublishedTable, backfill, main, published_tables

from squadopt.application.forecast_record import (
    check_forecast_record,
    forecast_record_schema,
)

LEAGUE = 77
SEASON = "2026-27"
DATA = Path("web/public/data")
DEADLINES = {6: "2026-10-10T10:00:00Z", 7: "2026-10-17T10:00:00Z"}


def git(repository: Path, *arguments: str, when: str | None = None) -> str:
    environment = None
    if when is not None:
        environment = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    completed = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return completed.stdout.strip()


def envelope(gameweek: int, stamp: str, capture: str, players: list[dict[str, Any]]) -> str:
    return json.dumps(
        {
            "contract_version": "provisional_league_ui_v1",
            "generated_at_utc": stamp,
            "source_kind": "live",
            "payload": {
                "season": SEASON,
                "gameweek": gameweek,
                "source_snapshot_id": capture,
                "players": players,
            },
        }
    )


def player(code: int, points: float, element: int | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": code,
        "name": f"Player Number {code}",
        "short_name": f"P{code}",
        "team": "Arsenal",
        "position": "DEF",
        "expected_points": points,
    }
    if element is not None:
        row["element_id"] = element
    return row


def publish(
    repository: Path,
    gameweek: int,
    stamp: str,
    capture: str,
    points: dict[int, float],
    *,
    own_table: bool = False,
    fixtures: bool = True,
) -> str:
    """Commit one site publication: the league's table, and the fixture list beside it."""

    data = repository / DATA
    table = data / "leagues" / str(LEAGUE) / "device-plan.json"
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text(
        envelope(gameweek, stamp, capture, [player(code, value) for code, value in points.items()]),
        encoding="utf-8",
    )
    if own_table:
        own = data / "device" / capture / "device-plan.json"
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(
            envelope(
                gameweek,
                stamp,
                capture,
                [player(code, value, element=code - 100) for code, value in points.items()],
            ),
            encoding="utf-8",
        )
    listed = [{"gameweek": week, "deadline_utc": deadline} for week, deadline in DEADLINES.items()]
    (data / "fixtures.json").write_text(
        json.dumps({"payload": {"gameweeks": listed if fixtures else []}}), encoding="utf-8"
    )
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "-m", f"site: gw{gameweek} at {stamp}", when=stamp)
    return git(repository, "rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "-q", "-b", "develop")
    git(root, "config", "user.email", "site@example.invalid")
    git(root, "config", "user.name", "Site")
    git(root, "config", "commit.gpgsign", "false")
    return root


def test_each_week_takes_the_last_table_committed_before_its_deadline(repository: Path) -> None:
    publish(repository, 6, "2026-10-09T06:00:00Z", "fpl-live-a", {101: 1.0, 102: 2.0})
    last = publish(repository, 6, "2026-10-10T06:00:00Z", "fpl-live-b", {101: 1.5, 102: 2.5})
    # A republish after the deadline, a commit with no deadline to read, and the next week
    # from the capture's own table, which names each player's element.
    late = publish(repository, 6, "2026-10-10T11:00:00Z", "fpl-live-c", {101: 9.0, 102: 9.0})
    blind = publish(repository, 7, "2026-10-14T06:00:00Z", "fpl-live-d", {101: 7.0}, fixtures=False)
    publish(
        repository,
        7,
        "2026-10-16T06:00:00Z",
        "fpl-live-e",
        {101: 3.0, 103: 4.0},
        own_table=True,
    )

    payload, lines = backfill(
        None, published_tables(repository, "develop", LEAGUE, season=SEASON), season=SEASON
    )

    assert [row["gameweek"] for row in payload["gameweeks"]] == [6, 7]
    six, seven = payload["gameweeks"]
    assert six["expected_scaled"] == [1500, 2500, None]
    assert (six["forecast_snapshot_id"], six["deadline_utc"]) == ("fpl-live-b", DEADLINES[6])
    assert seven["expected_scaled"] == [3000, None, 4000]
    assert seven["forecast_snapshot_id"] == "fpl-live-e"
    assert [row["element_id"] for row in payload["players"]] == [1, None, 3]
    assert six["actual"] is None and seven["actual"] is None
    assert len(lines) == 5
    assert lines[1].startswith(f"  expected  {last[:9]}")
    assert lines[2].startswith(f"  kept      {late[:9]}")
    assert lines[3].startswith(f"  skipped   {blind[:9]}: gameweek 7 has no deadline")


def test_an_existing_record_is_extended_and_keeps_its_later_forecast() -> None:
    def tables() -> Any:
        yield PublishedTable(
            "a" * 40,
            "2026-10-09T06:00:00Z",
            DEADLINES[6],
            json.loads(envelope(6, "", "fpl-live-a", [player(101, 1.0)]))["payload"],
        )
        yield "bbbbbbbbb: no table"

    existing, _ = backfill(None, tables(), season=SEASON)
    existing["gameweeks"][0].update(
        forecast_generated_at_utc="2026-10-10T06:00:00Z", expected_scaled=[1500]
    )
    payload, lines = backfill(existing, tables(), season=SEASON)
    assert payload["gameweeks"][0]["expected_scaled"] == [1500]
    assert lines[0].startswith("  kept    ") and lines[1] == "  skipped   bbbbbbbbb: no table"


def test_the_command_writes_the_record_and_its_schema(
    repository: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    publish(repository, 6, "2026-10-10T06:00:00Z", "fpl-live-b", {101: 1.5, 102: 2.5})
    monkeypatch.chdir(repository)
    arguments = ["--league", str(LEAGUE), "--revision", "develop"]
    target = repository / DATA / SEASON / "forecast-record.json"

    assert main([*arguments, "--dry-run"]) == 0
    assert not target.exists()
    assert "Dry run: nothing written." in capsys.readouterr().out

    assert main(arguments) == 0
    body = target.read_bytes()
    assert b"\r\n" not in body
    document = json.loads(body)
    # The same history writes the same bytes: the stamp is the revision's commit time.
    assert document["generated_at_utc"] == "2026-10-10T06:00:00Z"
    assert check_forecast_record(document)["gameweeks"][0]["expected_scaled"] == [1500, 2500]
    schema = repository / DATA / "schema" / "forecast_record_v1.schema.json"
    assert json.loads(schema.read_text("utf-8")) == forecast_record_schema()
    assert main(arguments) == 0 and target.read_bytes() == body

    assert main(["--league", str(LEAGUE), "--revision", "no-such-branch"]) == 1
    assert "backfill_forecast_record failed" in capsys.readouterr().err


def test_the_committed_record_is_the_one_the_page_can_read() -> None:
    document = json.loads((DATA / SEASON / "forecast-record.json").read_bytes())
    payload = check_forecast_record(document)
    assert payload["season"] == SEASON
    shipped = json.loads((DATA / "schema" / "forecast_record_v1.schema.json").read_text("utf-8"))
    assert shipped == forecast_record_schema()

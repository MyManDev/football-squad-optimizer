import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts import _prospective_price_manifest as manifest
from scripts import measure_prospective_real_squad_price as runner


def write(tree: Path, name: str, payload: dict) -> None:
    file = tree / name
    file.parent.mkdir(parents=True, exist_ok=True)
    envelope = {"league_id": 352490, "season": "2026-27", **payload}
    file.write_text(json.dumps({"payload": envelope}), encoding="utf-8")


def listing(tree, entries, through):
    write(
        tree,
        "members.json",
        {
            "members": [{"entry_id": e} for e in entries],
            "scored_gameweek": through,
            "gameweek": through + 1,
        },
    )


def record(gw, *, settled=True):
    return {
        "gameweek": gw,
        "status": "available" if settled else "unsettled",
        "advice_snapshot_id": f"decision-{gw}",
        "advice_sha256": "advice",
        "advice_captured_at_utc": "2026-12-11T10:00:00Z",
        "deadline_utc": "2026-12-12T13:30:00Z",
        "outcome_captured_at_utc": "2027-03-01T10:00:00Z" if settled else None,
        "outcome_snapshot_id": f"settled-{gw}" if settled else None,
    }


def test_terminal_publication_required_before_opening_histories_or_reading_scores(tmp_path):
    listing(tmp_path, [100], 23)
    with pytest.raises(ValueError, match=r"Wait.*GW24"):
        manifest.window_members(tmp_path, [tmp_path], manifest.PROSPECTIVE)
    with pytest.raises(ValueError, match="ten-week window"):
        manifest.window_members(tmp_path, [tmp_path], range(15, 18))


def test_archived_advice_preserves_departed_members_using_official_week_outcomes(
    tmp_path, monkeypatch
):
    current, old = tmp_path / "current", tmp_path / "archived"
    listing(current, [100], 24)
    listing(old, [100, 200], 16)
    write(
        current, "history/100.json", {"entry_id": 100, "weeks": [record(g) for g in range(15, 25)]}
    )
    write(old, "history/100.json", {"entry_id": 100, "weeks": [record(15)]})
    write(
        old,
        "history/200.json",
        {"entry_id": 200, "weeks": [record(g, settled=False) for g in (15, 16, 17)]},
    )
    monkeypatch.setattr(
        manifest,
        "captured_members",
        lambda _, capture: frozenset({100, 200} if int(capture.split("-")[1]) <= 17 else {100}),
    )
    with pytest.raises(ValueError, match=r"Incomplete.*GW15"):
        manifest.window_members(tmp_path, [current], manifest.PROSPECTIVE)
    selected = manifest.window_members(tmp_path, [current, old], manifest.PROSPECTIVE)
    assert len(selected) == 13
    assert [(r.gameweek, r.outcome_capture) for r in selected if r.entry == 200] == [
        (15, "settled-15"),
        (16, "settled-16"),
        (17, "settled-17"),
    ]


def test_no_lineup_is_solved_until_every_official_capture_validates(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "window_members", lambda *_: [])

    def cohorts(*_):
        yield SimpleNamespace(gameweek=15)
        raise ValueError("Final gameweek is not officially settled")

    monkeypatch.setattr(runner, "load_cohorts", cohorts)
    monkeypatch.setattr(runner, "score_week", lambda *_: pytest.fail("Interim solve"))
    with pytest.raises(ValueError, match="not officially settled"):
        runner.measure(tmp_path, [tmp_path], replay=False)


def test_member_list_blocks_an_omitted_decision_even_if_his_capture_is_absent(
    tmp_path, monkeypatch
):
    final, dated = tmp_path / "final", tmp_path / "dated"
    listing(final, [100], 24)
    listing(dated, [100, 200], 14)
    write(final, "history/100.json", {"entry_id": 100, "weeks": [record(g) for g in range(15, 25)]})
    write(dated, "history/100.json", {"entry_id": 100, "weeks": [record(15, settled=False)]})
    write(dated, "history/200.json", {"entry_id": 200, "weeks": []})
    monkeypatch.setattr(manifest, "captured_members", lambda *_: frozenset({100}))
    with pytest.raises(ValueError, match=r"Incomplete.*GW15"):
        manifest.window_members(tmp_path, [final, dated], manifest.PROSPECTIVE)

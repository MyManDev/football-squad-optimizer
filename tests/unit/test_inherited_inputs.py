"""Bounded archive reads, authenticated openings and separation of the market from outcomes."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from squadopt.experiments import inherited_inputs as inputs


@pytest.mark.parametrize("season", ["2020-21", "not-a-season", "2026-27"])
def test_rejects_other_populations_before_opening_any_file(tmp_path: Path, season: str) -> None:
    with pytest.raises(ValueError, match="four development seasons"):
        inputs.load_inherited_folds(tmp_path, tmp_path, tmp_path, season=season)


def test_reads_only_named_development_witnesses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inputs, "FOLDS", (("2021-22", 2),))
    plan = {"starting_xi": [1], "bench": [2], "captain": 1, "vice_captain": 2}
    row = {
        "side": "development",
        "season": "2021-22",
        "gameweek": 2,
        "witnesses": {"observed": plan},
    }
    record = tmp_path / "decisions.json"
    text = json.dumps({"decisions": [row]}, indent=2).rsplit("    }", 1)[0]
    record.write_bytes(text.encode() + b"    },\n    \xffnot a development decision")
    assert list(inputs._archived_roles(record)) == [((1,), (2,), 1, 2)]


def _synthetic_inputs(root: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    season = "2021-22"
    monkeypatch.setattr(inputs, "FOLDS", ((season, 2), (season, 3)))
    years = root / "archive" / "data" / season
    (years / "gws").mkdir(parents=True)
    development, plans = root / "markets", root / "plans"
    development.mkdir()
    plans.mkdir()
    fixtures = pd.DataFrame({"id": [1, 2, 3], "event": [1, 2, 3], "finished": True})
    fixtures.to_csv(years / "fixtures.csv", index=False)
    pd.DataFrame({"id": range(1, 18), "code": range(1, 18)}).to_csv(
        years / "players_raw.csv", index=False
    )
    positions = 2 * ["GK"] + 5 * ["DEF"] + 5 * ["MID"] + 3 * ["FWD"] + ["DEF", "MID"]
    sheet = []
    for gw in (1, 2, 3):
        ids = [*range(1, 16), *({1: [], 2: [16], 3: [17]}[gw])]
        for i in ids:
            sheet.append(
                dict(
                    element=i,
                    round=gw,
                    fixture=gw,
                    position=positions[i - 1],
                    minutes=90,
                    total_points=1,
                    yellow_cards=0,
                    red_cards=0,
                    value=50,
                )
            )
    sheet.append(dict(sheet[0]))  # one duplicated fixture, still one appearance
    pd.DataFrame(sheet).to_csv(years / "gws" / "merged_gw.csv", index=False)
    xi, bench = [1, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14], [2, 7, 12, 15]
    digest = hashlib.sha256()
    for gw in (2, 3):
        ids = list(range(1, 17)) if gw == 2 else list(range(1, 16))
        frame = pd.DataFrame(
            {
                "player_id": ids,
                "name": [f"P{i}" for i in ids],
                "team_id": [i % 10 for i in ids],
                "position": [positions[i - 1] for i in ids],
                "price_tenths": 50,
                "expected_points": 2.5,
                "total_points": 1,
                "minutes": 90,
                "card_participation": False,
            }
        )
        key = f"{season}-gw{gw:02d}"
        raw = frame.to_csv(index=False, lineterminator="\n").encode()
        (development / f"{key}.csv").write_bytes(raw)
        digest.update(f"{key} {hashlib.sha256(raw).hexdigest()}\n".encode())
        (plans / f"{key}.json").write_text(
            json.dumps(dict(fold=key, xi=xi, bench=bench, captain=1, vice=3))
        )
    monkeypatch.setattr(inputs, "FOLD_INPUTS_SHA256", digest.hexdigest())
    roles = [[season, gw, xi, bench, 1, 3] for gw in (2, 3)]
    monkeypatch.setattr(
        inputs,
        "OPENING_PLANS_SHA256",
        hashlib.sha256(json.dumps(roles, separators=(",", ":")).encode()).hexdigest(),
    )
    monkeypatch.setattr(
        inputs, "OPENING_SCORES_SHA256", {season: hashlib.sha256(b"[[2,12],[3,12]]").hexdigest()}
    )
    return development, plans, root / "archive"


def test_outside_pool_settlements_never_enter_the_market(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _synthetic_inputs(tmp_path, monkeypatch)
    first, second = inputs.load_inherited_folds(*paths, season="2021-22")
    assert (first.opening_score, second.opening_score) == (12, 12)
    assert list(first.market.loc[~first.market.price_known, "player_id"]) == [16]
    assert second.market.price_known.all()
    assert set(second.market.player_id) == set(range(1, 16))
    assert not set(inputs.OUTCOMES[1:]).intersection(second.market.columns)
    results = second.outcomes.set_index("player_id")
    assert (results.loc[16, "total_points"], results.loc[16, "minutes"]) == (0, 0)
    assert (results.loc[17, "total_points"], results.loc[17, "minutes"]) == (1, 90)
    monkeypatch.setattr(inputs, "OPENING_SCORES_SHA256", {"2021-22": ""})
    with pytest.raises(ValueError, match="archived weekly scores"):
        inputs.load_inherited_folds(*paths, season="2021-22")


def test_missing_fixture_disallows_zero_imputation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _synthetic_inputs(tmp_path, monkeypatch)
    with (paths[2] / "data" / "2021-22" / "fixtures.csv").open("a") as stream:
        stream.write("4,3,True\n")
    with pytest.raises(ValueError, match="fixture sheets are incomplete"):
        inputs.load_inherited_folds(*paths, season="2021-22")

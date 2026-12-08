import json
from pathlib import Path

import jsonschema

from squadopt.application.league_publication import write_player_figures
from squadopt.application.player_figures import player_figures
from squadopt.contracts.league_tree import device_plan_path, player_figures_path
from squadopt.platform.storage.league_document_writer import LEAGUE_DOCUMENT_WRITER

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "docs/contracts/player_figures_v1.schema.json").read_text("utf-8")
)


def bootstrap(elements: object) -> bytes:
    return json.dumps({"elements": elements}).encode("utf-8")


def element(identifier: int, **fields: object) -> dict[str, object]:
    return {"id": identifier, "total_points": 10, "selected_by_percent": "1.5", **fields}


def test_the_figures_are_the_game_s_own_in_element_order() -> None:
    document = player_figures(
        bootstrap(
            [
                element(7, total_points=88, selected_by_percent="12.3"),
                element(3, total_points=-2, selected_by_percent="0.0"),
                element(5, total_points=0, selected_by_percent=100),
            ]
        ),
        season="2026-27",
        snapshot_id="cap",
    )
    assert document == {
        "contract_version": "player_figures_v1",
        "season": "2026-27",
        "source_snapshot_id": "cap",
        "players": [
            {"element_id": 3, "total_points": -2, "selected_by_tenths": 0},
            {"element_id": 5, "total_points": 0, "selected_by_tenths": 1000},
            {"element_id": 7, "total_points": 88, "selected_by_tenths": 123},
        ],
    }
    jsonschema.validate(document, SCHEMA)


def test_an_element_without_a_figure_has_no_row() -> None:
    document = player_figures(
        bootstrap(
            [
                element(1),
                element(1, total_points=99),  # the id a second time
                element(2, total_points=None),
                element(3, total_points=True),
                element(4, selected_by_percent="many"),
                element(5, selected_by_percent="101.0"),
                element(6, selected_by_percent="-1"),
                element(0),
                {"total_points": 4, "selected_by_percent": "2.0"},
                "not a record",
            ]
        ),
        season="2026-27",
        snapshot_id="cap",
    )
    assert document is not None
    assert document["players"] == [{"element_id": 1, "total_points": 10, "selected_by_tenths": 15}]


def test_a_bootstrap_that_states_no_figure_gives_no_document() -> None:
    for payload in (b"not json", b"[]", b"{}", bootstrap("none"), bootstrap([{"id": 1}])):
        assert player_figures(payload, season="2026-27", snapshot_id="cap") is None


def test_the_figures_stand_beside_the_capture_s_table() -> None:
    assert player_figures_path("cap").as_posix() == "device/cap/player-figures.json"
    assert player_figures_path("cap").parent == device_plan_path("cap").parent


def test_the_file_is_written_once_and_replaced_only_when_the_payload_differs(
    tmp_path: Path,
) -> None:
    payload = player_figures(bootstrap([element(1)]), season="2026-27", snapshot_id="cap")
    assert payload is not None
    first = write_player_figures(
        tmp_path,
        "cap",
        payload,
        generated_at_utc="2026-08-27T10:00:00Z",
        document_writer=LEAGUE_DOCUMENT_WRITER,
    )
    assert first == tmp_path / "device" / "cap" / "player-figures.json"
    written = json.loads(first.read_text(encoding="utf-8"))
    assert written == {
        "contract_version": "provisional_league_ui_v1",
        "generated_at_utc": "2026-08-27T10:00:00Z",
        "source_kind": "live",
        "payload": payload,
    }
    # A second league of the run finds the same payload and leaves the first stamp.
    write_player_figures(
        tmp_path,
        "cap",
        payload,
        generated_at_utc="2026-08-27T11:00:00Z",
        document_writer=LEAGUE_DOCUMENT_WRITER,
    )
    assert json.loads(first.read_text(encoding="utf-8")) == written
    # A file from another build of the capture is replaced.
    other = {**payload, "players": [{**payload["players"][0], "total_points": 11}]}
    write_player_figures(
        tmp_path,
        "cap",
        other,
        generated_at_utc="2026-08-27T12:00:00Z",
        document_writer=LEAGUE_DOCUMENT_WRITER,
    )
    replaced = json.loads(first.read_text(encoding="utf-8"))
    assert replaced["payload"] == other and replaced["generated_at_utc"] == "2026-08-27T12:00:00Z"
    first.write_text("not json", encoding="utf-8")
    write_player_figures(
        tmp_path,
        "cap",
        payload,
        generated_at_utc="2026-08-27T13:00:00Z",
        document_writer=LEAGUE_DOCUMENT_WRITER,
    )
    assert json.loads(first.read_text(encoding="utf-8"))["payload"] == payload

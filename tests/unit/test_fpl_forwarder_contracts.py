"""The FPL forwarder's documents have closed schemas and synthetic examples (#980, ADR 0012).

The forwarder in `workers/fpl-proxy` answers `fpl_league_standings_v1` and
`fpl_entry_bundle_v1`. Its node tests build both from synthetic FPL-shaped answers and require
the result to equal the committed examples; this test holds the examples to the schemas with
jsonschema itself, and holds the bundle's member week to `week_live_v1`'s, so the block a
bundle carries is the block the live scorer reads.
"""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

CONTRACTS = Path(__file__).resolve().parents[2] / "docs" / "contracts"


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


STANDINGS = _load("fpl_league_standings_v1.schema.json")
STANDINGS_EXAMPLES = _load("fpl_league_standings_v1.examples.json")
BUNDLE = _load("fpl_entry_bundle_v1.schema.json")
BUNDLE_EXAMPLES = _load("fpl_entry_bundle_v1.examples.json")
SEASON = _load("fpl_entry_season_v1.schema.json")
SEASON_EXAMPLES = _load("fpl_entry_season_v1.examples.json")
SEASONS = _load("fpl_entry_seasons_v1.schema.json")
SEASONS_EXAMPLES = _load("fpl_entry_seasons_v1.examples.json")
SQUADS = _load("fpl_week_squads_v1.schema.json")
SQUADS_EXAMPLES = _load("fpl_week_squads_v1.examples.json")
EVENTS = _load("fpl_events_v1.schema.json")
EVENTS_EXAMPLES = _load("fpl_events_v1.examples.json")
WEEK_LIVE = _load("week_live_v1.schema.json")


def _validator(schema: dict) -> Draft202012Validator:
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


@pytest.mark.parametrize("name", sorted(STANDINGS_EXAMPLES))
def test_standings_examples_match_the_schema(name):
    example = STANDINGS_EXAMPLES[name]
    _validator(STANDINGS).validate(example)
    assert example["contract_version"] == "fpl_league_standings_v1"
    assert example["league"]["scoring"] == "classic"
    ranks = [row["rank_sort"] for row in example["results"]]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)


def test_standings_pages_are_one_league_continued():
    first, last = STANDINGS_EXAMPLES["first_page"], STANDINGS_EXAMPLES["last_page"]
    assert first["league"] == last["league"]
    assert (first["page"], first["has_next"]) == (1, True)
    assert (last["page"], last["has_next"]) == (2, False)
    assert first["last_updated_data"] == last["last_updated_data"]


@pytest.mark.parametrize("name", sorted(BUNDLE_EXAMPLES))
def test_bundle_examples_match_the_schema(name):
    example = BUNDLE_EXAMPLES[name]
    _validator(BUNDLE).validate(example)
    assert example["contract_version"] == "fpl_entry_bundle_v1"
    assert example["entry"]["id"] == example["entry_id"]
    weeks = [picks["entry_history"]["event"] for picks in example["picks"]]
    assert weeks == sorted(set(weeks))
    assert max(weeks) == example["gameweek"] - 1
    for picks in example["picks"]:
        assert sorted(row["position"] for row in picks["picks"]) == list(range(1, 16))


def test_bundle_examples_cover_the_free_hit_walk_back_and_a_late_joiner():
    walk = BUNDLE_EXAMPLES["free_hit_walk_back"]
    assert [picks["entry_history"]["event"] for picks in walk["picks"]] == [1, 8, 9]
    assert [picks["active_chip"] for picks in walk["picks"]] == [None, None, "freehit"]
    late = BUNDLE_EXAMPLES["late_joiner"]
    assert late["entry"]["started_event"] == 4
    assert [picks["entry_history"]["event"] for picks in late["picks"]] == [9]
    held = late["picks"][0]
    substitution = held["automatic_subs"][0]
    position = {row["element"]: row["position"] for row in held["picks"]}
    # FPL's own positions are kept in the picks; the member week names the deadline's order.
    assert position[substitution["element_in"]] <= 11 < position[substitution["element_out"]]
    order = late["current_week"]["pick_order"]
    assert order.index(substitution["element_out"]) < 11 <= order.index(substitution["element_in"])


def test_the_bundle_member_week_is_week_live_v1s():
    for name in ("memberWeek", "id", "gameweek"):
        assert BUNDLE["$defs"][name] == WEEK_LIVE["$defs"][name], name
    member = {"$ref": "#/$defs/memberWeek", "$defs": WEEK_LIVE["$defs"]}
    for example in BUNDLE_EXAMPLES.values():
        Draft202012Validator(member).validate(example["current_week"])
        assert example["current_week"]["entry_id"] == example["entry_id"]


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item.update(contract_version="fpl_league_standings_v2"),
        lambda item: item.update(page=1001),
        lambda item: item.update(page=0),
        lambda item: item.update(source_time="2026-10-19"),
        lambda item: item.update(raw_response="private"),
        lambda item: item["league"].update(id=0),
        lambda item: item["league"].update(scoring="h2h"),
        lambda item: item["league"].update(admin_entry=1),
        lambda item: item["results"][0].update(entry=-1),
        lambda item: item["results"][0].update(total=1.5),
        lambda item: item["results"][0].update(player_first_name="private"),
        lambda item: item["results"][0].pop("event_total"),
    ],
)
def test_standings_schema_refuses_malformed_or_unrequested_values(damage):
    example = copy.deepcopy(STANDINGS_EXAMPLES["first_page"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(STANDINGS).validate(example)


@pytest.mark.parametrize("page", [21, 406, 1000])
def test_country_league_pages_match_the_schema(page):
    example = copy.deepcopy(STANDINGS_EXAMPLES["first_page"])
    example["page"] = page
    _validator(STANDINGS).validate(example)


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item.update(contract_version="week_live_v1"),
        lambda item: item.update(gameweek=1),
        lambda item: item.update(gameweek=39),
        lambda item: item.update(entry_id=True),
        lambda item: item.update(raw_response="private"),
        lambda item: item["entry"].update(player_first_name="private"),
        lambda item: item["entry"].update(started_event=0),
        lambda item: item["history"].update(past=[]),
        lambda item: item["history"]["current"][0].update(points=50),
        lambda item: item["history"]["current"][0].update(event_transfers_cost=-4),
        lambda item: item["transfers"][0].update(element_in_cost=None),
        lambda item: item["picks"][0]["entry_history"].update(points=61),
        lambda item: item["picks"][0]["picks"][0].update(selling_price=55),
        lambda item: item["picks"][0]["picks"][0].update(is_captain=1),
        lambda item: item["current_week"].update(active_chip="manager"),
        lambda item: item["current_week"]["pick_order"].pop(),
        lambda item: item.pop("current_week"),
    ],
)
def test_bundle_schema_refuses_malformed_or_unrequested_values(damage):
    example = copy.deepcopy(BUNDLE_EXAMPLES["late_joiner"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(BUNDLE).validate(example)


def test_bundle_without_a_member_week_is_still_a_bundle():
    example = copy.deepcopy(BUNDLE_EXAMPLES["late_joiner"])
    example["current_week"] = None
    _validator(BUNDLE).validate(example)


@pytest.mark.parametrize("name", sorted(SEASON_EXAMPLES))
def test_season_examples_match_the_schema_and_rise_week_by_week(name):
    example = SEASON_EXAMPLES[name]
    _validator(SEASON).validate(example)
    assert example["contract_version"] == "fpl_entry_season_v1"
    weeks = [row["event"] for row in example["weeks"]]
    assert weeks == sorted(weeks) and len(set(weeks)) == len(weeks)
    # The week's points are here and nowhere in the bundle, so the two documents stay apart.
    assert all("points" in row and "total_points" in row for row in example["weeks"])
    assert all("points" not in row for row in BUNDLE_EXAMPLES["late_joiner"]["history"]["current"])


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["weeks"][0].update(points_on_bench=4),
        lambda item: item["weeks"][0].update(event_transfers_cost=-4),
        lambda item: item["weeks"][0].pop("total_points"),
        lambda item: item["chips"][0].update(time="2026-09-01T00:00:00Z"),
        lambda item: item.update(entry_id=0),
    ],
)
def test_season_schema_refuses_malformed_or_unrequested_values(damage):
    example = copy.deepcopy(SEASON_EXAMPLES["nine_weeks"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(SEASON).validate(example)


@pytest.mark.parametrize("name", sorted(EVENTS_EXAMPLES))
def test_events_examples_match_the_schema(name):
    example = EVENTS_EXAMPLES[name]
    _validator(EVENTS).validate(example)
    assert example["contract_version"] == "fpl_events_v1"
    ids = [row["id"] for row in example["events"]]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    for row in example["events"]:
        if not row["finished"]:
            assert row["highest_score"] is None


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["events"][0].update(deadline_time="2026-08-21T17:30:00Z"),
        lambda item: item["events"][0].update(finished="true"),
        lambda item: item["events"][0].update(id=39),
        lambda item: item.update(elements=[]),
    ],
)
def test_events_schema_refuses_the_rest_of_the_bootstrap(damage):
    example = copy.deepcopy(EVENTS_EXAMPLES["mid_season"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(EVENTS).validate(example)


PLAYERS = _load("fpl_players_v1.schema.json")
PLAYERS_EXAMPLES = _load("fpl_players_v1.examples.json")


@pytest.mark.parametrize("name", sorted(PLAYERS_EXAMPLES))
def test_players_examples_match_the_schema(name):
    example = PLAYERS_EXAMPLES[name]
    _validator(PLAYERS).validate(example)
    assert example["contract_version"] == "fpl_players_v1"
    ids = [row["id"] for row in example["players"]]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    codes = [row["code"] for row in example["players"]]
    assert len(set(codes)) == len(codes)


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["players"][0].update(web_name="Haaland"),
        lambda item: item["players"][0].update(status="x"),
        lambda item: item["players"][1].update(chance_of_playing_next_round=125),
        lambda item: item["players"][1].update(news_added="yesterday"),
        lambda item: item["players"][2].update(now_cost=-1),
        lambda item: item["players"][2].pop("cost_change_event"),
        lambda item: item.update(elements=[]),
    ],
)
def test_players_schema_refuses_the_rest_of_the_bootstrap(damage):
    example = copy.deepcopy(PLAYERS_EXAMPLES["three_players"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(PLAYERS).validate(example)


H2H_STANDINGS = _load("fpl_h2h_standings_v1.schema.json")
H2H_STANDINGS_EXAMPLES = _load("fpl_h2h_standings_v1.examples.json")
H2H_MATCHES = _load("fpl_h2h_matches_v1.schema.json")
H2H_MATCHES_EXAMPLES = _load("fpl_h2h_matches_v1.examples.json")


@pytest.mark.parametrize("name", sorted(H2H_STANDINGS_EXAMPLES))
def test_h2h_standings_examples_match_the_schema(name):
    example = H2H_STANDINGS_EXAMPLES[name]
    _validator(H2H_STANDINGS).validate(example)
    assert example["contract_version"] == "fpl_h2h_standings_v1"
    assert example["league"]["scoring"] == "h2h"
    for row in example["results"]:
        assert row["matches_played"] == (
            row["matches_won"] + row["matches_drawn"] + row["matches_lost"]
        )
        assert row["total"] == 3 * row["matches_won"] + row["matches_drawn"]


@pytest.mark.parametrize("name", sorted(H2H_MATCHES_EXAMPLES))
def test_h2h_matches_examples_match_the_schema(name):
    example = H2H_MATCHES_EXAMPLES[name]
    _validator(H2H_MATCHES).validate(example)
    assert example["contract_version"] == "fpl_h2h_matches_v1"
    ids = [row["id"] for row in example["results"]]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    # The league average plays as a side without an entry; a winner is one of the sides.
    for row in example["results"]:
        sides = {row["entry_1"]["entry"], row["entry_2"]["entry"]}
        assert row["winner"] is None or row["winner"] in sides


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["results"][0].update(division=1),
        lambda item: item["results"][0].update(matches_won=-1),
        lambda item: item["league"].update(scoring="classic"),
    ],
)
def test_h2h_standings_schema_refuses_the_rest_of_the_table(damage):
    example = copy.deepcopy(H2H_STANDINGS_EXAMPLES["first_page"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(H2H_STANDINGS).validate(example)


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["results"][0].update(entry_1_win=1),
        lambda item: item["results"][0]["entry_1"].update(total=27),
        lambda item: item["results"][0].update(winner=0),
    ],
)
def test_h2h_matches_schema_refuses_the_rest_of_the_pairing(damage):
    example = copy.deepcopy(H2H_MATCHES_EXAMPLES["gameweek_nine"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(H2H_MATCHES).validate(example)


@pytest.mark.parametrize("name", sorted(SEASONS_EXAMPLES))
def test_seasons_examples_match_the_schema(name):
    example = SEASONS_EXAMPLES[name]
    _validator(SEASONS).validate(example)
    for row in example["seasons"]:
        assert (row["status"] == "ok") == (row["season"] is not None) == (row["copy"] is not None)
        if row["season"] is not None:
            assert row["season"]["entry_id"] == row["entry"]


def test_a_season_inside_the_batch_is_the_season_document():
    """The batch carries the season route's own document, so the two shapes cannot drift."""

    alone = {k: v for k, v in SEASON.items() if k not in ("$schema", "title", "$defs")}
    assert SEASONS["$defs"]["season"] == alone
    for name, definition in SEASON["$defs"].items():
        assert SEASONS["$defs"][name] == definition, name


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["seasons"][0].update(season=None),
        lambda item: item["seasons"][1].update(copy="hit"),
        lambda item: item["seasons"][2].update(status="ok"),
        lambda item: item.update(seasons=[]),
        lambda item: item.update(seasons=item["seasons"] * 4),
    ],
)
def test_a_damaged_batch_is_refused(damage):
    example = copy.deepcopy(SEASONS_EXAMPLES["ok_missing_and_unavailable"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(SEASONS).validate(example)


@pytest.mark.parametrize("name", sorted(SQUADS_EXAMPLES))
def test_squads_examples_match_the_schema(name):
    example = SQUADS_EXAMPLES[name]
    _validator(SQUADS).validate(example)
    for row in example["squads"]:
        assert (row["status"] == "ok") == (row["picks"] is not None) == (row["copy"] is not None)
        if row["picks"] is not None:
            assert row["picks"]["entry_history"]["event"] == example["gameweek"]


def test_a_squad_inside_the_batch_is_the_bundles_picks():
    """The batch carries a bundle's own picks item, so the two shapes cannot drift."""

    for name in ("id", "gameweek", "count", "sourceTime", "picks"):
        assert SQUADS["$defs"][name] == BUNDLE["$defs"][name], name


@pytest.mark.parametrize(
    "damage",
    [
        lambda item: item["squads"][0].update(picks=None),
        lambda item: item["squads"][1].update(copy="hit"),
        lambda item: item["squads"][2].update(status="ok"),
        lambda item: item.update(squads=[]),
        lambda item: item.update(squads=item["squads"] * 4),
        lambda item: item.update(gameweek=39),
        lambda item: item["squads"][0]["picks"]["picks"][0].update(raw_only="x"),
    ],
)
def test_a_damaged_squads_answer_is_refused(damage):
    example = copy.deepcopy(SQUADS_EXAMPLES["ok_missing_and_unavailable"])
    damage(example)
    with pytest.raises(ValidationError):
        _validator(SQUADS).validate(example)

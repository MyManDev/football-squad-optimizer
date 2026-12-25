"""Adapter for the fixed 2026-27 DEFCON augmentation: the reading's candidate and the served one."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from squadopt.data.capture import (
    CapturedSnapshot,
    build_snapshot_id,
    payload_checksum,
    snapshot_fingerprint,
)
from squadopt.data.errors import DataError
from squadopt.data.payloads.fpl_live import BOOTSTRAP_PAYLOAD, FIXTURES_PAYLOAD, live_payload
from squadopt.data.timestamps import as_instant
from squadopt.live.recommendation import InSeasonProjection, infer_season, read_inputs
from squadopt.live.rules import read_season_rules
from squadopt.prediction.defcon_component import (
    DEFCON_CANDIDATE_VERSIONS,
    DEFCON_COMPONENT_CONTRACT_VERSION,
    DEFCON_DECLARATION_SHA256,
    DEFCON_PRIOR_APPEARANCES,
    DEFCON_SEASON,
    DEFCON_SERVED_VERSIONS,
    DefconComponentError,
    DefconRates,
    FixtureAppearance,
    expected_defcon_term,
    fit_defcon_rates,
)


class DefconInputError(ValueError):
    """An identity, duplicate key or forbidden season invalidates the inventory."""


class DefconForbiddenSeason(DefconInputError):
    """Refuse a forbidden season before the single outcome reading is claimed."""


class DefconUnreadableDocument(DefconInputError):
    """A retained file cannot be decoded as a JSON document."""


def require_field(record: Any, key: str, kind: type[Any], *, label: str | None = None) -> Any:
    value = record.get(key) if isinstance(record, dict) else None
    if not isinstance(value, kind) or (kind is int and type(value) is not int):
        raise DefconInputError(f"Required field {label or key} is absent or invalid.")
    return value


class DefconMissingInputs(ValueError):
    """This week cannot be paired under the fixed declaration."""


def integer(value: object, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise DefconMissingInputs("A required nonnegative integer is absent or invalid.")
    return value


def decode(content: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise DefconInputError("A JSON key is duplicated.")
            result[key] = value
        return result

    try:
        return json.loads(content, object_pairs_hook=unique)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise DefconUnreadableDocument("A retained JSON document is invalid.") from error


def payload(snapshot: CapturedSnapshot, name: str) -> Any:
    content = snapshot.payloads.get(name)
    if content is None or payload_checksum(content) != snapshot.metadata.checksums.get(name):
        raise DefconMissingInputs("A required payload is absent or fails its captured checksum.")
    return decode(content)


def identity(snapshot: CapturedSnapshot) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    if snapshot.metadata.source != "fpl-live":
        raise DefconInputError("Only fpl-live input is admitted.")
    metadata = snapshot.metadata
    fingerprint = snapshot_fingerprint(
        source=metadata.source,
        captured_at_utc=metadata.captured_at_utc,
        schema_version=metadata.schema_version,
        checksums=metadata.checksums,
    )
    if (
        metadata.schema_version != "snapshot_v1"
        or metadata.fingerprint != fingerprint
        or (
            metadata.snapshot_id
            != build_snapshot_id(
                source=metadata.source,
                captured_at_utc=metadata.captured_at_utc,
                fingerprint=fingerprint,
            )
        )
    ):
        raise DefconInputError("The decision capture metadata fails its identity binding.")
    bootstrap = payload(snapshot, BOOTSTRAP_PAYLOAD)
    require_field(bootstrap, "elements", list, label="bootstrap.elements")
    if infer_season(snapshot) != DEFCON_SEASON:
        raise DefconForbiddenSeason("Only 2026-27 is admitted; 2025-26 input is forbidden.")
    if not isinstance(bootstrap.get("elements"), list):
        raise DefconInputError("The roster is absent or invalid.")
    elements: dict[int, dict[str, Any]] = {}
    codes: set[int] = set()
    for element in bootstrap["elements"]:
        try:
            identifier = integer(element["id"], minimum=1)
            code = integer(element["code"], minimum=1)
            integer(element["team"], minimum=1)
        except (KeyError, TypeError, DefconMissingInputs) as error:
            raise DefconInputError("The roster has an invalid element, code or club.") from error
        if identifier in elements or code in codes:
            raise DefconInputError("The roster has duplicate element ids or persistent codes.")
        if require_field(element, "element_type", int) not in (1, 2, 3, 4):
            raise DefconInputError("The published roster contains an invalid position.")
        elements[identifier] = element
        codes.add(code)
    if not elements:
        raise DefconInputError("The roster is empty.")
    return bootstrap, elements


def fixture_map(snapshot: CapturedSnapshot) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    document = payload(snapshot, FIXTURES_PAYLOAD)
    if not isinstance(document, list):
        raise DefconInputError("The retained fixtures are not a list.")
    for fixture in document:
        identifier = integer(require_field(fixture, "id", int, label="fixture.id"), minimum=1)
        if identifier in result:
            raise DefconInputError("A fixture id is duplicated.")
        result[identifier] = fixture
    return result


def fixture_counts(
    fixtures: Mapping[int, dict[str, Any]], elements: Mapping[int, dict[str, Any]], week: int
) -> dict[int, int]:
    matching = [fixture for fixture in fixtures.values() if fixture.get("event") == week]
    clubs = [
        (
            require_field(fixture, "team_h", int, label="fixture.team_h"),
            require_field(fixture, "team_a", int, label="fixture.team_a"),
        )
        for fixture in matching
    ]
    return {
        element["code"]: sum(element["team"] in pair for pair in clubs)
        for element in elements.values()
    }


def settled(
    bootstrap: Mapping[str, Any], fixtures: Mapping[int, dict[str, Any]], week: int
) -> bool:
    events = [
        event
        for event in require_field(bootstrap, "events", list)
        if require_field(event, "id", int, label="event.id") == week
    ]
    if not events:
        return False
    if len(events) != 1:
        raise DefconInputError("A required event is duplicated.")
    played = [fixture for fixture in fixtures.values() if fixture.get("event") == week]
    return (
        events[0].get("finished") is True
        and events[0].get("data_checked") is True
        and all(
            fixture.get("finished") is True and fixture.get("finished_provisional") is True
            for fixture in played
        )
    )


@dataclass(frozen=True, slots=True)
class ParsedHistory:
    rows: tuple[FixtureAppearance, ...]
    unmapped_elements: tuple[int, ...]
    schema_crosschecks: int
    excluded_rows: tuple[dict[str, Any], ...] = ()
    schema_disagreements: tuple[dict[str, Any], ...] = ()


def history_week(
    snapshot: CapturedSnapshot,
    *,
    week: int,
    bootstrap: Mapping[str, Any],
    elements: Mapping[int, dict[str, Any]],
    fixtures: Mapping[int, dict[str, Any]],
    award_points: Mapping[str, int],
    deadline_utc: str | None = None,
) -> ParsedHistory:
    """Read awarded labels, excluding invalid fit or realized diagnostic fixtures."""
    if not settled(bootstrap, fixtures, week):
        raise DefconMissingInputs("A required prior or realized week is not settled.")
    if deadline_utc is not None and as_instant(snapshot.metadata.captured_at_utc) >= as_instant(
        deadline_utc
    ):
        raise DefconMissingInputs("Fit settlement was captured at or after the target deadline.")
    rows: list[FixtureAppearance] = []
    unmapped: list[int] = []
    excluded: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    seen: set[int] = set()
    crosschecks = 0
    for entry in require_field(payload(snapshot, live_payload(week)), "elements", list):
        element_id = integer(require_field(entry, "id", int, label="event-live.id"), minimum=1)
        if element_id in seen:
            raise DefconInputError("An event-live element is duplicated.")
        seen.add(element_id)
        if element_id not in elements:
            unmapped.append(element_id)
            continue
        element = elements[element_id]
        code = element["code"]
        position = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}[element["element_type"]]
        if position == "GK" and deadline_utc is None:
            continue
        local: set[int] = set()
        player_rows: list[FixtureAppearance] = []
        player_excluded = False
        try:
            total_minutes = integer(entry["stats"]["minutes"])
            if not isinstance(entry.get("explain"), list):
                raise DefconMissingInputs("Fixture explanations are absent.")
            if total_minutes > 0 and not entry["explain"]:
                raise DefconMissingInputs("Positive gameweek minutes have no fixture explanation.")
        except (DefconMissingInputs, KeyError, TypeError) as error:
            excluded.append(
                {"gameweek": week, "player_code": code, "fixture": None, "reason": str(error)}
            )
            continue
        for explanation in entry["explain"]:
            fixture_id = None
            try:
                if not isinstance(explanation, dict):
                    raise DefconMissingInputs("A fixture explanation is invalid.")
                fixture_id = explanation.get("fixture")
                fixture_id = integer(fixture_id, minimum=1)
                if fixture_id in local:
                    if deadline_utc is None:
                        raise DefconMissingInputs("duplicate_explanation_key")
                    raise DefconInputError("A player-fixture explanation is duplicated.")
                local.add(fixture_id)
                fixture = fixtures.get(fixture_id)
                if fixture is None or fixture.get("event") != week:
                    raise DefconMissingInputs("An explanation names an inconsistent fixture.")
                kickoff = fixture.get("kickoff_time")
                if not isinstance(kickoff, str):
                    raise DefconMissingInputs("A required fixture kickoff is absent.")
                if as_instant(kickoff) >= as_instant(snapshot.metadata.captured_at_utc):
                    raise DefconMissingInputs("A settled fixture does not precede its capture.")
                if deadline_utc is not None and as_instant(kickoff) >= as_instant(deadline_utc):
                    raise DefconMissingInputs("A fit fixture is at or after the target deadline.")
                stats: dict[str, dict[str, Any]] = {}
                for stat in explanation["stats"]:
                    key = stat["identifier"]
                    if key in stats:
                        if deadline_utc is None:
                            raise DefconMissingInputs("duplicate_explanation_key")
                        raise DefconInputError("An explanation statistic is duplicated.")
                    stats[key] = stat
                if "minutes" not in stats:
                    raise DefconMissingInputs("A fixture minutes explanation is absent.")
                minutes = integer(stats["minutes"]["value"])
                award = stats.get("defensive_contribution")
                points = 0
                if award is not None:
                    points = integer(award["points"])
                    value = integer(award["value"])
                    if (
                        integer(award["points_modification"]) != 0
                        or points not in (0, award_points[position])
                        or (points > 0 and minutes == 0)
                    ):
                        raise DefconMissingInputs(
                            "An award is modified or differs from captured rules."
                        )
                    if week <= 5 and position != "GK":
                        threshold = 10 if position == "DEF" else 12
                        crosschecks += 1
                        if (value >= threshold) != (points > 0):
                            disagreements.append(
                                {
                                    "gameweek": week,
                                    "player_code": code,
                                    "fixture": fixture_id,
                                    "reason": "award_value_threshold_disagreement",
                                }
                            )
                player_rows.append(
                    FixtureAppearance(
                        DEFCON_SEASON, week, fixture_id, code, position, kickoff, minutes, points
                    )
                )
            except (DefconMissingInputs, DataError, KeyError, TypeError) as error:
                player_excluded = True
                excluded.append(
                    {
                        "gameweek": week,
                        "player_code": code,
                        "fixture": fixture_id,
                        "reason": str(error),
                    }
                )
                if str(error) == "duplicate_explanation_key":
                    player_rows = []
                    break
        if not player_excluded and sum(row.minutes for row in player_rows) != total_minutes:
            unexplained = {
                f["id"]
                for f in fixtures.values()
                if f.get("event") == week and element["team"] in (f.get("team_h"), f.get("team_a"))
            } - local
            player_excluded = True
            if unexplained and sum(row.minutes for row in player_rows) < total_minutes:
                excluded.extend(
                    {
                        "gameweek": week,
                        "player_code": code,
                        "fixture": f,
                        "reason": "missing_fixture_explanation",
                    }
                    for f in sorted(unexplained)
                )
            else:
                excluded.extend(
                    {
                        "gameweek": week,
                        "player_code": code,
                        "fixture": row.fixture,
                        "reason": "fixture_minutes_total_mismatch",
                    }
                    for row in player_rows
                )
                player_rows = []
        if (
            week <= 5
            and total_minutes > 0
            and len(local) == 1
            and not player_excluded
            and position != "GK"
        ):
            try:
                count = integer(entry["stats"]["defensive_contribution"])
            except (DefconMissingInputs, KeyError, TypeError):
                disagreements.append(
                    {
                        "gameweek": week,
                        "player_code": code,
                        "fixture": next(iter(local)),
                        "reason": "count_absent",
                    }
                )
            else:
                threshold = 10 if position == "DEF" else 12
                crosschecks += 1
                if (count >= threshold) != (sum(row.awarded_points for row in player_rows) > 0):
                    disagreements.append(
                        {
                            "gameweek": week,
                            "player_code": code,
                            "fixture": next(iter(local)),
                            "reason": "count_award_disagreement",
                        }
                    )
        rows.extend(player_rows)
    return ParsedHistory(
        tuple(rows), tuple(sorted(unmapped)), crosschecks, tuple(excluded), tuple(disagreements)
    )


@dataclass(frozen=True, slots=True)
class _Component:
    """The fixed term for one capture, with what it was fitted on."""

    version: str
    terms: Mapping[int, float]
    rates: DefconRates
    rows: tuple[FixtureAppearance, ...]
    histories: tuple[ParsedHistory, ...]
    fitted_weeks: tuple[int, ...]
    left_out_weeks: tuple[int, ...]
    counts: Mapping[int, int]
    positions: Mapping[int, str]
    binding: Mapping[str, object]
    augmentation: str
    next_terms: Mapping[int, float]
    """The term of one match for each player the base states next-match points for: a club
    with no match this week, at the base's chance of appearing in that match."""

    def next_match(self, base: InSeasonProjection) -> Mapping[int, float] | None:
        """The base's next-match points with the term of one match added, or nothing."""

        if base.next_match_expected_points is None:
            return None
        return {
            code: value + self.next_terms[code]
            for code, value in base.next_match_expected_points.items()
        }


def _component(
    snapshot: CapturedSnapshot,
    base: InSeasonProjection,
    *,
    declaration_sha256: str,
    versions: Mapping[str, str],
    leave_out_unsettled: bool,
) -> _Component:
    if base.season != DEFCON_SEASON:
        raise DefconForbiddenSeason("Only 2026-27 is admitted; 2025-26 handoffs are forbidden.")
    bootstrap, elements = identity(snapshot)
    if base.source_snapshot_id != snapshot.metadata.snapshot_id:
        raise DefconMissingInputs("The published handoff and decision capture disagree.")
    if base.model_version not in DEFCON_CANDIDATE_VERSIONS or base.augmentation_fingerprint:
        raise DefconMissingInputs("The published default is not an admissible original base.")
    if len(declaration_sha256) != 64 or any(
        c not in "0123456789abcdef" for c in declaration_sha256
    ):
        raise DefconInputError("A declaration SHA-256 is required.")
    codes = {element["code"] for element in elements.values()}
    if set(base.expected_points) != codes:
        raise DefconInputError("The published handoff roster differs from its decision capture.")
    inputs = read_inputs(snapshot, season=DEFCON_SEASON, gameweek=base.gameweek)
    deadline = inputs.deadline.deadline_utc
    if as_instant(snapshot.metadata.captured_at_utc) >= as_instant(deadline):
        raise DefconMissingInputs("The decision capture is not before its own target deadline.")
    rules = read_season_rules(snapshot, season=DEFCON_SEASON)
    awards = {
        ("GK" if p == "GKP" else p): v for p, v in rules.scoring.defensive_contribution.items()
    }
    fixtures = fixture_map(snapshot)
    counts = fixture_counts(fixtures, elements, base.gameweek)
    positions = {
        element["code"]: {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}[element["element_type"]]
        for element in elements.values()
    }
    next_points = base.next_match_expected_points or {}
    next_chances = base.next_match_appearance_probability or {}
    # A position is required where a term is owed: a player with a match this week, or one
    # whose club has none and whose next match the base values.
    required = frozenset(
        positions[code]
        for code in codes
        if positions[code] != "GK" and (counts[code] or code in next_points)
    )
    if required and base.appearance_probability is None:
        raise DefconMissingInputs("The legacy handoff has no published appearance mapping.")
    # The reading admits a week only with every prior week settled, and refuses otherwise.
    # A weekly run cannot refuse: a week whose matches are over but whose check has not
    # come yet is left out of the counts and named, and the rates rest on the weeks before.
    weeks = tuple(range(1, base.gameweek))
    left_out = (
        tuple(week for week in weeks if not settled(bootstrap, fixtures, week))
        if leave_out_unsettled
        else ()
    )
    fitted = tuple(week for week in weeks if week not in left_out)
    histories = [
        history_week(
            snapshot,
            week=week,
            bootstrap=bootstrap,
            elements=elements,
            fixtures=fixtures,
            award_points=awards,
            deadline_utc=deadline,
        )
        for week in fitted
    ]
    rows = tuple(row for history in histories for row in history.rows)
    rates = fit_defcon_rates(
        rows,
        target_gameweek=base.gameweek,
        deadline_utc=deadline,
        award_points=awards,
        required_positions=required,
    )
    terms = {
        code: expected_defcon_term(
            player_code=code,
            position=positions[code],
            appearance_probability=(base.appearance_probability or {}).get(code),
            fixture_count=counts[code],
            award_points=awards[positions[code]],
            rates=rates,
        )
        for code in sorted(codes)
    }
    # One match, at the chance the base states for it: the declared arithmetic, once per
    # fixture, for the fixture the next-match points are of. A player without a stated
    # chance gets no term, as a direct-control row of this week gets none; an absent
    # mapping is not refused as the week's is, because a handoff folds "no player was
    # modelled" into the same absence and refusing would cost the whole week its term.
    next_terms = {
        code: expected_defcon_term(
            player_code=code,
            position=positions[code],
            appearance_probability=next_chances.get(code),
            fixture_count=1,
            award_points=awards[positions[code]],
            rates=rates,
        )
        for code in sorted(next_points)
    }
    hashes = {
        name: snapshot.metadata.checksums[name]
        for name in (
            BOOTSTRAP_PAYLOAD,
            FIXTURES_PAYLOAD,
            *(live_payload(w) for w in fitted),
        )
    }
    version = versions[base.model_version]
    binding = {
        "contract_version": DEFCON_COMPONENT_CONTRACT_VERSION,
        "base_fingerprint": base.fingerprint,
        "declaration_sha256": declaration_sha256,
        "candidate_version": version,
        "input_hashes": hashes,
    }
    augmentation = hashlib.sha256(
        json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return _Component(
        version=version,
        terms=terms,
        rates=rates,
        rows=rows,
        histories=tuple(histories),
        fitted_weeks=fitted,
        left_out_weeks=left_out,
        counts=counts,
        positions=positions,
        binding=binding,
        augmentation=augmentation,
        next_terms=next_terms,
    )


def candidate_handoff(
    snapshot: CapturedSnapshot, base: InSeasonProjection, *, declaration_sha256: str
) -> InSeasonProjection:
    """Return unconditional base plus DEFCON; production project applies availability."""
    component = _component(
        snapshot,
        base,
        declaration_sha256=declaration_sha256,
        versions=DEFCON_CANDIDATE_VERSIONS,
        leave_out_unsettled=False,
    )
    codes = set(component.terms)
    terms, counts, positions = component.terms, component.counts, component.positions
    rows, histories = component.rows, component.histories
    prior_minutes = {
        code: sum(row.minutes for row in rows if row.player_code == code) / (base.gameweek - 1)
        for code in sorted(codes)
    }
    return replace(
        base,
        model_version=component.version,
        expected_points={code: base.expected_points[code] + terms[code] for code in codes},
        next_match_expected_points=component.next_match(base),
        augmentation_fingerprint=component.augmentation,
        diagnostics={
            **dict(base.diagnostics),
            "defcon_component": {
                **component.binding,
                "rates": component.rates.document(),
                "terms": {str(code): terms[code] for code in sorted(codes)},
                **(
                    {
                        "next_match_terms": {
                            str(code): term for code, term in sorted(component.next_terms.items())
                        }
                    }
                    if component.next_terms
                    else {}
                ),
                "prior_minutes": {str(code): prior_minutes[code] for code in sorted(codes)},
                "fixture_counts": {str(code): counts[code] for code in sorted(codes)},
                "unmapped_history": {
                    str(w): list(h.unmapped_elements)
                    for w, h in zip(range(1, base.gameweek), histories, strict=True)
                },
                "development_schema_crosschecks": sum(h.schema_crosschecks for h in histories),
                "excluded_fit_rows": [row for h in histories for row in h.excluded_rows],
                "development_schema_disagreements": [
                    row for h in histories for row in h.schema_disagreements
                ],
                "zero_term_player_codes": sorted(
                    code
                    for code in codes
                    if positions[code] != "GK"
                    and counts[code]
                    and code not in (base.appearance_probability or {})
                ),
            },
        },
    )


def served_handoff(snapshot: CapturedSnapshot, base: InSeasonProjection) -> InSeasonProjection:
    """What the weekly builder publishes: the base plus the fixed term, or the base itself.

    The arithmetic is the declared one, on the declared labels: prior fixture appearances
    of this season in this capture, a prior of twenty appearances at the position's rate,
    and the base's own unconditional appearance chance once per fixture. The term is added
    to unconditional points, so the live path's availability step scales the whole.

    A base the term is not defined for travels unchanged and says why: the carry-over
    control already carries realized points wherever the game awarded them, another season
    has no declaration, and a capture whose history cannot be read is not a reason to stop
    a week's advice. The version then stays the base's, and with it the published sentence
    that the model does not forecast these points.
    """

    if base.model_version not in DEFCON_CANDIDATE_VERSIONS or base.season != DEFCON_SEASON:
        return replace(
            base,
            diagnostics={**dict(base.diagnostics), "defcon_component_status": "not_defined"},
        )
    try:
        component = _component(
            snapshot,
            base,
            declaration_sha256=DEFCON_DECLARATION_SHA256,
            versions=DEFCON_SERVED_VERSIONS,
            leave_out_unsettled=True,
        )
    except (DefconMissingInputs, DefconInputError, DefconComponentError, DataError) as error:
        return replace(
            base,
            diagnostics={
                **dict(base.diagnostics),
                "defcon_component_status": "refused",
                "defcon_component_refusal": f"{type(error).__name__}: {error}",
            },
        )
    codes = set(component.terms)
    rates = component.rates
    return replace(
        base,
        model_version=component.version,
        expected_points={
            code: base.expected_points[code] + component.terms[code] for code in codes
        },
        next_match_expected_points=component.next_match(base),
        augmentation_fingerprint=component.augmentation,
        diagnostics={
            **dict(base.diagnostics),
            "defcon_component_status": "added",
            "defcon_component": {
                **component.binding,
                "prior_fixture_appearances": DEFCON_PRIOR_APPEARANCES,
                "position_appearances": dict(rates.position_appearances),
                "position_awards": dict(rates.position_awards),
                "fitted_gameweeks": list(component.fitted_weeks),
                "left_out_gameweeks": list(component.left_out_weeks),
                "excluded_fit_rows": sum(len(h.excluded_rows) for h in component.histories),
                "players_with_a_term": sum(1 for value in component.terms.values() if value > 0),
                "players_without_a_stated_chance": sum(
                    1
                    for code in codes
                    if component.positions[code] != "GK"
                    and component.counts[code]
                    and code not in (base.appearance_probability or {})
                ),
                "term_total": sum(component.terms.values()),
                "base_model_version": base.model_version,
                **(
                    {"next_match_term_total": sum(component.next_terms.values())}
                    if component.next_terms
                    else {}
                ),
            },
        },
    )

"""Produce the in-season projection handoff a mid-season decision needs.

    python -m scripts.build_projection_handoff                    # latest capture
    python -m scripts.build_projection_handoff --snapshot-id ...  # a named capture
    python -m scripts.build_projection_handoff --dry-run          # report, write nothing

The live path projects the opening gameweek itself and refuses every later one without a
handoff from the model that produced it. This is that model's entry point: it reads one
capture, projects the deadline that capture is open for, and writes the file the tick waits
for.

Three contracts are worth stating because two of them fail late rather than loudly.

The handoff must be produced from **the capture the decision will run on**: the live path
compares ``source_snapshot_id`` and refuses a projection made from a different capture,
because a projection of another roster is not a projection of this one. So on a deadline day
the order is capture, then this script, then decide -- not a handoff prepared earlier in the
week.

The default component model reads only the prior event-live documents stored in that same
capture. They carry gameweek-level minutes and points, and every one must be settled. The
legacy rollback still reads the capture's cumulative in-season counters; ``in_season_totals``
refuses a capture taken before those counters reset.

The component version and its legacy rollback are pinned in ``live``. This script reports
which route it selected, so a fallback or refusal downstream is legible rather than
mysterious.

The component model was fitted on seasons that awarded no defensive contribution points, so
its base is completed with the fixed term of ``docs/defcon_component_prereg.md``, counted
from the same capture's settled weeks, and published under the version that names the term.
A base the term is not defined for, or a capture that cannot give it, is published as the
base and says so in its diagnostics.

Nothing is fetched. The capture is already on disk.
"""

import hashlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

import pandas as pd

from squadopt.application.defcon_component import served_handoff
from squadopt.application.publication_history import explicit_archive_seasons
from squadopt.contracts import OPTIONAL_COLUMNS
from squadopt.data.capture import CaptureReader
from squadopt.data.errors import DataSourceError
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    FIXTURES_PAYLOAD,
    FPL_LIVE_SOURCE,
    IncompleteLiveHistoryError,
    build_live_player_history,
    completed_gameweeks,
    fixture_snapshot,
    gameweek_deadlines,
    in_season_totals,
    live_event_outcomes,
    live_payload,
    next_open_deadline,
    player_snapshot,
    scored_gameweeks,
    team_codes,
    team_names,
)
from squadopt.data.sources.vaastav import build_fixture_panel, build_panel, load_team_codes
from squadopt.features.cross_season import carry_over_as_of
from squadopt.features.evidence_artifact import read_player_evidence_artifact
from squadopt.live import (
    CONTROL_MODEL_NAME,
    IN_SEASON_CONTROL_MODEL_VERSIONS,
    InSeasonProjection,
    handoff_path_for,
    infer_season,
    read_projection_handoff,
    write_projection_handoff,
)
from squadopt.prediction.component_dataset import (
    COMPONENT_FEATURE_CONFIG,
    COMPONENT_HISTORY_WINDOW,
    COMPONENT_TRAINING_SEASONS,
    build_component_modelling_frame,
    build_component_scoring_frame,
    component_feature_columns,
)
from squadopt.prediction.component_dataset import (
    FEATURE_CONTRACT_VERSION as COMPONENT_FEATURE_CONTRACT_VERSION,
)
from squadopt.prediction.component_models import (
    COMPONENT_MODEL_VERSION,
    FittedComponentModels,
    fit_component_models,
    predict_components,
)
from squadopt.prediction.components import DIRECT_CONTROL_ROUTE, prepare_component_prediction
from squadopt.prediction.elite_evidence import (
    COMPONENT_ELITE_FEATURE_CONTRACT_VERSION,
    COMPONENT_ELITE_MODEL_VERSION,
    ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION,
    ELITE_EVIDENCE_MODEL_VERSION,
    apply_elite_evidence,
)
from squadopt.prediction.in_season import (
    IN_SEASON_FEATURE_CONTRACT_VERSION,
    IN_SEASON_MODEL_VERSION,
    InSeasonBlendConfig,
    blend_in_season_projection,
)
from squadopt.prediction.integration import PredictionProvenance
from squadopt.prediction.opening import build_opening_projection_from_snapshot

DEFAULT_SNAPSHOT_ROOT: Final = Path("data/snapshots")
DEFAULT_HANDOFF_ROOT: Final = Path("data/handoffs")
# The component table's two columns for a club with no match in the target gameweek: what
# one match of its next gameweek is worth to each of its players, and the chance of
# appearing in it. Present only where some club has no match.
NEXT_MATCH_POINTS: Final = "next_match_expected_points"
NEXT_MATCH_CHANCE: Final = "next_match_appearance_probability"


def _latest_snapshot_id(snapshot_root: Path, *, capture_reader: CaptureReader) -> str:
    """Return the most recent live capture's identifier.

    Identifiers begin with the capture instant in a sortable spelling, so the newest is the
    last in lexical order — among the live captures: Top-100 and elite-picks captures share
    the root and sort after every ``fpl-live`` name, and a projection of the Overall
    standings pages is not a projection of anything.
    """

    live = capture_reader.list_snapshot_ids(snapshot_root, source=FPL_LIVE_SOURCE)
    if not live:
        raise SystemExit(f"No {FPL_LIVE_SOURCE} captures under {snapshot_root}.")
    return live[-1]


def _frame_fingerprint(frame: pd.DataFrame) -> str:
    ordered = frame.sort_values(["season", "gameweek", "player_id"], kind="stable")
    return hashlib.sha256(
        ordered.to_csv(index=False, lineterminator="\n").encode("utf-8")
    ).hexdigest()


def _team_bridge(bootstrap: bytes, season: str) -> pd.DataFrame:
    names = team_names(bootstrap)
    codes = team_codes(bootstrap)
    if set(names) != set(codes):
        raise SystemExit("Bootstrap team names and persistent codes do not share one id set.")
    return pd.DataFrame(
        {
            "season": season,
            "name": [names[identifier] for identifier in sorted(names)],
            "code": [codes[identifier] for identifier in sorted(names)],
        }
    )


def _carried(components: pd.DataFrame) -> list[str]:
    """The optional projection columns a producer actually estimated this week.

    Two readings of "actually" are needed here, and both of them are about telling an estimate
    apart from a consequence of the week's shape.

    A column **every** row leaves absent does not travel. It would reach the solve as an
    all-absent column, which is the promise of a number rather than a number, and a consumer
    meeting it falls back to exactly what it does when the column is not there. A column
    **some** rows fill does travel: the direct-control route leaves its component inputs
    missing by contract, so an absence there means nobody modelled that player, and that is a
    fact the consumer has to be able to read rather than one the handoff should hide.

    A row with no fixture is not evidence either way. :func:`~squadopt.prediction.components`
    writes zero into every number of a blank gameweek's row, so a producer that estimates
    nothing still leaves zeros behind wherever the week is blank. Counting those would make
    the carried set depend on whether some player's club happens to be idle, and would hand
    the consumer a column whose only filled rows say "will not start" about players who are
    not playing. ``start_probability`` is exactly that case today: the snapshot's own
    ``start_component_status`` reads ``unavailable``, and the column stays out.
    """

    estimated = components["fixture_count"].astype("int64").gt(0)
    return [
        name
        for name in OPTIONAL_COLUMNS
        if name in components.columns and bool(components.loc[estimated, name].notna().any())
    ]


def _next_match_venues(fixtures: pd.DataFrame, target: int) -> dict[int, bool]:
    """Each club's next match after ``target``, by persistent club code: at home or not.

    The next match is the first one of the club's next gameweek with a fixture, in kick-off
    order. A fixture the game has not placed in a gameweek yet is not in the table, and a
    club with no fixture left has no entry.
    """

    later = fixtures.loc[
        fixtures["gameweek"].astype("int64").gt(int(target)),
        ["team_id", "gameweek", "kickoff_time_utc", "fixture_id", "is_home"],
    ].copy(deep=True)
    if later.empty:
        return {}
    later["kickoff_time_utc"] = later["kickoff_time_utc"].astype("string")
    ordered = later.sort_values(
        ["team_id", "gameweek", "kickoff_time_utc", "fixture_id"],
        kind="stable",
        na_position="last",
    )
    first = ordered.drop_duplicates("team_id", keep="first")
    return {
        int(club): bool(home)
        for club, home in zip(
            first["team_id"].astype("int64").tolist(),
            first["is_home"].astype("boolean").fillna(False).tolist(),
            strict=True,
        )
    }


def _next_match_rows(
    models: FittedComponentModels,
    scoring: pd.DataFrame,
    *,
    fixtures: pd.DataFrame,
    bridge: pd.DataFrame,
    target: int,
    fallback_points: pd.Series,
    provenance: PredictionProvenance,
    captured_at_utc: str,
    decision_context: Mapping[str, str],
) -> pd.DataFrame | None:
    """What one match of the next gameweek is worth to the players whose club does not play.

    Their rows in ``scoring`` hold the decision point's recent minutes, points and price, and
    fixture columns that say "no match". Only those columns are replaced, by one match at the
    venue of the club's next fixture, and the rows are predicted by the models already fitted
    and composed exactly as this week's rows are. The blank week is never read as a missed
    match, because it is not in the history these rows were built from.

    ``None`` when every club plays, or when no club without a match has a fixture left.
    """

    blank = scoring["fixture_count"].astype("int64").eq(0)
    if not bool(blank.any()):
        return None
    venues = _next_match_venues(fixtures, target)
    codes = {
        str(name): int(code)
        for name, code in zip(bridge["name"].tolist(), bridge["code"].tolist(), strict=True)
    }
    home = (
        scoring.loc[blank, "team_id"]
        .astype("string")
        .map(lambda name: venues.get(codes.get(str(name), -1)))
    )
    placed = home.notna()
    if not bool(placed.any()):
        return None
    swapped = scoring.loc[home.index[placed]].copy(deep=True)
    at_home = home.loc[placed].astype(bool).astype("int64")
    swapped["fixture_count"] = 1
    swapped["home_fixture_count"] = at_home.to_numpy()
    swapped["away_fixture_count"] = (1 - at_home).to_numpy()
    predicted = predict_components(models, swapped, feature_columns=component_feature_columns())
    rows = pd.DataFrame(
        {
            "player_id": swapped["player_id"].astype("int64"),
            "fixture_count": swapped["fixture_count"].astype("int64"),
            "appearance_probability": predicted["appearance_probability"],
            "expected_minutes_if_appearance": predicted["expected_minutes_if_appearance"],
            "expected_points_if_appearance": predicted["expected_points_if_appearance"],
            "fallback_expected_points": swapped["player_id"]
            .map(fallback_points)
            .where(predicted["composition_route"].eq(DIRECT_CONTROL_ROUTE)),
            "composition_route": predicted["composition_route"],
            "evidence_status": predicted["evidence_status"],
        }
    )
    composed = prepare_component_prediction(
        rows,
        provenance,
        decision_timestamp_utc=captured_at_utc,
        decision_context=decision_context,
    ).table
    return pd.DataFrame(
        {
            "player_id": composed["player_id"].astype("int64"),
            NEXT_MATCH_POINTS: composed["expected_points"].astype("float64"),
            NEXT_MATCH_CHANCE: composed["appearance_probability"].astype("float64"),
        }
    )


def _component_table(
    archive_root: Path,
    *,
    bootstrap: bytes,
    fixtures: bytes,
    event_payloads: dict[int, bytes],
    season: str,
    target: int,
    source_snapshot_id: str,
    captured_at_utc: str,
    deadline_utc: str,
    fallback: pd.DataFrame,
    include_components: bool = False,
    training_seasons: Sequence[str] | None = None,
    next_match: bool = False,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """The component projection of one deadline, and its diagnostics.

    With ``next_match``, where some club has no match in the target gameweek, the table also
    carries ``NEXT_MATCH_POINTS`` and ``NEXT_MATCH_CHANCE`` for that club's players
    (``_next_match_rows``), missing for everyone else. The handoff's builder asks for them;
    the sampler's paths do not.
    """

    if next_match and include_components:
        raise ValueError(
            "The sampler's component table carries no next-match columns; ask for one or the other."
        )

    archives = (
        COMPONENT_TRAINING_SEASONS
        if training_seasons is None
        else explicit_archive_seasons(training_seasons, current_season=season)
    )
    if archives != COMPONENT_TRAINING_SEASONS:
        raise DataSourceError(
            f"{COMPONENT_MODEL_VERSION} requires the full Phase C training population "
            f"{COMPONENT_TRAINING_SEASONS!r}; a subset needs a separately versioned model."
        )
    training_panel = build_panel(archive_root, seasons=archives)
    training_fixtures = build_fixture_panel(archive_root, seasons=archives)
    training_team_codes = pd.concat(
        [
            load_team_codes(archive_root, training_season).assign(season=training_season)
            for training_season in archives
        ],
        ignore_index=True,
    )
    training = build_component_modelling_frame(
        training_panel,
        training_fixtures,
        training_team_codes,
        seasons=archives,
        config=COMPONENT_FEATURE_CONFIG,
    )
    models = fit_component_models(training, feature_columns=component_feature_columns())
    if models is None:
        raise SystemExit(
            "The declared Phase C training population is too thin to fit its component models."
        )

    current_panel, incomplete_players = build_live_player_history(
        bootstrap,
        fixtures,
        event_payloads,
        season=season,
        target_gameweek=target,
        source_snapshot_id=source_snapshot_id,
    )
    live_fixtures = fixture_snapshot(
        fixtures,
        bootstrap,
        season=season,
        snapshot_id=source_snapshot_id,
        captured_at_utc=captured_at_utc,
    )
    bridge = _team_bridge(bootstrap, season)
    scoring = build_component_scoring_frame(
        current_panel,
        live_fixtures,
        bridge,
        season=season,
        gameweek=target,
        config=COMPONENT_FEATURE_CONFIG,
    )
    predicted = predict_components(
        models,
        scoring,
        feature_columns=component_feature_columns(),
    )
    fallback_points = fallback.set_index("player_id")["expected_points"]
    rows = pd.DataFrame(
        {
            "player_id": scoring["player_id"].astype("int64"),
            "fixture_count": scoring["fixture_count"].astype("int64"),
            "appearance_probability": predicted["appearance_probability"],
            "expected_minutes_if_appearance": predicted["expected_minutes_if_appearance"],
            "expected_points_if_appearance": predicted["expected_points_if_appearance"],
            "fallback_expected_points": scoring["player_id"]
            .map(fallback_points)
            .where(predicted["composition_route"].eq(DIRECT_CONTROL_ROUTE)),
            "composition_route": predicted["composition_route"],
            "evidence_status": predicted["evidence_status"],
        }
    )
    last = training.sort_values(["season", "gameweek", "player_id"], kind="stable").iloc[-1]
    provenance = PredictionProvenance(
        model_name=CONTROL_MODEL_NAME,
        model_version=COMPONENT_MODEL_VERSION,
        feature_contract_version=COMPONENT_FEATURE_CONTRACT_VERSION,
        training_cutoff=f"{last['season']}:GW{int(last['gameweek']):02d}",
        training_data_fingerprint=_frame_fingerprint(training),
    )
    decision_context = {
        "source_snapshot_id": source_snapshot_id,
        "season": season,
        "gameweek": str(target),
        "deadline_utc": deadline_utc,
    }
    snapshot = prepare_component_prediction(
        rows,
        provenance,
        decision_timestamp_utc=captured_at_utc,
        decision_context=decision_context,
    )
    diagnostics: dict[str, object] = {
        **dict(snapshot.diagnostics),
        "component_fingerprint": snapshot.component_fingerprint,
        "component_training_seasons": list(archives),
        "component_training_rows": len(training),
        "component_training_appearance_rows": models.appearance_rows,
        "component_training_conditional_rows": models.conditional_rows,
        "component_history_gameweeks": sorted(event_payloads),
        "component_history_incomplete_players": len(incomplete_players),
    }
    carried = _carried(snapshot.table)
    table = snapshot.table.loc[:, ["player_id", "expected_points", *carried]]
    if next_match:
        stated = _next_match_rows(
            models,
            scoring,
            fixtures=live_fixtures,
            bridge=bridge,
            target=target,
            fallback_points=fallback_points,
            provenance=provenance,
            captured_at_utc=captured_at_utc,
            decision_context=decision_context,
        )
        if stated is not None:
            table = table.merge(stated, on="player_id", how="left", validate="one_to_one")
            diagnostics["next_match_players"] = len(stated)
    if include_components:
        diagnostics["component_training_cutoff"] = provenance.training_cutoff
        diagnostics["component_training_data_fingerprint"] = provenance.training_data_fingerprint
        # The sampler needs the raw conditional point mean, including negative values.
        raw = rows.drop(columns="expected_points_if_appearance").copy()
        raw["raw_expected_points_if_appearance"] = predicted["raw_expected_points_if_appearance"]
        # The sampler's frame already carries the producer's own copy of every carried column,
        # under the same name, so the projection's copy is dropped before the join rather than
        # arriving beside it as ``_x`` and ``_y``, which is a name no consumer looks for.
        table = raw.merge(
            table.drop(columns=[name for name in carried if name in raw.columns]),
            on="player_id",
            validate="one_to_one",
        )
    return table, diagnostics


def _listed_gameweeks(
    payloads: Mapping[str, bytes], bootstrap: bytes, played: int
) -> dict[int, int] | None:
    """How many of the played gameweeks' live documents list each player, by code.

    A player registered after the season began is absent from the documents of the weeks
    before he was, and those weeks are not zero-minute weeks for him. ``None`` when the
    capture lacks any played week's document: an older capture cannot say who was listed,
    and the blend then keeps the calendar count it has always used.
    """

    names = {week: live_payload(week) for week in range(1, played + 1)}
    if any(name not in payloads for name in names.values()):
        return None
    counts: dict[int, int] = {}
    for week, name in names.items():
        outcomes = live_event_outcomes(payloads[name], bootstrap, gameweek=week)
        for code in outcomes["player_id"].astype("int64").tolist():
            counts[int(code)] = counts.get(int(code), 0) + 1
    return counts


def _appearance(projected: pd.DataFrame) -> dict[int, float] | None:
    """The appearance chances this projection states, for the players it states them for.

    ``None`` when the column is not there at all, which is every route but the component
    one: the legacy blend and its elite variant model points without decomposing them,
    and a mapping of nothing would claim they had tried. A player the column leaves
    missing is left out of the mapping rather than entered at zero, because the
    direct-control route leaves its component inputs absent by contract and that absence
    means nobody modelled the player rather than that the player will not appear.
    """

    if "appearance_probability" not in projected.columns:
        return None
    stated = projected.loc[projected["appearance_probability"].notna()]
    return {
        int(code): float(chance)
        for code, chance in zip(
            stated["player_id"].astype("int64").tolist(),
            stated["appearance_probability"].astype("float64").tolist(),
            strict=True,
        )
    }


def _split_next_match(projected: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """This week's table without the next-match columns, and those numbers on their own.

    The numbers come back as a projection of their own (``player_id``, ``expected_points``
    and ``appearance_probability``) for the players that have one, so the uplift and the
    appearance mapping read them as they read this week's table. ``None`` where the table
    carries none, which is every week in which every club plays.
    """

    if NEXT_MATCH_POINTS not in projected.columns:
        return projected, None
    table = projected.drop(
        columns=[name for name in (NEXT_MATCH_POINTS, NEXT_MATCH_CHANCE) if name in projected]
    )
    stated = projected.loc[projected[NEXT_MATCH_POINTS].notna()]
    if stated.empty:
        return table, None
    rows = pd.DataFrame(
        {
            "player_id": stated["player_id"].astype("int64").to_numpy(),
            "expected_points": stated[NEXT_MATCH_POINTS].astype("float64").to_numpy(),
        }
    )
    if NEXT_MATCH_CHANCE in stated.columns:
        rows["appearance_probability"] = stated[NEXT_MATCH_CHANCE].astype("float64").to_numpy()
    return table, rows


def _points(projected: pd.DataFrame, column: str) -> dict[int, float]:
    """A projection's column by player code."""

    return {
        int(code): float(points)
        for code, points in zip(
            projected["player_id"].astype("int64").tolist(),
            projected[column].astype("float64").tolist(),
            strict=True,
        )
    }


def build(
    snapshot_root: Path,
    archive_root: Path,
    handoff_root: Path,
    *,
    snapshot_id: str | None = None,
    gameweek: int | None = None,
    config: InSeasonBlendConfig | None = None,
    evidence_table_path: Path | None = None,
    evidence_manifest_path: Path | None = None,
    control_only: bool = False,
    development_only: bool = False,
    training_seasons: Sequence[str] | None = None,
    defensive_contribution: bool = True,
    dry_run: bool = False,
    writer: Callable[[Path, InSeasonProjection], Path] = write_projection_handoff,
    capture_reader: CaptureReader,
) -> tuple[InSeasonProjection, Path | None, dict[str, object]]:
    """Project one capture's open deadline and write the handoff for it.

    ``defensive_contribution`` completes a component base with the fixed defensive
    contribution term. Turning it off publishes the bare base, which is what the
    scoreboard's base row and a comparison against the term are made from.

    ``development_only`` restricts all historical inputs to the frozen component training
    seasons for prospective 2026-27 in-season preparation. In particular, the legacy
    fallback cannot use the withheld season's carry-over in this mode. An explicit
    ``training_seasons`` selection takes precedence and restricts both component
    fitting and fallback reads; current captured history remains scoring evidence.
    """

    archives = None if training_seasons is None else explicit_archive_seasons(training_seasons)
    identifier = (
        _latest_snapshot_id(snapshot_root, capture_reader=capture_reader)
        if snapshot_id is None
        else snapshot_id
    )
    snapshot = capture_reader.read_snapshot(snapshot_root, identifier)
    bootstrap = snapshot.payloads[BOOTSTRAP_PAYLOAD]
    fixtures = snapshot.payloads[FIXTURES_PAYLOAD]
    captured_at = snapshot.metadata.captured_at_utc
    season = infer_season(snapshot)
    if training_seasons is not None:
        explicit_archive_seasons(training_seasons, current_season=season)

    # The deadline this capture is open for, read from the capture rather than supplied,
    # for the same reason the season is: a hand-passed gameweek can be the wrong one, and
    # the live path would then refuse the handoff after the work was done.
    deadlines = gameweek_deadlines(bootstrap)
    if gameweek is None:
        target_deadline = next_open_deadline(deadlines, as_of_utc=captured_at)
    else:
        matches = [entry for entry in deadlines if entry.gameweek == gameweek]
        if not matches:
            raise SystemExit(f"Capture {identifier} publishes no gameweek {gameweek} deadline.")
        target_deadline = matches[0]
    target = target_deadline.gameweek
    if (development_only or training_seasons is not None) and (season != "2026-27" or target <= 1):
        raise SystemExit("--development-only requires a 2026-27 in-season capture target.")
    # The in-season sample is every gameweek before the target, and the calendar alone is
    # not evidence that they were played: a capture taken mid-gameweek has a target whose
    # predecessors are still running, and `played` would count a week nobody has finished
    # (#224). The capture's own answer is one of two. `scored_gameweeks` is the event list's,
    # gated on `finished` **and** `data_checked`. `completed_gameweeks` is the fixture
    # list's: every match of the week finished, so its bonus is in, which is what the
    # component history below requires of each live document. The event flags follow the
    # fixtures by many hours (gameweek 13 of 2026-27 was unchecked thirteen hours after its
    # last kick-off with every fixture finished), and a week that is over by its fixtures
    # has been played, so either answer counts it. What the check still corrects is in the
    # next capture, and every capture builds its own handoff. A week counted before its
    # check is named in the diagnostics.
    #
    # This refuses rather than recounting. Deriving the number from the payload would change
    # the sample size, and the sample size changes the blend, so it is a model change that
    # owes a measurement rather than a guard that owes nothing. A correct capture is
    # unaffected: on `fpl-live-20260922T205533Z-7ff2c68eac7f` the target is 6 and the scored
    # set is {1, 2, 3, 4, 5}, so the two agree and nothing is raised.
    #
    # The comparison is over the set and not the count, because a gap in the middle is the
    # same defect and counting would not see it.
    played = target - 1
    unchecked = sorted(set(range(1, target)) - scored_gameweeks(bootstrap))
    unplayed = sorted(set(unchecked) - completed_gameweeks(fixtures)) if unchecked else []
    if unplayed:
        raise SystemExit(
            f"Capture {identifier} is open for gameweek {target}, so the in-season sample "
            f"would be {played} gameweeks, but {unplayed!r} are not over in this capture: "
            "its event list does not say they are finished and checked, and its fixture "
            "list does not say every match of theirs is finished. A mid-gameweek capture "
            "looks complete to the calendar and is not; take the capture after the previous "
            "week's last match."
        )

    roster = player_snapshot(bootstrap)
    history = in_season_totals(bootstrap, fixtures, captured_at_utc=captured_at)
    if archives is not None:
        panel = build_panel(archive_root, seasons=archives)
    elif development_only:
        panel = build_panel(archive_root, seasons=COMPONENT_TRAINING_SEASONS)
    else:
        panel = build_panel(archive_root)
    carried = carry_over_as_of(panel, target_season=season)
    # The opening control's own output, used only where a player has neither an in-season
    # record nor a carried one, so both paths price such a player identically by
    # construction rather than by two copies of one rule agreeing.
    fallback = build_opening_projection_from_snapshot(panel, roster, season=season)

    # Season minutes are divided by the weeks each player was listed in, not by `played`:
    # the direct-control route prices a late registration with exactly this number, and
    # the calendar count would charge him the weeks before he existed in the game.
    blend = blend_in_season_projection(
        roster,
        carried,
        history,
        fallback,
        gameweeks_played=played,
        gameweeks_listed=_listed_gameweeks(snapshot.payloads, bootstrap, played),
        config=config,
    )

    if (evidence_table_path is None) != (evidence_manifest_path is None):
        raise SystemExit("Evidence requires both --evidence-table and --evidence-manifest.")

    projected_table = blend.table
    model_version = IN_SEASON_MODEL_VERSION
    feature_contract_version = IN_SEASON_FEATURE_CONTRACT_VERSION
    diagnostics = dict(blend.diagnostics)
    if unchecked:
        # Absent from a capture whose every earlier week is checked, so its handoff keeps
        # the bytes and the fingerprint it always had.
        diagnostics["gameweeks_played_before_the_check"] = unchecked
    if archives is not None:
        assert training_seasons is not None
        diagnostics["fallback_training_seasons"] = list(archives)
        diagnostics["training_selection"] = {
            "contract_version": "prospective_training_selection_v1",
            "allowed_seasons": sorted(training_seasons),
            "archive_seasons_read": list(archives),
            "captured_history_season": season,
            "captured_history_role": "scoring_and_fallback_only",
        }
    elif development_only:
        diagnostics["fallback_training_seasons"] = list(COMPONENT_TRAINING_SEASONS)
    evidence_fingerprint: str | None = None
    # The base projection first — the component model when the capture carries settled
    # history, the legacy blend otherwise or on request — then, when the Top-100 evidence
    # is supplied, the same bounded uplift on whichever base was chosen. The two used to
    # be exclusive routes; they are one policy on two bases, and the handoff names which.
    if control_only:
        diagnostics["projection_selection"] = "explicit_legacy_control"
    else:
        history_weeks = tuple(range(max(1, target - COMPONENT_HISTORY_WINDOW), target))
        missing_history = [
            week for week in history_weeks if live_payload(week) not in snapshot.payloads
        ]
        if missing_history:
            diagnostics.update(
                {
                    "projection_selection": "legacy_control_fallback",
                    "component_fallback_reason": "missing_live_history_payloads",
                    "component_missing_gameweeks": missing_history,
                }
            )
        else:
            try:
                projected_table, component_diagnostics = _component_table(
                    archive_root,
                    bootstrap=bootstrap,
                    fixtures=fixtures,
                    event_payloads={
                        week: snapshot.payloads[live_payload(week)] for week in history_weeks
                    },
                    season=season,
                    target=target,
                    source_snapshot_id=identifier,
                    captured_at_utc=captured_at,
                    deadline_utc=target_deadline.deadline_utc,
                    fallback=blend.table,
                    training_seasons=training_seasons,
                    next_match=True,
                )
            except IncompleteLiveHistoryError as error:
                diagnostics.update(
                    {
                        "projection_selection": "legacy_control_fallback",
                        "component_fallback_reason": "provisional_live_history",
                        "component_fallback_detail": str(error),
                    }
                )
            else:
                model_version = COMPONENT_MODEL_VERSION
                feature_contract_version = COMPONENT_FEATURE_CONTRACT_VERSION
                diagnostics.update(component_diagnostics)
                diagnostics["projection_selection"] = "phase_c_component_default"

    # A club with no match this week: the component table says what one match of its next
    # gameweek is worth to its players. Taken apart here so every step below treats this
    # week's table as it always has, and given the same uplift where there is one.
    projected_table, next_match = _split_next_match(projected_table)

    if evidence_table_path is not None and evidence_manifest_path is not None:
        evidence = read_player_evidence_artifact(evidence_table_path, evidence_manifest_path)
        adjusted = apply_elite_evidence(
            projected_table,
            evidence,
            season=season,
            target_gameweek=target,
            deadline_timestamp_utc=target_deadline.deadline_utc,
            decision_captured_at_utc=captured_at,
        )
        projected_table = adjusted.table
        if next_match is not None:
            # The bounded relative uplift is a property of the player, not of the week: the
            # same support lifts his next match by the same share.
            lifted = apply_elite_evidence(
                next_match,
                evidence,
                season=season,
                target_gameweek=target,
                deadline_timestamp_utc=target_deadline.deadline_utc,
                decision_captured_at_utc=captured_at,
            )
            next_match = lifted.table
            diagnostics["elite_evidence_next_match_players_uplifted"] = lifted.diagnostics[
                "elite_evidence_players_uplifted"
            ]
        on_component = model_version == COMPONENT_MODEL_VERSION
        model_version = (
            COMPONENT_ELITE_MODEL_VERSION if on_component else ELITE_EVIDENCE_MODEL_VERSION
        )
        feature_contract_version = (
            COMPONENT_ELITE_FEATURE_CONTRACT_VERSION
            if on_component
            else ELITE_EVIDENCE_FEATURE_CONTRACT_VERSION
        )
        diagnostics.update(adjusted.diagnostics)
        manifest_digest = hashlib.sha256(evidence_manifest_path.read_bytes()).hexdigest()
        diagnostics["elite_evidence_manifest_sha256"] = manifest_digest
        evidence_fingerprint = hashlib.sha256(
            f"{evidence.attrs['table_sha256']}:{manifest_digest}".encode()
        ).hexdigest()
        diagnostics["elite_evidence_base_selection"] = diagnostics.get("projection_selection")
        diagnostics["projection_selection"] = (
            "phase_c_component_elite" if on_component else "legacy_elite_candidate"
        )

    expected = {
        int(code): float(points)
        for code, points in zip(
            projected_table["player_id"].astype("int64").tolist(),
            projected_table["expected_points"].astype("float64").tolist(),
            strict=True,
        )
    }
    projection = InSeasonProjection(
        season=season,
        gameweek=target,
        source_snapshot_id=identifier,
        model_name=CONTROL_MODEL_NAME,
        model_version=model_version,
        feature_contract_version=feature_contract_version,
        expected_points=expected,
        appearance_probability=_appearance(projected_table),
        evidence_fingerprint=evidence_fingerprint,
        diagnostics=diagnostics,
        next_match_expected_points=(
            None if next_match is None else _points(next_match, "expected_points")
        ),
        next_match_appearance_probability=(None if next_match is None else _appearance(next_match)),
    )
    if defensive_contribution:
        projection = served_handoff(snapshot, projection)
        model_version = projection.model_version
        diagnostics = dict(projection.diagnostics)

    path = handoff_path_for(handoff_root, season, target)
    written: Path | None = None
    if not dry_run:
        written = writer(path, projection)
        # Read it back through the consumer's own reader. The fingerprint check makes this
        # a measurement of producer-consumer agreement rather than a claim about it.
        reread = read_projection_handoff(written)
        if reread.fingerprint != projection.fingerprint:
            raise SystemExit(f"The handoff written to {written} does not read back identically.")

    report: dict[str, object] = {
        "snapshot_id": identifier,
        "captured_at_utc": captured_at,
        "season": season,
        "gameweek": target,
        "gameweeks_played": played,
        "handoff_path": str(path),
        "fingerprint": projection.fingerprint,
        "model_name": CONTROL_MODEL_NAME,
        "model_version": model_version,
        "version_is_promoted": model_version in IN_SEASON_CONTROL_MODEL_VERSIONS,
        **diagnostics,
    }
    return projection, written, report

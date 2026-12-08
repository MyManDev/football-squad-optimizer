"""Installed, transport-neutral rotation evidence export."""

import hashlib
import os
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pandas as pd

from squadopt.data._long_paths import addressable
from squadopt.data.atomic import write_document_once
from squadopt.data.capture import CapturedSnapshot, CaptureReader
from squadopt.data.claim_identity import normalise_claim_name
from squadopt.data.errors import DataError, InvalidValueError
from squadopt.data.sources.club_news import (
    ClubNewsError,
    FixtureClubNewsProvider,
    RawDocument,
)
from squadopt.data.sources.club_news_capture import CodedClub, read_club_news_capture
from squadopt.data.sources.club_news_claims import ParsedClaim, parse_claim_response
from squadopt.data.sources.club_news_coding import (
    UnlocatableClaim,
    locate_claims_reporting,
)
from squadopt.data.tables import EXPORT_LINE_TERMINATOR
from squadopt.data.timestamps import as_instant
from squadopt.features.rotation_evidence import (
    CONTRACT_VERSION,
    ClubModelProvenance,
    ModelProvenance,
    build_rotation_evidence_table,
)
from squadopt.features.rotation_evidence_artifact import ARTIFACT_CONTRACT_VERSION

_NAME_DIGEST_CHARACTERS: Final = 12


@dataclass(frozen=True, slots=True)
class RotationExportRequest:
    """One export, and exactly one club-news source.

    ``club_news_fixture`` and ``club_news_snapshot`` are alternatives, and exactly one must
    be given. The fixture stands in for a source and is what the offline tests use; the
    snapshot is a durable club-news capture, read from the same store as the decision
    capture. Refusing both is not pedantry: "which source produced this evidence" is the
    first question anyone asks of a row, and a precedence rule would answer it silently.
    """

    season: str
    target_gameweek: int
    deadline_utc: str
    snapshot: str
    snapshot_root: Path
    club_news_fixture: Path | None
    output_dir: Path
    club_news_snapshot: str | None = None
    table_name: str | None = None

    def __post_init__(self) -> None:
        if (self.club_news_fixture is None) == (self.club_news_snapshot is None):
            raise InvalidValueError(
                "Name exactly one club-news source: a fixture path or a capture id. Both "
                "would leave which one produced the evidence to a precedence rule, and "
                "neither leaves the week with no claims and no way to say why."
            )


def export_rotation_evidence(
    request: RotationExportRequest,
    *,
    repository_commit: str,
    capture_reader: CaptureReader,
) -> Mapping[str, object]:
    return _export(request, repository_commit=repository_commit, capture_reader=capture_reader)


@dataclass(frozen=True, slots=True)
class _ClubNewsInputs:
    """Everything the table needs from the club-news side of the week."""

    documents: tuple[RawDocument, ...]
    claims: tuple[ParsedClaim, ...]
    model: ClubModelProvenance
    clubs_declared: tuple[str, ...]
    clubs_covered: tuple[str, ...]
    unverifiable: tuple[UnlocatableClaim, ...] = ()
    unverifiable_response_clubs: Mapping[UnlocatableClaim, frozenset[str]] | None = None
    #: Covered clubs at least one of whose registered pages was not read. A narrowing of
    #: coverage, never a substitute for it -- every name here is also in ``clubs_covered``.
    clubs_partially_covered: tuple[str, ...] = ()
    capture_id: str | None = None
    captured_at_utc: str | None = None
    #: Responses the reader refused whole, each with the clubs it answered for and why.
    #: Those clubs are not in ``clubs_covered``: nothing they said survives into evidence.
    refused_responses: tuple[tuple[tuple[str, ...], str], ...] = ()


def _club_news_inputs(
    request: RotationExportRequest, *, capture_reader: CaptureReader
) -> _ClubNewsInputs:
    """Read the documents, claims and model provenance from whichever source was named.

    **The one construction site**, and now with two sources behind it rather than one. Both
    are pure: neither reaches a network nor calls a model. That is the whole shape of the
    integration -- the network adapter writes a capture in ``platform``, and this layer reads
    the capture. ``application`` therefore never imports ``platform``, and the import
    contract enforces it rather than a comment asking for it.

    Everything after this function -- locating, parsing, identity, the table, the manifest --
    is one path regardless of which source was used, so a fixture run and a capture run are
    the same production path with different bytes.
    """

    if request.club_news_snapshot is not None:
        return _inputs_from_capture(
            capture_reader.read_snapshot(request.snapshot_root, request.club_news_snapshot)
        )
    if request.club_news_fixture is None:  # pragma: no cover - __post_init__ refuses this
        raise InvalidValueError("No club-news source was named.")
    return _inputs_from_fixture(request.club_news_fixture)


def _inputs_from_capture(snapshot: CapturedSnapshot) -> _ClubNewsInputs:
    """Rebuild a week's club-news inputs from a durable capture.

    No network and no model: the documents and the raw responses come off the disk, the
    quotes are located against those same bytes, and the claims are parsed from the located
    result. Running this twice over one capture produces the same claims and the same table
    digest, which is what makes a decision defensible after the fact.

    **Responses are de-duplicated by their text before parsing.** One response can cover
    several clubs -- the fixture answers once for all of them -- and parsing the same
    response once per club would produce the same claim twice and refuse the week for a
    duplication this function created. Each distinct response is located only against the
    documents of its associated clubs; a per-club answer cannot borrow another call's sources.
    A legacy combined response retains every club explicitly associated with its stored text.
    The provenance mapping still has an entry per club.

    **A response the reader refuses whole costs the clubs it answered for, and not the
    week.** The parser refuses a response for a format breach, and for two claims about one
    player, because it has no rule for choosing between them. With one call per club that is
    one club's answer, and the other clubs' answers are still readable: they are kept, the
    refused club leaves the covered list, so its players read as not covered rather than as
    silent, and the refusal is returned with its reason. When no response survives there is
    no week to export, and the reader's own refusal is raised as before.
    """

    documents, coded, clubs_declared, clubs_covered, partially_covered = read_club_news_capture(
        snapshot
    )
    if not coded:
        raise DataError(
            f"{snapshot.metadata.snapshot_id} carries documents but no model response, so "
            "no claim can be read from it. A capture with nothing coded is a week that was "
            "read and not asked about."
        )

    claims: list[ParsedClaim] = []
    coverage_claims: list[ParsedClaim] = []
    unverifiable: list[UnlocatableClaim] = []
    unverifiable_response_clubs: dict[UnlocatableClaim, frozenset[str]] = {}
    refused: list[tuple[tuple[str, ...], str]] = []
    refusals: list[ClubNewsError] = []
    texts = tuple(dict.fromkeys(entry.response.text for entry in coded))
    for text in texts:
        associated = [entry for entry in coded if entry.response.text == text]
        response_clubs = {entry.club for entry in associated}
        response_documents = tuple(doc for doc in documents if doc.club in response_clubs)
        source_clubs: dict[str, set[str]] = {}
        for document in response_documents:
            for url in {document.requested_url, document.final_url}:
                source_clubs.setdefault(url, set()).add(normalise_claim_name(document.club))
        try:
            located, dropped = locate_claims_reporting(associated[0].response, response_documents)
            parsed = parse_claim_response(located, response_documents)
        except ClubNewsError as error:
            refusals.append(error)
            refused.append((tuple(entry.club for entry in associated), str(error)))
            continue
        claims.extend(parsed)
        # The table still counts resolved opponent mentions as refused claims. Coverage
        # and unresolved-player flags, however, describe only a club's own statements.
        coverage_claims.extend(
            claim
            for claim in parsed
            if source_clubs.get(claim.source_url) == {normalise_claim_name(claim.team_name)}
        )
        # A failed citation cannot establish source ownership. The stored response can:
        # its own-player error stays unresolved even if the cited URL was never fetched
        # or belongs to another club. An opponent response cannot flag that player.
        response_club_names = {normalise_claim_name(club) for club in response_clubs}
        for claim in dropped:
            if normalise_claim_name(claim.team_name) not in response_club_names:
                continue
            unverifiable.append(claim)
            unverifiable_response_clubs[claim] = unverifiable_response_clubs.get(
                claim, frozenset()
            ) | frozenset(response_clubs)

    if len(refusals) == len(texts):
        # Nothing the capture holds could be read, so there is no week left to narrow.
        raise refusals[0]
    without_answer = {club for clubs, _reason in refused for club in clubs}
    covered = _clubs_still_covered(
        tuple(club for club in clubs_covered if club not in without_answer),
        claims=coverage_claims,
        unverifiable=unverifiable,
    )
    # A club dropped from coverage above is no longer partly read either: it is unread, and
    # carrying its name in both lists would say two things about it at once.
    partial = tuple(club for club in partially_covered if club in set(covered))
    return _ClubNewsInputs(
        documents=documents,
        claims=tuple(claims),
        model=_provenance_from_capture(
            tuple(entry for entry in coded if entry.club not in without_answer)
        ),
        clubs_declared=clubs_declared,
        clubs_covered=covered,
        unverifiable=tuple(unverifiable),
        unverifiable_response_clubs=unverifiable_response_clubs,
        clubs_partially_covered=partial,
        capture_id=snapshot.metadata.snapshot_id,
        captured_at_utc=snapshot.metadata.captured_at_utc,
        refused_responses=tuple(refused),
    )


def _clubs_still_covered(
    clubs_covered: Sequence[str],
    *,
    claims: Sequence[ParsedClaim],
    unverifiable: Sequence[UnlocatableClaim],
) -> tuple[str, ...]:
    """Drop a club whose every claim lost its citation, and keep the rest covered.

    One unverifiable quote costs one claim. A club where *all* of them failed is a different
    state: nothing it said survives into evidence, so calling it covered would assert that its
    page was read into the table when none of it was. A club that was read and genuinely said
    nothing has no claims either way and stays covered, which is the distinction the coverage
    list exists to carry -- so only clubs that lost claims are reconsidered here.
    """

    lost = {normalise_claim_name(claim.team_name) for claim in unverifiable}
    if not lost:
        return tuple(clubs_covered)
    kept = {normalise_claim_name(claim.team_name) for claim in claims}
    return tuple(
        club
        for club in clubs_covered
        if normalise_claim_name(club) not in lost or normalise_claim_name(club) in kept
    )


def _provenance_from_capture(coded: Sequence[CodedClub]) -> ClubModelProvenance:
    """One provenance record per club, every field read from the capture.

    Nothing here is derived from a convention or a default. The response digest is taken
    over the stored bytes, the prompt digest is the one the capture recorded beside them, and
    the requested and serving model identities are the two the response itself carries. A
    week whose clubs disagree about any of the three is refused by
    :class:`ClubModelProvenance`, not smoothed over here.
    """

    return ClubModelProvenance(
        by_club={
            entry.club: ModelProvenance(
                identifier=entry.response.model_identifier,
                version=entry.response.model_version,
                prompt_sha256=entry.prompt_sha256,
                response_sha256=hashlib.sha256(entry.response.text.encode("utf-8")).hexdigest(),
                provider=entry.provider,
            )
            for entry in coded
        }
    )


def _inputs_from_fixture(fixture_path: Path) -> _ClubNewsInputs:
    """Read the same inputs from the committed synthetic fixture.

    Kept, and not as a courtesy: every offline test of the evidence path runs through here,
    and the fixture is the specification of the hard cases a live source cannot be relied on
    to contain.
    """

    provider = FixtureClubNewsProvider(fixture_path)
    documents = tuple(provider.fetch(url) for url in provider.urls)

    response = provider.code(documents, provider.roster())
    claims = parse_claim_response(response, documents)
    covered = provider.clubs_covered()
    provenance = ModelProvenance(
        identifier=response.model_identifier,
        version=response.model_version,
        # A6's prompt is a versioned constant, but it is not the question *this* response was
        # produced from: the fixture serves a canned answer that no prompt ever asked for.
        # Stamping it with `coding_prompt_sha256()` would claim the frozen prompt produced it,
        # which is a stronger and falser statement than a placeholder that says so plainly.
        prompt_sha256=hashlib.sha256(b"fixture-provider-has-no-prompt").hexdigest(),
        response_sha256=hashlib.sha256(response.text.encode("utf-8")).hexdigest(),
        # No adapter was asked, so no adapter is named. The same reasoning as the prompt
        # digest above: a fixture week is not a week served by a provider, and the manifest
        # saying nothing is the true statement.
        provider=None,
    )
    # Every covered club maps to this one response, which is what actually happened: the
    # fixture answers once for all of them, and saying so is not the same as pretending
    # there was a call per club. A real provider called per club builds this mapping from
    # its own responses and the digests then differ -- which is the case the table is now
    # able to record.
    model = ClubModelProvenance(by_club={club: provenance for club in covered})
    return _ClubNewsInputs(
        documents=documents,
        claims=claims,
        model=model,
        clubs_declared=provider.clubs_declared(),
        clubs_covered=covered,
    )


def _artifact_name(
    *,
    season: str,
    target_gameweek: int,
    distinguishing_snapshot: str,
    decision_snapshot_id: str | None = None,
) -> str:
    """The stem, built so a rehearsal is a different artifact from the real run.

    The digest is the capture the *claims* came from, because that is what a second run
    within one week actually changes. While the fixture stands in for a live source the
    claims are fixed, so the decision capture is what varies and is used instead; either
    way the manifest records both. When news and decision captures differ, a decision
    suffix prevents reusing that news for a later capture from colliding with this pair.
    """

    name = (
        f"{CONTRACT_VERSION}_{season}_gw{target_gameweek:02d}"
        f"_{distinguishing_snapshot[-_NAME_DIGEST_CHARACTERS:]}"
    )
    if decision_snapshot_id is not None and decision_snapshot_id != distinguishing_snapshot:
        name += f"_decision_{decision_snapshot_id[-_NAME_DIGEST_CHARACTERS:]}"
    return name


def _publish_once(payload: bytes, destination: Path) -> str:
    """Create a file exactly once, atomically, and say which of two happened.

    The bytes are completed and fsynced in a sibling temporary and published with a
    no-overwrite hard link, so the loser of a race compares its own bytes with the winner's
    and reports a replay when they agree. ``squadopt.data.atomic.write_bytes_once`` does the
    same, and the player evidence and settled outcomes exports publish through it.
    """

    Path(addressable(destination.parent)).mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.name}.tmp-{os.getpid()}-{secrets.token_hex(8)}"
    )
    try:
        with Path(addressable(temporary)).open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(addressable(temporary), addressable(destination))
        except FileExistsError:
            if Path(addressable(destination)).read_bytes() == payload:
                return "replay"
            raise DataError(
                f"{destination} already exists with different content; an artifact is never "
                "overwritten in place. Choose another name or remove it deliberately."
            ) from None
        return "written"
    finally:
        Path(addressable(temporary)).unlink(missing_ok=True)


def _manifest_identity(document: Mapping[str, object]) -> dict[str, object]:
    """What two exports of the same table must agree on: everything but the wall clock.

    A rerun within the week writes the same table and the same manifest except for
    ``generated_at_utc``; it is a replay, and the occupant's own stamp is the record.
    """

    return {key: value for key, value in document.items() if key != "generated_at_utc"}


def _table_bytes(table: pd.DataFrame) -> bytes:
    """The exact bytes the digest is taken over.

    The terminator is the project's own constant rather than pandas' platform default, so the
    digest identifies the table and not the operating system that wrote it.
    """

    return table.to_csv(index=False, lineterminator=EXPORT_LINE_TERMINATOR).encode("utf-8")


def _manifest(
    table: pd.DataFrame,
    *,
    season: str,
    target_gameweek: int,
    deadline_timestamp_utc: str,
    table_file: str,
    table_sha256: str,
    repository_commit: str,
    generated_at_utc: str,
    news_capture_id: str | None = None,
    news_captured_at_utc: str | None = None,
) -> dict[str, object]:
    attrs = table.attrs
    return {
        "contract_version": CONTRACT_VERSION,
        "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
        "season": season,
        "target_gameweek": target_gameweek,
        "deadline_timestamp_utc": deadline_timestamp_utc,
        "generated_at_utc": generated_at_utc,
        "repository_commit": repository_commit,
        "table_file": table_file,
        "table_sha256": table_sha256,
        "row_count": len(table),
        "roster_size": attrs["roster_size"],
        "roster_snapshot_id": attrs["roster_snapshot_id"],
        "source_snapshot_ids": list(attrs["source_snapshot_ids"]),
        "club_news_source_kind": "capture" if news_capture_id is not None else "fixture",
        "clubs_declared": list(attrs["clubs_declared"]),
        "clubs_covered": list(attrs["clubs_covered"]),
        "clubs_partially_covered": list(attrs["clubs_partially_covered"]),
        "documents_read": attrs["documents_read"],
        "document_sha256s": list(attrs["document_sha256s"]),
        "provider": attrs["provider"],
        "model_identifier": attrs["model_identifier"],
        "model_version": attrs["model_version"],
        "prompt_sha256": attrs["prompt_sha256"],
        "response_sha256s": list(attrs["response_sha256s"]),
        "claims_coded": attrs["claims_coded"],
        "claims_ambiguous": attrs["claims_ambiguous"],
        "players_with_conflicting_claims": list(attrs.get("players_with_conflicting_claims", ())),
        "players_not_addressed": attrs["players_not_addressed"],
        **(
            {
                "club_news_snapshot_id": news_capture_id,
                "club_news_captured_at_utc": news_captured_at_utc,
            }
            if news_capture_id is not None
            else {}
        ),
    }


def _decision_snapshot(
    root: Path, snapshot_id: str, *, capture_reader: CaptureReader
) -> CapturedSnapshot:
    return capture_reader.read_snapshot(root, snapshot_id)


def _export(
    arguments: RotationExportRequest, *, repository_commit: str, capture_reader: CaptureReader
) -> Mapping[str, object]:
    decision = _decision_snapshot(
        arguments.snapshot_root, arguments.snapshot, capture_reader=capture_reader
    )
    club_news = _club_news_inputs(arguments, capture_reader=capture_reader)
    if club_news.capture_id is not None and (
        club_news.captured_at_utc is None
        or as_instant(club_news.captured_at_utc) >= as_instant(decision.metadata.captured_at_utc)
    ):
        raise DataError("The club-news capture must complete before the decision capture.")
    table = build_rotation_evidence_table(
        season=arguments.season,
        target_gameweek=arguments.target_gameweek,
        deadline_timestamp_utc=arguments.deadline_utc,
        decision_snapshot=decision,
        claims=club_news.claims,
        documents=club_news.documents,
        clubs_declared=club_news.clubs_declared,
        clubs_covered=club_news.clubs_covered,
        clubs_partially_covered=club_news.clubs_partially_covered,
        model=club_news.model,
        unverifiable_claims=club_news.unverifiable,
        unverifiable_response_clubs=club_news.unverifiable_response_clubs,
        club_news_snapshot_id=arguments.club_news_snapshot,
    )
    name = arguments.table_name or _artifact_name(
        season=arguments.season,
        target_gameweek=arguments.target_gameweek,
        distinguishing_snapshot=arguments.club_news_snapshot or decision.metadata.snapshot_id,
        decision_snapshot_id=decision.metadata.snapshot_id,
    )
    table_path = arguments.output_dir / f"{name}.csv"
    manifest_path = arguments.output_dir / f"{name}.manifest.json"

    payload = _table_bytes(table)
    # The digest comes from the bytes that will be published, taken before publishing them,
    # so a replay and a first write record the same value for the same table.
    table_sha256 = hashlib.sha256(payload).hexdigest()
    table_outcome = _publish_once(payload, table_path)
    manifest = _manifest(
        table,
        season=arguments.season,
        target_gameweek=arguments.target_gameweek,
        deadline_timestamp_utc=arguments.deadline_utc,
        table_file=table_path.name,
        table_sha256=table_sha256,
        repository_commit=repository_commit,
        generated_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        news_capture_id=club_news.capture_id,
        news_captured_at_utc=club_news.captured_at_utc,
    )
    manifest_outcome = write_document_once(
        manifest, manifest_path, replay_identity=_manifest_identity
    )
    return {
        "table_path": table_path,
        "manifest_path": manifest_path,
        "table_sha256": table_sha256,
        "table_outcome": table_outcome,
        "manifest_outcome": manifest_outcome,
        "rows": len(table),
        "claims_coded": manifest["claims_coded"],
        "players_not_addressed": manifest["players_not_addressed"],
        # Not in the manifest, whose keys are the artifact contract's. The clubs are
        # absent from its covered list, which is what a reader of the table acts on.
        "responses_refused": [
            {"clubs": list(clubs), "reason": reason}
            for clubs, reason in club_news.refused_responses
        ],
    }

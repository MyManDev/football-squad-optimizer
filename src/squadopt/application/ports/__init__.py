"""The storage ports of the use cases: what a use case asks of durable state, as Protocols.

ADR 0011 (decision 1) declares each storage port in the innermost ring that consumes it. The
ports only the use cases consume belong here, one module per port group. `LeagueDocuments`
in `league_documents` is the one port of the published league tree: its directory, lookup,
device table digest and every write, the identity file included. `AdviceRecordFiles` in
`advice_records` lands the immutable member advice records, which live outside the tree. The
remaining planned groups are `archive` (`ArchiveReader`), `artifacts` (`ArtifactFiles`),
`club_news` (`ClubNewsFixture`, `ClubNewsFixtureOpener` and `ClubNewsSources`),
`rotation_evidence` (`RotationEvidenceReader`) and `revision` (`RevisionReader`).
`CaptureReader` is declared in `squadopt.data.capture`, because `live` consumes it as well,
and `LedgerStore` in `squadopt.live.ports`.

A port mirrors the existing `data` function one for one and is keyed by the root `Path` the
request already carries, so request types, command-line flags and the error messages that name
a root stay as they are. A use case takes its ports as required keyword-only arguments: not a
default value, not an import inside a function, not a registry. The file adapters are the
singletons of `squadopt.platform.storage`, wired at the composition roots, and
`tests/architecture/test_storage_ports.py` holds each adapter to its port. This package is a
source of the contract "The decision core imports no storage or source module", so nothing
here imports the storage half of `data`.
"""

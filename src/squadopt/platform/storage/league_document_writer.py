"""Filesystem implementation of the league publication writer."""

import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from squadopt.application.advice_record import (
    MEMBER_ADVICE_RECORD_CONTRACT_VERSION,
    RECORD_FILE,
    AdviceRecordNotLandedError,
)
from squadopt.application.ports.league_document_writer import LeagueDocumentWriter
from squadopt.data._long_paths import addressable
from squadopt.data.atomic import document_bytes, replace_retrying
from squadopt.data.errors import RenameRefusedError
from squadopt.live.ledger import (
    prune_stale_staging,
    record_lock,
    staging_directory,
    verify_manifest,
    write_manifest,
)


@dataclass(frozen=True, slots=True)
class FileLeagueDocumentWriter:
    """Expose rendered files and land immutable records using their existing write rules."""

    def write_text(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8", newline="\n")

    def replace_tree(self, source: Path, destination: Path) -> None:
        replace_retrying(source, destination)

    def write_identity(self, target: Path, record: Mapping[str, object]) -> None:
        temporary = target.with_name(target.name + ".tmp-" + uuid4().hex)
        try:
            Path(addressable(temporary)).write_bytes(document_bytes(record))
            replace_retrying(temporary, target)
        finally:
            Path(addressable(temporary)).unlink(missing_ok=True)

    def write_advice_record(
        self,
        directory: Path,
        record: Mapping[str, object],
        payload: bytes,
        check_existing: Callable[[bytes], None],
    ) -> None:
        entry_id = int(str(record["entry_id"]))
        season = str(record["season"])
        gameweek = int(str(record["gameweek"]))

        def check_settled() -> None:
            verify_manifest(directory)
            check_existing(Path(addressable(directory / RECORD_FILE)).read_bytes())

        if Path(addressable(directory)).exists():
            check_settled()
            return
        with record_lock(directory):
            # Re-check under the lock: another writer may have landed the record between the
            # check above and the lock, and the second writer must not overwrite the first.
            if Path(addressable(directory)).exists():
                check_settled()
                return
            # Staging siblings of a capture directory live in the member's week directory, so
            # that is the directory swept for the ones a dead writer left behind.
            prune_stale_staging(directory.parent.parent, f"entry-{entry_id}")
            staging = staging_directory(directory)
            # The staging sibling and the files inside it have longer names than the record
            # they become, so they are reached the way the landing rename already is.
            Path(addressable(staging)).mkdir(parents=True)
            landed = False
            try:
                Path(addressable(staging / RECORD_FILE)).write_bytes(payload)
                write_manifest(
                    staging,
                    contract_version=str(
                        record.get("contract_version", MEMBER_ADVICE_RECORD_CONTRACT_VERSION)
                    ),
                )
                verify_manifest(staging)
                # One rename: the record exists complete or does not exist at all. Windows
                # refuses that rename while anything still holds a handle on the bytes written
                # a moment ago, and the same rename then succeeds, so it is waited out rather
                # than failed. It used to be a plain os.replace inside a clause that deleted
                # the staging and re-raised: a scanner reading advice.json for a fraction of a
                # second was enough to destroy a complete record of a capture that is already
                # spent, and to do it for a reason the next attempt would not have had.
                try:
                    replace_retrying(staging, directory)
                    landed = True
                except PermissionError:
                    if not Path(addressable(directory)).exists():
                        raise
                    # The one refusal no retry survives: a record is already at this address.
                    # Under the lock that means another writer landed between the check above
                    # and here, and the occupant is the answer - the same advice replays, and
                    # different advice is the conflict it has always been. Ours is redundant
                    # either way, so it is the staging that goes, not the record.
                    check_settled()
                    return
                except RenameRefusedError as error:
                    raise AdviceRecordNotLandedError(
                        f"The advice record for entry {entry_id} in {season} gameweek "
                        f"{gameweek} was staged complete and could not be published: {error} "
                        "Nothing was recorded for this capture and nothing was overwritten; "
                        "re-run the publish of this capture to record it."
                    ) from error
            finally:
                # Everything that did not land is removed here, and only here: a staging that
                # landed *is* the record directory, and a staging that did not holds bytes
                # that are either incomplete or now redundant. Leaving one behind would leave
                # a half-written record beside the real ones for the stale sweep to find.
                if not landed:
                    shutil.rmtree(addressable(staging), ignore_errors=True)


LEAGUE_DOCUMENT_WRITER: LeagueDocumentWriter = FileLeagueDocumentWriter()

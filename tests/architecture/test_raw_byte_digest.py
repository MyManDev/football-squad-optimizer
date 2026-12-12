"""The audited raw-byte SHA-256 calculation is shared across publication and storage."""

import ast
from pathlib import Path

from squadopt.application import advice_record
from squadopt.data.checksums import sha256_of_bytes
from squadopt.live import ledger
from squadopt.platform import football_bundle


def test_digest_callers_share_the_storage_api_function() -> None:
    assert advice_record._sha256 is sha256_of_bytes
    assert ledger.digest_bytes is sha256_of_bytes
    assert football_bundle._digest is sha256_of_bytes


def test_only_one_function_hashes_an_unmodified_bytes_argument() -> None:
    package = Path(__file__).resolve().parents[2] / "src" / "squadopt"
    definitions = []
    for path in package.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or len(node.args.args) != 1:
                continue
            argument = node.args.args[0]
            if not isinstance(argument.annotation, ast.Name) or argument.annotation.id != "bytes":
                continue
            body = node.body[1:] if ast.get_docstring(node) is not None else node.body
            if len(body) != 1 or not isinstance(body[0], ast.Return) or body[0].value is None:
                continue
            if ast.unparse(body[0].value) in {
                f"sha256({argument.arg}).hexdigest()",
                f"hashlib.sha256({argument.arg}).hexdigest()",
            }:
                definitions.append((path.relative_to(package).as_posix(), node.name))
    assert definitions == [("data/digests.py", "sha256_of_bytes")]

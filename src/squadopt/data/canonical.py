"""Canonical representations shared by capture and file adapters."""

import hashlib


def sha256_of_bytes(content: bytes) -> str:
    """Return the lowercase hex SHA-256 digest of raw bytes."""

    return hashlib.sha256(content).hexdigest()

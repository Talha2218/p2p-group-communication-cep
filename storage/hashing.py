"""SHA-256 helpers. SHA-256 is a cryptographic hash (not encryption): it maps
any input to a 32-byte (256-bit) digest; a single changed bit changes the
digest completely, so comparing digests detects corruption."""

import hashlib

READ_BLOCK = 1024 * 1024


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(READ_BLOCK):
            digest.update(block)
    return digest.hexdigest()


def hash_file_and_chunks(path: str, chunk_size: int) -> tuple[str, list[str], int]:
    """One pass over the file: returns (whole-file SHA-256, per-chunk hashes, size)."""
    whole = hashlib.sha256()
    chunk_hashes: list[str] = []
    size = 0
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_size):
            whole.update(chunk)
            chunk_hashes.append(sha256_hex(chunk))
            size += len(chunk)
    return whole.hexdigest(), chunk_hashes, size

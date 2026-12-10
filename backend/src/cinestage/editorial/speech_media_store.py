"""Content-addressed local speech media storage with byte-level verification.

This is the desktop/single-host adapter. Cloud deployments must provide an
object-store implementation with equivalent immutable-key and checksum rules.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile
from typing import BinaryIO


class SpeechMediaError(RuntimeError):
    """Speech media is missing, malformed, or failed integrity verification."""


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_MEDIA_BYTES = 100 * 1024 * 1024


class FileSystemSpeechMediaStore:
    """Store immutable audio blobs under their SHA-256 digest."""

    def __init__(self, root: str | Path, *, max_bytes: int = _MAX_MEDIA_BYTES):
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        configured_root = Path(root).expanduser()
        configured_root.mkdir(parents=True, exist_ok=True)
        if configured_root.is_symlink():
            raise ValueError("speech media root must not be a symlink")
        self.root = configured_root.resolve()
        self.max_bytes = max_bytes

    @staticmethod
    def uri_for(digest: str) -> str:
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError("digest must be a lowercase SHA-256 hex string")
        return f"asset://sha256/{digest}"

    def _path_for_digest(self, digest: str) -> Path:
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise SpeechMediaError("invalid speech media digest")
        path = self.root / digest[:2] / digest[2:]
        # Resolve existing parents to reject symlink escapes.
        parent = path.parent.resolve()
        if parent != self.root and self.root not in parent.parents:
            raise SpeechMediaError("speech media path escapes configured root")
        return path

    def put_bytes(self, data: bytes) -> dict[str, str | int]:
        if not isinstance(data, bytes) or not data:
            raise SpeechMediaError("speech media must be non-empty bytes")
        if len(data) > self.max_bytes:
            raise SpeechMediaError("speech media exceeds configured size limit")
        digest = sha256(data).hexdigest()
        target = self._path_for_digest(digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            self.read_verified(self.uri_for(digest), expected_sha256=digest)
            return {"uri": self.uri_for(digest), "sha256": digest, "size_bytes": len(data)}
        fd, temporary = tempfile.mkstemp(prefix=".speech-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            # A content-addressed destination is immutable. Never overwrite it.
            try:
                os.link(temporary, target)
            except FileExistsError:
                self.read_verified(self.uri_for(digest), expected_sha256=digest)
            finally:
                os.unlink(temporary)
        except Exception:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise
        return {"uri": self.uri_for(digest), "sha256": digest, "size_bytes": len(data)}

    def read_verified(self, uri: str, *, expected_sha256: str) -> bytes:
        if not isinstance(uri, str) or not uri.startswith("asset://sha256/"):
            raise SpeechMediaError("speech media URI is not a local content-addressed asset")
        digest = uri.removeprefix("asset://sha256/")
        if digest != expected_sha256 or not _SHA256.fullmatch(digest):
            raise SpeechMediaError("speech media URI and expected digest do not match")
        path = self._path_for_digest(digest)
        try:
            if path.is_symlink():
                raise SpeechMediaError("speech media blob must not be a symlink")
            data = path.read_bytes()
        except FileNotFoundError as exc:
            raise SpeechMediaError("speech media blob does not exist") from exc
        if not data or len(data) > self.max_bytes or sha256(data).hexdigest() != digest:
            raise SpeechMediaError("speech media blob failed byte-level integrity verification")
        return data

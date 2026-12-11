"""Content-addressed media storage for approved asset reference images.

The storage layer is deliberately independent from Asset Bible metadata and
from any particular cloud vendor. AssetReferenceImage stores logical IDs;
this module stores bytes and returns stable, content-derived identifiers.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Protocol


_ALLOWED_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class StoredMedia:
    reference_id: str
    content_sha256: str
    mime_type: str
    size_bytes: int


class AssetMediaStore(Protocol):
    def _ensure_digest_parent(self, reference_id: str) -> int:
        """Create/open shard directories without following untrusted links."""
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        self.root.mkdir(parents=True, exist_ok=True)
        if os.open not in getattr(os, "supports_dir_fd", set()) or os.mkdir not in getattr(os, "supports_dir_fd", set()):
            raise IOError("safe descriptor-relative media writes are unsupported")
        if os.link not in getattr(os, "supports_dir_fd", set()):
            raise IOError("atomic no-replace media linking is unsupported")
        directory_flag = getattr(os, "O_DIRECTORY", 0)
        nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
        if not directory_flag or not nofollow_flag:
            raise IOError("safe no-follow directory access is unsupported")
        flags = os.O_RDONLY | directory_flag | nofollow_flag | getattr(os, "O_CLOEXEC", 0)
        try:
            current_fd = os.open(self.root, flags)
        except OSError as exc:
            raise IOError("media storage root cannot be opened safely") from exc
        try:
            for component in (reference_id[:2], reference_id[2:4]):
                try:
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except FileNotFoundError:
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=current_fd)
                    except FileExistsError:
                        pass
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except OSError as exc:
                    raise IOError("media shard directory cannot be opened safely") from exc
                os.close(current_fd)
                current_fd = next_fd
            return current_fd
        except Exception:
            os.close(current_fd)
            raise

    def _verify_existing_object(self, parent_fd: int, digest: str) -> None:
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(digest, flags, dir_fd=parent_fd)
        except OSError as exc:
            raise IOError("stored media path is not a safe regular file") from exc
        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode):
                raise IOError("stored media path is not a regular file")
            if metadata.st_size > self.max_bytes:
                raise IOError("stored media exceeds max_bytes")
            hasher = hashlib.sha256()
            total = 0
            while True:
                chunk = os.read(fd, min(1024 * 1024, self.max_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > self.max_bytes:
                    raise IOError("stored media exceeds max_bytes")
                hasher.update(chunk)
            if hasher.hexdigest() != digest:
                raise IOError("stored media content hash mismatch")
        finally:
            os.close(fd)

    def put_image(self, data: bytes, *, mime_type: str) -> StoredMedia:
        if not isinstance(data, bytes) or not data:
            raise ValueError("image data must be non-empty bytes")
        if len(data) > self.max_bytes:
            raise ValueError(f"image exceeds max_bytes ({self.max_bytes})")
        if mime_type not in _ALLOWED_MIME_TYPES:
            raise ValueError("unsupported image MIME type")
        if not _matches_image_signature(data, mime_type):
            raise ValueError("image bytes do not match declared MIME type")

        digest = hashlib.sha256(data).hexdigest()
        parent_fd = self._ensure_digest_parent(digest)
        temporary_name = f".upload-{os.getpid()}-{__import__('secrets').token_hex(16)}"
        temp_fd = None
        try:
            try:
                self._verify_existing_object(parent_fd, digest)
                return StoredMedia(digest, digest, mime_type, len(data))
            except FileNotFoundError:
                pass
            except IOError as exc:
                # A missing leaf is the only condition that permits creation.
                try:
                    os.stat(digest, dir_fd=parent_fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise exc

            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
            try:
                temp_fd = os.open(temporary_name, flags, 0o600, dir_fd=parent_fd)
            except OSError as exc:
                raise IOError("could not safely create media staging object") from exc
            view = memoryview(data)
            offset = 0
            while offset < len(view):
                written = os.write(temp_fd, view[offset:])
                if written <= 0:
                    raise IOError("short write while storing media")
                offset += written
            os.fsync(temp_fd)
            os.close(temp_fd)
            temp_fd = None

            try:
                os.link(
                    temporary_name,
                    digest,
                    src_dir_fd=parent_fd,
                    dst_dir_fd=parent_fd,
                    follow_symlinks=False,
                )
                os.fsync(parent_fd)
            except FileExistsError:
                # Another writer won the immutable-name race. Accept only
                # after verifying the exact object through a no-follow fd.
                self._verify_existing_object(parent_fd, digest)
            return StoredMedia(digest, digest, mime_type, len(data))
        finally:
            if temp_fd is not None:
                os.close(temp_fd)
            try:
                os.unlink(temporary_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
            finally:
                os.close(parent_fd)

    def read(self, reference_id: str) -> bytes: ...
    def exists(self, reference_id: str) -> bool: ...


class LocalAssetMediaStore:
    """Local content-addressed image store.

    Files are named only by their SHA-256 digest, never by user-provided paths
    or filenames. Writes use a temporary file and atomic replacement.
    """

    def __init__(self, root: str | Path, *, max_bytes: int = 20 * 1024 * 1024):
        self.root = Path(root).expanduser().resolve()
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.max_bytes = max_bytes

    def _path_for(self, reference_id: str) -> Path:
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        path = self.root / reference_id[:2] / reference_id[2:4] / reference_id
        # The digest-only path is contained under root even if implementation changes.
        if self.root not in path.resolve().parents:
            raise ValueError("media path escapes storage root")
        return path

    def _open_digest_parent(self, reference_id: str) -> int:
        """Open the digest's parent using no-follow directory descriptors.

        The configured root is trusted configuration. Every directory below
        it is opened relative to an already-open descriptor, so replacing a
        shard directory with a symlink cannot redirect the final open.
        """
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        if os.open not in getattr(os, "supports_dir_fd", set()):
            raise IOError("safe descriptor-relative media access is unsupported")
        directory_flag = getattr(os, "O_DIRECTORY", 0)
        nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
        if not directory_flag or not nofollow_flag:
            raise IOError("safe no-follow directory access is unsupported")
        flags = os.O_RDONLY | directory_flag | nofollow_flag | getattr(os, "O_CLOEXEC", 0)
        try:
            current_fd = os.open(self.root, flags)
        except OSError as exc:
            raise IOError("media storage root cannot be opened safely") from exc
        try:
            for component in (reference_id[:2], reference_id[2:4]):
                try:
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except OSError as exc:
                    raise IOError("media shard directory cannot be opened safely") from exc
                os.close(current_fd)
                current_fd = next_fd
            return current_fd
        except Exception:
            os.close(current_fd)
            raise

    def put_image(self, data: bytes, *, mime_type: str) -> StoredMedia:
        if not isinstance(data, bytes) or not data:
            raise ValueError("image data must be non-empty bytes")
        if len(data) > self.max_bytes:
            raise ValueError(f"image exceeds max_bytes ({self.max_bytes})")
        if mime_type not in _ALLOWED_MIME_TYPES:
            raise ValueError("unsupported image MIME type")
        if not _matches_image_signature(data, mime_type):
            raise ValueError("image bytes do not match declared MIME type")

        digest = hashlib.sha256(data).hexdigest()
        destination = self._path_for(digest)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            # A digest-shaped filename is not proof that its bytes are intact.
            # Never silently deduplicate against a corrupt or symlinked object.
            if destination.is_symlink() or not destination.is_file():
                raise IOError("stored media path is not a regular file")
            existing_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
            if existing_digest != digest:
                raise IOError("stored media content hash mismatch")
        else:
            fd, temporary_name = tempfile.mkstemp(prefix=".upload-", dir=destination.parent)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                # Another writer may have won the race. Its bytes must still
                # match this digest before we accept the deduplicated object.
                if destination.exists():
                    if destination.is_symlink() or not destination.is_file():
                        raise IOError("stored media path is not a regular file")
                    if hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
                        raise IOError("stored media content hash mismatch")
                else:
                    os.replace(temporary_name, destination)
            finally:
                if os.path.exists(temporary_name):
                    os.unlink(temporary_name)
        return StoredMedia(
            reference_id=digest,
            content_sha256=digest,
            mime_type=mime_type,
            size_bytes=len(data),
        )

    def read(self, reference_id: str) -> bytes:
        self._path_for(reference_id)  # validate the opaque digest before descriptor traversal
        parent_fd = self._open_digest_parent(reference_id)
        # Open the final component relative to a verified directory descriptor.
        # O_NOFOLLOW protects the leaf; descriptor-relative traversal protects
        # both shard directories from symlink substitution.
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | os.O_NOFOLLOW
        flags |= getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(reference_id, flags, dir_fd=parent_fd)
        except OSError as exc:
            raise IOError("stored media path cannot be opened safely") from exc
        finally:
            os.close(parent_fd)
        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode):
                raise IOError("stored media path is not a regular file")
            if metadata.st_size > self.max_bytes:
                raise IOError("stored media exceeds max_bytes")
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(fd, min(1024 * 1024, self.max_bytes + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > self.max_bytes:
                    raise IOError("stored media exceeds max_bytes")
            data = b"".join(chunks)
        finally:
            os.close(fd)
        if hashlib.sha256(data).hexdigest() != reference_id:
            raise IOError("stored media content hash mismatch")
        return data

    def exists(self, reference_id: str) -> bool:
        self._path_for(reference_id)
        try:
            parent_fd = self._open_digest_parent(reference_id)
        except IOError:
            # Missing or unsafe shard paths are not present as readable objects.
            return False
        try:
            try:
                metadata = os.stat(reference_id, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                return False
            return stat.S_ISREG(metadata.st_mode)
        finally:
            os.close(parent_fd)


def _matches_image_signature(data: bytes, mime_type: str) -> bool:
    if mime_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False

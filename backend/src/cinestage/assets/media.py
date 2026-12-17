"""Content-addressed media storage for approved asset reference images.

The storage layer is deliberately independent from Asset Bible metadata and
from any particular cloud vendor. AssetReferenceImage stores logical IDs;
this module stores bytes and returns stable, content-derived identifiers.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import errno
try:
    import fcntl
except ImportError:  # pragma: no cover - unsupported platforms fail closed at use time
    fcntl = None
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Callable, Iterator, Protocol


_ALLOWED_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class StoredMedia:
    reference_id: str
    content_sha256: str
    mime_type: str
    size_bytes: int


@dataclass(frozen=True)
class StagingFileCandidate:
    """Read-only snapshot of a crash-left or currently active staging entry."""

    relative_path: str
    size_bytes: int
    mtime_ns: int
    device: int
    inode: int


class AssetMediaStore(Protocol):
    def put_image(self, data: bytes, *, mime_type: str, publication_check: Callable[[str], None] | None = None) -> StoredMedia: ...
    def read(self, reference_id: str) -> bytes: ...
    def exists(self, reference_id: str) -> bool: ...


class LocalAssetMediaStore:
    """Local content-addressed image store with immutable, no-follow writes."""

    def __init__(self, root: str | Path, *, max_bytes: int = 20 * 1024 * 1024):
        self.root = Path(root).expanduser().resolve()
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.max_bytes = max_bytes

    def _path_for(self, reference_id: str) -> Path:
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        path = self.root / reference_id[:2] / reference_id[2:4] / reference_id
        if self.root not in path.resolve().parents:
            raise ValueError("media path escapes storage root")
        return path

    def _open_root_directory(self, *, create: bool) -> int:
        """Open the configured root by walking every absolute path component."""
        if os.open not in getattr(os, "supports_dir_fd", set()):
            raise IOError("safe descriptor-relative media access is unsupported")
        if create and os.mkdir not in getattr(os, "supports_dir_fd", set()):
            raise IOError("safe descriptor-relative media root creation is unsupported")
        directory_flag = getattr(os, "O_DIRECTORY", 0)
        nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
        if not directory_flag or not nofollow_flag:
            raise IOError("safe no-follow directory access is unsupported")
        flags = os.O_RDONLY | directory_flag | nofollow_flag | getattr(os, "O_CLOEXEC", 0)
        try:
            current_fd = os.open(os.path.sep, flags)
        except OSError as exc:
            raise IOError("filesystem root cannot be opened safely") from exc
        try:
            for component in self.root.parts[1:]:
                try:
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=current_fd)
                    except FileExistsError:
                        pass
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except OSError as exc:
                    raise IOError("media storage root path contains an unsafe component") from exc
                os.close(current_fd)
                current_fd = next_fd
            return current_fd
        except Exception as exc:
            os.close(current_fd)
            if isinstance(exc, IOError):
                raise
            raise IOError("media storage root path cannot be opened safely") from exc

    def _open_digest_parent(self, reference_id: str) -> int:
        """Open root and shard directories relative to no-follow descriptors."""
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        current_fd = self._open_root_directory(create=False)
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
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

    def _ensure_digest_parent(self, reference_id: str) -> int:
        """Create/open root and shard directories without following symlinks."""
        if not _SHA256_RE.fullmatch(reference_id):
            raise ValueError("invalid media reference_id")
        if os.open not in getattr(os, "supports_dir_fd", set()) or os.mkdir not in getattr(os, "supports_dir_fd", set()):
            raise IOError("safe descriptor-relative media writes are unsupported")
        if os.link not in getattr(os, "supports_dir_fd", set()):
            raise IOError("atomic no-replace media linking is unsupported")
        if os.link not in getattr(os, "supports_follow_symlinks", set()):
            raise IOError("no-follow atomic media linking is unsupported")
        if os.unlink not in getattr(os, "supports_dir_fd", set()):
            raise IOError("descriptor-relative media staging cleanup is unsupported")
        current_fd = self._open_root_directory(create=True)
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            for component in (reference_id[:2], reference_id[2:4]):
                try:
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except FileNotFoundError:
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=current_fd)
                    except FileExistsError:
                        pass
                    try:
                        next_fd = os.open(component, flags, dir_fd=current_fd)
                    except OSError as exc:
                        raise IOError("media shard directory cannot be opened safely") from exc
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
        except FileNotFoundError:
            raise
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

    @contextmanager
    def digest_lock(self, reference_id: str) -> Iterator[int]:
        """Acquire the stable per-digest Linux advisory lock used by writers.

        Lock files are persistent coordination objects: they must never be
        unlinked or replaced while this store is in use. This profile is
        single-host/local-filesystem only; unsupported platforms fail closed.
        """
        if not _SHA256_RE.fullmatch(reference_id or ""):
            raise ValueError("invalid media reference_id")
        if fcntl is None:
            raise IOError("stable media digest locking is unsupported on this platform")
        parent_fd = self._ensure_digest_parent(reference_id)
        lock_name = f".lock-{reference_id}"
        lock_fd = None
        try:
            flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
            try:
                lock_fd = os.open(lock_name, flags, 0o600, dir_fd=parent_fd)
            except OSError as exc:
                raise IOError("media digest lock cannot be opened safely") from exc
            metadata = os.fstat(lock_fd)
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                    or stat.S_IMODE(metadata.st_mode) & 0o077):
                raise IOError("media digest lock is not a private regular file")
            if hasattr(os, "geteuid") and metadata.st_uid != os.geteuid():
                raise IOError("media digest lock is not owned by the current user")
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            # Confirm the directory entry still names the inode we locked.
            current = os.stat(lock_name, dir_fd=parent_fd, follow_symlinks=False)
            if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                raise IOError("media digest lock identity changed while acquiring it")
            yield parent_fd
        finally:
            if lock_fd is not None:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(lock_fd)
            os.close(parent_fd)

    def put_image(
        self, data: bytes, *, mime_type: str,
        publication_check: Callable[[str], None] | None = None,
    ) -> StoredMedia:
        if not isinstance(data, bytes) or not data:
            raise ValueError("image data must be non-empty bytes")
        if len(data) > self.max_bytes:
            raise ValueError(f"image exceeds max_bytes ({self.max_bytes})")
        if mime_type not in _ALLOWED_MIME_TYPES:
            raise ValueError("unsupported image MIME type")
        if not _matches_image_signature(data, mime_type):
            raise ValueError("image bytes do not match declared MIME type")

        digest = hashlib.sha256(data).hexdigest()
        with self.digest_lock(digest) as parent_fd:
            return self._put_image_locked(
                data, mime_type=mime_type, digest=digest,
                parent_fd=parent_fd, publication_check=publication_check,
            )

    def _put_image_locked(
        self, data: bytes, *, mime_type: str, digest: str, parent_fd: int,
        publication_check: Callable[[str], None] | None,
    ) -> StoredMedia:
        temporary_name = f".upload-{os.getpid()}-{secrets.token_hex(16)}"
        temp_fd = None
        try:
            try:
                self._verify_existing_object(parent_fd, digest)
                if publication_check is not None:
                    publication_check(digest)
                return StoredMedia(digest, digest, mime_type, len(data))
            except FileNotFoundError:
                pass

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

            if publication_check is not None:
                publication_check(digest)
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
                self._verify_existing_object(parent_fd, digest)
            return StoredMedia(digest, digest, mime_type, len(data))
        finally:
            if temp_fd is not None:
                os.close(temp_fd)
            try:
                os.unlink(temporary_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
            else:
                # Persist removal of the staging directory entry. A crash
                # after a successful unlink must not resurrect the name.
                os.fsync(parent_fd)

    def delete_image_if_authorized(
        self, reference_id: str, *,
        deletion_check: Callable[[str], bool],
        deletion_complete: Callable[[str, int, int, int], bool] | None = None,
    ) -> bool:
        """Delete one verified object while holding its stable digest lock.

        The callback must perform the final transactional GC-claim, global
        reference and live-upload checks. It is invoked again immediately
        before unlink so a long verification cannot silently outlive authority.
        This primitive is not wired to an automatic worker.
        """
        if not _SHA256_RE.fullmatch(reference_id or ""):
            raise ValueError("invalid media reference_id")
        if not callable(deletion_check):
            raise TypeError("deletion_check must be callable")
        if deletion_complete is not None and not callable(deletion_complete):
            raise TypeError("deletion_complete must be callable")
        with self.digest_lock(reference_id) as parent_fd:
            if not deletion_check(reference_id):
                return False
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
            try:
                fd = os.open(reference_id, flags, dir_fd=parent_fd)
            except FileNotFoundError:
                # Crash recovery: unlink may have succeeded before its durable
                # SQLite receipt was committed. Reconcile absence only while
                # holding the digest lock and after fresh authorization.
                if deletion_complete is None:
                    return False
                return bool(deletion_check(reference_id) and deletion_complete(reference_id, 0, 0, 0))
            except OSError as exc:
                raise IOError("media object cannot be opened safely for deletion") from exc
            try:
                metadata = os.fstat(fd)
                if not stat.S_ISREG(metadata.st_mode):
                    raise IOError("media deletion target is not a regular file")
                if metadata.st_size > self.max_bytes:
                    raise IOError("media deletion target exceeds max_bytes")
                hasher = hashlib.sha256()
                total = 0
                while True:
                    chunk = os.read(fd, min(1024 * 1024, self.max_bytes + 1 - total))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise IOError("media deletion target exceeds max_bytes")
                    hasher.update(chunk)
                if hasher.hexdigest() != reference_id:
                    raise IOError("media deletion target content hash mismatch")
                current = os.stat(reference_id, dir_fd=parent_fd, follow_symlinks=False)
                if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                    raise IOError("media deletion target identity changed during verification")
                if not deletion_check(reference_id):
                    return False
                current = os.stat(reference_id, dir_fd=parent_fd, follow_symlinks=False)
                if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                    raise IOError("media deletion target identity changed before unlink")
                os.unlink(reference_id, dir_fd=parent_fd)
                os.fsync(parent_fd)
                if deletion_complete is not None:
                    return bool(deletion_complete(
                        reference_id, metadata.st_size, metadata.st_dev, metadata.st_ino,
                    ))
                return True
            finally:
                os.close(fd)

    def inventory_staging_files(self, *, limit: int = 1000) -> tuple[StagingFileCandidate, ...]:
        """Return a bounded, read-only snapshot of safe regular .upload-* entries.

        Results are advisory only. A file may still belong to a live writer, and
        this method does not establish ownership, age-based eligibility, or
        permission to delete any entry.
        """
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10000:
            raise ValueError("limit must be an integer between 1 and 10000")
        if os.open not in getattr(os, "supports_dir_fd", set()):
            raise IOError("descriptor-relative staging inventory is unsupported")
        if os.scandir not in getattr(os, "supports_fd", set()):
            raise IOError("descriptor-relative directory scanning is unsupported")
        directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )
        if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
            raise IOError("safe no-follow staging inventory is unsupported")

        candidates: list[StagingFileCandidate] = []
        root_fd = self._open_root_directory(create=False)
        try:
            with os.scandir(root_fd) as first_entries:
                first_names = sorted(entry.name for entry in first_entries)
            stop = False
            for first_name in first_names:
                if not re.fullmatch(r"[0-9a-f]{2}", first_name):
                    continue
                try:
                    first_fd = os.open(first_name, directory_flags, dir_fd=root_fd)
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    # A replaced symlink or non-directory is not traversed.
                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                        continue
                    raise IOError("staging inventory could not safely open first shard") from exc
                try:
                    with os.scandir(first_fd) as second_entries:
                        second_names = sorted(entry.name for entry in second_entries)
                    for second_name in second_names:
                        if not re.fullmatch(r"[0-9a-f]{2}", second_name):
                            continue
                        try:
                            second_fd = os.open(second_name, directory_flags, dir_fd=first_fd)
                        except FileNotFoundError:
                            continue
                        except OSError as exc:
                            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                                continue
                            raise IOError("staging inventory could not safely open second shard") from exc
                        try:
                            with os.scandir(second_fd) as entries:
                                staging_names = sorted(
                                    entry.name for entry in entries if entry.name.startswith(".upload-")
                                )
                            for name in staging_names:
                                try:
                                    fd = os.open(
                                        name,
                                        os.O_RDONLY
                                        | getattr(os, "O_BINARY", 0)
                                        | getattr(os, "O_NOFOLLOW", 0)
                                        | getattr(os, "O_NONBLOCK", 0)
                                        | getattr(os, "O_CLOEXEC", 0),
                                        dir_fd=second_fd,
                                    )
                                except FileNotFoundError:
                                    continue
                                except OSError as exc:
                                    # Do not follow a raced symlink or include an unsafe entry.
                                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                                        continue
                                    raise IOError("staging inventory could not safely open an entry") from exc
                                try:
                                    metadata = os.fstat(fd)
                                    if not stat.S_ISREG(metadata.st_mode):
                                        continue
                                    candidates.append(
                                        StagingFileCandidate(
                                            relative_path=f"{first_name}/{second_name}/{name}",
                                            size_bytes=metadata.st_size,
                                            mtime_ns=metadata.st_mtime_ns,
                                            device=metadata.st_dev,
                                            inode=metadata.st_ino,
                                        )
                                    )
                                finally:
                                    os.close(fd)
                                if len(candidates) >= limit:
                                    stop = True
                                    break
                        finally:
                            os.close(second_fd)
                        if stop:
                            break
                finally:
                    os.close(first_fd)
                if stop:
                    break
        finally:
            os.close(root_fd)
        return tuple(candidates)

    def read(self, reference_id: str) -> bytes:
        parent_fd = self._open_digest_parent(reference_id)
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
        try:
            parent_fd = self._open_digest_parent(reference_id)
        except IOError:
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

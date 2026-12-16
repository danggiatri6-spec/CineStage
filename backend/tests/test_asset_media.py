import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from cinestage.assets.media import LocalAssetMediaStore


PNG = b"\x89PNG\r\n\x1a\n" + b"test-payload"


def test_local_media_store_round_trips_content_addressed_image(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")

    assert stored.reference_id == hashlib.sha256(PNG).hexdigest()
    assert stored.content_sha256 == stored.reference_id
    assert stored.size_bytes == len(PNG)
    assert store.exists(stored.reference_id)
    assert store.read(stored.reference_id) == PNG


def test_identical_uploads_are_deduplicated(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    first = store.put_image(PNG, mime_type="image/png")
    second = store.put_image(PNG, mime_type="image/png")

    assert first == second
    assert len(list(tmp_path.rglob(first.reference_id))) == 1


@pytest.mark.parametrize(
    ("data", "mime_type"),
    [
        (b"", "image/png"),
        (b"not-an-image", "image/png"),
        (PNG, "image/svg+xml"),
        (PNG, "image/jpeg"),
    ],
)
def test_rejects_empty_invalid_or_mismatched_images(tmp_path, data, mime_type):
    store = LocalAssetMediaStore(tmp_path)
    with pytest.raises(ValueError):
        store.put_image(data, mime_type=mime_type)


def test_rejects_oversized_image(tmp_path):
    store = LocalAssetMediaStore(tmp_path, max_bytes=8)
    with pytest.raises(ValueError, match="max_bytes"):
        store.put_image(PNG, mime_type="image/png")


def test_rejects_path_traversal_and_non_digest_ids(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    with pytest.raises(ValueError, match="reference_id"):
        store.read("../../etc/passwd")


def test_detects_corrupted_stored_content(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / stored.reference_id
    path.write_bytes(b"corrupted")

    with pytest.raises(IOError, match="hash mismatch"):
        store.read(stored.reference_id)


def test_upload_refuses_to_deduplicate_corrupted_existing_object(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / stored.reference_id
    path.write_bytes(b"tampered")

    with pytest.raises(IOError, match="hash mismatch"):
        store.put_image(PNG, mime_type="image/png")


def test_upload_refuses_symlink_at_content_addressed_path(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / stored.reference_id
    path.unlink()
    outside = tmp_path / "outside"
    outside.write_bytes(PNG)
    path.symlink_to(outside)

    with pytest.raises(IOError, match="regular file"):
        store.put_image(PNG, mime_type="image/png")


def test_read_rejects_symlinked_intermediate_shard_directory(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    shard = tmp_path / stored.reference_id[:2]
    alternate = tmp_path / "alternate-shard"
    shard.rename(alternate)
    shard.symlink_to(alternate, target_is_directory=True)

    # The target remains inside the configured root, so path-resolution-only
    # containment checks are insufficient; descriptor traversal must reject it.
    with pytest.raises(IOError, match="shard directory"):
        store.read(stored.reference_id)


def test_exists_rejects_symlinked_intermediate_shard_directory(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    shard = tmp_path / stored.reference_id[:2]
    alternate = tmp_path / "alternate-shard"
    shard.rename(alternate)
    shard.symlink_to(alternate, target_is_directory=True)

    assert store.exists(stored.reference_id) is False



def test_concurrent_identical_uploads_create_one_immutable_object(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: store.put_image(PNG, mime_type="image/png"), range(24)))

    assert all(result == results[0] for result in results)
    assert store.read(results[0].reference_id) == PNG
    assert len(list(tmp_path.rglob(results[0].reference_id))) == 1
    assert not list(tmp_path.rglob(".upload-*"))


def test_upload_rejects_symlinked_intermediate_shard_directory(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    shard = tmp_path / stored.reference_id[:2]
    alternate = tmp_path / "alternate-shard"
    shard.rename(alternate)
    shard.symlink_to(alternate, target_is_directory=True)

    with pytest.raises(IOError, match="shard directory"):
        store.put_image(PNG, mime_type="image/png")

def test_read_rejects_symlinked_storage_root_ancestor_after_initialization(tmp_path):
    parent = tmp_path / "storage-parent"
    parent.mkdir()
    root = parent / "media"
    store = LocalAssetMediaStore(root)
    stored = store.put_image(PNG, mime_type="image/png")

    moved = tmp_path / "moved-parent"
    parent.rename(moved)
    parent.symlink_to(moved, target_is_directory=True)

    with pytest.raises(IOError, match="storage root path"):
        store.read(stored.reference_id)


def test_upload_rejects_symlinked_storage_root_ancestor_after_initialization(tmp_path):
    parent = tmp_path / "storage-parent"
    parent.mkdir()
    root = parent / "media"
    store = LocalAssetMediaStore(root)

    moved = tmp_path / "moved-parent"
    parent.rename(moved)
    parent.symlink_to(moved, target_is_directory=True)

    with pytest.raises(IOError, match="storage root path"):
        store.put_image(PNG, mime_type="image/png")



def test_exists_uses_descriptor_traversal_without_path_resolution(tmp_path, monkeypatch):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")

    def reject_path_resolution(_reference_id):
        raise AssertionError("exists() must not resolve a filesystem path")

    monkeypatch.setattr(store, "_path_for", reject_path_resolution)
    assert store.exists(stored.reference_id) is True


def test_upload_fails_closed_without_no_follow_hardlink_support(tmp_path, monkeypatch):
    import os

    supported = set(os.supports_follow_symlinks)
    supported.discard(os.link)
    monkeypatch.setattr(os, "supports_follow_symlinks", supported)
    store = LocalAssetMediaStore(tmp_path)

    with pytest.raises(IOError, match="no-follow atomic media linking"):
        store.put_image(PNG, mime_type="image/png")

    assert not list(tmp_path.rglob(".upload-*"))


def test_upload_fails_closed_without_descriptor_relative_unlink(tmp_path, monkeypatch):
    import os

    supported = set(os.supports_dir_fd)
    supported.discard(os.unlink)
    monkeypatch.setattr(os, "supports_dir_fd", supported)
    store = LocalAssetMediaStore(tmp_path)

    with pytest.raises(IOError, match="descriptor-relative media staging cleanup"):
        store.put_image(PNG, mime_type="image/png")

    assert not list(tmp_path.rglob(".upload-*"))



def test_upload_fsyncs_shard_directory_after_staging_unlink(tmp_path, monkeypatch):
    import os

    store = LocalAssetMediaStore(tmp_path)
    events = []
    real_fsync = os.fsync
    real_unlink = os.unlink

    def tracked_fsync(fd):
        events.append("fsync")
        return real_fsync(fd)

    def tracked_unlink(path, *args, **kwargs):
        result = real_unlink(path, *args, **kwargs)
        if str(path).startswith(".upload-"):
            events.append("unlink")
        return result

    monkeypatch.setattr(os, "fsync", tracked_fsync)
    monkeypatch.setattr(os, "unlink", tracked_unlink)
    # Preserve the dir_fd capability declaration for the wrapped function.
    monkeypatch.setattr(os, "supports_dir_fd", set(os.supports_dir_fd) | {tracked_unlink})

    store.put_image(PNG, mime_type="image/png")

    assert "unlink" in events
    unlink_index = events.index("unlink")
    assert events[unlink_index + 1] == "fsync"


def test_inventory_staging_files_is_read_only_and_excludes_symlinks_and_directories(tmp_path):
    import os

    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    shard = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4]

    staging = shard / ".upload-crash-left"
    staging.write_bytes(b"partial upload")
    outside = tmp_path / "outside"
    outside.write_bytes(b"must not be followed")
    (shard / ".upload-symlink").symlink_to(outside)
    (shard / ".upload-directory").mkdir()

    candidates = store.inventory_staging_files()

    assert len(candidates) == 1
    candidate = candidates[0]
    metadata = staging.stat()
    assert candidate.relative_path == (
        f"{stored.reference_id[:2]}/{stored.reference_id[2:4]}/.upload-crash-left"
    )
    assert candidate.size_bytes == len(b"partial upload")
    assert candidate.mtime_ns == metadata.st_mtime_ns
    assert candidate.device == metadata.st_dev
    assert candidate.inode == metadata.st_ino
    # Inventory is advisory and must not remove or mutate any entry.
    assert staging.read_bytes() == b"partial upload"
    assert outside.read_bytes() == b"must not be followed"


def test_inventory_staging_files_enforces_a_bounded_limit(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    shard = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4]
    (shard / ".upload-one").write_bytes(b"1")
    (shard / ".upload-two").write_bytes(b"22")

    candidates = store.inventory_staging_files(limit=1)

    assert len(candidates) == 1
    assert candidates[0].relative_path.endswith(".upload-one")


@pytest.mark.parametrize("limit", [0, -1, 10001, True, 1.5])
def test_inventory_staging_files_rejects_invalid_limits(tmp_path, limit):
    store = LocalAssetMediaStore(tmp_path)
    with pytest.raises(ValueError, match="limit"):
        store.inventory_staging_files(limit=limit)


def test_inventory_staging_files_fails_closed_without_fd_scandir(tmp_path, monkeypatch):
    import os

    supported = set(os.supports_fd)
    supported.discard(os.scandir)
    monkeypatch.setattr(os, "supports_fd", supported)
    store = LocalAssetMediaStore(tmp_path)

    with pytest.raises(IOError, match="descriptor-relative directory scanning"):
        store.inventory_staging_files()


def test_inventory_staging_files_does_not_follow_replaced_storage_root_symlink(tmp_path):
    store = LocalAssetMediaStore(tmp_path / "media")
    store.put_image(PNG, mime_type="image/png")

    root = tmp_path / "media"
    moved_root = tmp_path / "media-original"
    outside = tmp_path / "outside-root"
    outside.mkdir()
    (outside / ".upload-escape").write_bytes(b"outside")

    root.rename(moved_root)
    root.symlink_to(outside, target_is_directory=True)

    with pytest.raises(IOError, match="unsafe component"):
        store.inventory_staging_files()

    assert (outside / ".upload-escape").read_bytes() == b"outside"


def test_inventory_staging_files_does_not_follow_replaced_shard_symlink(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")

    first_shard = tmp_path / stored.reference_id[:2]
    second_shard = first_shard / stored.reference_id[2:4]
    moved_shard = tmp_path / "moved-shard"
    moved_shard.mkdir()
    outside_entry = moved_shard / ".upload-escape"
    outside_entry.write_bytes(b"outside")

    second_shard.rename(tmp_path / "original-shard")
    second_shard.symlink_to(moved_shard, target_is_directory=True)

    assert store.inventory_staging_files() == ()
    assert outside_entry.read_bytes() == b"outside"



def test_media_publication_check_runs_while_stable_digest_lock_is_held(tmp_path):
    import fcntl
    import os

    store = LocalAssetMediaStore(tmp_path)
    digest = hashlib.sha256(PNG).hexdigest()
    lock_path = tmp_path / digest[:2] / digest[2:4] / f".lock-{digest}"
    observed = []

    def check(locked_digest):
        assert locked_digest == digest
        fd = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            observed.append(True)
        finally:
            os.close(fd)

    stored = store.put_image(PNG, mime_type="image/png", publication_check=check)
    assert stored.reference_id == digest
    assert observed == [True]
    assert lock_path.is_file()


def test_rejected_media_publication_check_does_not_publish_object(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    digest = hashlib.sha256(PNG).hexdigest()

    def reject(_digest):
        raise RuntimeError("stale upload attempt")

    with pytest.raises(RuntimeError, match="stale upload attempt"):
        store.put_image(PNG, mime_type="image/png", publication_check=reject)
    assert not store.exists(digest)



def test_media_store_rejects_symlinked_digest_lock(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    lock_path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / f".lock-{stored.reference_id}"
    lock_path.unlink()
    outside = tmp_path / "outside-lock"
    outside.write_bytes(b"must not be opened as a lock")
    lock_path.symlink_to(outside)

    with pytest.raises(IOError, match="lock cannot be opened safely"):
        store.put_image(PNG, mime_type="image/png")
    assert outside.read_bytes() == b"must not be opened as a lock"



def _hold_media_digest_lock(root, digest, acquired, release):
    from cinestage.assets.media import LocalAssetMediaStore

    store = LocalAssetMediaStore(root)
    with store.digest_lock(digest):
        acquired.set()
        release.wait(10)


def test_digest_lock_excludes_an_independent_process(tmp_path):
    import fcntl
    import multiprocessing
    import os

    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    release = context.Event()
    process = context.Process(
        target=_hold_media_digest_lock,
        args=(str(tmp_path), stored.reference_id, acquired, release),
    )
    process.start()
    try:
        assert acquired.wait(10)
        lock_path = (
            tmp_path / stored.reference_id[:2] / stored.reference_id[2:4]
            / f".lock-{stored.reference_id}"
        )
        fd = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
    finally:
        release.set()
        process.join(10)
        if process.is_alive():
            process.terminate()
            process.join(5)
    assert process.exitcode == 0


def test_digest_lock_is_released_when_holder_process_dies(tmp_path):
    import multiprocessing

    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    release = context.Event()
    process = context.Process(
        target=_hold_media_digest_lock,
        args=(str(tmp_path), stored.reference_id, acquired, release),
    )
    process.start()
    assert acquired.wait(10)
    process.terminate()
    process.join(10)
    assert process.exitcode is not None

    # Kernel advisory locks are released on process death; the same digest
    # can be safely acquired by a recovering worker.
    with store.digest_lock(stored.reference_id):
        assert store.read(stored.reference_id) == PNG



def test_authorized_media_delete_verifies_hash_and_rechecks_under_digest_lock(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    checks = []

    def authorize(digest):
        checks.append(digest)
        assert store.exists(digest)
        return True

    assert store.delete_image_if_authorized(
        stored.reference_id, deletion_check=authorize,
    )
    assert checks == [stored.reference_id, stored.reference_id]
    assert not store.exists(stored.reference_id)


def test_media_delete_fails_closed_when_final_authorization_is_revoked(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    checks = 0

    def revoke_on_second_check(_digest):
        nonlocal checks
        checks += 1
        return checks == 1

    assert not store.delete_image_if_authorized(
        stored.reference_id, deletion_check=revoke_on_second_check,
    )
    assert checks == 2
    assert store.exists(stored.reference_id)


def test_media_delete_rejects_object_hash_mismatch(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    parent = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4]
    (parent / stored.reference_id).write_bytes(b"not the content addressed bytes")
    with pytest.raises(IOError, match="content hash mismatch"):
        store.delete_image_if_authorized(
            stored.reference_id, deletion_check=lambda _digest: True,
        )
    assert (parent / stored.reference_id).exists()


def test_delete_reconciles_absent_object_after_unlink_before_receipt_crash(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / stored.reference_id
    path.unlink()
    authorization_calls = []
    receipts = []

    def authorize(digest):
        authorization_calls.append(digest)
        return True

    def complete(digest, size_bytes, device, inode):
        receipts.append((digest, size_bytes, device, inode))
        return True

    assert store.delete_image_if_authorized(
        stored.reference_id,
        deletion_check=authorize,
        deletion_complete=complete,
    ) is True
    assert authorization_calls == [stored.reference_id, stored.reference_id]
    assert receipts == [(stored.reference_id, 0, 0, 0)]


def test_delete_does_not_record_receipt_when_absent_object_reauthorization_fails(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = tmp_path / stored.reference_id[:2] / stored.reference_id[2:4] / stored.reference_id
    path.unlink()
    calls = []
    receipts = []

    def authorize(_digest):
        calls.append(True)
        return len(calls) == 1

    assert store.delete_image_if_authorized(
        stored.reference_id,
        deletion_check=authorize,
        deletion_complete=lambda *args: receipts.append(args) or True,
    ) is False
    assert receipts == []

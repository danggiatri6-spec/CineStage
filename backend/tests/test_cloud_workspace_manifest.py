import hashlib
from pathlib import Path

import pytest

from cinestage.execution.cloud_workspace import (
    WorkspaceFile, WorkspaceSnapshot, PublishedWorkspace,
    validate_workspace_manifest, workspace_manifest_sha256, verify_workspace_contents,
    verify_workspace_snapshot,
)


def entry(path="assets/hero.png", size=12, digest="a" * 64):
    return WorkspaceFile(relative_path=path, size_bytes=size, sha256=digest)


def test_manifest_is_sorted_and_keeps_immutable_file_records():
    result = validate_workspace_manifest([entry("z/file.bin"), entry("a/file.bin")])
    assert [item.relative_path for item in result] == ["a/file.bin", "z/file.bin"]


@pytest.mark.parametrize("path", [
    "../secret", "/absolute/file", "a/../secret", "a//file", "a\\\\secret", "a/./file",
])
def test_manifest_rejects_unsafe_paths(path):
    with pytest.raises(ValueError, match="unsafe"):
        validate_workspace_manifest([entry(path)])


def test_manifest_rejects_duplicate_paths_invalid_size_and_digest():
    with pytest.raises(ValueError, match="duplicate"):
        validate_workspace_manifest([entry(), entry()])
    with pytest.raises(ValueError, match="size"):
        validate_workspace_manifest([entry(size=-1)])
    with pytest.raises(ValueError, match="SHA-256"):
        validate_workspace_manifest([entry(digest="not-a-digest")])


def test_manifest_digest_is_order_independent_and_content_sensitive():
    first = [entry("b/file.bin"), entry("a/file.bin")]
    reordered = list(reversed(first))
    assert workspace_manifest_sha256(first) == workspace_manifest_sha256(reordered)
    changed = [entry("b/file.bin", size=13), entry("a/file.bin")]
    assert workspace_manifest_sha256(first) != workspace_manifest_sha256(changed)


def test_workspace_snapshot_identity_and_published_prefix_are_validated():
    digest = "b" * 64
    snapshot = WorkspaceSnapshot("tenant", "project", 3, digest)
    assert snapshot.revision == 3
    with pytest.raises(ValueError, match="revision"):
        WorkspaceSnapshot("tenant", "project", 1.5, digest)
    with pytest.raises(ValueError, match="SHA-256"):
        WorkspaceSnapshot("tenant", "project", 3, "invalid")
    with pytest.raises(ValueError, match="object_prefix"):
        PublishedWorkspace("tenant", "project", 3, digest, " ")



def test_manifest_rejects_windows_drive_absolute_paths():
    with pytest.raises(ValueError, match="unsafe"):
        validate_workspace_manifest([entry("C:/workspace/secret.txt")])


def test_workspace_content_verification_checks_exact_files_hashes_and_sizes(tmp_path):
    payload = b"immutable project bytes"
    digest = hashlib.sha256(payload).hexdigest()
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "hero.bin").write_bytes(payload)
    manifest = [entry("assets/hero.bin", size=len(payload), digest=digest)]
    verified = verify_workspace_contents(tmp_path, manifest)
    assert verified == tuple(manifest)


def test_workspace_content_verification_rejects_missing_extra_and_modified_files(tmp_path):
    payload = b"original"
    digest = hashlib.sha256(payload).hexdigest()
    (tmp_path / "asset.bin").write_bytes(payload)
    manifest = [entry("asset.bin", size=len(payload), digest=digest)]
    verify_workspace_contents(tmp_path, manifest)

    (tmp_path / "extra.bin").write_bytes(b"extra")
    with pytest.raises(ValueError, match="unmanifested"):
        verify_workspace_contents(tmp_path, manifest)
    (tmp_path / "extra.bin").unlink()

    (tmp_path / "asset.bin").write_bytes(b"modified")
    with pytest.raises(ValueError, match="mismatch"):
        verify_workspace_contents(tmp_path, manifest)

    (tmp_path / "asset.bin").unlink()
    with pytest.raises(ValueError, match="missing"):
        verify_workspace_contents(tmp_path, manifest)


def test_workspace_content_verification_rejects_symlinks(tmp_path):
    outside = tmp_path.parent / "outside-workspace-file"
    outside.write_bytes(b"outside")
    (tmp_path / "linked.bin").symlink_to(outside)
    digest = hashlib.sha256(b"outside").hexdigest()
    with pytest.raises(ValueError, match="symbolic link"):
        verify_workspace_contents(
            tmp_path, [entry("linked.bin", size=len(b"outside"), digest=digest)]
        )



def test_workspace_snapshot_verification_binds_manifest_digest(tmp_path):
    payload = b"snapshot-bound bytes"
    digest = hashlib.sha256(payload).hexdigest()
    (tmp_path / "asset.bin").write_bytes(payload)
    manifest = [entry("asset.bin", size=len(payload), digest=digest)]
    snapshot = WorkspaceSnapshot(
        "tenant", "project", 7, workspace_manifest_sha256(manifest)
    )
    assert verify_workspace_snapshot(tmp_path, snapshot, manifest) == tuple(manifest)

    changed_manifest = [entry("asset.bin", size=len(payload), digest="c" * 64)]
    with pytest.raises(ValueError, match="manifest digest"):
        verify_workspace_snapshot(tmp_path, snapshot, changed_manifest)

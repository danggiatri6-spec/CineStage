import pytest

from cinestage.execution.cloud_workspace import (
    WorkspaceFile, WorkspaceSnapshot, PublishedWorkspace,
    validate_workspace_manifest, workspace_manifest_sha256,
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

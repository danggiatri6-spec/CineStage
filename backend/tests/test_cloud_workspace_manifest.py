import pytest

from cinestage.execution.cloud_workspace import (
    WorkspaceFile,
    validate_workspace_manifest,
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

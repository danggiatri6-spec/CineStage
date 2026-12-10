from hashlib import sha256

import pytest

from cinestage.editorial.speech_media_store import (
    FileSystemSpeechMediaStore,
    SpeechMediaError,
)


def test_content_addressed_media_round_trip_verifies_actual_bytes(tmp_path):
    store = FileSystemSpeechMediaStore(tmp_path / "media")
    payload = b"RIFF-test-audio-bytes"
    stored = store.put_bytes(payload)

    assert stored["sha256"] == sha256(payload).hexdigest()
    assert stored["uri"] == f"asset://sha256/{stored['sha256']}"
    assert store.read_verified(stored["uri"], expected_sha256=stored["sha256"]) == payload


def test_existing_digest_is_idempotent_and_immutable(tmp_path):
    store = FileSystemSpeechMediaStore(tmp_path / "media")
    payload = b"audio"
    first = store.put_bytes(payload)
    second = store.put_bytes(payload)
    assert first == second
    assert store.read_verified(first["uri"], expected_sha256=first["sha256"]) == payload


def test_read_rejects_wrong_digest_and_missing_blob(tmp_path):
    store = FileSystemSpeechMediaStore(tmp_path / "media")
    stored = store.put_bytes(b"audio")
    with pytest.raises(SpeechMediaError, match="do not match"):
        store.read_verified(stored["uri"], expected_sha256="0" * 64)
    with pytest.raises(SpeechMediaError, match="does not exist"):
        store.read_verified(f"asset://sha256/{'1' * 64}", expected_sha256="1" * 64)


def test_corrupted_blob_is_rejected(tmp_path):
    store = FileSystemSpeechMediaStore(tmp_path / "media")
    stored = store.put_bytes(b"audio")
    path = tmp_path / "media" / stored["sha256"][:2] / stored["sha256"][2:]
    path.write_bytes(b"tampered")
    with pytest.raises(SpeechMediaError, match="integrity"):
        store.read_verified(stored["uri"], expected_sha256=stored["sha256"])


def test_upload_rejects_empty_and_oversized_payloads(tmp_path):
    store = FileSystemSpeechMediaStore(tmp_path / "media", max_bytes=4)
    with pytest.raises(SpeechMediaError, match="non-empty"):
        store.put_bytes(b"")
    with pytest.raises(SpeechMediaError, match="size limit"):
        store.put_bytes(b"12345")


def test_uri_rejects_path_traversal_and_non_sha256_values():
    with pytest.raises(ValueError):
        FileSystemSpeechMediaStore.uri_for("../escape")

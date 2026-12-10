import hashlib
import pytest

from cinestage.execution.comfyui_image_output import ComfyUIImageOutputPersister, StoredImageStore

PNG = b"\\x89PNG\\r\\n\\x1a\\n" + b"fixture-image-bytes"


def metadata(job="prompt-1"):
    return {
        "provider_id": "comfyui", "provider_job_id": job,
        "content_sha256": hashlib.sha256(PNG).hexdigest(),
    }


def test_runtime_output_persister_writes_content_addressed_image(tmp_path):
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/images")
    persist = ComfyUIImageOutputPersister(store=store)
    result = persist(PNG, metadata())
    assert result["uri"] == "https://media.example/images/" + result["content_sha256"] + ".png"
    assert result["asset_uri"] == "asset://image/" + result["content_sha256"]
    assert result["content_type"] == "image/png"
    assert result["size_bytes"] == len(PNG)
    assert store.read_image(result["content_sha256"]) == PNG


def test_image_persistence_is_idempotent_for_same_provider_job(tmp_path):
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/images")
    persist = ComfyUIImageOutputPersister(store=store)
    assert persist(PNG, metadata()) == persist(PNG, metadata())


def test_image_persistence_rejects_rebinding_job_to_different_bytes(tmp_path):
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/images")
    persist = ComfyUIImageOutputPersister(store=store)
    persist(PNG, metadata())
    with pytest.raises(RuntimeError, match="different persisted image"):
        persist(b"\\xff\\xd8\\xffdifferent", metadata())


def test_image_persistence_rejects_hash_mismatch_and_unsafe_public_uri(tmp_path):
    with pytest.raises(ValueError, match="HTTPS"):
        StoredImageStore(tmp_path, public_uri_base="http://media.example/images")
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/images")
    persist = ComfyUIImageOutputPersister(store=store)
    with pytest.raises(RuntimeError, match="hash"):
        persist(PNG, dict(metadata(), content_sha256="0" * 64))


def test_image_persistence_rejects_unsupported_image_bytes(tmp_path):
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/images")
    with pytest.raises(ValueError, match="supported"):
        ComfyUIImageOutputPersister(store=store)(b"not-an-image", metadata())

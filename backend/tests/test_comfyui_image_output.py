import pytest

from cinestage.execution.comfyui_image_output import ComfyUIImageOutputPersister, StoredImageStore


PNG = b"\\x89PNG\\r\\n\\x1a\\n" + b"fixture-image-bytes"


class FakeImageClient:
    def __init__(self, data=PNG):
        self.data = data
        self.calls = []

    def download_image(self, *, filename, subfolder="", image_type="output"):
        self.calls.append((filename, subfolder, image_type))
        return self.data


def descriptor():
    return {
        "provider_id": "comfyui",
        "provider_job_id": "prompt-1",
        "outputs": {"4": {"images": [{
            "filename": "first-frame.png", "subfolder": "cinestage", "type": "output"
        }]}},
    }


def test_comfyui_image_output_downloads_and_persists_one_content_addressed_image(tmp_path):
    client = FakeImageClient()
    store = StoredImageStore(tmp_path)
    result = ComfyUIImageOutputPersister(client=client, store=store)(descriptor())

    assert result["asset_uri"] == "asset://image/" + result["content_sha256"]
    assert result["content_type"] == "image/png"
    assert result["size_bytes"] == len(PNG)
    assert store.read_image(result["content_sha256"]) == PNG
    assert client.calls == [("first-frame.png", "cinestage", "output")]


def test_comfyui_image_output_is_idempotent_for_same_job_and_bytes(tmp_path):
    client = FakeImageClient()
    persister = ComfyUIImageOutputPersister(client=client, store=StoredImageStore(tmp_path))
    first = persister(descriptor())
    second = persister(descriptor())
    assert first == second


def test_comfyui_image_output_rejects_job_rebinding_to_different_bytes(tmp_path):
    store = StoredImageStore(tmp_path)
    first = ComfyUIImageOutputPersister(client=FakeImageClient(), store=store)(descriptor())
    changed = FakeImageClient(b"\\xff\\xd8\\xff" + b"different-image")
    with pytest.raises(RuntimeError, match="different persisted image"):
        ComfyUIImageOutputPersister(client=changed, store=store)(descriptor())


def test_comfyui_image_output_rejects_ambiguous_or_invalid_output(tmp_path):
    store = StoredImageStore(tmp_path)
    client = FakeImageClient()
    persister = ComfyUIImageOutputPersister(client=client, store=store)
    ambiguous = descriptor()
    ambiguous["outputs"]["5"] = {"images": [{"filename": "second.png"}]}
    with pytest.raises(RuntimeError, match="exactly one"):
        persister(ambiguous)

    invalid = FakeImageClient(b"not-an-image")
    with pytest.raises(ValueError, match="supported"):
        ComfyUIImageOutputPersister(client=invalid, store=store)(descriptor())

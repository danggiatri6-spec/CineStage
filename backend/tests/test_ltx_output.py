import io

import pytest

from cinestage.execution.ltx_output import LocalGeneratedVideoStore, LtxOutputPersister


MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32


class FakeResponse(io.BytesIO):
    status = 200

    def __init__(self, data, *, content_type="video/mp4", url="https://cdn.ltx.example/out.mp4"):
        super().__init__(data)
        self.headers = {"Content-Type": content_type, "Content-Length": str(len(data))}
        self._url = url

    def geturl(self):
        return self._url


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        return self.response


def descriptor(**changes):
    value = {
        "video_url": "https://cdn.ltx.example/out.mp4?signature=secret",
        "provider_id": "ltx",
        "provider_job_id": "job-42",
    }
    value.update(changes)
    return value


def test_ltx_output_persister_downloads_valid_mp4_and_registers_durable_asset(tmp_path):
    store = LocalGeneratedVideoStore(tmp_path)
    opener = FakeOpener(FakeResponse(MP4))
    persist = LtxOutputPersister(
        store=store, allowed_hosts={"cdn.ltx.example"}, opener=opener,
    )
    result = persist(descriptor(model_id="ltx-2-5-pro", duration_seconds=8,
                                resolution="1280x720", fps=24))
    assert result["asset_uri"].startswith("asset://video/")
    assert result["content_sha256"]
    assert result["model_id"] == "ltx-2-5-pro"
    assert result["duration_seconds"] == 8
    assert result["resolution"] == "1280x720"
    assert result["fps"] == 24
    assert store.read_video(result["content_sha256"]) == MP4
    assert opener.requests[0][0].get_method() == "GET"


def test_ltx_output_persistence_is_idempotent_for_repeated_poll(tmp_path):
    store = LocalGeneratedVideoStore(tmp_path)
    first = store.put_video(MP4, provider_id="ltx", provider_job_id="job-42")
    second = store.put_video(MP4, provider_id="ltx", provider_job_id="job-42")
    assert first == second


def test_ltx_output_persister_rejects_untrusted_host_before_network(tmp_path):
    opener = FakeOpener(FakeResponse(MP4))
    persist = LtxOutputPersister(
        store=LocalGeneratedVideoStore(tmp_path),
        allowed_hosts={"cdn.ltx.example"}, opener=opener,
    )
    with pytest.raises(ValueError, match="allow-listed"):
        persist(descriptor(video_url="https://169.254.169.254/latest/meta-data"))
    assert opener.requests == []


def test_ltx_output_persister_rejects_redirect_outside_allowlist(tmp_path):
    opener = FakeOpener(FakeResponse(
        MP4, url="https://evil.example/out.mp4",
    ))
    persist = LtxOutputPersister(
        store=LocalGeneratedVideoStore(tmp_path),
        allowed_hosts={"cdn.ltx.example"}, opener=opener,
    )
    with pytest.raises(ValueError, match="changed"):
        persist(descriptor())


def test_ltx_output_persister_rejects_non_mp4_or_oversized_payload(tmp_path):
    opener = FakeOpener(FakeResponse(b"not mp4"))
    persist = LtxOutputPersister(
        store=LocalGeneratedVideoStore(tmp_path),
        allowed_hosts={"cdn.ltx.example"}, opener=opener,
    )
    with pytest.raises(ValueError, match="MP4"):
        persist(descriptor())

    opener = FakeOpener(FakeResponse(MP4))
    limited = LtxOutputPersister(
        store=LocalGeneratedVideoStore(tmp_path / "limited"),
        allowed_hosts={"cdn.ltx.example"}, max_bytes=8, opener=opener,
    )
    with pytest.raises(ValueError, match="download limit"):
        limited(descriptor())

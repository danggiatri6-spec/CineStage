import test from "node:test";
import assert from "node:assert/strict";
import { LtxMediaUploader } from "../src/ltx-media-uploader.js";

const json = body => ({ ok: true, status: 200, json: async () => body });
test("LTX uploader obtains a signed URL and uploads bytes with every required header", async () => {
  const calls = [];
  const uploader = new LtxMediaUploader({
    apiKey: "test-key",
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      if (url.endsWith("/v1/upload")) return json({
        upload_url: "https://storage.example/signed", storage_uri: "ltx://bucket/uploads/file-1",
        expires_at: "2026-12-10T12:00:00Z",
        required_headers: { "x-goog-if-generation-match": "0", "x-goog-content-length-range": "0,209715200" }
      });
      return { ok: true, status: 200 };
    }
  });
  const bytes = new Uint8Array([1, 2, 3, 4]);
  const result = await uploader.upload({ body: bytes, filename: "scene.png", contentType: "image/png" });
  assert.equal(calls[0].url, "https://api.ltx.io/v1/upload");
  assert.equal(calls[0].init.headers.Authorization, "Bearer test-key");
  assert.equal(calls[1].url, "https://storage.example/signed");
  assert.equal(calls[1].init.method, "PUT");
  assert.equal(calls[1].init.body, bytes);
  assert.equal(calls[1].init.headers["x-goog-if-generation-match"], "0");
  assert.equal(calls[1].init.headers["Content-Type"], "image/png");
  assert.equal(result.uri, "ltx://bucket/uploads/file-1");
});

test("LTX uploader rejects unsupported MIME types and images over 15 MB", async () => {
  const uploader = new LtxMediaUploader({ apiKey: "test-key", fetchImpl: async () => json({}) });
  await assert.rejects(uploader.upload({ body: new Uint8Array([1]), filename: "x", contentType: "image/gif" }), { code: "LTX_UPLOAD_MIME_UNSUPPORTED" });
  await assert.rejects(uploader.upload({ body: new Uint8Array(15 * 1024 * 1024 + 1), filename: "x.png", contentType: "image/png" }), { code: "LTX_IMAGE_TOO_LARGE" });
});

test("LTX uploader rejects failed signed PUT", async () => {
  const uploader = new LtxMediaUploader({
    apiKey: "test-key",
    fetchImpl: async url => url.endsWith("/v1/upload")
      ? json({ upload_url: "https://storage.example/signed", storage_uri: "ltx://bucket/file", required_headers: {} })
      : { ok: false, status: 503 }
  });
  await assert.rejects(uploader.upload({ body: new Uint8Array([1]), filename: "x.png", contentType: "image/png" }), error => error.code === "LTX_UPLOAD_FAILED" && error.retryable);
});

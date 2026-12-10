import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Readable } from "node:stream";
import { FileSystemOutputStore } from "../src/filesystem-output-store.js";

test("filesystem output store streams MP4 into a local file and returns file URI", async () => {
  const directory = await mkdtemp(join(tmpdir(), "cinestage-output-"));
  try {
    const bytes = Buffer.from("fake-mp4-data");
    const store = new FileSystemOutputStore({
      directory,
      fetchImpl: async () => new Response(Readable.toWeb(Readable.from([bytes])), {
        status: 200, headers: { "content-type": "video/mp4", "content-length": String(bytes.length) }
      })
    });
    const result = await store.putFromUrl({ url: "https://storage.googleapis.com/signed/video.mp4", filename: "shot-01.mp4" });
    assert.equal(result.content_type, "video/mp4");
    assert.equal(result.size_bytes, bytes.length);
    assert.equal(await readFile(join(directory, "shot-01.mp4"), "utf8"), "fake-mp4-data");
    assert.equal((await stat(join(directory, "shot-01.mp4"))).mode & 0o777, 0o600);
    assert.match(result.uri, /^file:/);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("filesystem output store blocks non-allowlisted hosts and oversized downloads", async () => {
  const directory = await mkdtemp(join(tmpdir(), "cinestage-output-"));
  try {
    const store = new FileSystemOutputStore({
      directory, maxBytes: 4,
      fetchImpl: async () => new Response(Readable.toWeb(Readable.from([Buffer.from("12345")])), {
        status: 200, headers: { "content-type": "video/mp4" }
      })
    });
    await assert.rejects(store.putFromUrl({ url: "https://evil.example/video.mp4", filename: "bad.mp4" }), { code: "OUTPUT_URL_HOST_BLOCKED" });
    await assert.rejects(store.putFromUrl({ url: "https://storage.googleapis.com/video.mp4", filename: "large.mp4" }), { code: "OUTPUT_TOO_LARGE" });
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

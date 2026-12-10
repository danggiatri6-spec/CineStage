import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { JsonFileLtxJobStore, InMemoryLtxJobStore } from "../src/ltx-job-store.js";

const record = {
  key: "ltx:task-1", task_id: "task-1", provider_job_id: "provider-1",
  endpoint: "text-to-video", request_fingerprint: "fingerprint-1", task_fingerprint: "task-fingerprint-1",
  submitted_at: "2026-12-10T00:00:00.000Z"
};

test("JSON LTX job store survives reload and returns immutable provider job identity", async () => {
  const dir = await mkdtemp(join(tmpdir(), "cinestage-ltx-store-"));
  const filePath = join(dir, "jobs.json");
  try {
    const first = new JsonFileLtxJobStore({ filePath });
    assert.equal(await first.get(record.key), null);
    await first.put(record);
    const second = new JsonFileLtxJobStore({ filePath });
    assert.deepEqual(await second.get(record.key), record);
    assert.match(await readFile(filePath, "utf8"), /"schema_version": 1/);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("JSON LTX job store rejects conflicting task-to-provider mappings", async () => {
  const dir = await mkdtemp(join(tmpdir(), "cinestage-ltx-store-"));
  const filePath = join(dir, "jobs.json");
  try {
    const store = new JsonFileLtxJobStore({ filePath });
    await store.put(record);
    await assert.rejects(store.put({ ...record, provider_job_id: "provider-2" }), {
      code: "LTX_JOB_RECORD_CONFLICT"
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("in-memory LTX job store is idempotent for identical records", async () => {
  const store = new InMemoryLtxJobStore();
  assert.deepEqual(await store.put(record), record);
  assert.deepEqual(await store.put(record), record);
});


test("JSON LTX job store serializes concurrent inserts without losing records", async () => {
  const dir = await mkdtemp(join(tmpdir(), "cinestage-ltx-store-"));
  const filePath = join(dir, "jobs.json");
  try {
    const store = new JsonFileLtxJobStore({ filePath });
    const second = { ...record, key: "ltx:task-2", task_id: "task-2", provider_job_id: "provider-2" };
    const third = { ...record, key: "ltx:task-3", task_id: "task-3", provider_job_id: "provider-3" };
    await Promise.all([store.put(second), store.put(third)]);
    const restarted = new JsonFileLtxJobStore({ filePath });
    assert.deepEqual(await restarted.get(second.key), second);
    assert.deepEqual(await restarted.get(third.key), third);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});


test("JSON LTX job store rejects task fingerprint drift for an existing key", async () => {
  const dir = await mkdtemp(join(tmpdir(), "cinestage-ltx-store-"));
  const filePath = join(dir, "jobs.json");
  try {
    const store = new JsonFileLtxJobStore({ filePath });
    await store.put(record);
    await assert.rejects(store.put({ ...record, task_fingerprint: "different-shot" }), {
      code: "LTX_JOB_RECORD_CONFLICT"
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

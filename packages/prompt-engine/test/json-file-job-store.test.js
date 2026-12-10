import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { JsonFileJobStore } from "../src/json-file-job-store.js";
import { GenerationOrchestrator } from "../src/generation-orchestrator.js";

const compiled = {
  payload: { prompt: "Persist this shot" },
  validation: { status: "passed", findings: [] },
  provenance: { shot_id: "shot-persist", asset_versions: [{ asset_id: "scene-1", version: 3 }] }
};

test("JSON file store survives reload and preserves idempotency", () => {
  const directory = mkdtempSync(join(tmpdir(), "cinestage-jobs-"));
  try {
    const store = new JsonFileJobStore({ filePath: join(directory, "jobs.json") });
    const first = new GenerationOrchestrator({ store });
    const created = first.createJob({ compiled, target: "video", idempotencyKey: "persist-1" });
    first.validateJob(created.job_id);

    const restored = new GenerationOrchestrator({ store: new JsonFileJobStore({ filePath: join(directory, "jobs.json") }) });
    assert.equal(restored.getJob(created.job_id).state, "ready");
    assert.equal(restored.createJob({ compiled, target: "video", idempotencyKey: "persist-1" }).job_id, created.job_id);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});

test("store rejects malformed snapshots", () => {
  const directory = mkdtempSync(join(tmpdir(), "cinestage-jobs-bad-"));
  try {
    const store = new JsonFileJobStore({ filePath: join(directory, "bad.json") });
    store.save({ jobs: [] });
    assert.deepEqual(store.load(), { schema_version: 1, jobs: [] });
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});

import { mkdir, readFile, rename, unlink, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { randomUUID } from "node:crypto";
import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };
const clone = value => structuredClone(value);

/** In-memory reference store for tests only. */
export class InMemoryLtxJobStore {
  #jobs = new Map();
  async get(key) { const value = this.#jobs.get(key); return value ? clone(value) : null; }
  async put(record) {
    const current = this.#jobs.get(record.key);
    if (current && (current.request_fingerprint !== record.request_fingerprint || current.task_fingerprint !== record.task_fingerprint || current.provider_job_id !== record.provider_job_id)) {
      fail("LTX_JOB_RECORD_CONFLICT", "LTX task key is already bound to a different provider job.", { key: record.key });
    }
    if (!current) this.#jobs.set(record.key, clone(record));
    return clone(this.#jobs.get(record.key));
  }
}

/**
 * Single-process desktop persistence. Cloud deployments should implement the
 * same get/put contract with a transactional database and a unique key index.
 */
export class JsonFileLtxJobStore {
  #filePath;
  #jobs = new Map();
  #loaded = false;
  #writeChain = Promise.resolve();

  constructor({ filePath } = {}) {
    if (typeof filePath !== "string" || !filePath.trim()) fail("LTX_JOB_STORE_PATH_REQUIRED", "A non-empty filePath is required.");
    this.#filePath = filePath;
  }

  async #load() {
    if (this.#loaded) return;
    let parsed;
    try { parsed = JSON.parse(await readFile(this.#filePath, "utf8")); }
    catch (error) {
      if (error.code === "ENOENT") { this.#loaded = true; return; }
      fail("LTX_JOB_STORE_READ_FAILED", "Could not read the LTX job store.", { cause: error.message });
    }
    if (parsed?.schema_version !== 1 || !Array.isArray(parsed.jobs)) {
      fail("LTX_JOB_STORE_INVALID", "LTX job store must use schema_version 1 and a jobs array.");
    }
    for (const record of parsed.jobs) {
      if (!record || typeof record.key !== "string" || typeof record.provider_job_id !== "string" ||
          typeof record.request_fingerprint !== "string" || typeof record.task_fingerprint !== "string" || typeof record.endpoint !== "string") {
        fail("LTX_JOB_STORE_INVALID_RECORD", "LTX job store contains an invalid provider job record.");
      }
      if (this.#jobs.has(record.key)) fail("LTX_JOB_STORE_DUPLICATE_KEY", "LTX job store contains duplicate keys.", { key: record.key });
      this.#jobs.set(record.key, record);
    }
    this.#loaded = true;
  }

  async get(key) {
    await this.#load();
    const value = this.#jobs.get(key);
    return value ? clone(value) : null;
  }

  async put(record) {
    await this.#load();
    const write = async () => {
      const current = this.#jobs.get(record.key);
      if (current && (current.request_fingerprint !== record.request_fingerprint || current.task_fingerprint !== record.task_fingerprint || current.provider_job_id !== record.provider_job_id)) {
        fail("LTX_JOB_RECORD_CONFLICT", "LTX task key is already bound to a different provider job.", { key: record.key });
      }
      if (current) return clone(current);
      const next = new Map(this.#jobs);
      next.set(record.key, clone(record));
      const snapshot = JSON.stringify({ schema_version: 1, jobs: [...next.values()] }, null, 2) + "\n";
      await mkdir(dirname(this.#filePath), { recursive: true });
      const temp = this.#filePath + "." + randomUUID() + ".tmp";
      try {
        await writeFile(temp, snapshot, { encoding: "utf8", mode: 0o600, flag: "wx" });
        await rename(temp, this.#filePath);
      } catch (error) {
        fail("LTX_JOB_STORE_WRITE_FAILED", "Could not persist the LTX provider job record.", { cause: error.message });
      } finally {
        await unlink(temp).catch(() => {});
      }
      this.#jobs = next;
      return clone(this.#jobs.get(record.key));
    };
    const pending = this.#writeChain.catch(() => {}).then(write);
    this.#writeChain = pending;
    return pending;
  }
}

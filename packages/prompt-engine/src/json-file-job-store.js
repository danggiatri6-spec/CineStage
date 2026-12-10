import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { PromptEngineError } from "./errors.js";

const clone = value => structuredClone(value);

/**
 * Single-process durable JSON store for development and desktop MVP use.
 * Production multi-worker deployments should use a transactional database store.
 */
export class JsonFileJobStore {
  #filePath;

  constructor({ filePath }) {
    if (!filePath || typeof filePath !== "string") {
      throw new PromptEngineError("STORE_PATH_REQUIRED", "A filePath is required.");
    }
    this.#filePath = resolve(filePath);
  }

  load() {
    try {
      const parsed = JSON.parse(readFileSync(this.#filePath, "utf8"));
      if (parsed.schema_version !== 1 || !Array.isArray(parsed.jobs)) {
        throw new PromptEngineError("STORE_FORMAT_INVALID", "Unsupported job store format.");
      }
      return clone(parsed);
    } catch (error) {
      if (error.code === "ENOENT") return { schema_version: 1, jobs: [] };
      if (error instanceof PromptEngineError) throw error;
      throw new PromptEngineError("STORE_READ_FAILED", "Could not read the generation job store.", { cause: error.message });
    }
  }

  save(snapshot) {
    const data = { schema_version: 1, jobs: clone(snapshot.jobs ?? []) };
    const directory = dirname(this.#filePath);
    const temporary = `${this.#filePath}.tmp`;
    try {
      mkdirSync(directory, { recursive: true });
      writeFileSync(temporary, JSON.stringify(data, null, 2), { encoding: "utf8", mode: 0o600 });
      renameSync(temporary, this.#filePath);
    } catch (error) {
      throw new PromptEngineError("STORE_WRITE_FAILED", "Could not persist generation jobs.", { cause: error.message });
    }
  }
}

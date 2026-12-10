import { createWriteStream } from "node:fs";
import { mkdir, rename, rm } from "node:fs/promises";
import { basename, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { randomUUID } from "node:crypto";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";
import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };

/**
 * Desktop/local output store for LTX result URLs.
 * Downloads directly to a temporary file, enforces a byte cap, then atomically renames.
 */
export class FileSystemOutputStore {
  #directory;
  #fetch;
  #allowedHosts;
  #maxBytes;

  constructor({ directory, fetchImpl = globalThis.fetch, allowedHosts = ["storage.googleapis.com"], maxBytes = 2 * 1024 * 1024 * 1024 } = {}) {
    if (typeof directory !== "string" || !directory.trim()) fail("OUTPUT_DIRECTORY_REQUIRED", "A local output directory is required.");
    if (typeof fetchImpl !== "function") fail("OUTPUT_FETCH_REQUIRED", "A fetch implementation is required.");
    if (!Array.isArray(allowedHosts) || allowedHosts.length === 0 || allowedHosts.some(host => typeof host !== "string" || !host.trim())) {
      fail("OUTPUT_ALLOWED_HOSTS_INVALID", "allowedHosts must be a non-empty list of host names.");
    }
    if (!Number.isSafeInteger(maxBytes) || maxBytes < 1) fail("OUTPUT_MAX_BYTES_INVALID", "maxBytes must be a positive safe integer.");
    this.#directory = resolve(directory);
    this.#fetch = fetchImpl;
    this.#allowedHosts = new Set(allowedHosts.map(host => host.toLowerCase()));
    this.#maxBytes = maxBytes;
  }

  async putFromUrl({ url, filename, contentType = "video/mp4" } = {}) {
    let parsed;
    try { parsed = new URL(url); } catch { fail("OUTPUT_URL_INVALID", "Output URL must be a valid HTTPS URL."); }
    if (parsed.protocol !== "https:" || !this.#allowedHosts.has(parsed.hostname.toLowerCase())) {
      fail("OUTPUT_URL_HOST_BLOCKED", "Output URL host is not in the configured HTTPS allowlist.", { hostname: parsed.hostname });
    }
    if (contentType !== "video/mp4") fail("OUTPUT_CONTENT_TYPE_UNSUPPORTED", "Local video output store currently accepts video/mp4 only.", { content_type: contentType });
    const safeName = basename(String(filename ?? "render.mp4")).replace(/[^a-zA-Z0-9._-]/g, "_");
    if (!safeName || safeName === "." || safeName === "..") fail("OUTPUT_FILENAME_INVALID", "A safe output filename is required.");
    await mkdir(this.#directory, { recursive: true });
    const destination = join(this.#directory, safeName);
    const temporary = join(this.#directory, "." + safeName + "." + randomUUID() + ".part");
    let bytes = 0;
    try {
      const response = await this.#fetch(parsed.toString(), { method: "GET", redirect: "error" });
      if (!response.ok) {
        const error = new PromptEngineError("OUTPUT_DOWNLOAD_FAILED", "Provider output download returned HTTP " + response.status, { http_status: response.status });
        error.retryable = response.status === 408 || response.status === 429 || response.status >= 500;
        throw error;
      }
      const responseType = response.headers?.get?.("content-type")?.split(";")[0]?.trim().toLowerCase();
      if (responseType && responseType !== "video/mp4" && responseType !== "application/octet-stream") {
        fail("OUTPUT_CONTENT_TYPE_MISMATCH", "Provider output did not return an MP4-compatible content type.", { content_type: responseType });
      }
      const length = Number(response.headers?.get?.("content-length"));
      if (Number.isFinite(length) && length > this.#maxBytes) fail("OUTPUT_TOO_LARGE", "Provider output exceeds the configured local storage limit.", { size_bytes: length, max_bytes: this.#maxBytes });
      if (!response.body) fail("OUTPUT_BODY_MISSING", "Provider output response has no body.");
      const limiter = new Transform({
        transform: (chunk, _encoding, callback) => {
          bytes += chunk.length;
          if (bytes > this.#maxBytes) callback(new PromptEngineError("OUTPUT_TOO_LARGE", "Provider output exceeds the configured local storage limit.", { max_bytes: this.#maxBytes }));
          else callback(null, chunk);
        }
      });
      await pipeline(Readable.fromWeb(response.body), limiter, createWriteStream(temporary, { flags: "wx", mode: 0o600 }));
      await rename(temporary, destination);
      return { uri: pathToFileURL(destination).href, filename: safeName, content_type: "video/mp4", size_bytes: bytes };
    } catch (error) {
      await rm(temporary, { force: true }).catch(() => {});
      if (error instanceof PromptEngineError) throw error;
      const wrapped = new PromptEngineError("OUTPUT_PERSIST_FAILED", error?.message ?? "Unable to persist provider output.");
      wrapped.retryable = true;
      throw wrapped;
    }
  }
}

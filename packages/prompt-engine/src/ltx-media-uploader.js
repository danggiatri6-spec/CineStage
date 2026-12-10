import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };
const MAX_UPLOAD_BYTES = 200 * 1024 * 1024;
const IMAGE_LIMIT_BYTES = 15 * 1024 * 1024;
const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

function byteLength(body) {
  if (body instanceof ArrayBuffer) return body.byteLength;
  if (ArrayBuffer.isView(body)) return body.byteLength;
  if (typeof Blob !== "undefined" && body instanceof Blob) return body.size;
  return null;
}

/** Uploads media using LTX's signed-URL flow. */
export class LtxMediaUploader {
  #apiKey;
  #fetch;
  #baseUrl;

  constructor({ apiKey, fetchImpl = globalThis.fetch, baseUrl = "https://api.ltx.io" } = {}) {
    if (typeof apiKey !== "string" || !apiKey.trim()) fail("LTX_API_KEY_REQUIRED", "LTX API key must be injected at runtime.");
    if (typeof fetchImpl !== "function") fail("LTX_FETCH_REQUIRED", "A fetch implementation is required.");
    this.#apiKey = apiKey;
    this.#fetch = fetchImpl;
    this.#baseUrl = baseUrl.replace(/\/$/, "");
  }

  async upload({ body, filename, contentType } = {}) {
    const size = byteLength(body);
    if (size == null || size <= 0) fail("LTX_UPLOAD_BODY_INVALID", "Upload body must be a non-empty Buffer, Uint8Array, ArrayBuffer, or Blob.");
    if (size > MAX_UPLOAD_BYTES) fail("LTX_UPLOAD_TOO_LARGE", "LTX upload endpoint has a 200 MB file size limit.", { size_bytes: size });
    if (!["image/png", "image/jpeg", "image/webp", "video/mp4", "video/quicktime", "video/x-matroska", "video/webm", "video/mp2t", "audio/wav", "audio/mpeg", "audio/mp4", "audio/ogg"].includes(contentType)) {
      fail("LTX_UPLOAD_MIME_UNSUPPORTED", "Unsupported LTX upload MIME type.", { content_type: contentType });
    }
    if (contentType.startsWith("image/") && size > IMAGE_LIMIT_BYTES) {
      fail("LTX_IMAGE_TOO_LARGE", "LTX image inputs are limited to 15 MB.", { size_bytes: size });
    }
    const signed = await this.#request("/v1/upload", {
      method: "POST",
      headers: {}
    });
    if (typeof signed.upload_url !== "string" || typeof signed.storage_uri !== "string" ||
        !signed.required_headers || typeof signed.required_headers !== "object") {
      fail("LTX_UPLOAD_RESPONSE_INVALID", "LTX upload response is missing upload_url, storage_uri, or required_headers.");
    }
    const putHeaders = { ...signed.required_headers, "Content-Type": contentType };
    let uploaded;
    try {
      uploaded = await this.#fetch(signed.upload_url, { method: "PUT", headers: putHeaders, body });
    } catch (cause) {
      const error = new PromptEngineError("LTX_UPLOAD_NETWORK_ERROR", cause?.message ?? "LTX signed upload failed.");
      error.retryable = true;
      throw error;
    }
    if (!uploaded.ok) {
      const error = new PromptEngineError("LTX_UPLOAD_FAILED", "LTX signed upload returned HTTP " + uploaded.status, { http_status: uploaded.status });
      error.retryable = uploaded.status === 408 || uploaded.status === 429 || uploaded.status >= 500;
      throw error;
    }
    return { uri: signed.storage_uri, filename, content_type: contentType, size_bytes: size, expires_at: signed.expires_at };
  }

  async #request(path, init) {
    let response;
    try {
      response = await this.#fetch(this.#baseUrl + path, {
        ...init,
        headers: { Authorization: "Bearer " + this.#apiKey, ...init.headers }
      });
    } catch (cause) {
      const error = new PromptEngineError("LTX_NETWORK_ERROR", cause?.message ?? "LTX upload URL request failed.");
      error.retryable = true;
      throw error;
    }
    let body;
    try { body = await response.json(); } catch { body = {}; }
    if (!response.ok) {
      const detail = body.error ?? body;
      const error = new PromptEngineError(detail.type ?? "LTX_HTTP_" + response.status, detail.message ?? "LTX upload URL request failed.", { http_status: response.status });
      error.retryable = response.status === 408 || response.status === 429 || response.status >= 500;
      throw error;
    }
    return body;
  }
}

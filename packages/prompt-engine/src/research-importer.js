import { createHash } from "node:crypto";
import { PromptEngineError } from "./errors.js";

const sha256 = value => createHash("sha256").update(value, "utf8").digest("hex");

/**
 * Import plain text research without rewriting it. Extraction is intentionally
 * conservative: the importer records source material; human/AI extraction is a
 * separate stage and must attach confidence and review state to every field.
 */
export function importResearchText({ text, source = {} }) {
  if (typeof text !== "string" || !text.trim()) {
    throw new PromptEngineError("EMPTY_RESEARCH_SOURCE", "Research source text must be a non-empty string.");
  }
  const originalText = text;
  const sourceId = source.source_id ?? `src_${sha256(originalText).slice(0, 16)}`;
  return Object.freeze({
    source_record: Object.freeze({
      source_id: sourceId,
      original_text: originalText,
      content_sha256: sha256(originalText),
      source_url: source.source_url ?? null,
      source_title: source.source_title ?? null,
      author: source.author ?? null,
      commit_or_version: source.commit_or_version ?? null,
      imported_at: source.imported_at ?? null,
      license_status: source.license_status ?? "unknown",
      license_name: source.license_name ?? null
    }),
    normalized_record: Object.freeze({
      template_id: null,
      status: "unparsed",
      category: null,
      targets: [],
      parameters: {},
      extracted_fields: [],
      needs_review: true
    })
  });
}

/** Attach an extraction while preserving original source and requiring provenance. */
export function attachExtraction(imported, extraction) {
  if (!imported?.source_record?.source_id) throw new PromptEngineError("INVALID_SOURCE_RECORD", "A valid imported source record is required.");
  if (!Array.isArray(extraction?.fields)) throw new PromptEngineError("INVALID_EXTRACTION", "Extraction must contain a fields array.");
  for (const [index, field] of extraction.fields.entries()) {
    if (typeof field.path !== "string" || typeof field.value === "undefined" ||
        typeof field.confidence !== "number" || field.confidence < 0 || field.confidence > 1 ||
        !field.source_excerpt) {
      throw new PromptEngineError("INVALID_EXTRACTED_FIELD", `Extracted field ${index} requires path, value, confidence 0..1 and source_excerpt.`, { index });
    }
  }
  const parameters = {};
  for (const field of extraction.fields) parameters[field.path] = field.value;
  return Object.freeze({
    source_record: imported.source_record,
    normalized_record: Object.freeze({
      template_id: extraction.template_id ?? null,
      status: extraction.needs_review === false ? "review_pending_approval" : "needs_review",
      category: extraction.category ?? null,
      targets: extraction.targets ?? [],
      parameters,
      extracted_fields: extraction.fields.map(field => ({ ...field })),
      needs_review: extraction.needs_review !== false
    })
  });
}

import { PromptEngineError } from "./errors.js";

const clone = value => structuredClone(value);

/**
 * Provider dialect profiles describe prompt organization, not API contracts.
 * Concrete API request fields, limits and endpoint versions must be supplied
 * by a separately versioned transport integration.
 */
export const MODEL_PROFILES = Object.freeze({
  "ltx-2.5": Object.freeze({
    model_id: "ltx-2.5",
    target: "video",
    prompt_style: "motion_explicit",
    sections: ["subject", "appearance", "action", "camera", "environment", "timing", "audio"],
    capabilities: { timed_beats: true, audio_sync: true, reference_assets: true }
  }),
  "minimax-h3": Object.freeze({
    model_id: "minimax-h3",
    target: "video",
    prompt_style: "cinematic_narrative",
    sections: ["subject", "appearance", "action", "camera", "environment", "timing", "audio"],
    capabilities: { timed_beats: true, audio_sync: true, reference_assets: true }
  }),
  "generic-video": Object.freeze({
    model_id: "generic-video",
    target: "video",
    prompt_style: "structured_sections",
    sections: ["subject", "appearance", "action", "camera", "environment", "timing", "audio"],
    capabilities: { timed_beats: true, audio_sync: true, reference_assets: true }
  })
});

function valueOrFallback(value, fallback) {
  return value == null || value === "" ? fallback : value;
}

function buildSections(payload, profile) {
  const assets = payload.initial_state?.assets ?? [];
  const characters = assets.filter(a => a.asset_type === "character" || /character|person|actor/i.test(a.asset_id));
  const subject = characters.map(a => a.facts).filter(Boolean);
  const appearance = assets.map(a => ({ asset_id: a.asset_id, version: a.version, facts: a.facts }));
  const action = payload.performance?.action ?? "No explicit action supplied";
  const camera = payload.camera ?? {};
  const environment = assets.filter(a => /location|environment|scene/i.test(a.asset_id)).map(a => a.facts);
  const timing = payload.timing ?? {};
  const audio = payload.audio_sync ?? {};
  const values = { subject, appearance, action, camera, environment, timing, audio };
  return profile.sections.map(name => ({ name, content: clone(values[name]) }));
}

function renderPrompt(sections, style) {
  if (style === "motion_explicit") {
    return sections.map(section => {
      const body = typeof section.content === "string" ? section.content : JSON.stringify(section.content);
      return `[${section.name.toUpperCase()}]\n${body}`;
    }).join("\n\n");
  }
  if (style === "cinematic_narrative") {
    return sections.map(section => {
      const body = typeof section.content === "string" ? section.content : JSON.stringify(section.content);
      return `${section.name}: ${body}`;
    }).join("\n");
  }
  return sections;
}

/**
 * Convert a compiled video payload into a model-oriented prompt package.
 * This is deliberately not a provider HTTP request and makes no claim about
 * undocumented API parameter names or current service limits.
 */
export function adaptVideoPrompt({ payload, model, overrides = {} }) {
  if (!payload || payload.target !== "video" || !payload.shot_id) {
    throw new PromptEngineError("INVALID_VIDEO_PAYLOAD", "A compiled video payload with shot_id is required.");
  }
  const profile = MODEL_PROFILES[model];
  if (!profile) throw new PromptEngineError("UNKNOWN_MODEL_PROFILE", `No registered model profile: ${model}`, { model });
  const capabilities = { ...profile.capabilities, ...(overrides.capabilities ?? {}) };
  const sections = buildSections(payload, profile);
  const unsupported = [];
  if (!capabilities.timed_beats && (payload.timing?.beats?.length ?? 0) > 0) unsupported.push("timed_beats");
  if (!capabilities.audio_sync && Object.keys(payload.audio_sync ?? {}).length > 0) unsupported.push("audio_sync");
  if (!capabilities.reference_assets && (payload.references?.length ?? 0) > 0) unsupported.push("reference_assets");
  const references = capabilities.reference_assets ? clone(payload.references ?? []) : [];
  const prompt = renderPrompt(sections, profile.prompt_style);
  const review = unsupported.map(feature => ({ feature, reason: "model_profile_does_not_support_feature" }));
  return Object.freeze({
    package_type: "cinestage.model-prompt-package",
    package_version: "1.0.0",
    model_profile: model,
    model_profile_version: "1.0.0",
    shot_id: payload.shot_id,
    prompt,
    sections,
    timing: capabilities.timed_beats ? clone(payload.timing ?? {}) : { duration_seconds: payload.timing?.duration_seconds, fps: payload.timing?.fps },
    audio_sync: capabilities.audio_sync ? clone(payload.audio_sync ?? {}) : null,
    references,
    validation: { status: review.length ? "review_required" : "passed", review_items: review },
    transport: {
      ready: false,
      note: "Map this prompt package to the selected provider's current API contract in a separately versioned transport adapter."
    }
  });
}

import { PromptEngineError } from "./errors.js";

const TARGETS = new Set(["image", "video", "native_animation"]);

/**
 * Compose deterministic, inspectable prompt sections. The composer never
 * invents missing asset facts and only accepts approved templates.
 */
export function composePrompt({ shot, assetContext, templates = [], target }) {
  if (!shot || !assetContext) throw new PromptEngineError("INVALID_COMPOSITION_CONTEXT", "Shot and resolved asset context are required.");
  if (!TARGETS.has(target)) throw new PromptEngineError("UNKNOWN_TARGET", `Unsupported target: ${target}`);
  if (!shot.generation_targets.includes(target)) throw new PromptEngineError("TARGET_NOT_REQUESTED", `Shot does not request ${target}.`);
  const applicable = templates.filter(template => {
    if (template.review?.status !== "approved" || template.review?.needs_review) {
      throw new PromptEngineError("TEMPLATE_NOT_APPROVED", `Template ${template.template_id}@${template.version} is not approved.`);
    }
    if (!template.targets.includes(target)) return false;
    return true;
  });
  const sections = [
    { section: "locked_assets", content: assetContext },
    { section: "shot_direction", content: structuredClone(shot.shot_direction) },
    ...applicable.map(template => ({
      section: `template:${template.category}`,
      template_id: template.template_id,
      template_version: template.version,
      content: structuredClone(template.parameters)
    }))
  ];
  return Object.freeze({
    target,
    shot_id: shot.shot_id,
    sections,
    template_versions: applicable.map(t => ({ template_id: t.template_id, version: t.version })),
    text: sections.map(section => {
      if (section.section === "locked_assets") return "LOCKED ASSETS\n" + JSON.stringify(section.content);
      if (section.section === "shot_direction") return "SHOT DIRECTION\n" + JSON.stringify(section.content);
      return `${section.section.toUpperCase()} (${section.template_id}@${section.template_version})\n${JSON.stringify(section.content)}`;
    }).join("\n\n")
  });
}

import { PromptEngineError } from "./errors.js";

/** In-memory registry contract; persistence adapters can implement the same operations later. */
export class TemplateRegistry {
  #templates = new Map();

  register(template) {
    const key = `${template.template_id}@${template.version}`;
    if (this.#templates.has(key)) throw new PromptEngineError("TEMPLATE_VERSION_EXISTS", `Template already registered: ${key}`);
    if (template.review?.status !== "approved" || template.review?.needs_review) {
      throw new PromptEngineError("TEMPLATE_NOT_APPROVED", `Template must be approved before registration: ${key}`);
    }
    this.#templates.set(key, structuredClone(template));
    return key;
  }

  get(templateId, version) {
    const template = this.#templates.get(`${templateId}@${version}`);
    if (!template) throw new PromptEngineError("TEMPLATE_NOT_FOUND", `Template not found: ${templateId}@${version}`);
    return structuredClone(template);
  }

  resolve(templateId, version, stack = []) {
    const key = `${templateId}@${version}`;
    if (stack.includes(key)) throw new PromptEngineError("TEMPLATE_INHERITANCE_CYCLE", "Template inheritance cycle detected.", { cycle: [...stack, key] });
    const current = this.get(templateId, version);
    if (!current.parent_template_id) return current;
    const parent = this.#latestApproved(current.parent_template_id);
    const inherited = this.resolve(parent.template_id, parent.version, [...stack, key]);
    return {
      ...inherited,
      ...current,
      parameters: { ...inherited.parameters, ...current.parameters },
      constraints: [...(inherited.constraints ?? []), ...(current.constraints ?? [])],
      targets: [...new Set([...(inherited.targets ?? []), ...(current.targets ?? [])])]
    };
  }

  #latestApproved(templateId) {
    const candidates = [...this.#templates.values()]
      .filter(t => t.template_id === templateId && t.review?.status === "approved" && !t.review?.needs_review)
      .sort((a,b) => b.version - a.version);
    if (!candidates.length) throw new PromptEngineError("TEMPLATE_PARENT_NOT_FOUND", `No approved parent template: ${templateId}`);
    return candidates[0];
  }
}

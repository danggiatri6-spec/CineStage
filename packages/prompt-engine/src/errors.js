export class PromptEngineError extends Error {
  constructor(code, message, details = {}) {
    super(message);
    this.name = "PromptEngineError";
    this.code = code;
    this.details = details;
  }
}

export function finding(ruleId, severity, entityPath, message, evidence = [], suggestedResolution = null) {
  return { rule_id: ruleId, severity, entity_path: entityPath, message, evidence, suggested_resolution: suggestedResolution };
}

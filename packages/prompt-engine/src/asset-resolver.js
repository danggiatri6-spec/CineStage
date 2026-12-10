import { PromptEngineError } from "./errors.js";

/**
 * Resolve shot asset references to pinned, immutable versions.
 * Asset records are expected to be keyed by asset_id and contain a versions array.
 */
export function resolveAssets(shot, assetStore, options = {}) {
  const { requireApproved = true } = options;
  const refs = [
    ...shot.assets.character_ids.map(id => [id, "character"]),
    ...(shot.assets.location_id ? [[shot.assets.location_id, "location"]] : []),
    ...shot.assets.wardrobe_ids.map(id => [id, "wardrobe"]),
    ...shot.assets.prop_ids.map(id => [id, "prop"]),
    ...(shot.assets.style_asset_id ? [[shot.assets.style_asset_id, "visual_style"]] : [])
  ];
  const resolved = {};

  for (const [assetId, expectedType] of refs) {
    const record = assetStore[assetId];
    if (!record) throw new PromptEngineError("ASSET_NOT_FOUND", `Asset not found: ${assetId}`, { assetId, expectedType });
    if (record.asset_type !== expectedType) {
      throw new PromptEngineError("ASSET_TYPE_MISMATCH", `Expected ${expectedType} for ${assetId}, received ${record.asset_type}`, { assetId, expectedType, actualType: record.asset_type });
    }
    const requestedVersion = shot.asset_versions?.[assetId] ?? record.current_version;
    const version = record.versions.find(v => v.version === requestedVersion);
    if (!version) throw new PromptEngineError("ASSET_VERSION_NOT_FOUND", `Version ${requestedVersion} not found for ${assetId}`, { assetId, requestedVersion });
    if (requireApproved && version.status !== "approved") {
      throw new PromptEngineError("ASSET_VERSION_NOT_APPROVED", `Asset ${assetId}@${requestedVersion} is not approved`, { assetId, requestedVersion, status: version.status });
    }
    resolved[assetId] = Object.freeze({ asset_id: assetId, asset_type: expectedType, version: version.version, facts: structuredClone(version.facts), references: structuredClone(version.references ?? []), continuity_locks: structuredClone(version.continuity_locks ?? {}) });
  }
  return Object.freeze(resolved);
}

/** Inject immutable asset facts separately from shot-local performance direction. */
export function buildAssetContext(shot, resolvedAssets) {
  const entries = Object.values(resolvedAssets);
  return Object.freeze({
    characters: entries.filter(a => a.asset_type === "character"),
    location: entries.find(a => a.asset_type === "location") ?? null,
    wardrobe: entries.filter(a => a.asset_type === "wardrobe"),
    props: entries.filter(a => a.asset_type === "prop"),
    visual_style: entries.find(a => a.asset_type === "visual_style") ?? null,
    shot_direction: structuredClone(shot.shot_direction)
  });
}

import { finding } from "./errors.js";

/**
 * Audit resolved asset records and the shot's continuity requirements.
 * Missing or unapproved location baselines block strict scene continuity.
 */
export function auditAssetContinuity(shot, resolvedAssets) {
  const findings = [];
  for (const asset of Object.values(resolvedAssets)) {
    const locks = asset.continuity_locks ?? {};
    const required = asset.asset_type === "location" && shot.continuity_contract?.location_layout === "locked";
    const approvedReferences = (asset.references ?? []).filter(ref => ref.status === "approved" && ref.uri);
    if (required && approvedReferences.length === 0) {
      findings.push(finding("LOC-001", "blocking", `assets.${asset.asset_id}.references`, "Locked location has no approved reference image/baseline.", [asset.asset_id], "Upload and approve a location reference image or approve a generated baseline."));
    }
    if (asset.asset_type === "character" && shot.continuity_contract?.character_appearance === "locked" && locks.appearance === false) {
      findings.push(finding("CHAR-001", "review", `assets.${asset.asset_id}.continuity_locks.appearance`, "Shot locks character appearance but the asset does not declare an appearance lock.", [asset.asset_id]));
    }
    if (asset.asset_type === "wardrobe" && shot.continuity_contract?.wardrobe === "locked" && locks.wardrobe === false) {
      findings.push(finding("WARDROBE-001", "review", `assets.${asset.asset_id}.continuity_locks.wardrobe`, "Shot locks wardrobe but the asset does not declare a wardrobe lock.", [asset.asset_id]));
    }
  }
  return findings;
}

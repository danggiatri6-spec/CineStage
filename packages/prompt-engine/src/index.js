import { PromptEngineError } from "./errors.js";
import { resolveAssets } from "./asset-resolver.js";
import { detectDirectionConflicts } from "./conflict-detector.js";
import { ImageCompiler, VideoCompiler, NativeAnimationCompiler } from "./compilers.js";

export { PromptEngineError, finding } from "./errors.js";
export { resolveAssets, buildAssetContext } from "./asset-resolver.js";
export { detectDirectionConflicts } from "./conflict-detector.js";
export { ImageCompiler, VideoCompiler, NativeAnimationCompiler } from "./compilers.js";

/** Compile a requested target without mutating the canonical shot or asset store. */
export function compileShot({ shot, assetStore, target, requireApprovedAssets = true }) {
  const conflicts = detectDirectionConflicts(shot);
  const blocking = conflicts.filter(item => item.severity === "blocking");
  if (blocking.length) throw new PromptEngineError("SHOT_CONFLICT", "Shot contains blocking direction conflicts.", { findings: conflicts });

  const assets = resolveAssets(shot, assetStore, { requireApproved: requireApprovedAssets });
  const context = Object.freeze({ shot: structuredClone(shot), assets });
  const compilers = {
    image: new ImageCompiler(),
    video: new VideoCompiler(),
    native_animation: new NativeAnimationCompiler()
  };
  const compiler = compilers[target];
  if (!compiler) throw new PromptEngineError("UNKNOWN_TARGET", `Unsupported generation target: ${target}`, { target });
  const payload = compiler.compile(context);
  return Object.freeze({
    payload,
    validation: { status: conflicts.some(item => item.severity === "review") ? "review_required" : "passed", findings: conflicts },
    provenance: {
      shot_id: shot.shot_id,
      asset_versions: Object.values(assets).map(asset => ({ asset_id: asset.asset_id, version: asset.version })),
      compiler: compiler.constructor.name,
      compiler_version: "0.1.0"
    }
  });
}

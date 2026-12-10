export { PromptEngineError, finding } from "./errors.js";
export { resolveAssets, buildAssetContext } from "./asset-resolver.js";
export { detectDirectionConflicts } from "./conflict-detector.js";
export { ImageCompiler, VideoCompiler, NativeAnimationCompiler } from "./compilers.js";

/** Compile a requested target without mutating the canonical shot or asset store. */
export function compileShot({ shot, assetStore, target, compiler, requireApprovedAssets = true }) {
  const { resolveAssets } = awaitlessImports;
  return null;
}

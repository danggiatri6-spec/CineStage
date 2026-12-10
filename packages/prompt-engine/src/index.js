import { PromptEngineError } from "./errors.js";
import { resolveAssets } from "./asset-resolver.js";
import { detectDirectionConflicts } from "./conflict-detector.js";
import { ImageCompiler, VideoCompiler, NativeAnimationCompiler } from "./compilers.js";
import { auditAssetContinuity } from "./continuity-auditor.js";
export { TemplateRegistry } from "./template-registry.js";
export { auditAssetContinuity } from "./continuity-auditor.js";

export { PromptEngineError, finding } from "./errors.js";
export { resolveAssets, buildAssetContext } from "./asset-resolver.js";
export { detectDirectionConflicts } from "./conflict-detector.js";
export { ImageCompiler, VideoCompiler, NativeAnimationCompiler } from "./compilers.js";

/** Compile a requested target without mutating the canonical shot or asset store. */
export function compileShot({ shot, assetStore, target, requireApprovedAssets = true }) {
  const conflicts = detectDirectionConflicts(shot);
  const assets = resolveAssets(shot, assetStore, { requireApproved: requireApprovedAssets });
  const continuity = auditAssetContinuity(shot, assets);
  const findings = [...conflicts, ...continuity];
  const blocking = findings.filter(item => item.severity === "blocking");
  if (blocking.length) throw new PromptEngineError("VALIDATION_BLOCKED", "Shot failed blocking validation.", { findings });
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
    validation: { status: findings.some(item => item.severity === "review") ? "review_required" : "passed", findings },
    provenance: {
      shot_id: shot.shot_id,
      asset_versions: Object.values(assets).map(asset => ({ asset_id: asset.asset_id, version: asset.version })),
      compiler: compiler.constructor.name,
      compiler_version: "0.1.0"
    }
  });
}

export { importResearchText, attachExtraction } from "./research-importer.js";
export { composePrompt } from "./prompt-composer.js";
export { SceneReferenceManager } from "./scene-reference-manager.js";
export { enhanceCinematicShot } from "./cinematic-enhancer.js";

export { adaptVideoPrompt, MODEL_PROFILES } from "./model-adapter.js";

export { planKeyframes } from "./keyframe-director.js";
export { normalizeAudioTimeline } from "./audio-visual-sync.js";

export { GenerationOrchestrator } from "./generation-orchestrator.js";

export { JsonFileJobStore } from "./json-file-job-store.js";

export { WorkerCoordinator, InMemoryWorkerLeaseStore, WorkerQueueTransport } from "./worker-coordinator.js";

export { WorkerResultBridge } from "./worker-result-bridge.js";

export { GenerationWorkerRuntime } from "./generation-worker-runtime.js";

export { LtxVideoProvider } from "./ltx-video-provider.js";

export { LtxMediaUploader } from "./ltx-media-uploader.js";

export { FileSystemOutputStore } from "./filesystem-output-store.js";

export { InMemoryLtxJobStore, JsonFileLtxJobStore } from "./ltx-job-store.js";

export { ProviderJobCoordinator, InMemoryProviderJobStore } from "./provider-job-coordinator.js";

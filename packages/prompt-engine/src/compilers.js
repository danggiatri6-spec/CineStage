import { PromptEngineError } from "./errors.js";

function assertContext(context, target) {
  if (!context?.shot || !context?.assets) throw new PromptEngineError("INVALID_CONTEXT", "Compiler requires { shot, assets }.");
  if (!context.shot.generation_targets.includes(target)) {
    throw new PromptEngineError("TARGET_NOT_REQUESTED", `Shot does not request ${target} output.`, { target });
  }
}
function refs(assets) {
  return Object.values(assets).flatMap(a => a.references.map(r => ({ asset_id: a.asset_id, asset_version: a.version, ...r })));
}

export class ImageCompiler {
  compile(context) {
    assertContext(context, "image");
    const { shot, assets } = context;
    return {
      target: "image",
      shot_id: shot.shot_id,
      composition: { shot_size: shot.shot_direction.shot_size, camera_angle: shot.shot_direction.camera_angle, camera_height: shot.shot_direction.camera_height, lens: shot.shot_direction.lens, framing: shot.shot_direction.framing },
      subject: { action_pose: shot.shot_direction.character_action, expression: shot.shot_direction.facial_expression, gaze: shot.shot_direction.gaze_direction },
      immutable_assets: Object.values(assets).map(a => ({ asset_id: a.asset_id, asset_type: a.asset_type, version: a.version, facts: a.facts })),
      references: refs(assets),
      lighting_intent: shot.shot_direction.lighting_intent
    };
  }
}

export class VideoCompiler {
  compile(context) {
    assertContext(context, "video");
    const { shot, assets } = context;
    return {
      target: "video",
      shot_id: shot.shot_id,
      initial_state: { assets: Object.values(assets).map(a => ({ asset_id: a.asset_id, asset_type: a.asset_type, version: a.version, facts: a.facts })), framing: shot.shot_direction.framing },
      performance: { action: shot.shot_direction.character_action, expression: shot.shot_direction.facial_expression, gaze: shot.shot_direction.gaze_direction, screen_direction: shot.shot_direction.screen_direction },
      camera: { motion: shot.shot_direction.camera_motion, angle: shot.shot_direction.camera_angle, lens: shot.shot_direction.lens },
      timing: { duration_seconds: shot.shot_direction.duration_seconds, fps: shot.shot_direction.fps, beats: structuredClone(shot.shot_direction.timed_beats ?? []) },
      audio_sync: structuredClone(shot.audio_sync ?? {}),
      references: refs(assets)
    };
  }
}

export class NativeAnimationCompiler {
  compile(context) {
    assertContext(context, "native_animation");
    const { shot, assets } = context;
    const tracks = (shot.animation_tracks ?? []).map(track => ({
      track_id: track.track_id,
      target_asset_id: track.target_asset_id,
      property: track.property,
      interpolation: track.interpolation ?? "linear",
      keyframes: track.keyframes.map(k => ({ time_seconds: k.time_seconds, value: structuredClone(k.value) }))
    }));
    return {
      target: "native_animation",
      shot_id: shot.shot_id,
      duration_seconds: shot.shot_direction.duration_seconds,
      fps: shot.shot_direction.fps,
      character_assets: Object.values(assets).filter(a => a.asset_type === "character").map(a => ({ asset_id: a.asset_id, version: a.version, facts: a.facts })),
      tracks,
      audio_sync: structuredClone(shot.audio_sync ?? {}),
      references: refs(assets)
    };
  }
}

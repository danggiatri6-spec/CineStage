import test from "node:test";
import assert from "node:assert/strict";
import { resolveAssets, ImageCompiler, VideoCompiler, NativeAnimationCompiler, detectDirectionConflicts, PromptEngineError, compileShot, TemplateRegistry, auditAssetContinuity } from "../src/index.js";

const shot = {
  shot_id: "s1", scene_id: "sc1", sequence: 1,
  assets: { character_ids: ["c1"], location_id: "l1", wardrobe_ids: ["w1"], prop_ids: ["p1"], style_asset_id: null },
  generation_targets: ["image", "video", "native_animation"],
  continuity_contract: { character_appearance: "locked", wardrobe: "locked", location_layout: "locked" },
  shot_direction: { shot_size: "medium", camera_angle: "eye level", camera_motion: "push in", character_action: "turns toward doorway", facial_expression: "concern", gaze_direction: "doorway", duration_seconds: 4, fps: 24, timed_beats: [] },
  animation_tracks: [{ track_id: "body", target_asset_id: "c1", property: "root.position", interpolation: "linear", keyframes: [{ time_seconds: 0, value: [0,0,0] }, { time_seconds: 4, value: [1,0,0] }] }]
};
const store = Object.fromEntries([
  ["c1","character"],["l1","location"],["w1","wardrobe"],["p1","prop"]
].map(([id,type]) => [id, { asset_type:type, current_version:1, versions:[{ version:1, status:"approved", facts:{ label:id }, references: type === "location" ? [{ reference_id: "loc-ref", kind: "image", uri: "refs/location.png", status: "approved" }] : [], continuity_locks:{ identity:true, appearance:true, wardrobe:true } }] }]));

test("resolves exact asset versions and injects facts", () => {
  const resolved = resolveAssets(shot, store);
  assert.equal(resolved.c1.version, 1);
  assert.equal(resolved.l1.facts.label, "l1");
});

test("missing asset fails explicitly", () => {
  assert.throws(() => resolveAssets(shot, {}), e => e instanceof PromptEngineError && e.code === "ASSET_NOT_FOUND");
});

test("image compiler emits static composition only", () => {
  const payload = new ImageCompiler().compile({ shot, assets: resolveAssets(shot, store) });
  assert.equal(payload.target, "image");
  assert.equal(payload.composition.shot_size, "medium");
  assert.equal("timing" in payload, false);
});

test("video compiler does not require keyframes", () => {
  const noKeys = { ...shot, animation_tracks: [] };
  const payload = new VideoCompiler().compile({ shot: noKeys, assets: resolveAssets(noKeys, store) });
  assert.equal(payload.target, "video");
  assert.equal(payload.timing.duration_seconds, 4);
});

test("native animation compiler emits structured keyframe tracks", () => {
  const payload = new NativeAnimationCompiler().compile({ shot, assets: resolveAssets(shot, store) });
  assert.equal(payload.tracks[0].keyframes.length, 2);
});

test("overlapping opposite facing beats are blocking", () => {
  const conflicting = { ...shot, shot_direction: { ...shot.shot_direction, timed_beats: [
    { start_seconds:0, end_seconds:2, action:"facing camera" },
    { start_seconds:1, end_seconds:3, action:"back to camera" }
  ] } };
  assert.equal(detectDirectionConflicts(conflicting)[0].severity, "blocking");
});

test("non-overlapping sequential facing beats are allowed", () => {
  const sequential = { ...shot, shot_direction: { ...shot.shot_direction, timed_beats: [
    { start_seconds:0, end_seconds:2, action:"facing camera" },
    { start_seconds:2, end_seconds:3, action:"back to camera" }
  ] } };
  assert.equal(detectDirectionConflicts(sequential).length, 0);
});


test("compileShot returns payload and version provenance", () => {
  const result = compileShot({ shot, assetStore: store, target: "video" });
  assert.equal(result.payload.target, "video");
  assert.equal(result.provenance.asset_versions.length, 4);
  assert.equal(result.validation.status, "passed");
});

test("compileShot blocks unresolved overlapping direction conflicts", () => {
  const conflicting = { ...shot, shot_direction: { ...shot.shot_direction, timed_beats: [
    { start_seconds:0, end_seconds:2, action:"facing camera" },
    { start_seconds:1, end_seconds:3, action:"back to camera" }
  ] } };
  assert.throws(() => compileShot({ shot: conflicting, assetStore: store, target: "video" }), e => e.code === "VALIDATION_BLOCKED");
});


test("template registry composes approved parent and child parameters", () => {
  const registry = new TemplateRegistry();
  registry.register({ template_id:"base", version:1, category:"camera", targets:["video"], parameters:{ lens:"50mm", motion:"static" }, constraints:[], review:{status:"approved",needs_review:false} });
  registry.register({ template_id:"push", version:1, parent_template_id:"base", category:"camera", targets:["video"], parameters:{ motion:"slow push-in" }, constraints:[], review:{status:"approved",needs_review:false} });
  const merged = registry.resolve("push", 1);
  assert.equal(merged.parameters.lens, "50mm");
  assert.equal(merged.parameters.motion, "slow push-in");
});

test("template registry refuses unreviewed templates", () => {
  const registry = new TemplateRegistry();
  assert.throws(() => registry.register({ template_id:"draft", version:1, review:{status:"unreviewed",needs_review:true} }), e => e.code === "TEMPLATE_NOT_APPROVED");
});

test("locked location without approved reference is blocked by continuity audit", () => {
  const noReferenceStore = structuredClone(store);
  noReferenceStore.l1.versions[0].references = [];
  const assets = resolveAssets(shot, noReferenceStore);
  assert.equal(auditAssetContinuity(shot, assets)[0].rule_id, "LOC-001");
});

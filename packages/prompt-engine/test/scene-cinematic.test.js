import test from "node:test";
import assert from "node:assert/strict";
import { SceneReferenceManager } from "../src/scene-reference-manager.js";
import { enhanceCinematicShot } from "../src/cinematic-enhancer.js";

test("scene baseline requires reference image and approval", () => {
  const manager = new SceneReferenceManager();
  assert.throws(() => manager.registerBaseline({ location_id:"loc1", name:"Cafe", spatial_layout:{}, approval:{status:"approved",approved_by:"director"} }), e => e.code === "SCENE_REFERENCE_REQUIRED");
  assert.throws(() => manager.registerBaseline({ location_id:"loc1", name:"Cafe", reference_image:{uri:"https://cdn.example/cafe.png"}, spatial_layout:{}, approval:{status:"pending"} }), e => e.code === "SCENE_REFERENCE_NOT_APPROVED");
});

test("scene baseline is versioned and immutable", () => {
  const manager = new SceneReferenceManager();
  const baseline = { location_id:"loc1", version:1, name:"Cafe", reference_image:{uri:"https://cdn.example/cafe.png"}, spatial_layout:{door:"north",counter:"east"}, visual_facts:{walls:"green"}, approval:{status:"approved",approved_by:"director"} };
  manager.registerBaseline(baseline);
  assert.throws(() => manager.registerBaseline(baseline), e => e.code === "SCENE_VERSION_EXISTS");
  const shot = manager.lockShotToScene({shot_id:"s1",assets:{character:"c1"}}, {location_id:"loc1",version:1});
  assert.equal(shot.asset_versions.loc1, 1);
  assert.equal(shot.scene_reference.spatial_layout.counter, "east");
});

test("scene versions can evolve without overwriting previous reference", () => {
  const manager = new SceneReferenceManager();
  const base = {location_id:"loc1",name:"Cafe",reference_image:{uri:"https://cdn.example/cafe.png"},spatial_layout:{door:"north"},approval:{status:"approved",approved_by:"director"}};
  manager.registerBaseline({...base,version:1});
  manager.registerBaseline({...base,version:2,reference_image:{uri:"https://cdn.example/cafe-v2.png"}});
  assert.equal(manager.resolve("loc1",1).reference_image.uri, "https://cdn.example/cafe.png");
  assert.equal(manager.resolve("loc1").version, 2);
});

test("cinematic enhancer uses explicit brief and preset, flags missing decisions", () => {
  const shot = {shot_id:"s1",timing:{duration_seconds:5},shot_direction:{character_action:"turns toward window",shot_size:"close-up",camera_angle:"eye-level",lens_mm:50,camera_movement:"slow push-in",composition:"subject left",lighting:"soft window key",performance:"restrained surprise",environment_motion:"curtain moves gently",timed_beats:[{start_seconds:0,end_seconds:2,action:"looks down"},{start_seconds:2,end_seconds:5,action:"looks up"}]}};
  const result = enhanceCinematicShot({shot,target:"video"});
  assert.equal(result.validation.status,"passed");
  assert.match(result.prompt,/CAMERA MOVEMENT/);
  assert.equal(result.enhanced_direction.lens_mm,50);
});

test("cinematic enhancer never silently fills missing creative fields", () => {
  const result = enhanceCinematicShot({shot:{shot_id:"s2",timing:{duration_seconds:3},shot_direction:{character_action:"walks"}},target:"video",preset:{shot_size:"wide"}});
  assert.equal(result.validation.status,"review_required");
  assert.ok(result.validation.review_items.some(item=>item.field==="camera_movement"));
});

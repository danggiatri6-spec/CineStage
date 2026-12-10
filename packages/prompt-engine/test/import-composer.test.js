import test from "node:test";
import assert from "node:assert/strict";
import { importResearchText, attachExtraction } from "../src/research-importer.js";
import { composePrompt } from "../src/prompt-composer.js";

test("research importer preserves exact source text and hashes it", () => {
  const text = "A hand-held close-up; keep the original wording.\n";
  const result = importResearchText({ text, source: { source_url: "https://example.org/workflow", license_status: "unknown" } });
  assert.equal(result.source_record.original_text, text);
  assert.equal(result.source_record.content_sha256.length, 64);
  assert.equal(result.normalized_record.status, "unparsed");
  assert.equal(result.normalized_record.needs_review, true);
});

test("research extraction requires confidence and source excerpt", () => {
  const imported = importResearchText({ text: "slow dolly in" });
  assert.throws(() => attachExtraction(imported, { fields: [{ path:"camera.motion", value:"dolly in" }] }), e => e.code === "INVALID_EXTRACTED_FIELD");
});

test("research extraction records field provenance without losing source", () => {
  const text = "Slow dolly in toward the subject.";
  const imported = importResearchText({ text });
  const result = attachExtraction(imported, { category:"camera", targets:["video"], fields:[{ path:"camera.motion", value:"slow dolly in", confidence:0.98, source_excerpt:"Slow dolly in" }] });
  assert.equal(result.source_record.original_text, text);
  assert.equal(result.normalized_record.parameters["camera.motion"], "slow dolly in");
  assert.equal(result.normalized_record.needs_review, true);
});

test("prompt composer builds ordered, target-filtered sections", () => {
  const shot = { shot_id:"s1", generation_targets:["video"], shot_direction:{character_action:"walks forward"} };
  const assetContext = { characters:[{asset_id:"c1",version:1,facts:{hair:"black"}}], location:null, wardrobe:[], props:[] };
  const templates = [
    { template_id:"cam", version:2, category:"camera", targets:["video"], parameters:{motion:"tracking"}, review:{status:"approved",needs_review:false} },
    { template_id:"img", version:1, category:"lighting", targets:["image"], parameters:{key:"soft"}, review:{status:"approved",needs_review:false} }
  ];
  const result = composePrompt({ shot, assetContext, templates, target:"video" });
  assert.deepEqual(result.template_versions, [{template_id:"cam",version:2}]);
  assert.equal(result.sections[0].section, "locked_assets");
  assert.equal(result.sections[1].section, "shot_direction");
});

test("prompt composer refuses unapproved templates", () => {
  const shot = { shot_id:"s1", generation_targets:["image"], shot_direction:{} };
  assert.throws(() => composePrompt({ shot, assetContext:{}, target:"image", templates:[{template_id:"draft",version:1,targets:["image"],review:{status:"unreviewed",needs_review:true}}] }), e => e.code === "TEMPLATE_NOT_APPROVED");
});

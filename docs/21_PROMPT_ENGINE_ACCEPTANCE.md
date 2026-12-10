# Prompt Engine Phase 1 - Validation Matrix

| ID | Input condition | Expected result | Severity |
|---|---|---|---|
| SHOT-001 | Unique shot/scene IDs and valid sequence | Pass | — |
| SHOT-002 | Duplicate character IDs in one shot | Reject schema | Blocking |
| ASSET-001 | Referenced asset ID cannot resolve | Emit dangling-reference finding | Blocking |
| ASSET-002 | Asset version changes after shot approval | Keep old shot pinned to prior version | Blocking if silently changed |
| LOC-001 | First appearance of location has no approved reference | Set asset to pending_reference; block strict continuity | Blocking |
| LOC-002 | New location reference approved | Allow location asset approval | — |
| TMP-001 | Template has unknown license status | Preserve unknown; mark needs_review | Review |
| TMP-002 | Template extracted field confidence below project threshold | Prevent automatic application to locked constraints | Review |
| CMP-IMG-001 | Target list contains image only | Produce image payload without video fields | — |
| CMP-VID-001 | Target list contains video only | Produce video payload without requiring keyframe IDs | — |
| CMP-ANIM-001 | Target list contains native_animation | Produce structured tracks/keyframes | — |
| CONFLICT-001 | Two mutually exclusive directions occur at same time | Emit blocking conflict_report | Blocking |
| CONFLICT-002 | Directions are split into non-overlapping timed beats | Accept if beat ranges are valid | — |
| DET-001 | Same input + same compiler/template/asset versions | Byte-equivalent normalized output | — |
| PROV-001 | Compile payload | Include shot revision, asset/template versions and compiler version | Blocking |

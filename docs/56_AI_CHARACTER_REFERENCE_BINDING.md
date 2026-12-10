# Character reference binding for AI video

The AI-video control manifest now has a small, deterministic character-reference
resolver. It accepts records from the project's authoritative asset catalogue
and converts them into immutable `ReferenceAsset` values carrying the actor ID,
asset ID, content SHA-256, URI, and role.

Rules:

- Missing actor assets fail closed.
- Multiple visual versions for one actor require an explicit asset selection.
- A selected asset must be bound to that exact actor.
- Duplicate asset IDs, malformed hashes, and empty URI/version metadata are rejected.
- The resolver never invents an asset URI, checksum, actor ID, or version.

This is the binding seam, not yet a complete Character Bible or asset-management
UI. A production integration must supply catalogue records from the project
asset store and preserve its approval/version semantics.


## Direct Asset Bible integration

The new Asset Bible adapter connects the project-scoped, revisioned Character Bible
to AI shot references. It requires an explicit mapping from screenplay/CelStudio
actor IDs to Asset Bible entity IDs, and accepts only the active approved version.
When continuity is locked, the version must also be locked. Only approved reference
images belonging to that exact version are eligible.

A single approved image can be selected deterministically. If several approved
views exist, the caller must select a reference ID; the adapter does not guess
which angle best represents the shot. The media URL must be an HTTPS URL issued
by the configured signed provider-media resolver. It is not constructed from a
local path or accepted as an arbitrary client-supplied URL. The reference digest
must match the content-addressed media ID used by the media gateway.

The adapter intentionally does not choose wardrobe, infer face similarity, or
select a camera-facing view from shot size. Those are explicit creative decisions
or future, separately validated capabilities.


## Approved reference integrity

An approved Asset Bible reference image must now carry a valid lowercase
64-character SHA-256 digest. Unapproved references may remain pending without a
digest, but any supplied digest must still be well-formed. This prevents an
approved reference from entering a generation-ready snapshot with identity
metadata but no content-integrity anchor. The media gateway must still verify
the actual bytes against this digest when resolving the reference for a provider.


## Scene, wardrobe, and prop continuity

`build_scene_wardrobe_prop_references_from_bible` resolves environment, wardrobe,
and prop references from approved active Asset Bible versions. It applies the same
content-addressed reference and HTTPS provider-media requirements as character
references. Multiple approved views require an explicit reference selection.

Wardrobe is actor-bound: the caller must provide an explicit actor-to-character
entity mapping and wardrobe-to-actor assignment, and the Asset Bible must contain
the corresponding `WEARS` relationship. The adapter does not infer who wears
an item from names, dialogue, or visual prompts.

Cross-shot continuity validation now pins:
- the character asset/version/reference for each actor;
- the wardrobe asset/version/reference for each actor;
- the scene reference within a continuity group;
- the version/reference of any prop that reappears in that group.

Different props may enter or leave a scene; a prop that is repeated cannot silently
change version. Intentional scene, wardrobe, or character changes should be modeled
as a new continuity group or an explicit future change event, not hidden by replacing
a reference midway through a group.



## Director-to-AI shot binding

The Director coverage adapter accepts an optional `references_by_shot_id` mapping.
Each entry is a list of already-resolved `ReferenceAsset` records for that exact
shot. This is the hand-off point for the Asset Bible resolvers above: callers
resolve approved active versions and short-lived signed media URLs first, then
pass the resulting immutable references into the canonical Director sequence.

The adapter validates that:
- references target shot IDs present in the sequence;
- character references belong to actors participating in that shot;
- wardrobe references name a wearer participating in that shot;
- no shot contains more than one scene reference;
- duplicate asset IDs cannot carry conflicting metadata; and
- the complete manifest sequence passes cross-shot continuity validation.

This bridge does not infer assets from screenplay text, generate signed URLs,
or submit provider jobs. Scene/wardrobe/prop selections remain explicit inputs.


## Execution-time shot-scoped media binding

The execution service now accepts a `shot_control_manifests` array in the
immutable prompt package. Each manifest is revalidated against the typed
`ShotControlManifest` contract, and duplicate shot IDs are rejected.

Before a job is authorized, every shot reference is checked against the
authoritative Asset Bible snapshot by asset ID, active version ID, asset kind,
and approved content-addressed reference digest. This prevents a client from
injecting a reference from another project, version, or asset role.

At worker submission time, the media resolver refreshes each distinct
content-addressed reference once. It verifies tenant/project and snapshot scope,
HTTPS URL safety, MIME type, expiry, returned reference identity, and exact
content digest. The resulting provider media record is attached to
`resolved_references` on the specific shot that uses it. Repeated references
across shots share one resolution result without losing their per-shot binding.

The legacy package-level `asset_bindings` path remains supported. This is a
provider-neutral package contract; it does not claim a live vendor upload or
submission API has been implemented.


## Canonical Director route packaging

The new `cinestage.director.execution_package.attach_shot_manifests` helper
attaches the ordered output of `director_sequence_to_manifests` to the selected
compiled video route's immutable prompt package. It revalidates every typed
manifest, requires a single project and episode, rejects duplicate shot IDs,
requires an enabled video route, and verifies that shot durations cover the
compiled video duration (within half a frame). The helper returns a copied
execution plan and does not mutate the compiled input or submit a provider job.

This closes the Director-sequence-to-execution-package handoff. The existing
receipt-based authorization and job creation APIs then freeze the enriched
execution plan, and the worker resolves shot references before calling the
registered provider adapter.

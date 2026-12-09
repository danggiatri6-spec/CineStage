# AI Video Provider Capability Negotiation

Every model must declare a versioned capability profile. CineStage does not infer
features from a provider brand, model family, marketing name, or a successful
historical request.

`negotiate_shot_controls` runs before provider submission and checks:

- explicitly declared control fields (character/scene/wardrobe/prop references,
  first/last frames, motion reference, camera controls, lens, negative prompt);
- video mode, duration limits, supported frame rates and aspect ratios;
- maximum reference count.

A control listed in `required_controls` blocks submission when unsupported. An
optional control may be omitted, but the decision records it in
`omitted_optional_controls` and `findings`. Unknown controls are unsupported.
The result is auditable and includes provider/model/capability version identity.

This module is a preflight gate, not a provider transport. It does not fetch asset
URIs, upload references, submit jobs, or claim that any real provider supports a
feature. Asset resolution must remain tenant-scoped and hash-verified before upload.

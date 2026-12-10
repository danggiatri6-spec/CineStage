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


## Multiple models per provider

A provider vendor may expose several models with different capability profiles.
The registry stores provider adapters and declarations by the exact
(provider_id, model_id) pair. Execution submission, polling, and cancellation
resolve that exact pair; they do not fall back to whichever model was most
recently registered under the vendor name.

The legacy dictionary view remains available for integrations that use one
model per provider. Model-aware execution uses the explicit provider_for lookup.
This prevents a fast/cheap model registration from accidentally replacing the
provider object used by a higher-quality model, or vice versa.

The Scorpio AI adapter remains a transport seam only. No endpoint, auth format,
upload mechanism, or vendor request schema is assumed until the official API
contract is supplied.

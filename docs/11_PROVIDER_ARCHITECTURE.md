# 11 · Provider Architecture

## Adapter contract
Each provider adapter declares provider identity, model catalog, capabilities, input/output schemas, authentication method, cost estimator, submission/status/cancel methods, error taxonomy and terms/region metadata.

## Routing
Route by requested capability, quality target, latency, privacy, availability, region and estimated cost. User may pin a provider/model. Routing decisions must be explainable and reproducible.

## Cost controls
- Show estimated cost and uncertainty before paid generation.
- Require explicit per-job or explicitly scoped batch approval.
- Enforce project/user budgets and hard limits.
- Record actual provider-reported usage and currency.
- Handle ambiguous timeouts by reconciling remote status before resubmission.
- Never call a paid API during tests or development without explicit authorization.

## Credentials
Use OS credential vault or server secret manager. Mask secrets in UI/logs. Never write keys to Git, project files, prompts, error reports or telemetry.

## Local and hosted providers
Treat local ComfyUI/workflows and hosted APIs as adapters. A local endpoint is not automatically safe or trusted; validate paths, payload size, permissions and resource limits.

## Model catalog
Model IDs, versions, pricing and capabilities change. Store fetched catalog snapshots with retrieval time and source. Do not hardcode claims of cheapest/best without dated evidence.

## License and terms
Track code license, model-weight license, training/data restrictions, commercial-use rights, output rights, attribution and geographic availability separately.

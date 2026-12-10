# Stale PR Compatibility Audit — 2026-12-10

## Scope and live GitHub state

This audit compares the open PR heads with their current target branches. It is a compatibility review, not approval to merge.

| PR | Head branch | Base branch | Ahead | Behind | Changed files |
|---|---|---|---:|---:|---:|
| #30 Shot Take History | work/shot-take-history | work/ai-video-control-pipeline | 5 | 81 | 4 |
| #31 Structured Prompt Compiler | work/structured-prompt-compiler | work/ai-video-control-pipeline | 8 | 81 | 7 |
| #36 AI Film Research Registry | work/film-project-research-registry | work/template-workflow-intelligence | 7 | 91 | 7 |

At audit time, #30 and #31 are open and non-draft; #36 is open and draft. None is merged.

## PR #30 — Shot Take History

### What is useful
- Immutable, shot-scoped take record with exact prompt hash.
- Versioned PromptRecipe, style bible, workflow and reference asset provenance.
- Append-only SQLite persistence, scoped reads, duplicate detection and retry lineage.
- Explicit tests for prompt hash mismatch, invalid references and retry lineage.

### Integration boundary
The PR's own documentation correctly says this is a persistence primitive only. It is not connected to the production ExecutionService, worker/provider callbacks, review UI or cloud object storage. Do not describe it as an end-to-end take history feature.

### Required before integration
1. Adapt persistence to the authoritative job lifecycle and server-derived tenant/project identity; never trust client-supplied status, hashes or scope.
2. Add a repository/service interface compatible with the production execution store and shared cloud database strategy; SQLite file-local storage is not a multi-worker persistence solution.
3. Define transaction/idempotency semantics against the canonical generation job and attempt IDs.
4. Verify output asset URIs against the canonical asset store rather than accepting arbitrary HTTPS URLs as durable outputs.
5. Add worker completion/failure/retry integration tests and authenticated API/UI review flow.

## PR #31 — Structured Prompt Compiler

### What is useful
- Separates source prompt, intended effect, observed output and GPT analysis.
- Validates structured shot intent and compiles deterministically through the existing PromptRecipeRegistry.
- Distinguishes image-to-video from text-to-video information needs.
- Preserves creator locks and unresolved uncertainty rather than silently inventing facts.
- Documents evidence provenance and model-specific recipe behavior.

### Integration boundary
This PR does not call GPT, perform image understanding, submit provider jobs or connect to the UI. It is a schema/compiler foundation, not an automatic prompt-generation feature yet.

### Required before integration
1. Keep Python as the sole production execution runtime; compiler remains a stateless Python domain module.
2. Connect a structured-output LLM adapter and validate every response against StructuredShotIntent.
3. Resolve all source reference IDs to authorized, version-pinned asset records before compilation.
4. Persist exact compiled prompt and recipe provenance in the canonical take record.
5. Add provider/model contract tests for unsupported controls, missing recipe, duration, references and prompt serialization.
6. Ensure source evidence records have field-level provenance; inferred analysis must never be promoted to creator-authored facts.

## Branch and workflow hazards

Both PR #30 and #31 modify only the backend workflow's branch filter in addition to their feature files. Their heads are 81 commits behind the target branch, so updating either branch wholesale risks overwriting newer workflow and runtime changes. Reconcile the workflow filter separately; feature code should be ported/rebased only after checking current contracts in the target branch.

The two PRs are independent feature slices and should not be merged as a combined stale branch. Recommended sequence:
1. Rebase/port PR #31's schema/compiler slice onto the current AI execution branch and run the complete backend suite.
2. Port PR #30's take ledger against the current execution and asset-store contracts.
3. Integrate prompt compilation -> immutable take record -> execution job in one end-to-end test.
4. Keep both PRs unmerged until those gates pass.

## PR #36 — Research Registry and Template Composer

The PR adds a source-evidence manifest and a deterministic template composer. It is also 91 commits behind its base. The code is a useful research/import boundary, but it does not crawl repositories, fetch source binaries, execute workflows, or automatically populate production templates. Preserve the distinction between creator files, creator statements, observed results and analyst inference. Reconcile its scene-continuity re-export with the current canonical scene domain before integration.

## CI status

The template syntax-fix commit `aafae7220f20303bfac4e4b33635491b18c3de37` is associated with Actions run `48488572219`. At the time of this audit the run and its backend-tests job were still queued. No passing result is claimed.

## Decision

No PR or branch was merged or updated by this audit. Do not merge stale heads directly. Use the current `work/ai-video-control-pipeline` branch as the integration target, port the smallest feature slices, and require CI plus execution-level tests before promoting them.

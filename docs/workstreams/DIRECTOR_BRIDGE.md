# Workstream B — AI Director to Native CelStudio Operations

Base: work/celstudio-runtime-rebased

## Objective
Make natural-language/script-driven direction operate the same CelStudio project model and commands as a human editor. CelStudio Script remains the source of truth.

## Scope
1. Audit native project, Script, catalogue, MCP and editing APIs at the pinned upstream SHA.
2. Define a small capability manifest generated from the actual runtime (not a hand-maintained duplicate).
3. Map Director intents to validated native Script operations; reject unsupported operations with actionable diagnostics.
4. Add preview -> explicit approval -> revision-checked apply flow, preserving unknown fields and Series/Episode inheritance.
5. Expose operation results and errors in a machine-readable format suitable for a future chat/editor panel.
6. Add contract tests proving AI and human-facing endpoints use the same adapter/operation path.

## File ownership
Own backend/src/cinestage/director/**, backend/tests/test_director_*.py, and docs related to Director bridge. Avoid editing celstudio/native.py and shared API composition unless a coordinated interface change is required.

## Acceptance
- A natural-language-derived intent can compile into native Script operations.
- Preview does not mutate the project.
- Approved apply is revision-safe and validates/compiles through CelStudio.
- Unknown Script fields survive round-trip.
- Capability manifest is derived from the pinned runtime.
- No parallel custom animation/timeline data model is introduced.

## Explicit non-goals
No image/video vendor transport and no new renderer.

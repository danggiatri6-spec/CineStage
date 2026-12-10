# Shot Take History

CineStage records each generated take as an append-only, shot-scoped provenance
record. A retry creates a new take; it never overwrites the prompt, reference
versions, workflow version, or output of an earlier take.

Each record binds:
- tenant, project, episode, canonical shot, generation job, and attempt number;
- provider and exact model ID;
- exact positive prompt text and its SHA-256 digest;
- PromptRecipe ID/version and Visual Style Bible ID/version;
- workflow template ID/version;
- approved reference asset IDs, versions, roles, and content hashes;
- output URI/hash, provider job ID, result status, and failure explanation;
- optional retry lineage to an earlier take for the same shot.

The SQLite ledger enforces tenant/project-scoped reads, idempotency for an exact
job-attempt record, conflict detection when a retry key is reused with different
content, and same-shot retry lineage. The record is immutable after append.

This module is a persistence primitive. It is not yet wired into the execution
worker, provider callbacks, UI review controls, or cloud object storage. Those
integrations must pass server-authoritative job/attempt data and verified output
media; client-supplied status or hashes must not be trusted.

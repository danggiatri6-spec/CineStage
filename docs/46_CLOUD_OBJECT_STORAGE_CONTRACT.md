# Cloud object-storage adapter contract

The cloud worker must materialize an immutable tenant/project revision into an isolated temporary directory, run the pinned CelStudio runtime, then publish generated assets and a new manifest atomically. The provider-neutral contract lives in `cinestage.execution.cloud_workspace`.

## Required invariants
- Every operation is scoped by tenant, project, and immutable revision.
- Materialization must verify the manifest hash and every blob checksum.
- Workers never write directly into the currently published project prefix.
- Publish requires a fencing token from the job lease; expired workers cannot publish.
- Publish writes blobs first and changes the canonical manifest pointer last.
- Temporary directories are unique per job and cleaned on success, failure, cancellation, and lease loss.
- Object-store credentials remain server-side; clients receive short-lived scoped URLs only.

## Not implemented yet
No S3/GCS/Azure SDK, cloud credentials, multipart transfer, or atomic manifest backend is claimed by this interface. A concrete adapter and integration tests are separate deliverables.

## Local workspace verification helper

`verify_workspace_contents(root, entries)` is the shared preflight for a concrete
storage adapter after extraction and before handing files to CelStudio. It
requires the workspace's regular-file set to match the manifest exactly,
rejects symbolic links and unmanifested files, checks each byte length and
SHA-256 using bounded-memory streaming, and rejects missing or modified files.
Manifest paths also reject Windows drive-absolute forms such as `C:/...`.

The helper does not replace adapter-level isolation: the adapter must still
create a fresh per-job directory, enforce containment during extraction, verify
the canonical manifest identity, and atomically publish only with a valid
fencing token.

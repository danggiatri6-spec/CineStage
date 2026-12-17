# Media Upload / Garbage-Collection Fencing Protocol

**Status: partial writer-side fencing plus a guarded deletion primitive; automated/destructive GC remains disabled.** The Linux local media store now has a persistent per-digest `flock` lock used by every `put_image` call. The idempotent HTTP upload path validates its exact durable attempt under SQLite `BEGIN IMMEDIATE` while holding that lock immediately before publication, and its subsequent Bible save commits only that exact attempt ID/generation. The lock file is persistent and must never be unlinked or replaced. This is a single-host/local-filesystem profile only. No automatic collector or destructive GC worker is enabled. The storage adapter now exposes a locked, hash-verifying deletion primitive, but it is not wired to a background worker or API.

## 1. Problem statement

The current SQLite repository serializes metadata operations with `BEGIN IMMEDIATE` and stores upload leases and per-digest GC claims. The local media store publishes immutable content-addressed objects with descriptor-relative, no-follow filesystem operations.

These controls do not fence a process that has already passed a database check and is then paused. After its lease expires, a collector may claim the digest and remove the object; the old process can later resume and publish, unlink, or otherwise mutate the same digest path. A database lease cannot revoke a file descriptor or an already-authorized filesystem operation.

Therefore, **lease expiry is not proof that a writer has stopped**, and a database claim alone is not deletion authorization.

## 2. Required invariants

1. Every writer publication and every destructive collector operation for a digest must participate in the same storage-level coordination primitive.
2. A writer must prove that its exact durable upload attempt is still current immediately before publication. A retry must not revive an older attempt.
3. A collector must acquire the storage-level primitive before its final reachability/lease recheck and retain it through object deletion and directory durability work.
4. The final metadata recheck and storage mutation must occur while the same storage-level exclusion remains held. No check-then-release-then-delete sequence is allowed.
5. A stale writer that resumes after its lease/attempt has been superseded must fail closed; it must not publish merely because it still has staged bytes or an open descriptor.
6. A digest may be deleted only after verifying its regular-file type and content hash, and only when no tenant/project/Bible reference or valid upload attempt can reach it.
7. Failure, timeout, unsupported locking semantics, database unavailability, or ambiguous ownership must preserve the object. Never fall back to age-only deletion.
8. The protocol must be explicit about its coordination domain. A local filesystem lock is not automatically a cross-host lock or a cloud object-store conditional operation.

## 3. Durable upload-attempt model

The current idempotency row is keyed by tenant/project/Bible/idempotency key. The implementation phase should extend it with:

- `attempt_id`: cryptographically random identifier for one concrete execution attempt.
- `fencing_generation`: monotonically increasing integer allocated transactionally for the digest (or another rigorously defined conflict domain).
- `state`: at minimum `staged`, `publishing`, `committed`, `expired`, `aborted`.
- `lease_expires_at`, `created_at`, `updated_at`, and terminal timestamps.
- An immutable request fingerprint and exact semantic metadata (asset, version, role, view).

Rules:

- Repeating the same idempotency key and fingerprint may return the existing committed result.
- A retry after an expired/aborted attempt creates a **new attempt_id and a strictly greater fencing_generation**; it does not revive the old attempt.
- A retry with a different fingerprint remains a conflict.
- State transitions use compare-and-swap predicates over attempt_id, generation, expected state and lease validity.
- Generation allocation must be transactional and must never decrease or be reused, including after process restart.

## 4. Storage coordination contract

Introduce a storage adapter contract conceptually equivalent to:

- `acquire_digest_exclusive(reference_id, timeout) -> guard`
- `publish_if_current(reference_id, staged_object, attempt_id, fencing_generation, guard)`
- `delete_if_unreachable(reference_id, expected_digest, guard)`

The guard is an unforgeable in-process handle to an acquired storage-level exclusion, not a caller-supplied boolean. Implementations must verify that it refers to the same digest and remains held for the entire operation.

For the local Linux filesystem adapter, a candidate implementation is a per-digest advisory OS lock held on a stable lock object in the verified shard directory. The lock object itself must be opened without following symlinks and must not be unlinked/replaced while participants may hold it. All writer and collector processes must use the same lock namespace and filesystem.

Important limitations:

- Advisory locks protect only cooperating processes.
- The lock's crash-release behavior and semantics must be verified for the supported filesystem.
- This is initially a **single-host/local-filesystem** coordination profile, not a multi-host/NFS guarantee.
- Unsupported platforms/filesystems must fail closed until an equivalent primitive is implemented and tested.
- Cloud object storage needs a separate adapter based on provider-supported conditional writes/deletes, generation preconditions or equivalent atomic compare-and-swap semantics. Do not emulate it with SQLite leases alone.

## 5. Writer protocol

1. Validate bytes and compute the content digest before allocating the durable attempt.
2. In a database transaction, reject an active GC claim and create/renew only the exact current attempt. Allocate a fresh attempt ID and monotonically increasing generation when a new attempt is required.
3. Write bytes to a unique staging object. Flush file contents and required directory metadata.
4. Acquire the storage-level digest exclusion.
5. While holding the exclusion, transactionally re-read the upload attempt and GC claim. Require exact attempt ID and generation, an allowed state, a live lease, and no active GC claim. Transition to `publishing` using compare-and-swap.
6. Publish with atomic no-replace semantics while still holding the exclusion. Verify any pre-existing content-addressed object by regular-file type, size bound and SHA-256.
7. Persist publication state and release the exclusion only after the storage mutation is durable.
8. Commit the Asset Bible reference and upload attempt in one metadata transaction. The reference commit must be rejected if a collector claim has become active. If publication succeeds but metadata commit fails, leave the immutable object for delayed, fenced collection; do not eagerly delete it.

The implementation must resolve the publication-to-metadata-commit interval. Acceptable designs include retaining the same digest exclusion through the metadata commit, or a durable published-attempt state that remains a GC root until committed/aborted under a new fenced transition. Simply releasing the lock after publication and relying on an expiring lease is insufficient.

## 6. Collector protocol

1. Discover advisory candidates; discovery itself grants no authority.
2. Acquire the storage-level digest exclusion.
3. In a fresh `BEGIN IMMEDIATE` transaction, recheck all-tenant reachability, every upload attempt, live leases, attempt generations and the collector claim. Require the grace period to have elapsed and no writer attempt to be publishable.
4. Persist a collector generation/claim tied to the digest while still holding the storage exclusion.
5. Open the object relative to verified directory descriptors with no-follow semantics; require a regular file, enforce size limits, and recompute SHA-256 equal to the requested digest.
6. Delete the exact opened object without following/re-resolving an attacker-controlled path. Ensure the implementation cannot delete a replacement object that appeared after verification; use descriptor-relative identity checks and the platform's supported atomic unlink semantics.
7. Fsync the containing directory where required by the durability contract.
8. Mark the collector operation complete and release the storage exclusion.

If any step cannot establish exact object identity or coordination ownership, abort without deletion. A crash after unlink but before recording completion must be recoverable and idempotent; a retry must treat an absent object as a completed deletion only after the durable claim and exact digest scope are reconciled.

## 7. Required race tests

Use independent processes, not only threads or mocked repository calls. Tests must deterministically pause workers at synchronization barriers and cover:

- Writer pauses before acquiring storage exclusion; lease expires; collector deletes; old writer resumes and is rejected by stale attempt/generation.
- Writer holds storage exclusion while paused; collector cannot delete; writer resumes and completes; collector rechecks and preserves the now-referenced object.
- Writer publishes but pauses before metadata commit; collector must preserve the object because the published attempt remains a GC root.
- Old attempt resumes after a retry has allocated a higher generation; old attempt cannot publish or commit.
- Two collectors contend for the same digest; only one obtains the storage exclusion and deletion authority.
- Process death releases the local lock; recovery safely resumes without treating PID/mtime as proof of writer death.
- Symlink replacement of root, shard, lock object and object path does not redirect lock acquisition, verification or deletion.
- Hash mismatch, non-regular object, oversized object, DB outage, lock timeout and unsupported filesystem all fail closed.
- Same digest referenced from another tenant/project/Bible is never deleted.
- Crash at each boundary (before/after claim, before/after unlink, before/after directory fsync, before/after completion record) is idempotently recoverable.

## 8. Rollout gates

Do not add a destructive worker until all are true:

- The repository schema and migrations support immutable attempts and monotonic fencing generations.
- The storage adapter exposes one shared, tested exclusion primitive used by every writer and collector path.
- The metadata/storage ordering closes the publication-to-reference-commit gap.
- Independent-process race tests pass on every supported filesystem profile.
- Deletion verifies object identity and digest and fsyncs directory metadata as required.
- Operational controls include dry-run mode, bounded batches, audit records, metrics, pause/kill switch and recovery runbook.
- The exact PR head has all required CI workflows green.
- The deployment explicitly selects a supported coordination profile; SQLite WAL on an arbitrary network filesystem is not accepted as a distributed lock service.

Until then, `inventory_staging_files()`, candidate listing and SQLite GC claims remain advisory primitives. The guarded media deletion primitive must only be invoked by a future collector that follows the complete protocol. No staging-file cleanup worker or automatic GC is authorized by this design document.


## 9. Implemented writer-side fencing slice (2026-12-13)

The following code now exists in the PR #42 branch:

- `LocalAssetMediaStore.digest_lock(reference_id)` opens a stable `.lock-{digest}` regular file relative to the verified shard directory with no-follow semantics and holds an exclusive Linux advisory `flock`.
- Lock files are intentionally persistent. They are not staging files and must never be unlinked as part of cleanup.
- `put_image()` always acquires the digest lock, including deduplicated-object paths. It accepts an optional `publication_check` callback and invokes it while the lock is held immediately before returning a verified existing object or publishing a newly staged object.
- The HTTP idempotent upload route retrieves the durable attempt identity after staging and passes a callback to the media service. The SQLite validator checks the exact attempt ID, generation, digest, staged state, unexpired lease and absence of an active GC claim in a `BEGIN IMMEDIATE` transaction.
- The subsequent Asset Bible save accepts the exact attempt identity and only commits that attempt. A superseded or expired attempt cannot use a later retry's row to commit its own save.
- The non-idempotent upload path also uses the storage lock for publication, but has no durable attempt identity to validate.

### Boundaries still open

- No collector worker orchestrates claim acquisition, `.lock-{digest}`, final authorization and deletion. The guarded deletion primitive is described in section 10; it is not automatically invoked.
- Independent-process regression tests now prove that separate processes exclude each other on the digest lock and that the kernel releases the lock when its holder process dies. They do not yet cover full writer/collector interleavings, stale publication races, or delete crash idempotence.
- The callback transaction commits before the filesystem link; safety against a paused writer depends on the writer retaining the digest lock through publication and on the future collector acquiring the same lock before its final DB recheck and deletion.
- The HTTP route releases the digest lock when `put_image()` returns, before the Bible metadata transaction. The future collector must acquire that same lock and perform its final global-reference/attempt check while holding it. The metadata save and collector claim are serialized by SQLite: whichever commits first determines whether the reference becomes a root or the upload is rejected.
- `flock` behavior is assumed only for supported Linux local filesystems. Do not claim NFS, multi-host, Windows or cloud-object-store fencing.
- The persistent lock namespace still requires deployment ownership/permission controls; same-user hostile replacement is outside this initial local profile.

The implementation must not enable destructive GC until the collector side, exact-object deletion, fsync ordering and independent-process tests are complete.


## 10. Implemented collector-side deletion primitives (2026-12-14)

The PR branch now includes the following non-worker building blocks:

- `SQLiteAssetBibleRepository.authorize_media_gc_delete()` requires the exact live claim token, performs a fresh all-tenant reference lookup, rejects any still-live staged upload, verifies the expired-upload grace period, and extends the claim lease. It is intended to be called only while the caller holds the storage digest lock.
- `LocalAssetMediaStore.delete_image_if_authorized()` acquires that same persistent digest lock used by writers, calls the authorization callback, opens the object descriptor-relative with no-follow/nonblocking flags, verifies regular-file type, maximum size and SHA-256, checks the directory entry still identifies the opened inode, repeats the transactional authorization immediately before unlink, then fsyncs the shard directory.
- If authorization is revoked during object verification, deletion is aborted and the object is preserved.
- Regression tests cover global-reference rechecks, claim-token ownership, hash mismatch, and authorization revocation between the two checks.

This is still **not an end-to-end collector**. There is no batch worker, claim completion state, audit/metrics surface, retry/recovery loop, or full process-level writer-versus-collector race suite. The deletion primitive is not called by production request paths or background jobs. Automatic GC remains disabled.

The current local-filesystem threat model assumes the storage root and shard directories are not writable by untrusted same-UID processes. Advisory `flock` coordinates cooperating processes; it does not defend against a hostile process that can replace directory entries while deletion runs. Deployments requiring that threat model need stronger directory ownership/isolation or a platform-specific atomic deletion primitive.

## 11. Durable deletion receipt primitive (2026-12-14)

The SQLite repository now has an additive asset_media_gc_deletions table and
complete_media_gc_deletion() primitive:

- A caller holding the digest storage lock may record the exact claim token,
  deleted object size, device and inode after unlink and shard-directory fsync.
- The method rechecks the exact live claim, global reference ledger and active
  staged uploads in BEGIN IMMEDIATE, then records the receipt and closes the
  claim in the same transaction.
- Advisory candidate discovery and claim acquisition exclude digests with a
  deletion receipt. A later durable upload intent clears the old receipt in
  the same transaction that stages the new upload, allowing legitimate
  recreation of the same content-addressed digest.
- Regression tests cover wrong-token rejection, receipt persistence,
  candidate suppression and receipt invalidation by a new upload intent.

This is a repository primitive, not an end-to-end collector or proof that
unlink occurred. Its caller contract requires successful exact-object unlink
and directory fsync while retaining the storage digest lock. No production
path calls it. A crash after unlink but before receipt commit is still not
automatically reconciled; the future collector must safely detect an absent
object under a fresh live claim and complete an idempotent recovery path.
Automatic/destructive GC remains disabled pending that recovery path and
independent-process writer/collector race tests.
## 12. In-lock deletion receipt and absent-object recovery (2026-12-16)

`LocalAssetMediaStore.delete_image_if_authorized()` now accepts an optional
`deletion_complete` callback. When supplied:

- On a present object, the callback receives the digest, verified size, device
  and inode only after exact-object unlink and shard-directory fsync.
- The callback runs before the digest lock is released. A repository receipt
  can therefore close the claim without opening a gap for a writer.
- If the object is already absent, the method performs a fresh authorization
  while holding the same digest lock, then invokes the callback with
  `(digest, 0, 0, 0)`. This is the recovery path for a crash after unlink/fsync
  but before the SQLite receipt transaction committed.
- If reauthorization or receipt persistence fails, the method reports failure;
  it does not manufacture a completion receipt.

Regression tests cover absent-object reconciliation and revoked authorization.
This is still a low-level primitive, not a collector orchestration or proof of
full writer/collector race safety. A caller must pass
`repository.authorize_media_gc_delete` as `deletion_check` and a callback that
calls `repository.complete_media_gc_deletion` as `deletion_complete`, while
using the same repository and digest. No automatic GC worker is enabled.
## 13. Explicit single-item collector (2026-12-16)

`cinestage.assets.media_gc.MediaGarbageCollector` now composes the repository
and local storage primitives without registering a background task:

- `preview()` returns advisory candidates and performs no claim or filesystem mutation.
- `collect_one(..., dry_run=True)` reports whether a candidate would be collected.
- An explicit non-dry-run call creates a random claim token, obtains the exact
  repository claim, and invokes the storage deletion primitive with final
  authorization and in-lock receipt callbacks.
- A successful result means the object was deleted or an earlier unlink crash
  was reconciled and the durable receipt was committed.
- Failure attempts a token-scoped claim release; exceptions are re-raised.

Integration tests cover dry-run non-mutation, successful one-object deletion,
candidate suppression after receipt, and recovery when the object is already
absent. The class is opt-in only: it is not wired to FastAPI startup, a
scheduler, or a background worker. Batch execution, audit export, metrics,
operator pause controls and independent-process writer/collector interleaving
tests remain rollout gates. Automatic GC remains disabled.
## 14. Independent-process writer/collector interleaving test

- Added a spawn-based integration test using separate OS processes, a shared SQLite repository file, and the real LocalAssetMediaStore digest lock.
- The writer validates its upload attempt inside the digest lock, then pauses before publishing. The test expires that attempt and lets a separate collector claim the digest while the writer still owns the lock.
- After the writer resumes and publishes, the collector must acquire the same digest lock, re-authorize against SQLite, remove the now-unreferenced object, and persist the deletion receipt.
- Assertions cover both process exits, writer publication, collector deletion, absence of a global Asset Bible reference, and the persisted receipt size.
- This exercises one important ordering: writer validation first, then lease expiry/GC claim, then writer publication, then collector re-authorization/deletion. It does not yet prove every process-crash point, concurrent reference-creation path, or the reverse ordering where a claim exists before a writer enters publication. Automatic/background GC remains disabled.
- Verification is pending for the commit containing this test.

## 15. Exact single-digest eligibility lookup

- The explicit collector previously checked eligibility by scanning a preview capped at 1,000 candidates. A valid digest beyond that page could incorrectly be reported as not eligible.
- Added SQLiteAssetBibleRepository.is_collectible_media_candidate(reference_id), which evaluates the same global-reference, active-upload, deletion-receipt and grace-period conditions for one digest directly.
- MediaGarbageCollector.collect_one now uses this exact lookup; preview remains bounded and advisory.
- Added coverage for eligible, ineligible and malformed digest inputs. The collector remains explicit opt-in; no automatic GC is enabled.
- CI verification for the latest changes is pending.
## 16. Reverse ordering: GC claim before a new writer

- Added a spawn-based process test where the repository first grants a live GC claim for an expired digest, then a separate writer process attempts to stage a fresh upload intent for that same digest.
- The writer must receive the repository conflict indicating that the digest is reserved for garbage collection; it must not create a new staged upload while the claim is live.
- The test then releases the exact claim token and verifies that a fresh upload intent can be staged. This covers claim-first admission fencing; it complements the writer-lock-first/delete-re-authorization test in section 14.
- This is not a substitute for a full HTTP request integration test or process termination at every filesystem/SQLite boundary. Automatic/background GC remains disabled pending the complete rollout gates.
- CI verification for this commit is pending.

## 17. Completed-deletion receipt also fences metadata-only reference creation

A completed deletion receipt means the content-addressed object has been unlinked and its shard directory has been fsynced. It is not sufficient to fence only new uploads: trusted metadata save paths can also add a reference to a digest. If such a save were allowed after the receipt, the Asset Bible could point at bytes that no longer exist.

The SQLite \`save()\` transaction therefore rejects any new Bible revision whose reference set intersects a completed deletion receipt. This check is in the same \`BEGIN IMMEDIATE\` transaction as the reference-index update. A fresh \`stage_media_upload()\` intent clears the old receipt as part of its transactional admission; the normal upload path must then publish and commit the exact fenced attempt before the reference becomes reachable again.

This gives the two possible serial orders:
- metadata save wins first: the collector's final reachability check / receipt transaction sees the reference and refuses completion;
- deletion receipt wins first: a later metadata-only save sees the receipt and fails with a conflict until a fresh upload intent is staged.

Regression coverage deletes an unreferenced object through the explicit collector, then verifies that a metadata-only Asset Bible save cannot reintroduce its digest and that the failed save leaves the Bible revision and global reference index unchanged.

This remains a SQLite/local-store invariant. It does not enable automatic GC, and it does not replace deployment-level process isolation or cloud object-store conditional operations.


## 18. Expired collector claim takeover and stale-token fencing

A collector lease can expire while its process is paused or has failed. A later collector may replace the claim token for the same digest. Every destructive authorization, completion receipt, and release operation is scoped to the exact token and requires the claim to remain live. Therefore an older collector cannot authorize deletion, write a receipt, or release the replacement collector's claim after takeover.

A repository regression test forces the first claim lease into the past, obtains a replacement claim, and verifies that the old token fails all three operations while the new token can authorize and complete the receipt. This validates SQLite token fencing; the filesystem lock remains the separate serialization mechanism for cooperating local-store processes.

The test does not simulate arbitrary process suspension during kernel filesystem calls, host power loss, or a distributed object store. Those require deployment-specific failure testing before any automatic collector is enabled.

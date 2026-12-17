"""Transactional SQLite Asset Bible repository for local and single-node deployments.

The repository serializes revision checks and writes in one BEGIN IMMEDIATE
transaction. It is safe across independent processes sharing the same SQLite
database file; it is not a substitute for a managed distributed database in a
multi-region deployment.
"""
from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from .bible import AssetBible
from .repository import AssetBibleConflictError, AssetBibleNotFoundError


class SQLiteAssetBibleRepository:
    """Tenant/project-scoped Asset Bible persistence with transactional CAS."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database == ":memory:":
            raise ValueError("SQLiteAssetBibleRepository requires a file-backed database")
        Path(self.database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_bibles (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    bible_id TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK(revision >= 1),
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (tenant_id, project_id, bible_id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_bibles_tenant_project
                ON asset_bibles(tenant_id, project_id, updated_at)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_media_references (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    bible_id TEXT NOT NULL,
                    reference_id TEXT NOT NULL CHECK(length(reference_id) = 64),
                    PRIMARY KEY (tenant_id, project_id, bible_id, reference_id),
                    FOREIGN KEY (tenant_id, project_id, bible_id)
                        REFERENCES asset_bibles(tenant_id, project_id, bible_id)
                        ON DELETE CASCADE
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_media_reference_lookup
                ON asset_media_references(tenant_id, project_id, reference_id)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_media_uploads (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    bible_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    request_fingerprint TEXT NOT NULL CHECK(length(request_fingerprint) = 64),
                    asset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    reference_id TEXT NOT NULL CHECK(length(reference_id) = 64),
                    role TEXT NOT NULL,
                    view TEXT,
                    state TEXT NOT NULL CHECK(state IN ('staged', 'committed')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    committed_at TEXT,
                    lease_expires_at TEXT,
                    expired_at TEXT,
                    PRIMARY KEY (tenant_id, project_id, bible_id, idempotency_key)
                )
            """)
            upload_columns = {row["name"] for row in db.execute("PRAGMA table_info(asset_media_uploads)")}
            if "attempt_id" not in upload_columns:
                db.execute("ALTER TABLE asset_media_uploads ADD COLUMN attempt_id TEXT")
            if "fencing_generation" not in upload_columns:
                db.execute("ALTER TABLE asset_media_uploads ADD COLUMN fencing_generation INTEGER")
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_media_fencing_generations (
                    reference_id TEXT PRIMARY KEY CHECK(length(reference_id) = 64),
                    generation INTEGER NOT NULL CHECK(generation >= 0)
                )
            """)
            if "lease_expires_at" not in upload_columns:
                db.execute("ALTER TABLE asset_media_uploads ADD COLUMN lease_expires_at TEXT")
                db.execute("UPDATE asset_media_uploads SET lease_expires_at=datetime(created_at, '+1 hour') WHERE lease_expires_at IS NULL")
            if "expired_at" not in upload_columns:
                db.execute("ALTER TABLE asset_media_uploads ADD COLUMN expired_at TEXT")
            # Assign durable identities to pre-fencing rows. These legacy
            # generations are metadata only; no old in-flight process is fenced
            # until every writer path validates the attempt under storage lock.
            legacy_rows = db.execute("""
                SELECT tenant_id, project_id, bible_id, idempotency_key, reference_id
                FROM asset_media_uploads
                WHERE attempt_id IS NULL OR fencing_generation IS NULL
                ORDER BY reference_id, created_at, idempotency_key
            """).fetchall()
            for legacy in legacy_rows:
                current = db.execute("""
                    SELECT generation FROM asset_media_fencing_generations
                    WHERE reference_id=?
                """, (legacy["reference_id"],)).fetchone()
                generation = (current["generation"] if current else 0) + 1
                db.execute("""
                    INSERT INTO asset_media_fencing_generations(reference_id, generation)
                    VALUES (?, ?)
                    ON CONFLICT(reference_id) DO UPDATE SET generation=excluded.generation
                """, (legacy["reference_id"], generation))
                db.execute("""
                    UPDATE asset_media_uploads
                    SET attempt_id=?, fencing_generation=?
                    WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
                """, (secrets.token_hex(24), generation, legacy["tenant_id"],
                      legacy["project_id"], legacy["bible_id"], legacy["idempotency_key"]))
            db.execute("""
                INSERT INTO asset_media_fencing_generations(reference_id, generation)
                SELECT reference_id, MAX(fencing_generation)
                FROM asset_media_uploads
                GROUP BY reference_id
                ON CONFLICT(reference_id) DO UPDATE SET
                    generation=MAX(generation, excluded.generation)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_media_upload_gc
                ON asset_media_uploads(state, lease_expires_at, expired_at, reference_id)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_media_gc_claims (
                    reference_id TEXT PRIMARY KEY CHECK(length(reference_id) = 64),
                    claim_token TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('claimed', 'released')),
                    claimed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    lease_expires_at TEXT NOT NULL,
                    released_at TEXT
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_media_gc_claim_lease
                ON asset_media_gc_claims(state, lease_expires_at, reference_id)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_media_gc_deletions (
                    reference_id TEXT PRIMARY KEY CHECK(length(reference_id) = 64),
                    claim_token TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
                    device INTEGER NOT NULL,
                    inode INTEGER NOT NULL
                )
            """)
            # Idempotent backfill for databases created before the media
            # reachability index existed. Existing Bible payloads remain the
            # source of truth during this schema migration.
            rows = db.execute("""
                SELECT tenant_id, project_id, bible_id, payload_json
                FROM asset_bibles
            """).fetchall()
            for row in rows:
                stored_bible = AssetBible.model_validate_json(row["payload_json"])
                reference_ids = {
                    reference.reference_id
                    for asset in stored_bible.assets
                    for version in asset.versions
                    for reference in version.reference_images
                }
                for reference_id in reference_ids:
                    if re.fullmatch(r"[0-9a-f]{64}", reference_id) is None:
                        raise IOError("stored Asset Bible contains an invalid media reference ID")
                    db.execute("""
                        INSERT OR IGNORE INTO asset_media_references
                        (tenant_id, project_id, bible_id, reference_id)
                        VALUES (?, ?, ?, ?)
                    """, (row["tenant_id"], row["project_id"], row["bible_id"], reference_id))

    @staticmethod
    def _validate_scope(tenant_id: str, project_id: str, bible_id: str) -> None:
        if any(not isinstance(value, str) or not value.strip()
               for value in (tenant_id, project_id, bible_id)):
            raise ValueError("tenant_id, project_id and bible_id must be non-empty strings")

    def get(self, *, tenant_id: str, project_id: str, bible_id: str) -> AssetBible:
        self._validate_scope(tenant_id, project_id, bible_id)
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT payload_json, revision FROM asset_bibles
                WHERE tenant_id=? AND project_id=? AND bible_id=?
            """, (tenant_id, project_id, bible_id)).fetchone()
        if row is None:
            raise AssetBibleNotFoundError(bible_id)
        bible = AssetBible.model_validate_json(row["payload_json"])
        if (bible.project_id != project_id or bible.bible_id != bible_id
                or bible.revision != row["revision"]):
            raise IOError("stored Asset Bible identity or revision does not match its database key")
        return bible

    def save(
        self,
        bible: AssetBible,
        *,
        tenant_id: str,
        project_id: str,
        expected_revision: int,
        media_upload_attempt: dict[str, str | int | None] | None = None,
    ) -> AssetBible:
        self._validate_scope(tenant_id, project_id, bible.bible_id)
        if bible.project_id != project_id:
            raise ValueError("Asset Bible project_id does not match authenticated project")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        if bible.revision != expected_revision + 1:
            raise ValueError("saved Asset Bible revision must increment exactly once")

        reference_ids = {
            reference.reference_id
            for asset in bible.assets
            for version in asset.versions
            for reference in version.reference_images
        }
        if any(re.fullmatch(r"[0-9a-f]{64}", item) is None for item in reference_ids):
            raise ValueError("Asset Bible media reference IDs must be lowercase SHA-256 digests")

        payload = bible.model_dump_json()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT revision FROM asset_bibles
                WHERE tenant_id=? AND project_id=? AND bible_id=?
            """, (tenant_id, project_id, bible.bible_id)).fetchone()
            current_revision = row["revision"] if row is not None else 0
            if current_revision != expected_revision:
                db.rollback()
                raise AssetBibleConflictError(
                    f"Asset Bible revision conflict: expected {expected_revision}, found {current_revision}"
                )
            if row is None:
                db.execute("""
                    INSERT INTO asset_bibles
                    (tenant_id, project_id, bible_id, revision, payload_json)
                    VALUES (?, ?, ?, ?, ?)
                """, (tenant_id, project_id, bible.bible_id, bible.revision, payload))
            else:
                cursor = db.execute("""
                    UPDATE asset_bibles
                    SET revision=?, payload_json=?, updated_at=CURRENT_TIMESTAMP
                    WHERE tenant_id=? AND project_id=? AND bible_id=? AND revision=?
                """, (
                    bible.revision, payload, tenant_id, project_id,
                    bible.bible_id, expected_revision,
                ))
                if cursor.rowcount != 1:
                    db.rollback()
                    raise AssetBibleConflictError("Asset Bible changed during transactional save")

            if media_upload_attempt is not None:
                attempt_id = media_upload_attempt.get("attempt_id")
                fencing_generation = media_upload_attempt.get("fencing_generation")
                reference_id = media_upload_attempt.get("reference_id")
                idempotency_key = media_upload_attempt.get("idempotency_key")
                if (not isinstance(attempt_id, str) or not isinstance(idempotency_key, str)
                        or not isinstance(reference_id, str)
                        or isinstance(fencing_generation, bool) or not isinstance(fencing_generation, int)
                        or reference_id not in reference_ids):
                    db.rollback()
                    raise AssetBibleConflictError("media upload commit identity is invalid or absent from the saved Bible")
                attempt = db.execute("""
                    SELECT attempt_id, fencing_generation, reference_id, state, lease_expires_at,
                           asset_id, version_id, role, view
                    FROM asset_media_uploads
                    WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
                """, (tenant_id, project_id, bible.bible_id, idempotency_key)).fetchone()
                now = db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
                if (attempt is None or attempt["attempt_id"] != attempt_id
                        or attempt["fencing_generation"] != fencing_generation
                        or attempt["reference_id"] != reference_id
                        or attempt["state"] != "staged"
                        or attempt["lease_expires_at"] is None
                        or attempt["lease_expires_at"] <= now):
                    db.rollback()
                    raise AssetBibleConflictError("media upload attempt was superseded or expired before metadata commit")
                semantic_match = any(
                    asset.asset_id == attempt["asset_id"]
                    and version.version_id == attempt["version_id"]
                    and reference.reference_id == reference_id
                    and reference.role.value == attempt["role"]
                    and reference.view == attempt["view"]
                    for asset in bible.assets
                    for version in asset.versions
                    for reference in version.reference_images
                )
                if not semantic_match:
                    db.rollback()
                    raise AssetBibleConflictError("saved media reference does not match the exact upload attempt semantics")

            # A durable deletion receipt means the content-addressed object
            # has already been removed. A metadata-only save must not resurrect
            # a reference to those missing bytes: a fresh upload intent clears
            # the receipt before publication and reference commit.
            if reference_ids:
                placeholders = ",".join("?" for _ in reference_ids)
                deleted = db.execute(
                    f"SELECT reference_id FROM asset_media_gc_deletions "
                    f"WHERE reference_id IN ({placeholders}) LIMIT 1",
                    tuple(sorted(reference_ids)),
                ).fetchone()
                if deleted is not None:
                    db.rollback()
                    raise AssetBibleConflictError(
                        "media reference has a completed garbage-collection receipt; a fresh upload is required"
                    )

            # A live GC claim fences every metadata writer sharing this
            # SQLite repository. The claim and this check serialize under
            # BEGIN IMMEDIATE; a writer must retry after the claim is released.
            if reference_ids:
                placeholders = ",".join("?" for _ in reference_ids)
                claimed = db.execute(
                    f"SELECT reference_id FROM asset_media_gc_claims WHERE state='claimed' "
                    f"AND lease_expires_at > CURRENT_TIMESTAMP AND reference_id IN ({placeholders}) LIMIT 1",
                    tuple(sorted(reference_ids)),
                ).fetchone()
                if claimed is not None:
                    db.rollback()
                    raise AssetBibleConflictError("media reference is currently reserved for garbage collection")

            # Keep the reachability index in the same transaction as the Bible
            # revision. A failed CAS cannot publish media references.
            db.execute("""
                DELETE FROM asset_media_references
                WHERE tenant_id=? AND project_id=? AND bible_id=?
            """, (tenant_id, project_id, bible.bible_id))
            db.executemany("""
                INSERT INTO asset_media_references
                (tenant_id, project_id, bible_id, reference_id)
                VALUES (?, ?, ?, ?)
            """, [
                (tenant_id, project_id, bible.bible_id, reference_id)
                for reference_id in sorted(reference_ids)
            ])
            # Commit only the exact attempt when the HTTP upload path supplies
            # its fencing identity. Other trusted metadata saves retain the
            # legacy semantic-match behavior.
            if media_upload_attempt is not None:
                cursor = db.execute("""
                    UPDATE asset_media_uploads
                    SET state='committed', committed_at=CURRENT_TIMESTAMP
                    WHERE tenant_id=? AND project_id=? AND bible_id=?
                      AND idempotency_key=? AND attempt_id=? AND fencing_generation=?
                      AND reference_id=? AND state='staged'
                      AND lease_expires_at > CURRENT_TIMESTAMP
                """, (tenant_id, project_id, bible.bible_id,
                      media_upload_attempt["idempotency_key"],
                      media_upload_attempt["attempt_id"],
                      media_upload_attempt["fencing_generation"],
                      media_upload_attempt["reference_id"]))
                if cursor.rowcount != 1:
                    db.rollback()
                    raise AssetBibleConflictError("media upload attempt lost its fence before metadata commit")
            else:
                for asset in bible.assets:
                    for version in asset.versions:
                        for reference in version.reference_images:
                            db.execute("""
                                UPDATE asset_media_uploads
                                SET state='committed', committed_at=CURRENT_TIMESTAMP
                                WHERE tenant_id=? AND project_id=? AND bible_id=?
                                  AND asset_id=? AND version_id=? AND reference_id=?
                                  AND role=? AND view IS ?
                                  AND state='staged' AND lease_expires_at > CURRENT_TIMESTAMP
                            """, (tenant_id, project_id, bible.bible_id, asset.asset_id,
                                  version.version_id, reference.reference_id,
                                  reference.role.value, reference.view))
            db.commit()
        return bible

    @staticmethod
    def _next_fencing_generation(db: sqlite3.Connection, reference_id: str) -> int:
        row = db.execute("""
            SELECT generation FROM asset_media_fencing_generations WHERE reference_id=?
        """, (reference_id,)).fetchone()
        generation = (row["generation"] if row else 0) + 1
        db.execute("""
            INSERT INTO asset_media_fencing_generations(reference_id, generation)
            VALUES (?, ?)
            ON CONFLICT(reference_id) DO UPDATE SET generation=excluded.generation
        """, (reference_id, generation))
        return generation

    def media_upload_attempt(
        self, *, tenant_id: str, project_id: str, bible_id: str, idempotency_key: str,
    ) -> dict[str, str | int | None] | None:
        """Return the durable identity of the current upload attempt.

        Consumers must still validate this identity while holding the shared
        storage-level digest exclusion before publishing any object bytes.
        """
        self._validate_scope(tenant_id, project_id, bible_id)
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT attempt_id, fencing_generation, reference_id, state, lease_expires_at
                FROM asset_media_uploads
                WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
            """, (tenant_id, project_id, bible_id, idempotency_key)).fetchone()
        if row is None:
            return None
        return {
            "attempt_id": row["attempt_id"],
            "fencing_generation": row["fencing_generation"],
            "reference_id": row["reference_id"],
            "state": row["state"],
            "lease_expires_at": row["lease_expires_at"],
        }

    def stage_media_upload(
        self, *, tenant_id: str, project_id: str, bible_id: str,
        idempotency_key: str, request_fingerprint: str, asset_id: str,
        version_id: str, reference_id: str, role: str, view: str | None,
        lease_seconds: int = 3600,
    ) -> str:
        """Durably stage an upload intent before the media object is written.

        Returns the existing state for an identical retry; conflicting reuse of
        an idempotency key is rejected. A staged row is not a media reference.
        """
        self._validate_scope(tenant_id, project_id, bible_id)
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 60 <= lease_seconds <= 86400:
            raise ValueError("lease_seconds must be an integer between 60 and 86400")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 200:
            raise ValueError("idempotency_key must be a non-empty string up to 200 characters")
        if re.fullmatch(r"[0-9a-f]{64}", request_fingerprint or "") is None:
            raise ValueError("request_fingerprint must be a lowercase SHA-256 digest")
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if any(not isinstance(value, str) or not value.strip() for value in (asset_id, version_id, role)):
            raise ValueError("asset_id, version_id and role must be non-empty strings")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            claim = db.execute("""
                SELECT 1 FROM asset_media_gc_claims
                WHERE reference_id=? AND state='claimed' AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id,)).fetchone()
            if claim is not None:
                db.rollback()
                raise AssetBibleConflictError("media reference is currently reserved for garbage collection")
            row = db.execute("""
                SELECT request_fingerprint, state, lease_expires_at, attempt_id, fencing_generation
                FROM asset_media_uploads
                WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
            """, (tenant_id, project_id, bible_id, idempotency_key)).fetchone()
            if row is not None:
                if row["request_fingerprint"] != request_fingerprint:
                    db.rollback()
                    raise AssetBibleConflictError("idempotency key was already used for a different upload request")
                if row["state"] == "staged":
                    if row["lease_expires_at"] and row["lease_expires_at"] > db.execute(
                        "SELECT CURRENT_TIMESTAMP"
                    ).fetchone()[0]:
                        # A live retry renews the same concrete attempt.
                        db.execute("""
                            UPDATE asset_media_uploads
                            SET lease_expires_at=datetime('now', ?), expired_at=NULL
                            WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
                              AND state='staged' AND attempt_id=? AND fencing_generation=?
                        """, (f"+{lease_seconds} seconds", tenant_id, project_id, bible_id,
                              idempotency_key, row["attempt_id"], row["fencing_generation"]))
                    else:
                        # An expired attempt is never resurrected. Allocate a
                        # fresh identity and a strictly increasing digest fence.
                        db.execute("DELETE FROM asset_media_gc_deletions WHERE reference_id=?", (reference_id,))
                        generation_row = db.execute("""
                            SELECT generation FROM asset_media_fencing_generations
                            WHERE reference_id=?
                        """, (reference_id,)).fetchone()
                        generation = (generation_row["generation"] if generation_row else 0) + 1
                        db.execute("""
                            INSERT INTO asset_media_fencing_generations(reference_id, generation)
                            VALUES (?, ?)
                            ON CONFLICT(reference_id) DO UPDATE SET generation=excluded.generation
                        """, (reference_id, generation))
                        db.execute("""
                            UPDATE asset_media_uploads
                            SET attempt_id=?, fencing_generation=?,
                                lease_expires_at=datetime('now', ?), expired_at=NULL
                            WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
                              AND state='staged'
                        """, (secrets.token_hex(24), generation, f"+{lease_seconds} seconds",
                              tenant_id, project_id, bible_id, idempotency_key))
                db.commit()
                return row["state"]
            # A genuinely new upload intent may recreate a previously collected digest.
            db.execute("DELETE FROM asset_media_gc_deletions WHERE reference_id=?", (reference_id,))
            db.execute("""
                INSERT INTO asset_media_uploads
                (tenant_id, project_id, bible_id, idempotency_key, request_fingerprint,
                 asset_id, version_id, reference_id, role, view, state, lease_expires_at,
                 attempt_id, fencing_generation)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'staged', datetime('now', ?), ?, ?)
            """, (tenant_id, project_id, bible_id, idempotency_key, request_fingerprint,
                  asset_id, version_id, reference_id, role, view, f"+{lease_seconds} seconds",
                  secrets.token_hex(24), self._next_fencing_generation(db, reference_id)))
            db.commit()
        return "staged"

    def validate_media_upload_attempt(
        self, *, tenant_id: str, project_id: str, bible_id: str,
        idempotency_key: str, attempt_id: str, fencing_generation: int,
        reference_id: str,
    ) -> None:
        """Validate the exact live attempt while its digest storage lock is held."""
        self._validate_scope(tenant_id, project_id, bible_id)
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if isinstance(fencing_generation, bool) or not isinstance(fencing_generation, int) or fencing_generation < 1:
            raise ValueError("fencing_generation must be a positive integer")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT attempt_id, fencing_generation, reference_id, state, lease_expires_at
                FROM asset_media_uploads
                WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
            """, (tenant_id, project_id, bible_id, idempotency_key)).fetchone()
            claim = db.execute("""
                SELECT 1 FROM asset_media_gc_claims
                WHERE reference_id=? AND state='claimed' AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id,)).fetchone()
            valid = (
                row is not None
                and row["attempt_id"] == attempt_id
                and row["fencing_generation"] == fencing_generation
                and row["reference_id"] == reference_id
                and row["state"] == "staged"
                and row["lease_expires_at"] is not None
                and row["lease_expires_at"] > db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
                and claim is None
            )
            if not valid:
                db.rollback()
                raise AssetBibleConflictError("media upload attempt is stale, expired, or reserved for garbage collection")
            db.commit()

    def media_upload_state(
        self, *, tenant_id: str, project_id: str, bible_id: str, idempotency_key: str,
    ) -> str | None:
        self._validate_scope(tenant_id, project_id, bible_id)
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT state FROM asset_media_uploads
                WHERE tenant_id=? AND project_id=? AND bible_id=? AND idempotency_key=?
            """, (tenant_id, project_id, bible_id, idempotency_key)).fetchone()
        return row["state"] if row is not None else None

    def expire_stale_media_uploads(self) -> int:
        """Mark expired staged intents for audit; this never deletes media bytes."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("""
                UPDATE asset_media_uploads
                SET expired_at=CURRENT_TIMESTAMP
                WHERE state='staged' AND expired_at IS NULL
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= CURRENT_TIMESTAMP
            """)
            db.commit()
            return cursor.rowcount

    def is_collectible_media_candidate(self, reference_id: str, *, grace_seconds: int = 86400) -> bool:
        """Check one digest exactly without truncating a bounded candidate listing."""
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if isinstance(grace_seconds, bool) or not isinstance(grace_seconds, int) or grace_seconds < 0:
            raise ValueError("grace_seconds must be a non-negative integer")
        self.expire_stale_media_uploads()
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT 1
                FROM asset_media_uploads AS uploads
                WHERE uploads.reference_id=? AND uploads.state='staged'
                  AND uploads.expired_at IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_gc_deletions AS done
                    WHERE done.reference_id=uploads.reference_id
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_references AS refs
                    WHERE refs.reference_id=uploads.reference_id
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_uploads AS active
                    WHERE active.reference_id=uploads.reference_id
                      AND active.state='staged'
                      AND active.lease_expires_at > CURRENT_TIMESTAMP
                  )
                GROUP BY uploads.reference_id
                HAVING MAX(uploads.expired_at) <= datetime('now', ?)
            """, (reference_id, f"-{grace_seconds} seconds")).fetchone()
        return row is not None

    def list_collectible_media_candidates(self, *, grace_seconds: int = 86400, limit: int = 100) -> list[dict[str, str]]:
        """Return advisory candidates only; this method never deletes media bytes."""
        if isinstance(grace_seconds, bool) or not isinstance(grace_seconds, int) or grace_seconds < 0:
            raise ValueError("grace_seconds must be a non-negative integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer between 1 and 1000")
        self.expire_stale_media_uploads()
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT uploads.reference_id, MAX(uploads.expired_at) AS latest_expired_at
                FROM asset_media_uploads AS uploads
                WHERE uploads.state='staged' AND uploads.expired_at IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_gc_deletions AS done
                    WHERE done.reference_id=uploads.reference_id
                  )
                  AND NOT EXISTS (SELECT 1 FROM asset_media_references AS refs WHERE refs.reference_id=uploads.reference_id)
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_uploads AS active
                    WHERE active.reference_id=uploads.reference_id AND active.state='staged'
                      AND active.lease_expires_at > CURRENT_TIMESTAMP
                  )
                GROUP BY uploads.reference_id
                HAVING MAX(uploads.expired_at) <= datetime('now', ?)
                ORDER BY latest_expired_at ASC, uploads.reference_id ASC
                LIMIT ?
            """, (f"-{grace_seconds} seconds", limit)).fetchall()
        return [{"reference_id": row["reference_id"], "latest_expired_at": row["latest_expired_at"]} for row in rows]

    def claim_collectible_media_candidate(
        self, reference_id: str, *, claim_token: str,
        grace_seconds: int = 86400, lease_seconds: int = 300,
    ) -> bool:
        """Atomically reserve an eligible digest; this does not delete its object."""
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if not isinstance(claim_token, str) or not claim_token.strip() or len(claim_token) > 200:
            raise ValueError("claim_token must be a non-empty string up to 200 characters")
        if isinstance(grace_seconds, bool) or not isinstance(grace_seconds, int) or grace_seconds < 0:
            raise ValueError("grace_seconds must be a non-negative integer")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 30 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer between 30 and 3600")
        self.expire_stale_media_uploads()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            eligible = db.execute("""
                SELECT 1 FROM asset_media_uploads AS uploads
                WHERE uploads.reference_id=? AND uploads.state='staged' AND uploads.expired_at IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_gc_deletions AS done
                    WHERE done.reference_id=uploads.reference_id
                  )
                  AND NOT EXISTS (SELECT 1 FROM asset_media_references AS refs WHERE refs.reference_id=uploads.reference_id)
                  AND NOT EXISTS (
                    SELECT 1 FROM asset_media_uploads AS active
                    WHERE active.reference_id=uploads.reference_id AND active.state='staged'
                      AND active.lease_expires_at > CURRENT_TIMESTAMP
                  )
                GROUP BY uploads.reference_id
                HAVING MAX(uploads.expired_at) <= datetime('now', ?)
            """, (reference_id, f"-{grace_seconds} seconds")).fetchone()
            if eligible is None:
                db.rollback()
                return False
            existing = db.execute("""
                SELECT claim_token FROM asset_media_gc_claims
                WHERE reference_id=? AND state='claimed' AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id,)).fetchone()
            if existing is not None:
                db.rollback()
                return False
            db.execute("""
                INSERT INTO asset_media_gc_claims
                    (reference_id, claim_token, state, claimed_at, lease_expires_at, released_at)
                VALUES (?, ?, 'claimed', CURRENT_TIMESTAMP, datetime('now', ?), NULL)
                ON CONFLICT(reference_id) DO UPDATE SET
                    claim_token=excluded.claim_token, state='claimed',
                    claimed_at=CURRENT_TIMESTAMP, lease_expires_at=excluded.lease_expires_at,
                    released_at=NULL
            """, (reference_id, claim_token, f"+{lease_seconds} seconds"))
            db.commit()
        return True

    def authorize_media_gc_delete(
        self, reference_id: str, *, claim_token: str, lease_seconds: int = 300,
        grace_seconds: int = 86400,
    ) -> bool:
        """Revalidate and extend a live GC claim immediately before storage deletion.

        Caller must already hold the storage-level digest lock. This transaction
        is the final global reachability/active-upload check; it never deletes bytes.
        """
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if not isinstance(claim_token, str) or not claim_token.strip() or len(claim_token) > 200:
            raise ValueError("claim_token must be a non-empty string up to 200 characters")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 30 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer between 30 and 3600")
        if isinstance(grace_seconds, bool) or not isinstance(grace_seconds, int) or grace_seconds < 0:
            raise ValueError("grace_seconds must be a non-negative integer")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            claim = db.execute("""
                SELECT 1 FROM asset_media_gc_claims
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id, claim_token)).fetchone()
            referenced = db.execute("""
                SELECT 1 FROM asset_media_references WHERE reference_id=? LIMIT 1
            """, (reference_id,)).fetchone()
            active_upload = db.execute("""
                SELECT 1 FROM asset_media_uploads
                WHERE reference_id=? AND state='staged'
                  AND lease_expires_at > CURRENT_TIMESTAMP
                LIMIT 1
            """, (reference_id,)).fetchone()
            eligible = db.execute("""
                SELECT 1 FROM asset_media_uploads
                WHERE reference_id=? AND state='staged' AND expired_at IS NOT NULL
                GROUP BY reference_id
                HAVING MAX(expired_at) <= datetime('now', ?)
            """, (reference_id, f"-{grace_seconds} seconds")).fetchone()
            if claim is None or referenced is not None or active_upload is not None or eligible is None:
                db.rollback()
                return False
            cursor = db.execute("""
                UPDATE asset_media_gc_claims
                SET lease_expires_at=datetime('now', ?)
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (f"+{lease_seconds} seconds", reference_id, claim_token))
            if cursor.rowcount != 1:
                db.rollback()
                return False
            db.commit()
            return True

    def renew_media_gc_claim(
        self, reference_id: str, *, claim_token: str, lease_seconds: int = 300,
    ) -> bool:
        """Renew only a still-live claim owned by this token.

        An expired claim cannot be revived: once its lease expires, another
        collector may have reclaimed it and the old worker must stop.
        """
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if not isinstance(claim_token, str) or not claim_token.strip() or len(claim_token) > 200:
            raise ValueError("claim_token must be a non-empty string up to 200 characters")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 30 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer between 30 and 3600")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("""
                UPDATE asset_media_gc_claims
                SET lease_expires_at=datetime('now', ?)
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (f"+{lease_seconds} seconds", reference_id, claim_token))
            db.commit()
            return cursor.rowcount == 1

    def release_media_gc_claim(self, reference_id: str, *, claim_token: str) -> bool:
        """Release only the caller's live claim; expired claims can be reclaimed."""
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if not isinstance(claim_token, str) or not claim_token.strip():
            raise ValueError("claim_token must be a non-empty string")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("""
                UPDATE asset_media_gc_claims
                SET state='released', released_at=CURRENT_TIMESTAMP
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id, claim_token))
            db.commit()
            return cursor.rowcount == 1

    def complete_media_gc_deletion(
        self, reference_id: str, *, claim_token: str,
        size_bytes: int, device: int, inode: int,
    ) -> bool:
        """Persist an audited deletion receipt and close the exact live claim.

        The caller must hold the digest storage lock and must call this only
        after unlink plus shard-directory fsync succeeded. This method does
        not inspect or delete filesystem objects.
        """
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("reference_id must be a lowercase SHA-256 digest")
        if not isinstance(claim_token, str) or not claim_token.strip() or len(claim_token) > 200:
            raise ValueError("claim_token must be a non-empty string up to 200 characters")
        for name, value in (("size_bytes", size_bytes), ("device", device), ("inode", inode)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            claim = db.execute("""
                SELECT 1 FROM asset_media_gc_claims
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id, claim_token)).fetchone()
            referenced = db.execute(
                "SELECT 1 FROM asset_media_references WHERE reference_id=? LIMIT 1",
                (reference_id,),
            ).fetchone()
            active_upload = db.execute("""
                SELECT 1 FROM asset_media_uploads
                WHERE reference_id=? AND state='staged'
                  AND lease_expires_at > CURRENT_TIMESTAMP LIMIT 1
            """, (reference_id,)).fetchone()
            if claim is None or referenced is not None or active_upload is not None:
                db.rollback()
                return False
            db.execute("""
                INSERT INTO asset_media_gc_deletions
                    (reference_id, claim_token, size_bytes, device, inode)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(reference_id) DO UPDATE SET
                    claim_token=excluded.claim_token, deleted_at=CURRENT_TIMESTAMP,
                    size_bytes=excluded.size_bytes, device=excluded.device, inode=excluded.inode
            """, (reference_id, claim_token, size_bytes, device, inode))
            cursor = db.execute("""
                UPDATE asset_media_gc_claims
                SET state='released', released_at=CURRENT_TIMESTAMP
                WHERE reference_id=? AND claim_token=? AND state='claimed'
                  AND lease_expires_at > CURRENT_TIMESTAMP
            """, (reference_id, claim_token))
            if cursor.rowcount != 1:
                db.rollback()
                return False
            db.commit()
            return True

    def is_media_referenced(
        self, reference_id: str, *, tenant_id: str, project_id: str,
    ) -> bool:
        self._validate_scope(tenant_id, project_id, "media-reference-query")
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("media reference ID must be a lowercase SHA-256 digest")
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT 1 FROM asset_media_references
                WHERE tenant_id=? AND project_id=? AND reference_id=?
                LIMIT 1
            """, (tenant_id, project_id, reference_id)).fetchone()
        return row is not None

    def referenced_media_ids(self, *, tenant_id: str, project_id: str) -> frozenset[str]:
        self._validate_scope(tenant_id, project_id, "media-reference-query")
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT DISTINCT reference_id FROM asset_media_references
                WHERE tenant_id=? AND project_id=?
            """, (tenant_id, project_id)).fetchall()
        return frozenset(row["reference_id"] for row in rows)


    def is_media_referenced_anywhere(self, reference_id: str) -> bool:
        """Return global reachability for a shared content-addressed media object.

        Garbage collection must use this method rather than a tenant-scoped
        query because identical digest paths may be shared across tenants.
        """
        if re.fullmatch(r"[0-9a-f]{64}", reference_id or "") is None:
            raise ValueError("media reference ID must be a lowercase SHA-256 digest")
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT 1 FROM asset_media_references
                WHERE reference_id=?
                LIMIT 1
            """, (reference_id,)).fetchone()
        return row is not None

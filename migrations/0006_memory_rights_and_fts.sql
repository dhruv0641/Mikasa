-- 0006_memory_rights_and_fts.sql
-- Additive M6 memory lifecycle, SEC-02 rights enforcement, Gujarati-safe FTS5,
-- revocation audit ledger, and fail-closed offline restore tombstone gate.
-- Preserves kit tables (source, memory, tombstone, learning) and 0001..0005.

ALTER TABLE source ADD COLUMN revoked_ms INTEGER;
ALTER TABLE source ADD COLUMN scope TEXT NOT NULL DEFAULT 'private' CHECK(scope IN ('private', 'public', 'device_only'));
ALTER TABLE source ADD COLUMN purpose TEXT NOT NULL DEFAULT 'memory';
ALTER TABLE source ADD COLUMN updated_ms INTEGER;

CREATE TABLE memory_meta (
    memory_id TEXT PRIMARY KEY NOT NULL REFERENCES memory(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('short_term', 'long_term', 'semantic', 'episodic', 'preference', 'procedural')),
    scope TEXT NOT NULL CHECK(scope IN ('private', 'public', 'device_only')),
    predicate TEXT NOT NULL,
    normalized_value TEXT NOT NULL,
    display_text TEXT NOT NULL,
    aliases_text TEXT NOT NULL DEFAULT '',
    confidence TEXT NOT NULL CHECK(confidence IN ('confirmed', 'corroborated', 'tentative', 'disputed')),
    preference_origin TEXT CHECK(preference_origin IS NULL OR preference_origin IN ('explicit', 'inferred')),
    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1),
    valid_from_ms INTEGER NOT NULL,
    valid_to_ms INTEGER CHECK(valid_to_ms IS NULL OR valid_to_ms > valid_from_ms),
    observed_ms INTEGER NOT NULL,
    created_ms INTEGER NOT NULL,
    updated_ms INTEGER NOT NULL,
    revoked_ms INTEGER
);

CREATE INDEX memory_source_status_expiry ON memory(source_id, status, expires_ms);
CREATE INDEX memory_subject_status ON memory(subject_ref, status);
CREATE INDEX memory_meta_scope_kind ON memory_meta(scope, kind, revoked_ms);
CREATE INDEX memory_meta_lookup ON memory_meta(scope, predicate, normalized_value);

CREATE TABLE tombstone_entry (
    tombstone_id TEXT PRIMARY KEY NOT NULL REFERENCES tombstone(id),
    entity_kind TEXT NOT NULL CHECK(entity_kind IN ('source', 'memory')),
    target_id TEXT NOT NULL,
    source_id TEXT,
    revision INTEGER NOT NULL CHECK(revision >= 1),
    reason_code TEXT NOT NULL,
    at_ms INTEGER NOT NULL,
    UNIQUE(entity_kind, target_id, revision)
);

CREATE INDEX tombstone_entry_target ON tombstone_entry(entity_kind, target_id);
CREATE INDEX tombstone_entry_revision ON tombstone_entry(revision);

CREATE TABLE memory_restore_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    state TEXT NOT NULL CHECK(state IN ('ready', 'quarantined')),
    last_replay_revision INTEGER NOT NULL DEFAULT 0 CHECK(last_replay_revision >= 0),
    replayed_ms INTEGER
);

INSERT INTO memory_restore_state(id, state, last_replay_revision, replayed_ms)
VALUES (1, 'ready', 0, NULL);

CREATE TABLE memory_revocation_log (
    id TEXT PRIMARY KEY NOT NULL,
    target_kind TEXT NOT NULL CHECK(target_kind IN ('source', 'memory')),
    target_id TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    memories_withdrawn INTEGER NOT NULL CHECK(memories_withdrawn >= 0),
    fts_deleted INTEGER NOT NULL CHECK(fts_deleted >= 0),
    learning_deleted INTEGER NOT NULL CHECK(learning_deleted >= 0),
    tombstones_written INTEGER NOT NULL CHECK(tombstones_written >= 0),
    offline_replicas_pending INTEGER NOT NULL DEFAULT 0 CHECK(offline_replicas_pending >= 0),
    adapter_quarantine_required INTEGER NOT NULL DEFAULT 0 CHECK(adapter_quarantine_required IN (0, 1)),
    at_ms INTEGER NOT NULL
);

-- Standalone FTS5 table (SQLite forbids triggers on virtual tables, so all
-- write guards live on memory_meta and sync triggers mirror rows here).
-- categories 'L* N* M*' keeps Gujarati/Devanagari vowel marks attached to words.
CREATE VIRTUAL TABLE memory_fts USING fts5(
    memory_id UNINDEXED,
    subject_ref,
    display_text,
    aliases_text,
    tokenize="unicode61 remove_diacritics 0 categories 'L* N* M*'"
);

CREATE TRIGGER memory_deny_insert_rights
BEFORE INSERT ON memory
WHEN NOT EXISTS (
    SELECT 1 FROM source AS s
    WHERE s.id = NEW.source_id
      AND s.allow_store = 1
      AND s.revoked_ms IS NULL
)
  OR EXISTS (
    SELECT 1 FROM tombstone_entry AS te
    WHERE (te.entity_kind = 'memory' AND te.target_id = NEW.id)
       OR (te.entity_kind = 'source' AND te.target_id = NEW.source_id)
)
  OR (NEW.supersedes IS NOT NULL AND NEW.supersedes = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'memory insert denied by rights or tombstone');
END;

CREATE TRIGGER memory_deny_update_rights
BEFORE UPDATE OF source_id, status, kind, subject_ref, fact_ref, supersedes, expires_ms ON memory
WHEN (NEW.supersedes IS NOT NULL AND NEW.supersedes = NEW.id)
  OR (
    NEW.source_id <> OLD.source_id
    AND (
        OLD.status IN ('withdrawn', 'expired')
        OR EXISTS (
            SELECT 1 FROM memory_meta AS mm
            WHERE mm.memory_id = OLD.id AND mm.revoked_ms IS NOT NULL
        )
        OR EXISTS (
            SELECT 1 FROM tombstone_entry AS te
            WHERE te.entity_kind = 'memory' AND te.target_id = OLD.id
        )
        OR NOT EXISTS (
            SELECT 1 FROM source AS s
            WHERE s.id = NEW.source_id
              AND s.allow_store = 1
              AND s.revoked_ms IS NULL
        )
        OR EXISTS (
            SELECT 1 FROM tombstone_entry AS te
            WHERE te.entity_kind = 'source' AND te.target_id = NEW.source_id
        )
    )
)
  OR (
    NEW.status IN ('candidate', 'active', 'disputed')
    AND (
        OLD.status IN ('withdrawn', 'expired')
        OR EXISTS (
            SELECT 1 FROM memory_meta AS mm
            WHERE mm.memory_id = OLD.id AND mm.revoked_ms IS NOT NULL
        )
        OR EXISTS (
            SELECT 1 FROM tombstone_entry AS te
            WHERE (te.entity_kind = 'memory' AND te.target_id = OLD.id)
               OR (te.entity_kind = 'source' AND te.target_id = NEW.source_id)
        )
        OR NOT EXISTS (
            SELECT 1 FROM source AS s
            WHERE s.id = NEW.source_id
              AND s.allow_store = 1
              AND s.revoked_ms IS NULL
        )
    )
)
  OR (
    (NEW.kind IS NOT OLD.kind OR NEW.subject_ref IS NOT OLD.subject_ref
     OR NEW.fact_ref IS NOT OLD.fact_ref OR NEW.supersedes IS NOT OLD.supersedes
     OR NEW.expires_ms IS NOT OLD.expires_ms)
    AND (
        OLD.status IN ('withdrawn', 'expired')
        OR EXISTS (
            SELECT 1 FROM memory_meta AS mm
            WHERE mm.memory_id = OLD.id AND mm.revoked_ms IS NOT NULL
        )
        OR EXISTS (
            SELECT 1 FROM tombstone_entry AS te
            WHERE te.entity_kind = 'memory' AND te.target_id = OLD.id
        )
    )
)
BEGIN
    SELECT RAISE(ABORT, 'memory update denied by rights or tombstone');
END;

CREATE TRIGGER memory_status_withdraw_clears_fts
AFTER UPDATE OF status ON memory
WHEN NEW.status IN ('withdrawn', 'expired')
BEGIN
    DELETE FROM memory_fts WHERE memory_id = NEW.id;
END;

CREATE TRIGGER memory_delete_clears_fts
AFTER DELETE ON memory
BEGIN
    DELETE FROM memory_fts WHERE memory_id = OLD.id;
END;

CREATE TRIGGER memory_meta_deny_invalid_insert
BEFORE INSERT ON memory_meta
WHEN NOT EXISTS (
    SELECT 1
    FROM memory AS m
    JOIN source AS s ON s.id = m.source_id
    WHERE m.id = NEW.memory_id
      AND m.status IN ('candidate', 'active', 'disputed')
      AND s.allow_store = 1
      AND s.revoked_ms IS NULL
)
  OR NEW.revoked_ms IS NOT NULL
  OR EXISTS (
    SELECT 1 FROM tombstone_entry AS te
    WHERE (te.entity_kind = 'memory' AND te.target_id = NEW.memory_id)
       OR (te.entity_kind = 'source' AND te.target_id = (SELECT source_id FROM memory WHERE id = NEW.memory_id))
)
BEGIN
    SELECT RAISE(ABORT, 'memory_meta insert denied by rights or tombstone');
END;

CREATE TRIGGER memory_meta_fts_after_insert
AFTER INSERT ON memory_meta
BEGIN
    DELETE FROM memory_fts WHERE memory_id = NEW.memory_id;
    INSERT INTO memory_fts(memory_id, subject_ref, display_text, aliases_text)
    SELECT m.id, m.subject_ref, NEW.display_text, NEW.aliases_text
    FROM memory AS m
    JOIN source AS s ON s.id = m.source_id
    WHERE m.id = NEW.memory_id
      AND m.status IN ('candidate', 'active', 'disputed')
      AND NEW.revoked_ms IS NULL
      AND s.allow_store = 1
      AND s.revoked_ms IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM tombstone_entry AS te
          WHERE (te.entity_kind = 'memory' AND te.target_id = m.id)
             OR (te.entity_kind = 'source' AND te.target_id = m.source_id)
      );
END;

CREATE TRIGGER memory_meta_id_immutable
BEFORE UPDATE OF memory_id ON memory_meta
BEGIN
    SELECT RAISE(ABORT, 'memory_meta.memory_id is immutable');
END;

CREATE TRIGGER memory_meta_revoke_immutable
BEFORE UPDATE OF revoked_ms ON memory_meta
WHEN OLD.revoked_ms IS NOT NULL AND NEW.revoked_ms IS NOT OLD.revoked_ms
BEGIN
    SELECT RAISE(ABORT, 'memory revocation is permanent');
END;

CREATE TRIGGER memory_meta_timestamps_immutable_when_revoked
BEFORE UPDATE OF observed_ms, created_ms, updated_ms ON memory_meta
WHEN OLD.revoked_ms IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'revoked memory_meta timestamps are immutable');
END;

CREATE TRIGGER memory_meta_deny_invalid_update
BEFORE UPDATE OF kind, scope, predicate, normalized_value, display_text, aliases_text,
                 confidence, preference_origin, version, valid_from_ms, valid_to_ms ON memory_meta
WHEN NEW.revoked_ms IS NOT NULL
  OR OLD.revoked_ms IS NOT NULL
  OR EXISTS (
      SELECT 1 FROM tombstone_entry AS te
      WHERE (te.entity_kind = 'memory' AND te.target_id = OLD.memory_id)
         OR (te.entity_kind = 'source' AND te.target_id = (SELECT source_id FROM memory WHERE id = OLD.memory_id))
  )
  OR NOT EXISTS (
      SELECT 1
      FROM memory AS m
      JOIN source AS s ON s.id = m.source_id
      WHERE m.id = OLD.memory_id
        AND m.status IN ('candidate', 'active', 'disputed')
        AND s.allow_store = 1
        AND s.revoked_ms IS NULL
  )
BEGIN
    SELECT RAISE(ABORT, 'memory_meta update denied by rights or tombstone');
END;

CREATE TRIGGER memory_meta_fts_after_update
AFTER UPDATE OF display_text, aliases_text, revoked_ms ON memory_meta
BEGIN
    DELETE FROM memory_fts WHERE memory_id = NEW.memory_id;
    INSERT INTO memory_fts(memory_id, subject_ref, display_text, aliases_text)
    SELECT m.id, m.subject_ref, NEW.display_text, NEW.aliases_text
    FROM memory AS m
    JOIN source AS s ON s.id = m.source_id
    WHERE m.id = NEW.memory_id
      AND m.status IN ('candidate', 'active', 'disputed')
      AND NEW.revoked_ms IS NULL
      AND s.allow_store = 1
      AND s.revoked_ms IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM tombstone_entry AS te
          WHERE (te.entity_kind = 'memory' AND te.target_id = m.id)
             OR (te.entity_kind = 'source' AND te.target_id = m.source_id)
      );
END;

CREATE TRIGGER memory_meta_fts_after_delete
AFTER DELETE ON memory_meta
BEGIN
    DELETE FROM memory_fts WHERE memory_id = OLD.memory_id;
END;

CREATE TRIGGER source_revoke_immutable
BEFORE UPDATE OF revoked_ms ON source
WHEN OLD.revoked_ms IS NOT NULL AND NEW.revoked_ms IS NOT OLD.revoked_ms
BEGIN
    SELECT RAISE(ABORT, 'source revocation is permanent');
END;

CREATE TRIGGER source_deny_restore_allow_store
BEFORE UPDATE OF allow_store ON source
WHEN OLD.revoked_ms IS NOT NULL AND NEW.allow_store = 1
BEGIN
    SELECT RAISE(ABORT, 'revoked source cannot re-enable allow_store');
END;

CREATE TRIGGER source_revoke_cascade_withdraw
AFTER UPDATE OF allow_store, revoked_ms ON source
WHEN NEW.allow_store = 0 OR NEW.revoked_ms IS NOT NULL
BEGIN
    DELETE FROM memory_fts
    WHERE memory_id IN (SELECT id FROM memory WHERE source_id = NEW.id);
    UPDATE memory_meta
    SET revoked_ms = COALESCE(revoked_ms, NEW.revoked_ms, NEW.updated_ms, 0)
    WHERE memory_id IN (SELECT id FROM memory WHERE source_id = NEW.id)
      AND revoked_ms IS NULL;
    UPDATE memory
    SET status = 'withdrawn'
    WHERE source_id = NEW.id
      AND status IN ('candidate', 'active', 'disputed');
END;

CREATE TRIGGER source_no_silent_delete
BEFORE DELETE ON source
WHEN EXISTS (SELECT 1 FROM memory WHERE source_id = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'cannot delete source with existing memories without revocation');
END;

CREATE TRIGGER tombstone_no_update
BEFORE UPDATE ON tombstone
BEGIN
    SELECT RAISE(ABORT, 'tombstone records are immutable');
END;

CREATE TRIGGER tombstone_no_delete
BEFORE DELETE ON tombstone
BEGIN
    SELECT RAISE(ABORT, 'tombstone records are immutable');
END;

CREATE TRIGGER tombstone_entry_no_update
BEFORE UPDATE ON tombstone_entry
BEGIN
    SELECT RAISE(ABORT, 'tombstone_entry records are immutable');
END;

CREATE TRIGGER tombstone_entry_no_delete
BEFORE DELETE ON tombstone_entry
BEGIN
    SELECT RAISE(ABORT, 'tombstone_entry records are immutable');
END;

CREATE TRIGGER tombstone_entry_after_insert_memory
AFTER INSERT ON tombstone_entry
WHEN NEW.entity_kind = 'memory'
BEGIN
    DELETE FROM memory_fts WHERE memory_id = NEW.target_id;
    UPDATE memory_meta
    SET revoked_ms = COALESCE(revoked_ms, NEW.at_ms)
    WHERE memory_id = NEW.target_id
      AND revoked_ms IS NULL;
    UPDATE memory
    SET status = 'withdrawn'
    WHERE id = NEW.target_id
      AND status IN ('candidate', 'active', 'disputed');
END;

CREATE TRIGGER tombstone_entry_after_insert_source
AFTER INSERT ON tombstone_entry
WHEN NEW.entity_kind = 'source'
BEGIN
    UPDATE source
    SET allow_store = 0,
        revoked_ms = COALESCE(revoked_ms, NEW.at_ms),
        updated_ms = COALESCE(updated_ms, NEW.at_ms)
    WHERE id = NEW.target_id
      AND (allow_store <> 0 OR revoked_ms IS NULL);
END;

CREATE TRIGGER memory_revocation_log_no_update
BEFORE UPDATE ON memory_revocation_log
BEGIN
    SELECT RAISE(ABORT, 'memory_revocation_log is immutable');
END;

CREATE TRIGGER memory_revocation_log_no_delete
BEFORE DELETE ON memory_revocation_log
BEGIN
    SELECT RAISE(ABORT, 'memory_revocation_log is immutable');
END;

CREATE TRIGGER approval_immutable_fields
BEFORE UPDATE OF id, task, digest, version, expires_ms ON approval
BEGIN
    SELECT RAISE(ABORT, 'approval immutable');
END;

CREATE TRIGGER approval_used_once
BEFORE UPDATE OF used_ms ON approval
WHEN OLD.used_ms IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'approval already used');
END;

CREATE TRIGGER approval_no_delete
BEFORE DELETE ON approval
BEGIN
    SELECT RAISE(ABORT, 'approval immutable');
END;

CREATE TRIGGER approval_decision_integrity_guard
BEFORE INSERT ON approval_decision
WHEN NOT EXISTS (
    SELECT 1
    FROM approval AS a
    JOIN task AS t ON t.id = a.task
    WHERE a.id = NEW.approval_id
      AND t.device = NEW.device
      AND a.digest = NEW.digest
      AND a.used_ms IS NULL
      AND NEW.decided_ms < a.expires_ms
)
BEGIN
    SELECT RAISE(ABORT, 'approval decision integrity check failed');
END;

CREATE TRIGGER control_state_monotonic_guard
BEFORE UPDATE OF policy_version, next_event_cursor ON control_state
WHEN NEW.policy_version < OLD.policy_version
  OR NEW.next_event_cursor < OLD.next_event_cursor
BEGIN
    SELECT RAISE(ABORT, 'control_state counters must be monotonic');
END;

CREATE TABLE control_state_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL CHECK(action IN ('stop', 'resume')),
    actor TEXT NOT NULL,
    reason TEXT NOT NULL,
    at_ms INTEGER NOT NULL
);

CREATE TRIGGER control_state_audit_no_update
BEFORE UPDATE ON control_state_audit
BEGIN
    SELECT RAISE(ABORT, 'control_state_audit is immutable');
END;

CREATE TRIGGER control_state_audit_no_delete
BEFORE DELETE ON control_state_audit
BEGIN
    SELECT RAISE(ABORT, 'control_state_audit is immutable');
END;

CREATE TRIGGER task_approved_requires_decision
BEFORE UPDATE OF state ON task
WHEN NEW.state = 'approved'
 AND OLD.state <> 'approved'
 AND NOT EXISTS (
     SELECT 1
     FROM approval AS a
     JOIN approval_decision AS d ON d.approval_id = a.id
     WHERE a.task = OLD.id
       AND d.decision = 'approve'
       AND d.digest = OLD.request_digest
 )
BEGIN
    SELECT RAISE(ABORT, 'approved task requires matching approval decision');
END;

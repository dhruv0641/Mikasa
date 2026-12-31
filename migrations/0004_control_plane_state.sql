CREATE TABLE control_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    stopped INTEGER NOT NULL DEFAULT 0 CHECK(stopped IN (0, 1)),
    stopped_ms INTEGER,
    stop_reason TEXT,
    policy_version INTEGER NOT NULL DEFAULT 1 CHECK(policy_version >= 1),
    next_event_cursor INTEGER NOT NULL DEFAULT 1 CHECK(next_event_cursor >= 1)
);

INSERT INTO control_state(id, stopped, stopped_ms, stop_reason, policy_version, next_event_cursor)
VALUES (1, 0, NULL, NULL, 1, 1);

CREATE TABLE task_request (
    task_id TEXT PRIMARY KEY NOT NULL REFERENCES task(id),
    target TEXT NOT NULL,
    args_ref TEXT NOT NULL,
    policy_version INTEGER NOT NULL CHECK(policy_version >= 1),
    plan_digest TEXT NOT NULL,
    lease_owner TEXT,
    updated_ms INTEGER NOT NULL
);

CREATE TRIGGER task_request_immutable_fields
BEFORE UPDATE OF task_id, target, args_ref, policy_version, plan_digest ON task_request
BEGIN
    SELECT RAISE(ABORT, 'task_request identity and digest fields are immutable');
END;

CREATE TRIGGER task_request_no_delete
BEFORE DELETE ON task_request
BEGIN
    SELECT RAISE(ABORT, 'task_request records cannot be deleted');
END;

CREATE TABLE event_log (
    cursor INTEGER PRIMARY KEY NOT NULL CHECK(cursor >= 1),
    event_id TEXT NOT NULL UNIQUE REFERENCES event(id),
    origin TEXT NOT NULL,
    policy_version INTEGER NOT NULL CHECK(policy_version >= 1)
);

CREATE TRIGGER event_no_update
BEFORE UPDATE ON event
BEGIN
    SELECT RAISE(ABORT, 'event records are immutable');
END;

CREATE TRIGGER event_no_delete
BEFORE DELETE ON event
BEGIN
    SELECT RAISE(ABORT, 'event records cannot be deleted');
END;

CREATE TRIGGER event_log_no_update
BEFORE UPDATE ON event_log
BEGIN
    SELECT RAISE(ABORT, 'event_log records are immutable');
END;

CREATE TRIGGER event_log_no_delete
BEFORE DELETE ON event_log
BEGIN
    SELECT RAISE(ABORT, 'event_log records cannot be deleted');
END;

CREATE TABLE approval_decision (
    approval_id TEXT PRIMARY KEY NOT NULL REFERENCES approval(id),
    device TEXT NOT NULL REFERENCES device(id),
    decision TEXT NOT NULL CHECK(decision IN ('approve', 'deny')),
    digest TEXT NOT NULL,
    assertion_ref TEXT NOT NULL UNIQUE,
    decided_ms INTEGER NOT NULL
);

CREATE TRIGGER approval_decision_no_update
BEFORE UPDATE ON approval_decision
BEGIN
    SELECT RAISE(ABORT, 'approval_decision records are immutable');
END;

CREATE TRIGGER approval_decision_no_delete
BEFORE DELETE ON approval_decision
BEGIN
    SELECT RAISE(ABORT, 'approval_decision records cannot be deleted');
END;

CREATE INDEX task_lease_expiry ON task(state, lease_ms);

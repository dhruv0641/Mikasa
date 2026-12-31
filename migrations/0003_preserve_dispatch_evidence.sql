CREATE TRIGGER task_state_transition_guard
BEFORE UPDATE OF state ON task
WHEN NOT (
    OLD.state = NEW.state
    OR (OLD.state = 'ready' AND NEW.state IN ('leased', 'waiting', 'approved', 'dispatched', 'failed', 'cancelled', 'expired'))
    OR (OLD.state = 'leased' AND NEW.state IN ('ready', 'waiting', 'approved', 'dispatched', 'unknown', 'failed', 'cancelled', 'expired'))
    OR (OLD.state = 'waiting' AND NEW.state IN ('ready', 'leased', 'approved', 'dispatched', 'unknown', 'failed', 'cancelled', 'expired'))
    OR (OLD.state = 'approved' AND NEW.state IN ('leased', 'waiting', 'dispatched', 'unknown', 'failed', 'cancelled', 'expired'))
    OR (OLD.state = 'dispatched' AND NEW.state IN ('unknown', 'verified', 'failed'))
    OR (OLD.state = 'unknown' AND NEW.state IN ('verified', 'failed'))
)
 OR (
    NEW.state IN ('ready', 'leased', 'waiting', 'approved', 'cancelled', 'expired')
    AND EXISTS (
        SELECT 1 FROM effect
        WHERE task = OLD.id AND state IN ('dispatched', 'unknown', 'verified')
    )
)
BEGIN
    SELECT RAISE(ABORT, 'invalid or regressive task state transition');
END;

CREATE TRIGGER effect_insert_state_guard
BEFORE INSERT ON effect
WHEN NOT (
    (NEW.state = 'prepared' AND EXISTS (
        SELECT 1 FROM task WHERE id = NEW.task
          AND state IN ('ready', 'leased', 'waiting', 'approved')
    ))
    OR (NEW.state = 'dispatched' AND EXISTS (
        SELECT 1 FROM task WHERE id = NEW.task AND state = 'dispatched'
    ))
    OR (NEW.state = 'unknown' AND EXISTS (
        SELECT 1 FROM task WHERE id = NEW.task AND state = 'unknown'
    ))
    OR (NEW.state = 'verified' AND EXISTS (
        SELECT 1 FROM task WHERE id = NEW.task AND state = 'verified'
    ))
    OR (NEW.state = 'failed' AND EXISTS (
        SELECT 1 FROM task WHERE id = NEW.task AND state = 'failed'
    ))
)
BEGIN
    SELECT RAISE(ABORT, 'effect state must match its task state');
END;

CREATE TRIGGER effect_state_transition_guard
BEFORE UPDATE OF state ON effect
WHEN NOT (
    OLD.state = NEW.state
    OR (OLD.state = 'prepared' AND NEW.state IN ('dispatched', 'unknown', 'failed'))
    OR (OLD.state = 'dispatched' AND NEW.state IN ('unknown', 'verified', 'failed'))
    OR (OLD.state = 'unknown' AND NEW.state IN ('verified', 'failed'))
)
 OR NOT EXISTS (
    SELECT 1 FROM task
    WHERE id = OLD.task
      AND (
          (NEW.state = 'prepared' AND state IN ('ready', 'leased', 'waiting', 'approved'))
          OR (NEW.state = 'dispatched' AND state = 'dispatched')
          OR (NEW.state = 'unknown' AND state = 'unknown')
          OR (NEW.state = 'verified' AND state = 'verified')
          OR (NEW.state = 'failed' AND state = 'failed')
      )
)
BEGIN
    SELECT RAISE(ABORT, 'invalid or regressive effect state transition');
END;

CREATE TRIGGER effect_identity_immutable
BEFORE UPDATE OF id, task, step, target_digest ON effect
BEGIN
    SELECT RAISE(ABORT, 'effect identity and target are immutable');
END;

CREATE TRIGGER effect_evidence_immutable
BEFORE DELETE ON effect
BEGIN
    SELECT RAISE(ABORT, 'effect evidence cannot be deleted');
END;

CREATE TRIGGER reservation_identity_immutable
BEFORE UPDATE OF id, month, task, amount ON reservation
BEGIN
    SELECT RAISE(ABORT, 'reservation identity and amount are immutable');
END;

CREATE TRIGGER reservation_evidence_immutable
BEFORE DELETE ON reservation
BEGIN
    SELECT RAISE(ABORT, 'reservation evidence cannot be deleted');
END;

CREATE TRIGGER task_evidence_delete_guard
BEFORE DELETE ON task
WHEN EXISTS (SELECT 1 FROM reservation WHERE task = OLD.id)
  OR EXISTS (SELECT 1 FROM effect WHERE task = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'task with budget or effect evidence cannot be deleted');
END;

UPDATE task SET state = state;
UPDATE effect SET state = state;

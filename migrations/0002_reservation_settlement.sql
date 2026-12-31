CREATE TABLE reservation_settlement (
    reservation_id TEXT PRIMARY KEY NOT NULL REFERENCES reservation(id),
    actual_paise INTEGER NOT NULL CHECK(actual_paise >= 0)
);

CREATE TRIGGER reservation_must_start_held
BEFORE INSERT ON reservation
WHEN NEW.state != 'held'
  OR typeof(NEW.amount) != 'integer'
  OR NOT EXISTS (
      SELECT 1 FROM budget
      WHERE month = NEW.month
        AND cap BETWEEN 0 AND 50000
        AND spent + reserved + NEW.amount <= cap
  )
  OR NOT EXISTS (
      SELECT 1 FROM task
      WHERE id = NEW.task
        AND state IN ('ready', 'leased', 'waiting', 'approved')
  )
BEGIN
    SELECT RAISE(ABORT, 'reservation must be held, known, pre-dispatch and within budget');
END;

CREATE TRIGGER reservation_state_transition_guard
BEFORE UPDATE OF state ON reservation
WHEN typeof(NEW.amount) != 'integer'
  OR NEW.amount < 0
  OR NOT (
      OLD.state = NEW.state
      OR (OLD.state = 'held' AND NEW.state IN ('unknown', 'released', 'settled'))
      OR (OLD.state = 'unknown' AND NEW.state = 'settled')
  )
BEGIN
    SELECT RAISE(ABORT, 'invalid reservation state transition');
END;

CREATE TRIGGER reservation_release_guard
BEFORE UPDATE OF state ON reservation
WHEN NEW.state = 'released'
 AND NOT EXISTS (
    SELECT 1 FROM task
    WHERE id = OLD.task
      AND state IN ('ready', 'leased', 'waiting', 'approved', 'cancelled', 'expired')
      AND NOT EXISTS (
          SELECT 1 FROM effect
          WHERE task = OLD.task
            AND state IN ('dispatched', 'unknown', 'verified')
      )
)
BEGIN
    SELECT RAISE(ABORT, 'release requires proof that no effect was dispatched');
END;

CREATE TRIGGER reservation_settlement_guard
BEFORE INSERT ON reservation_settlement
WHEN NOT EXISTS (
    SELECT 1 FROM reservation
    WHERE id = NEW.reservation_id
      AND state IN ('held', 'unknown')
      AND typeof(NEW.actual_paise) = 'integer'
      AND NEW.actual_paise <= amount
)
BEGIN
    SELECT RAISE(ABORT, 'settlement must match an open reservation and stay within its amount');
END;

CREATE TRIGGER reservation_settlement_immutable_update
BEFORE UPDATE ON reservation_settlement
BEGIN
    SELECT RAISE(ABORT, 'settlement records are immutable');
END;

CREATE TRIGGER reservation_settlement_immutable_delete
BEFORE DELETE ON reservation_settlement
BEGIN
    SELECT RAISE(ABORT, 'settlement records are immutable');
END;

CREATE TRIGGER settled_reservation_requires_record
BEFORE UPDATE OF state ON reservation
WHEN NEW.state = 'settled'
 AND NOT EXISTS (
    SELECT 1 FROM reservation_settlement
    WHERE reservation_id = OLD.id
)
BEGIN
    SELECT RAISE(ABORT, 'settled reservation requires a settlement record');
END;

CREATE TRIGGER reservation_insert_accounting
AFTER INSERT ON reservation
BEGIN
    UPDATE budget
    SET reserved = reserved + NEW.amount
    WHERE month = NEW.month;
END;

CREATE TRIGGER reservation_release_accounting
AFTER UPDATE OF state ON reservation
WHEN OLD.state = 'held' AND NEW.state = 'released'
BEGIN
    UPDATE budget
    SET reserved = reserved - OLD.amount
    WHERE month = OLD.month;
END;

CREATE TRIGGER reservation_settlement_accounting
AFTER UPDATE OF state ON reservation
WHEN OLD.state IN ('held', 'unknown') AND NEW.state = 'settled'
BEGIN
    UPDATE budget
    SET reserved = reserved - OLD.amount,
        spent = spent + (
            SELECT actual_paise
            FROM reservation_settlement
            WHERE reservation_id = OLD.id
        )
    WHERE month = OLD.month;
END;

CREATE TRIGGER reservation_settlement_marks_settled
AFTER INSERT ON reservation_settlement
BEGIN
    UPDATE reservation
    SET state = 'settled'
    WHERE id = NEW.reservation_id AND state IN ('held', 'unknown');
END;

UPDATE reservation SET state = state;

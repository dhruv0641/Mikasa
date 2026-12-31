CREATE TRIGGER budget_cap_insert_guard
BEFORE INSERT ON budget
WHEN NEW.cap < 0 OR NEW.cap > 50000
BEGIN
    SELECT RAISE(ABORT, 'monthly budget cap must be between 0 and 50000 paise');
END;

CREATE TRIGGER budget_cap_update_guard
BEFORE UPDATE OF cap ON budget
WHEN NEW.cap < 0 OR NEW.cap > 50000
BEGIN
    SELECT RAISE(ABORT, 'monthly budget cap must be between 0 and 50000 paise');
END;

UPDATE budget SET cap = cap;

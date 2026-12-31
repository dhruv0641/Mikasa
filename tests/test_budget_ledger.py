from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from brain.budget import (
    BudgetExceededError,
    InvalidAmountError,
    ReservationConflictError,
    ReservationStateError,
    UnknownCostError,
    mark_unknown,
    release,
    reserve,
    settle,
)
from brain.storage import apply_migrations


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS = ROOT / "migrations"
MONTH = "2099-01"


def new_database(cap=0):
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    apply_migrations(db, MIGRATIONS)
    db.execute(
        "INSERT INTO device(id, key_ref, policy_version) VALUES ('device-1', 'key-1', 1)"
    )
    db.execute("INSERT INTO budget(month, cap) VALUES (?, ?)", (MONTH, cap))
    for task_id in ("task-1", "task-2", "task-3"):
        db.execute(
            "INSERT INTO task(id, device, op, request_key, request_digest, state, "
            "priority, created_ms, deadline_ms) "
            "VALUES (?, 'device-1', 'test.call', ?, 'synthetic', 'ready', 0, 1, 2)",
            (task_id, task_id),
        )
    db.commit()
    return db


def budget_totals(db):
    return db.execute(
        "SELECT cap, spent, reserved FROM budget WHERE month = ?",
        (MONTH,),
    ).fetchone()


class BudgetLedgerTests(unittest.TestCase):
    def test_zero_cap_and_unknown_cost_deny_reservations(self):
        db = new_database()
        self.addCleanup(db.close)

        with self.assertRaises(UnknownCostError):
            reserve(db, "reservation-1", MONTH, "task-1", None)
        with self.assertRaises(BudgetExceededError):
            reserve(db, "reservation-1", MONTH, "task-1", 1)

        self.assertEqual(budget_totals(db), (0, 0, 0))

    def test_reservation_is_atomic_and_retry_does_not_double_count(self):
        db = new_database(cap=3)
        self.addCleanup(db.close)

        first = reserve(db, "reservation-1", MONTH, "task-1", 2)
        retry = reserve(db, "reservation-1", MONTH, "task-1", 2)
        self.assertEqual(first, retry)
        self.assertEqual(budget_totals(db), (3, 0, 2))
        with self.assertRaises(ReservationConflictError):
            reserve(db, "reservation-1", MONTH, "task-1", 1)
        with self.assertRaises(BudgetExceededError):
            reserve(db, "reservation-2", MONTH, "task-2", 2)

        self.assertEqual(budget_totals(db), (3, 0, 2))
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0],
            1,
        )

    def test_negative_boolean_float_and_over_cap_amounts_are_rejected(self):
        db = new_database(cap=50_000)
        self.addCleanup(db.close)

        for amount in (-1, True, 1.5):
            with self.subTest(amount=amount):
                with self.assertRaises(InvalidAmountError):
                    reserve(db, "reservation-1", MONTH, "task-1", amount)
        with self.assertRaises(BudgetExceededError):
            reserve(db, "reservation-1", MONTH, "task-1", 50_001)

        self.assertEqual(budget_totals(db), (50_000, 0, 0))

    def test_exact_monthly_cap_can_be_reserved(self):
        db = new_database(cap=50_000)
        self.addCleanup(db.close)

        reservation = reserve(db, "reservation-1", MONTH, "task-1", 50_000)

        self.assertEqual(reservation.amount_paise, 50_000)
        self.assertEqual(budget_totals(db), (50_000, 0, 50_000))

    def test_unknown_charge_stays_reserved_until_settled_once(self):
        db = new_database(cap=10)
        self.addCleanup(db.close)
        reserve(db, "reservation-1", MONTH, "task-1", 6)

        self.assertEqual(mark_unknown(db, "reservation-1").state, "unknown")
        self.assertEqual(mark_unknown(db, "reservation-1").state, "unknown")
        self.assertEqual(budget_totals(db), (10, 0, 6))
        with self.assertRaises(ReservationStateError):
            release(db, "reservation-1")

        settled = settle(db, "reservation-1", 4)
        self.assertEqual((settled.state, settled.actual_paise), ("settled", 4))
        self.assertEqual(settle(db, "reservation-1", 4), settled)
        with self.assertRaises(ReservationConflictError):
            settle(db, "reservation-1", 3)
        self.assertEqual(budget_totals(db), (10, 4, 0))

    def test_release_requires_a_pre_dispatch_task_without_effects(self):
        db = new_database(cap=10)
        self.addCleanup(db.close)
        reserve(db, "reservation-1", MONTH, "task-1", 3)
        db.execute("UPDATE task SET state = 'dispatched' WHERE id = 'task-1'")
        db.commit()

        with self.assertRaises(ReservationStateError):
            release(db, "reservation-1")
        self.assertEqual(budget_totals(db), (10, 0, 3))

        reserve(db, "reservation-2", MONTH, "task-2", 4)
        db.execute("UPDATE task SET state = 'dispatched' WHERE id = 'task-2'")
        db.execute("UPDATE task SET state = 'unknown' WHERE id = 'task-2'")
        db.execute(
            "INSERT INTO effect(id, task, step, target_digest, state) "
            "VALUES ('effect-1', 'task-2', 0, 'synthetic', 'unknown')"
        )
        db.commit()
        with self.assertRaises(ReservationStateError):
            release(db, "reservation-2")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM effect WHERE id = 'effect-1'")
        db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE task SET state = 'cancelled' WHERE id = 'task-2'")
        db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE reservation SET amount = 1 WHERE id = 'reservation-2'")
        db.rollback()
        with self.assertRaises(ReservationStateError):
            release(db, "reservation-2")

        reserve(db, "reservation-3", MONTH, "task-3", 1)
        db.execute("UPDATE task SET state = 'cancelled' WHERE id = 'task-3'")
        db.commit()
        released = release(db, "reservation-3")
        self.assertEqual(released.state, "released")
        self.assertEqual(release(db, "reservation-3"), released)
        self.assertEqual(budget_totals(db), (10, 0, 7))

    def test_cost_over_reservation_keeps_hold_for_reconciliation(self):
        db = new_database(cap=10)
        self.addCleanup(db.close)
        reserve(db, "reservation-1", MONTH, "task-1", 3)

        with self.assertRaises(UnknownCostError):
            settle(db, "reservation-1", None)
        with self.assertRaises(BudgetExceededError):
            settle(db, "reservation-1", 4)

        self.assertEqual(budget_totals(db), (10, 0, 3))
        self.assertEqual(
            db.execute(
                "SELECT state FROM reservation WHERE id = 'reservation-1'"
            ).fetchone()[0],
            "held",
        )

    def test_database_guards_reject_invalid_state_and_settlement(self):
        db = new_database(cap=10)
        self.addCleanup(db.close)
        reserve(db, "reservation-1", MONTH, "task-1", 3)

        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO reservation_settlement(reservation_id, actual_paise) "
                "VALUES ('reservation-1', 4)"
            )
        db.rollback()
        mark_unknown(db, "reservation-1")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE reservation SET state = 'released' WHERE id = 'reservation-1'"
            )

        self.assertEqual(budget_totals(db), (10, 0, 3))

    def test_reopened_database_replays_reservation_without_double_count(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.sqlite3"
            db = sqlite3.connect(path)
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            apply_migrations(db, MIGRATIONS)
            db.execute(
                "INSERT INTO device(id, key_ref, policy_version) "
                "VALUES ('device-1', 'key-1', 1)"
            )
            db.execute("INSERT INTO budget(month, cap) VALUES (?, 5)", (MONTH,))
            db.execute(
                "INSERT INTO task(id, device, op, request_key, request_digest, state, "
                "priority, created_ms, deadline_ms) "
                "VALUES ('task-1', 'device-1', 'test.call', 'task-1', "
                "'synthetic', 'ready', 0, 1, 2)"
            )
            db.commit()
            reserve(db, "reservation-1", MONTH, "task-1", 5)
            db.close()

            with closing(sqlite3.connect(path)) as reopened:
                reopened.execute("PRAGMA foreign_keys = ON")
                replay = reserve(reopened, "reservation-1", MONTH, "task-1", 5)
                self.assertEqual(replay.state, "held")
                self.assertEqual(budget_totals(reopened), (5, 0, 5))

    def test_concurrent_reservations_cannot_take_the_last_paise_twice(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "concurrent.sqlite3"
            db = sqlite3.connect(path)
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            apply_migrations(db, MIGRATIONS)
            db.execute(
                "INSERT INTO device(id, key_ref, policy_version) "
                "VALUES ('device-1', 'key-1', 1)"
            )
            db.execute("INSERT INTO budget(month, cap) VALUES (?, 1)", (MONTH,))
            for task_id in ("task-1", "task-2"):
                db.execute(
                    "INSERT INTO task(id, device, op, request_key, request_digest, state, "
                    "priority, created_ms, deadline_ms) "
                    "VALUES (?, 'device-1', 'test.call', ?, 'synthetic', 'ready', 0, 1, 2)",
                    (task_id, task_id),
                )
            db.commit()
            db.close()

            barrier = threading.Barrier(2)

            def attempt(task_id):
                with closing(sqlite3.connect(path, timeout=5)) as connection:
                    connection.execute("PRAGMA foreign_keys = ON")
                    barrier.wait()
                    try:
                        reserve(connection, f"reservation-{task_id}", MONTH, task_id, 1)
                        return True
                    except BudgetExceededError:
                        return False

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(attempt, ("task-1", "task-2")))

            self.assertEqual(sum(results), 1)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(budget_totals(db), (1, 0, 1))
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0],
                    1,
                )


if __name__ == "__main__":
    unittest.main()

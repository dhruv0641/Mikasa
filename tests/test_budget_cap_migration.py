import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from brain.storage import apply_migrations


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS = ROOT / "migrations"
MAX_CAP_PAISE = 50_000


def new_database():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    return db


class BudgetCapMigrationTests(unittest.TestCase):
    def test_default_and_maximum_cap_are_allowed(self):
        db = new_database()
        self.addCleanup(db.close)
        apply_migrations(db, MIGRATIONS)

        db.execute("INSERT INTO budget(month) VALUES ('2099-01')")
        db.execute(
            "INSERT INTO budget(month, cap) VALUES ('2099-02', ?)",
            (MAX_CAP_PAISE,),
        )

        self.assertEqual(
            db.execute("SELECT month, cap FROM budget ORDER BY month").fetchall(),
            [("2099-01", 0), ("2099-02", MAX_CAP_PAISE)],
        )

    def test_insert_and_update_cannot_exceed_maximum(self):
        db = new_database()
        self.addCleanup(db.close)
        apply_migrations(db, MIGRATIONS)

        with self.assertRaisesRegex(sqlite3.IntegrityError, "50000 paise"):
            db.execute(
                "INSERT INTO budget(month, cap) VALUES ('2099-01', ?)",
                (MAX_CAP_PAISE + 1,),
            )
        db.execute("INSERT INTO budget(month) VALUES ('2099-02')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "50000 paise"):
            db.execute(
                "UPDATE budget SET cap = ? WHERE month = '2099-02'",
                (MAX_CAP_PAISE + 1,),
            )

        self.assertEqual(
            db.execute("SELECT cap FROM budget WHERE month = '2099-02'").fetchone()[0],
            0,
        )

    def test_negative_cap_is_rejected(self):
        db = new_database()
        self.addCleanup(db.close)
        apply_migrations(db, MIGRATIONS)

        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO budget(month, cap) VALUES ('2099-01', -1)")
        db.execute("INSERT INTO budget(month) VALUES ('2099-02')")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE budget SET cap = -1 WHERE month = '2099-02'")

    def test_migration_preserves_valid_data(self):
        db = new_database()
        self.addCleanup(db.close)
        db.execute(
            "INSERT INTO budget(month, cap, spent, reserved) VALUES ('2099-01', 50000, 123, 456)"
        )
        db.commit()

        apply_migrations(db, MIGRATIONS)

        self.assertEqual(
            db.execute(
                "SELECT cap, spent, reserved FROM budget WHERE month = '2099-01'"
            ).fetchone(),
            (50000, 123, 456),
        )

    def test_preexisting_over_cap_data_aborts_migration_atomically(self):
        db = new_database()
        self.addCleanup(db.close)
        db.execute("INSERT INTO budget(month) VALUES ('2099-01')")
        db.execute("UPDATE budget SET cap = 50001 WHERE month = '2099-01'")
        db.commit()

        with self.assertRaisesRegex(sqlite3.IntegrityError, "50000 paise"):
            apply_migrations(db, MIGRATIONS)

        self.assertEqual(
            db.execute("SELECT cap FROM budget WHERE month = '2099-01'").fetchone()[0],
            50001,
        )
        self.assertIsNone(
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'trigger' "
                "AND name = 'budget_cap_insert_guard'"
            ).fetchone()
        )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0],
            0,
        )

    def test_existing_spend_and_reservation_constraint_remains_active(self):
        db = new_database()
        self.addCleanup(db.close)
        apply_migrations(db, MIGRATIONS)
        db.execute(
            "INSERT INTO budget(month, cap, spent, reserved) VALUES ('2099-01', 50000, 49999, 1)"
        )

        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE budget SET reserved = 2 WHERE month = '2099-01'")

    def test_reapplying_same_migration_is_safe(self):
        db = new_database()
        self.addCleanup(db.close)

        apply_migrations(db, MIGRATIONS)
        apply_migrations(db, MIGRATIONS)

        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0],
            len(list(MIGRATIONS.glob("*.sql"))),
        )

    def test_applied_migration_checksum_cannot_change(self):
        db = new_database()
        self.addCleanup(db.close)
        apply_migrations(db, MIGRATIONS)
        with tempfile.TemporaryDirectory() as temporary:
            changed_migrations = Path(temporary)
            original = MIGRATIONS / "0001_enforce_monthly_budget_cap.sql"
            changed = changed_migrations / original.name
            shutil.copyfile(original, changed)
            changed.write_text(
                changed.read_text(encoding="utf-8") + "-- changed\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Applied migration changed"):
                apply_migrations(db, changed_migrations)

        self.assertFalse(db.in_transaction)

    def test_migrations_reject_an_open_transaction(self):
        db = new_database()
        self.addCleanup(db.close)
        db.execute("BEGIN")

        with self.assertRaisesRegex(RuntimeError, "existing transaction"):
            apply_migrations(db, MIGRATIONS)

        db.rollback()


if __name__ == "__main__":
    unittest.main()

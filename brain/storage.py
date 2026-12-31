from contextlib import contextmanager
import hashlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path


@contextmanager
def immediate_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    if connection.in_transaction:
        raise RuntimeError("Cannot start a transaction inside an existing transaction")
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.commit()
    finally:
        if connection.in_transaction:
            connection.rollback()


def _statements(script):
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            if pending.strip():
                yield pending
            pending = ""
    if pending.strip():
        raise ValueError("Incomplete SQL migration")


def apply_migrations(connection: sqlite3.Connection, directory: Path) -> None:
    if connection.in_transaction:
        raise RuntimeError("Cannot apply migrations inside an existing transaction")
    if not directory.is_dir():
        raise FileNotFoundError(directory)

    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migration ("
        "version TEXT PRIMARY KEY NOT NULL, sha256 TEXT NOT NULL)"
    )
    for path in sorted(directory.glob("*.sql")):
        version, separator, name = path.stem.partition("_")
        if len(version) != 4 or not version.isdigit() or not separator or not name:
            raise ValueError(f"Invalid migration filename: {path.name}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()

        with immediate_transaction(connection):
            applied = connection.execute(
                "SELECT sha256 FROM schema_migration WHERE version = ?",
                (version,),
            ).fetchone()
            if applied is not None:
                if applied[0] != digest:
                    raise ValueError(f"Applied migration changed: {version}")
                continue

            for statement in _statements(path.read_text(encoding="utf-8")):
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migration(version, sha256) VALUES (?, ?)",
                (version, digest),
            )

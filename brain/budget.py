from dataclasses import dataclass
from datetime import date
import sqlite3

from brain.storage import immediate_transaction


MAX_MONTHLY_CAP_PAISE = 50_000
PRE_DISPATCH_STATES = frozenset(
    {"ready", "leased", "waiting", "approved", "cancelled", "expired"}
)


class BudgetLedgerError(Exception):
    pass


class UnknownCostError(BudgetLedgerError):
    pass


class InvalidAmountError(BudgetLedgerError):
    pass


class BudgetExceededError(BudgetLedgerError):
    pass


class ReservationConflictError(BudgetLedgerError):
    pass


class ReservationStateError(BudgetLedgerError):
    pass


class LedgerInvariantError(BudgetLedgerError):
    pass


@dataclass(frozen=True)
class Reservation:
    id: str
    month: str
    task_id: str
    amount_paise: int
    state: str
    actual_paise: int | None


def _validate_id(value: str, field: str) -> None:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"{field} must be a non-empty identifier")


def _validate_month(month: str) -> None:
    if not isinstance(month, str) or len(month) != 7 or month[4] != "-":
        raise ValueError("month must use YYYY-MM")
    try:
        parsed = date.fromisoformat(month + "-01")
    except ValueError as exc:
        raise ValueError("month must use a valid YYYY-MM") from exc
    if parsed.strftime("%Y-%m") != month:
        raise ValueError("month must use a valid YYYY-MM")


def _validate_amount(amount_paise: int | None) -> int:
    if amount_paise is None:
        raise UnknownCostError("cost must be known before reserving or settling")
    if type(amount_paise) is not int or amount_paise < 0:
        raise InvalidAmountError("cost must be a non-negative integer number of paise")
    if amount_paise > MAX_MONTHLY_CAP_PAISE:
        raise BudgetExceededError("per-request amount exceeds the maximum monthly cap")
    return amount_paise


def _get_reservation(connection: sqlite3.Connection, reservation_id: str):
    return connection.execute(
        "SELECT r.id, r.month, r.task, r.amount, r.state, s.actual_paise "
        "FROM reservation AS r "
        "LEFT JOIN reservation_settlement AS s ON s.reservation_id = r.id "
        "WHERE r.id = ?",
        (reservation_id,),
    ).fetchone()


def _as_reservation(row) -> Reservation:
    return Reservation(row[0], row[1], row[2], row[3], row[4], row[5])


def reserve(
    connection: sqlite3.Connection,
    reservation_id: str,
    month: str,
    task_id: str,
    amount_paise: int | None,
) -> Reservation:
    _validate_id(reservation_id, "reservation_id")
    _validate_id(task_id, "task_id")
    _validate_month(month)
    amount = _validate_amount(amount_paise)

    with immediate_transaction(connection):
        existing = _get_reservation(connection, reservation_id)
        if existing is not None:
            if existing[1:4] != (month, task_id, amount):
                raise ReservationConflictError("reservation id was reused with different input")
            return _as_reservation(existing)

        task = connection.execute(
            "SELECT state FROM task WHERE id = ?",
            (task_id,),
        ).fetchone()
        if task is None or task[0] not in {"ready", "leased", "waiting", "approved"}:
            raise ReservationStateError("reservation requires an existing pre-dispatch task")

        connection.execute("INSERT OR IGNORE INTO budget(month) VALUES (?)", (month,))
        budget = connection.execute(
            "SELECT cap, spent, reserved FROM budget WHERE month = ?",
            (month,),
        ).fetchone()
        if budget is None or not 0 <= budget[0] <= MAX_MONTHLY_CAP_PAISE:
            raise LedgerInvariantError("budget row is missing or outside the approved cap")
        if budget[1] < 0 or budget[2] < 0 or budget[1] + budget[2] + amount > budget[0]:
            raise BudgetExceededError("reservation exceeds the approved monthly balance")

        connection.execute(
            "INSERT INTO reservation(id, month, task, amount, state) "
            "VALUES (?, ?, ?, ?, 'held')",
            (reservation_id, month, task_id, amount),
        )
        return Reservation(reservation_id, month, task_id, amount, "held", None)


def mark_unknown(connection: sqlite3.Connection, reservation_id: str) -> Reservation:
    _validate_id(reservation_id, "reservation_id")
    with immediate_transaction(connection):
        row = _get_reservation(connection, reservation_id)
        if row is None:
            raise ReservationStateError("reservation does not exist")
        if row[4] == "unknown":
            return _as_reservation(row)
        if row[4] != "held":
            raise ReservationStateError("only a held reservation can become unknown")
        connection.execute(
            "UPDATE reservation SET state = 'unknown' WHERE id = ? AND state = 'held'",
            (reservation_id,),
        )
        return _as_reservation(_get_reservation(connection, reservation_id))


def release(connection: sqlite3.Connection, reservation_id: str) -> Reservation:
    _validate_id(reservation_id, "reservation_id")
    with immediate_transaction(connection):
        row = _get_reservation(connection, reservation_id)
        if row is None:
            raise ReservationStateError("reservation does not exist")
        if row[4] == "released":
            return _as_reservation(row)
        if row[4] != "held":
            raise ReservationStateError("only a held reservation can be released")
        task = connection.execute(
            "SELECT state FROM task WHERE id = ?",
            (row[2],),
        ).fetchone()
        if task is None or task[0] not in PRE_DISPATCH_STATES:
            raise ReservationStateError("release requires a task proven not dispatched")
        effect = connection.execute(
            "SELECT 1 FROM effect WHERE task = ? "
            "AND state IN ('dispatched', 'unknown', 'verified') LIMIT 1",
            (row[2],),
        ).fetchone()
        if effect is not None:
            raise ReservationStateError("release cannot follow a dispatched or unknown effect")
        connection.execute(
            "UPDATE reservation SET state = 'released' WHERE id = ? AND state = 'held'",
            (reservation_id,),
        )
        return _as_reservation(_get_reservation(connection, reservation_id))


def settle(
    connection: sqlite3.Connection,
    reservation_id: str,
    actual_paise: int | None,
) -> Reservation:
    _validate_id(reservation_id, "reservation_id")
    actual = _validate_amount(actual_paise)
    with immediate_transaction(connection):
        row = _get_reservation(connection, reservation_id)
        if row is None:
            raise ReservationStateError("reservation does not exist")
        if row[4] == "settled":
            if row[5] != actual:
                raise ReservationConflictError("settlement was already recorded with another amount")
            return _as_reservation(row)
        if row[4] not in {"held", "unknown"}:
            raise ReservationStateError("only held or unknown reservations can be settled")
        if actual > row[3]:
            raise BudgetExceededError("actual cost exceeds the reserved amount")

        connection.execute(
            "INSERT INTO reservation_settlement(reservation_id, actual_paise) VALUES (?, ?)",
            (reservation_id, actual),
        )
        return _as_reservation(_get_reservation(connection, reservation_id))

"""Synthetic scheduling inputs for the fictional Downtown Pharmacy HR roster."""
from contextlib import closing
import sqlite3

DEMO_STORE = "Downtown Pharmacy"


def demo_database(source):
    """Copy the import database and add sample scheduling inputs in memory."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        source.backup(conn)
        _seed(conn)
    except (sqlite3.Error, ValueError):
        conn.close()
        raise
    return closing(conn)


def _seed(conn):
    store = conn.execute("SELECT store_id FROM STORE WHERE store_name = ?",
                         (DEMO_STORE,)).fetchone()
    if store is None:
        raise ValueError(f"Demo requires {DEMO_STORE}")
    store_id = store[0]
    # Replace scheduling inputs only on the disposable copy for a repeatable demo.
    conn.execute("DELETE FROM STAFFING_REQUIREMENT WHERE store_id = ?", (store_id,))
    for table in ("AVAILABILITY", "TIME_OFF_REQUEST"):
        conn.execute(f"DELETE FROM {table} WHERE employee_id IN "
                     "(SELECT employee_id FROM EMPLOYEE WHERE store_id = ?)", (store_id,))

    shift_id = conn.execute("""
        INSERT INTO SHIFT_DEFINITION
            (store_id, shift_name, start_time, end_time, paid_hours, is_late_shift)
        VALUES (?, 'Synthetic day', '09:00', '17:00', 8, 0)
        ON CONFLICT (store_id, shift_name) DO UPDATE SET
            start_time = excluded.start_time, end_time = excluded.end_time,
            paid_hours = excluded.paid_hours, is_late_shift = excluded.is_late_shift
        RETURNING shift_def_id
        """, (store_id,)).fetchone()[0]
    for day in range(1, 8):
        conn.execute("""
            INSERT INTO STAFFING_REQUIREMENT
                (store_id, shift_def_id, role_id, day_of_week, min_staff, max_staff)
            SELECT ?, ?, role_id, ?, 1, 1 FROM ROLE
            WHERE role_name IN ('Pharmacist', 'Cashier', 'Stock Clerk')
            """, (store_id, shift_id, day))
        conn.execute("""
            INSERT INTO AVAILABILITY
                (employee_id, day_of_week, start_time, end_time, availability_type,
                 effective_from, submitted_at)
            SELECT employee_id, ?, '09:00', '17:00', 'AVAILABLE', '2026-12-07', '2026-12-01'
            FROM EMPLOYEE WHERE store_id = ? AND hr_employee_id <> 'E1002'
            """, (day, store_id))
    conn.execute("""
        INSERT INTO AVAILABILITY
            (employee_id, day_of_week, start_time, end_time, availability_type,
             effective_from, submitted_at)
        SELECT employee_id, 1, '09:00', '17:00', 'AVAILABLE', '2026-12-07', '2026-12-01'
        FROM EMPLOYEE WHERE store_id = ? AND hr_employee_id = 'E1002'
        """, (store_id,))
    conn.execute("""
        INSERT INTO TIME_OFF_REQUEST
            (employee_id, start_date, end_date, reason_type, status, submitted_at)
        SELECT employee_id, '2026-12-07', '2026-12-07', 'PERSONAL', 'APPROVED', '2026-12-01'
        FROM EMPLOYEE WHERE store_id = ? AND hr_employee_id = 'E1003'
        """, (store_id,))

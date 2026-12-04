"""Load one store-week from the ShiftSync SQLite schema."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3


# Each field maps to a distinct value in a concrete staffing requirement.
@dataclass(frozen=True)
class Demand:  # pylint: disable=too-many-instance-attributes
    """A dated shift-role staffing requirement in local store time."""

    day: date
    shift: str
    role: str
    start: time
    end: time
    paid: int
    minimum: int
    maximum: int | None


@dataclass(frozen=True)
class Week:
    """Model inputs keyed by employee ID and by demand index."""

    timezone: str
    demands: tuple[Demand, ...]
    candidates: tuple[tuple[int, ...], ...]
    limits: dict[int, int]
    rest: int
    consecutive: int


def open_database(path):
    """Open an existing database without granting write access."""
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _units(hours):
    # Integer hundredths of an hour preserve SQLite's documented precision.
    return int(Decimal(str(hours)) * 100)


def _demands(conn, store_id, monday):
    rows = conn.execute("""
        SELECT sr.*, sd.shift_name, sd.start_time, sd.end_time, sd.paid_hours, r.role_name
        FROM STAFFING_REQUIREMENT sr
        JOIN SHIFT_DEFINITION sd ON sd.shift_def_id = sr.shift_def_id
        JOIN ROLE r ON r.role_id = sr.role_id
        WHERE sr.store_id = ? AND sd.store_id = sr.store_id
          AND (sr.week_start_date IS NULL OR sr.week_start_date = ?)
        ORDER BY sr.day_of_week, sd.start_time, sd.shift_def_id, r.role_name
        """, (store_id, monday.isoformat()))
    groups = defaultdict(list)
    for row in rows:
        groups[row["day_of_week"], row["shift_def_id"], row["role_id"]].append(row)

    for (weekday, _, _), rows_for_slot in groups.items():
        selected = [row for row in rows_for_slot if row["week_start_date"]] or rows_for_slot
        if len(selected) != 1:
            raise ValueError("Duplicate staffing requirements for a shift, role and date")
        row = selected[0]
        start, end = map(time.fromisoformat, (row["start_time"], row["end_time"]))
        paid = _units(row["paid_hours"])
        minimum, maximum = row["min_staff"], row["max_staff"]
        if end <= start or paid <= 0:
            raise ValueError("Each shift needs same-day times and positive paid hours")
        if maximum is not None and maximum < minimum:
            raise ValueError("Maximum staffing is below minimum staffing")
        yield Demand(monday + timedelta(days=weekday - 1), row["shift_name"],
                     row["role_name"], start, end, paid, minimum, maximum)


def _available(demand, windows):
    day, start, end = demand.day, demand.start, demand.end
    allowed = []
    for row in windows:
        if row["day_of_week"] != day.isoweekday() or day < date.fromisoformat(
            row["effective_from"]
        ):
            continue
        if row["effective_to"] and day > date.fromisoformat(row["effective_to"]):
            continue
        lower, upper = map(time.fromisoformat, (row["start_time"], row["end_time"]))
        if row["availability_type"] == "UNAVAILABLE":
            if lower < end and start < upper:
                return False
        else:
            allowed.append((lower, upper))

    # Adjacent and overlapping positive windows can cover a shift together.
    for lower, upper in sorted(allowed):
        if lower > start:
            break
        start = max(start, upper)
        if start >= end:
            return True
    return False


def _candidates(conn, store_id, demands):
    employees = defaultdict(list)
    for row in conn.execute("""
        SELECT e.employee_id, r.role_name, r.requires_license,
               er.license_number, er.license_expiry
        FROM EMPLOYEE e JOIN EMPLOYEE_ROLE er USING(employee_id) JOIN ROLE r USING(role_id)
        WHERE e.store_id = ? AND e.employment_status = 'ACTIVE'
        ORDER BY e.employee_id
        """, (store_id,)):
        employees[row["role_name"]].append(row)

    windows = defaultdict(list)
    for row in conn.execute("SELECT * FROM AVAILABILITY"):
        windows[row["employee_id"]].append(row)
    leave = defaultdict(list)
    for row in conn.execute("SELECT * FROM TIME_OFF_REQUEST WHERE status = 'APPROVED'"):
        leave[row["employee_id"]].append(
            (date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"]))
        )
    for demand in demands:
        eligible = []
        for row in employees[demand.role]:
            employee = row["employee_id"]
            if row["requires_license"] and not (
                row["license_number"] and row["license_number"].strip()
                and row["license_expiry"]
                and date.fromisoformat(row["license_expiry"]) >= demand.day
            ):
                continue
            if _available(demand, windows[employee]) and not any(
                start <= demand.day <= end for start, end in leave[employee]
            ):
                eligible.append(employee)
        yield tuple(eligible)


def load_week(conn, store_name, monday):
    """Load concrete demands, eligible IDs and active hard-rule limits."""
    if monday.isoweekday() != 1:
        raise ValueError("Week start must be a Monday")
    store = conn.execute("SELECT * FROM STORE WHERE store_name = ?", (store_name,)).fetchone()
    if store is None:
        raise ValueError(f"Unknown store: {store_name}")
    store_id = store["store_id"]
    demands = tuple(_demands(conn, store_id, monday))
    if not demands:
        raise ValueError("No staffing requirements for this store-week")

    rules = defaultdict(list)
    for row in conn.execute("""
        SELECT rule_code, rule_value FROM SCHEDULING_RULE
        WHERE is_active = 1 AND rule_class = 'HARD' AND rule_value IS NOT NULL
          AND (store_id = ? OR store_id IS NULL)
        """, (store_id,)):
        rules[row["rule_code"]].append(row["rule_value"])
    limits = {
        row["employee_id"]: _units(min([row["max_weekly_hours"], *rules["MAX_WEEKLY_HOURS"]]))
        for row in conn.execute("""
            SELECT employee_id, max_weekly_hours FROM EMPLOYEE
            WHERE store_id = ? AND employment_status = 'ACTIVE'
            """, (store_id,))
    }
    return Week(store["timezone"], demands, tuple(_candidates(conn, store_id, demands)),
                limits, _units(max(rules["MIN_REST_HOURS"], default=0)),
                int(min(rules["MAX_CONSEC_DAYS"], default=7)))

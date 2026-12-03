#!/usr/bin/env python3
"""ShiftSync HR/Payroll import (Process 1.0) - schema-on-write ETL.

Stages (see Section 12.2): Extract -> Staging -> Validate (V01-V10, B1-B3)
-> Transform -> Load (idempotent upsert, one transaction) -> log.

Usage:
    python hr_import.py --init --db shiftsync.db --file hr_export_clean.csv
    python hr_import.py --db shiftsync.db --file hr_export_with_errors.csv --report errors.csv
Runs on SQLite (prototype). schema.sql is the same schema planned for PostgreSQL.
"""
import argparse
import csv
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

EXPECTED_COLUMNS = ["employee_number", "first_name", "last_name", "email", "phone", "hire_date",
                    "status", "contract_type", "contract_hours", "max_hours", "hourly_rate",
                    "store_name", "roles", "license_number", "license_expiry", "is_manager"]
REQUIRED = ["employee_number", "first_name", "last_name", "email", "hire_date", "status",
            "contract_type", "contract_hours", "store_name", "roles"]
STATUS_MAP = {"active": "ACTIVE", "leave": "ON_LEAVE", "terminated": "TERMINATED"}
CONTRACT_MAP = {"full-time": "FULL_TIME", "part-time": "PART_TIME", "casual": "CASUAL"}
MAX_HOURS_CEILING = Decimal("60")      # V06 system ceiling
MAX_REJECT_RATE = 0.20                 # B3
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
WARNING_CODES = {"BAD_PHONE", "EXPIRED_LICENSE"}

DEFAULT_SCHEMA = Path(__file__).resolve().parent.parent / "data" / "schema.sql"


# ------------------------------------------------------------------ helpers
@dataclass
class Issue:
    line: int
    field: str
    code: str
    message: str
    raw: str
    severity: str  # REJECT or WARN


class BatchError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn, schema_path=DEFAULT_SCHEMA):
    conn.executescript(Path(schema_path).read_text())
    seed_reference(conn)


def seed_reference(conn):
    """Placeholder reference data so the import has stores, roles and a default hour limit."""
    if conn.execute("SELECT COUNT(*) FROM STORE").fetchone()[0] == 0:
        conn.executemany("INSERT INTO STORE(store_name, address, timezone) VALUES (?,?,?)", [
            ("Downtown Pharmacy", "100 Main St", "America/Toronto"),
            ("Westside Pharmacy", "250 West Ave", "America/Toronto"),
            ("Eastgate Retail", "75 East Rd", "America/Toronto")])
    if conn.execute("SELECT COUNT(*) FROM ROLE").fetchone()[0] == 0:
        conn.executemany("INSERT INTO ROLE(role_name, requires_license) VALUES (?,?)", [
            ("Pharmacist", 1), ("Pharmacy Technician", 0), ("Cashier", 0),
            ("Stock Clerk", 0), ("Shift Lead", 0)])
    if conn.execute("SELECT COUNT(*) FROM SCHEDULING_RULE").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO SCHEDULING_RULE(store_id, rule_code, rule_class, rule_value, weight, source, is_active) "
            "VALUES (NULL,?,?,?,?,?,1)", [
                ("MAX_WEEKLY_HOURS", "HARD", 44, None, "LABOUR_LAW"),
                ("MIN_REST_HOURS", "HARD", 11, None, "LABOUR_LAW"),
                ("MAX_CONSEC_DAYS", "HARD", 6, None, "COMPANY_POLICY"),
                ("FAIR_WEEKENDS", "SOFT", None, 5, "COMPANY_POLICY"),
                ("FAIR_LATE_SHIFTS", "SOFT", None, 3, "COMPANY_POLICY"),
                ("MIN_OVERTIME", "SOFT", None, 10, "COMPANY_POLICY")])
    conn.commit()


def _dec(text):
    try:
        v = Decimal(text.strip())
        return v if v.is_finite() else None
    except (InvalidOperation, AttributeError):
        return None


def _date(text):
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


# ------------------------------------------------------------------ stage 1-2: extract + staging
def extract(path):
    """Extract + batch checks B1 (readable, header ok) and B2 (at least one row)."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            header = [h.strip() for h in (reader.fieldnames or [])]
            missing = [c for c in EXPECTED_COLUMNS if c not in header]
            if missing:
                raise BatchError("BAD_HEADER", "Missing column(s): " + ", ".join(missing))
            rows = [{k.strip(): (v or "") for k, v in r.items() if k} for r in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise BatchError("BAD_HEADER", f"File cannot be read: {e}")
    if not rows:
        raise BatchError("EMPTY_FILE", "File contains no data rows")
    return rows


def stage(conn, rows):
    """Raw rows, all text, into a temporary staging table (not part of the 14 permanent tables)."""
    cols = ", ".join(f"{c} TEXT" for c in EXPECTED_COLUMNS)
    conn.execute("DROP TABLE IF EXISTS temp.stg_hr_employee")
    conn.execute(f"CREATE TEMP TABLE stg_hr_employee (line_no INTEGER PRIMARY KEY, {cols})")
    conn.executemany(
        f"INSERT INTO temp.stg_hr_employee VALUES (?, {', '.join('?' * len(EXPECTED_COLUMNS))})",
        [(i + 2, *[r.get(c, "") for c in EXPECTED_COLUMNS]) for i, r in enumerate(rows)])  # line 1 = header
    return conn.execute("SELECT * FROM temp.stg_hr_employee ORDER BY line_no").fetchall()


# ------------------------------------------------------------------ stage 3-4: validate + transform
class Context:
    def __init__(self, conn, today):
        self.today = today
        self.stores = {r["store_name"].lower(): r["store_id"] for r in conn.execute("SELECT * FROM STORE")}
        self.roles = {r["role_name"].lower(): (r["role_id"], bool(r["requires_license"]))
                      for r in conn.execute("SELECT * FROM ROLE")}
        self.db_emails = {r["email"].lower(): r["hr_employee_id"]
                          for r in conn.execute("SELECT email, hr_employee_id FROM EMPLOYEE")}
        rule = conn.execute("SELECT rule_value FROM SCHEDULING_RULE WHERE rule_code='MAX_WEEKLY_HOURS' "
                            "AND is_active=1 AND store_id IS NULL").fetchone()
        self.default_max = Decimal(str(rule[0])) if rule and rule[0] is not None else Decimal("44")
        self.seen_ids = set()
        self.accepted_emails = {}


def validate_row(row, ctx):
    """Return (issues, record). record is None when the row has a REJECT issue."""
    line = row["line_no"]
    raw = {c: (row[c] or "").strip() for c in EXPECTED_COLUMNS}
    issues = []

    def reject(field, code, msg, value=None):
        issues.append(Issue(line, field, code, msg, raw[field] if value is None else value, "REJECT"))

    def warn(field, code, msg):
        issues.append(Issue(line, field, code, msg, raw[field], "WARN"))

    rec = {}
    # V01 required fields
    for f in REQUIRED:
        if not raw[f]:
            reject(f, "MISSING_FIELD", f"Required field '{f}' is empty")
    # V02 unique employee_number within the file (first occurrence wins)
    emp_no = raw["employee_number"].upper()
    if emp_no:
        if emp_no in ctx.seen_ids:
            reject("employee_number", "DUPLICATE_ID", f"employee_number {emp_no} appears more than once in the file")
        ctx.seen_ids.add(emp_no)
    rec["hr_employee_id"] = emp_no
    rec["first_name"] = " ".join(raw["first_name"].split())
    rec["last_name"] = " ".join(raw["last_name"].split())
    # V03 email format + uniqueness
    email = raw["email"].lower()
    if email:
        if not EMAIL_RE.match(email):
            reject("email", "BAD_EMAIL", "Email address is not valid")
        else:
            owner = ctx.accepted_emails.get(email) or ctx.db_emails.get(email)
            if owner and owner != emp_no:
                reject("email", "DUPLICATE_EMAIL", f"Email already used by employee {owner}")
    rec["email"] = email
    # V04 dates
    hire = _date(raw["hire_date"]) if raw["hire_date"] else None
    if raw["hire_date"]:
        if hire is None:
            reject("hire_date", "BAD_DATE", "hire_date must be a valid yyyy-mm-dd date")
        elif hire > ctx.today:
            reject("hire_date", "BAD_DATE", "hire_date is in the future")
    rec["hire_date"] = hire.isoformat() if hire else None
    expiry = _date(raw["license_expiry"]) if raw["license_expiry"] else None
    if raw["license_expiry"] and expiry is None:
        reject("license_expiry", "BAD_DATE", "license_expiry must be a valid yyyy-mm-dd date")
    # V05 allowed values
    if raw["status"]:
        rec["employment_status"] = STATUS_MAP.get(raw["status"].lower())
        if rec["employment_status"] is None:
            reject("status", "BAD_VALUE", "status must be Active, Leave or Terminated")
    if raw["contract_type"]:
        rec["contract_type"] = CONTRACT_MAP.get(raw["contract_type"].lower())
        if rec["contract_type"] is None:
            reject("contract_type", "BAD_VALUE", "contract_type must be Full-time, Part-time or Casual")
    mgr = raw["is_manager"].lower()
    if mgr not in ("", "y", "n"):
        reject("is_manager", "BAD_VALUE", "is_manager must be Y or N")
    rec["app_role"] = "MANAGER" if mgr == "y" else "EMPLOYEE"
    rate = None
    if raw["hourly_rate"]:
        rate = _dec(raw["hourly_rate"])
        if rate is None or rate <= 0:
            reject("hourly_rate", "BAD_VALUE", "hourly_rate must be a number greater than 0")
            rate = None
    rec["hourly_rate"] = float(round(rate, 2)) if rate is not None else None
    # V06 hours
    ch = _dec(raw["contract_hours"]) if raw["contract_hours"] else None
    mh = _dec(raw["max_hours"]) if raw["max_hours"] else ctx.default_max
    if raw["contract_hours"] and (ch is None or ch <= 0):
        reject("contract_hours", "BAD_HOURS", "contract_hours must be a number greater than 0")
    elif raw["max_hours"] and mh is None:
        reject("max_hours", "BAD_HOURS", "max_hours must be a number")
    elif ch is not None and mh is not None and not (ch <= mh <= MAX_HOURS_CEILING):
        reject("max_hours", "BAD_HOURS",
               f"Need contract_hours <= max_hours <= {MAX_HOURS_CEILING} (got {ch} / {mh})",
               f"{raw['contract_hours']} / {raw['max_hours'] or 'blank'}")
    rec["contract_hours_week"] = float(ch) if ch is not None else None
    rec["max_weekly_hours"] = float(mh) if mh is not None else None
    # V07 store
    if raw["store_name"]:
        rec["store_id"] = ctx.stores.get(raw["store_name"].lower())
        if rec["store_id"] is None:
            reject("store_name", "UNKNOWN_STORE", f"Store '{raw['store_name']}' does not exist")
    # V08 roles (first role is primary)
    role_rows, needs_license = [], False
    for i, name in enumerate([x.strip() for x in raw["roles"].split(";") if x.strip()]):
        found = ctx.roles.get(name.lower())
        if not found:
            reject("roles", "UNKNOWN_ROLE", f"Role '{name}' does not exist", name)
            continue
        if found[0] in [r["role_id"] for r in role_rows]:
            continue
        role_rows.append({"role_id": found[0], "is_primary": 1 if i == 0 else 0, "licensed": found[1]})
        needs_license = needs_license or found[1]
    # V09 licences
    if needs_license:
        if not raw["license_number"] or not raw["license_expiry"]:
            reject("license_number", "MISSING_LICENSE", "Licensed role needs license_number and license_expiry",
                   raw["license_number"] or "(blank)")
        elif expiry is not None and expiry < ctx.today:
            warn("license_expiry", "EXPIRED_LICENSE", "Licence expired; row loads but role cannot be scheduled")
    for r in role_rows:
        r["license_number"] = raw["license_number"] if r["licensed"] and raw["license_number"] else None
        r["license_expiry"] = expiry.isoformat() if r["licensed"] and expiry else None
    rec["roles"] = role_rows
    # V10 phone
    phone = None
    if raw["phone"]:
        digits = re.sub(r"[\s\-().+]", "", raw["phone"])
        if digits.isdigit() and 10 <= len(digits) <= 15:
            phone = ("+1" + digits) if len(digits) == 10 else "+" + digits
        else:
            warn("phone", "BAD_PHONE", "Phone not valid; stored as NULL (no SMS)")
    rec["phone"] = phone

    if any(i.severity == "REJECT" for i in issues):
        return issues, None
    ctx.accepted_emails[email] = emp_no
    return issues, rec


# ------------------------------------------------------------------ stage 5: load
COMPARE = ["store_id", "first_name", "last_name", "email", "phone", "hire_date", "employment_status",
           "contract_type", "contract_hours_week", "max_weekly_hours", "hourly_rate", "app_role"]


def load(conn, batch_id, records):
    """Idempotent upsert on hr_employee_id. Caller wraps this in one transaction."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    for rec in records:
        row = conn.execute("SELECT * FROM EMPLOYEE WHERE hr_employee_id=?", (rec["hr_employee_id"],)).fetchone()
        new_roles = sorted((r["role_id"], r["is_primary"], r["license_number"], r["license_expiry"]) for r in rec["roles"])
        if row is None:
            cur = conn.execute(
                "INSERT INTO EMPLOYEE(hr_employee_id, store_id, first_name, last_name, email, phone, hire_date, "
                "employment_status, contract_type, contract_hours_week, max_weekly_hours, hourly_rate, app_role, "
                "notify_channel, last_batch_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?, 'EMAIL', ?)",
                (rec["hr_employee_id"], rec["store_id"], rec["first_name"], rec["last_name"], rec["email"],
                 rec["phone"], rec["hire_date"], rec["employment_status"], rec["contract_type"],
                 rec["contract_hours_week"], rec["max_weekly_hours"], rec["hourly_rate"], rec["app_role"], batch_id))
            emp_id = cur.lastrowid
            counts["inserted"] += 1
        else:
            emp_id = row["employee_id"]
            old_roles = sorted(tuple(r) for r in conn.execute(
                "SELECT role_id, is_primary, license_number, license_expiry FROM EMPLOYEE_ROLE WHERE employee_id=?",
                (emp_id,)))
            if all(row[c] == rec[c] for c in COMPARE) and old_roles == new_roles:
                counts["unchanged"] += 1
                continue
            conn.execute(
                "UPDATE EMPLOYEE SET store_id=?, first_name=?, last_name=?, email=?, phone=?, hire_date=?, "
                "employment_status=?, contract_type=?, contract_hours_week=?, max_weekly_hours=?, hourly_rate=?, "
                "app_role=?, last_batch_id=? WHERE employee_id=?",
                (rec["store_id"], rec["first_name"], rec["last_name"], rec["email"], rec["phone"], rec["hire_date"],
                 rec["employment_status"], rec["contract_type"], rec["contract_hours_week"], rec["max_weekly_hours"],
                 rec["hourly_rate"], rec["app_role"], batch_id, emp_id))
            counts["updated"] += 1
        conn.execute("DELETE FROM EMPLOYEE_ROLE WHERE employee_id=?", (emp_id,))
        conn.executemany(
            "INSERT INTO EMPLOYEE_ROLE(employee_id, role_id, is_primary, license_number, license_expiry) VALUES (?,?,?,?,?)",
            [(emp_id, r["role_id"], r["is_primary"], r["license_number"], r["license_expiry"]) for r in rec["roles"]])
    return counts


# ------------------------------------------------------------------ orchestration
def _log_issues(conn, batch_id, issues):
    conn.executemany(
        "INSERT INTO IMPORT_ERROR(batch_id, source_row, field_name, error_code, message, raw_value) VALUES (?,?,?,?,?,?)",
        [(batch_id, i.line, i.field or None, i.code, i.message[:200], (i.raw or None) and i.raw[:200]) for i in issues])


def _close_batch(conn, batch_id, read, loaded, rejected, status):
    conn.execute("UPDATE IMPORT_BATCH SET finished_at=?, rows_read=?, rows_loaded=?, rows_rejected=?, status=? "
                 "WHERE batch_id=?", (datetime.now().isoformat(timespec="seconds"), read, loaded, rejected, status, batch_id))
    conn.commit()


def run_import(conn, path, max_reject_rate=MAX_REJECT_RATE, today=None):
    today = today or date.today()
    cur = conn.execute("INSERT INTO IMPORT_BATCH(source_file, started_at, rows_read, rows_loaded, rows_rejected, status) "
                       "VALUES (?,?,0,0,0,'RUNNING')", (Path(path).name, datetime.now().isoformat(timespec="seconds")))
    batch_id = cur.lastrowid
    conn.commit()
    summary = dict(batch_id=batch_id, status="FAILED", rows_read=0, rows_loaded=0, rows_rejected=0,
                   inserted=0, updated=0, unchanged=0, warnings=0)
    try:
        rows = extract(path)                                   # B1, B2
    except BatchError as e:
        _log_issues(conn, batch_id, [Issue(0, "", e.code, str(e), "", "REJECT")])
        _close_batch(conn, batch_id, 0, 0, 0, "FAILED")
        return summary
    staged = stage(conn, rows)
    ctx = Context(conn, today)
    all_issues, records, rejected_rows = [], [], 0
    for row in staged:
        issues, rec = validate_row(row, ctx)
        all_issues += issues
        if rec is None:
            rejected_rows += 1
        else:
            records.append(rec)
    summary.update(rows_read=len(staged), rows_rejected=rejected_rows,
                   warnings=sum(1 for i in all_issues if i.severity == "WARN"))
    if rejected_rows / len(staged) > max_reject_rate:          # B3
        all_issues.append(Issue(0, "", "TOO_MANY_REJECTS",
                                f"{rejected_rows} of {len(staged)} rows rejected (limit {max_reject_rate:.0%}); nothing loaded", "", "REJECT"))
        _log_issues(conn, batch_id, all_issues)
        _close_batch(conn, batch_id, len(staged), 0, rejected_rows, "FAILED")
        return summary
    try:
        counts = load(conn, batch_id, records)
        _log_issues(conn, batch_id, all_issues)
        conn.commit()                                          # one transaction for the whole load
    except Exception:
        conn.rollback()
        _log_issues(conn, batch_id, all_issues)
        _close_batch(conn, batch_id, len(staged), 0, rejected_rows, "FAILED")
        raise
    loaded = sum(counts.values())
    status = "PARTIAL" if rejected_rows else "SUCCESS"
    _close_batch(conn, batch_id, len(staged), loaded, rejected_rows, status)
    summary.update(counts, status=status, rows_loaded=loaded)
    return summary


def write_error_report(conn, batch_id, path):
    """Error report for the manager / HR: one line per problem, with severity."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source_row", "field", "error_code", "severity", "message", "original_value"])
        for r in conn.execute("SELECT * FROM IMPORT_ERROR WHERE batch_id=? ORDER BY source_row, error_id", (batch_id,)):
            w.writerow([r["source_row"], r["field_name"] or "", r["error_code"],
                        "WARNING" if r["error_code"] in WARNING_CODES else "REJECTED", r["message"], r["raw_value"] or ""])


def main(argv=None):
    p = argparse.ArgumentParser(description="Import HR/Payroll employee data into ShiftSync.")
    p.add_argument("--db", default="shiftsync.db")
    p.add_argument("--file", required=True)
    p.add_argument("--init", action="store_true", help="create tables from schema.sql and seed stores/roles/rules")
    p.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    p.add_argument("--report", help="write an error report CSV for this run")
    p.add_argument("--max-reject-rate", type=float, default=MAX_REJECT_RATE)
    a = p.parse_args(argv)
    conn = connect(a.db)
    if a.init:
        init_db(conn, a.schema)
    s = run_import(conn, a.file, a.max_reject_rate)
    if a.report:
        write_error_report(conn, s["batch_id"], a.report)
    print(f"Batch {s['batch_id']}: {s['status']} | read {s['rows_read']}, loaded {s['rows_loaded']} "
          f"(new {s['inserted']}, updated {s['updated']}, unchanged {s['unchanged']}), "
          f"rejected {s['rows_rejected']}, warnings {s['warnings']}")
    return 0 if s["status"] in ("SUCCESS", "PARTIAL") else 1


if __name__ == "__main__":
    sys.exit(main())

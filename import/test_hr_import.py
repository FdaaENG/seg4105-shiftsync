"""pytest tests for the HR import (rules V01-V10, B1-B3, load rules). Run: pytest -v"""
import csv
import shutil
from datetime import date
from pathlib import Path

import pytest

import hr_import as imp
import gen_sample_data as gen

HERE = Path(__file__).resolve().parent
TODAY = date(2026, 12, 3)


@pytest.fixture
def conn(tmp_path):
    c = imp.connect(str(tmp_path / "test.db"))
    imp.init_db(c)
    yield c
    c.close()


@pytest.fixture(scope="module")
def clean_rows():
    return gen.make_clean()


def write(tmp_path, rows, name="in.csv", fields=None):
    p = tmp_path / name
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields or imp.EXPECTED_COLUMNS)
        w.writeheader(); w.writerows(rows)
    return p


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def errors(conn, batch_id):
    return [(r["source_row"], r["error_code"]) for r in
            conn.execute("SELECT * FROM IMPORT_ERROR WHERE batch_id=? ORDER BY error_id", (batch_id,))]


# ---------------------------------------------------------------- happy path and idempotence
def test_clean_file_loads_all_rows(conn):
    s = imp.run_import(conn, HERE / "hr_export_clean.csv", today=TODAY)
    assert (s["status"], s["rows_read"], s["rows_loaded"], s["rows_rejected"]) == ("SUCCESS", 60, 60, 0)
    assert count(conn, "EMPLOYEE") == 60 and count(conn, "IMPORT_ERROR") == 0
    assert count(conn, "EMPLOYEE_ROLE") >= 60


def test_second_run_changes_nothing(conn):
    imp.run_import(conn, HERE / "hr_export_clean.csv", today=TODAY)
    s = imp.run_import(conn, HERE / "hr_export_clean.csv", today=TODAY)
    assert (s["inserted"], s["updated"], s["unchanged"]) == (0, 0, 60)
    assert count(conn, "EMPLOYEE") == 60


def test_changed_row_is_updated_and_roles_replaced(conn, tmp_path, clean_rows):
    imp.run_import(conn, write(tmp_path, clean_rows), today=TODAY)
    rows = [dict(r) for r in clean_rows]
    rows[20]["hourly_rate"] = "99.00"
    rows[21]["roles"] = "Stock Clerk"                     # role set replaced
    s = imp.run_import(conn, write(tmp_path, rows, "v2.csv"), today=TODAY)
    assert (s["inserted"], s["updated"], s["unchanged"]) == (0, 2, 58)
    emp = conn.execute("SELECT employee_id, hourly_rate FROM EMPLOYEE WHERE hr_employee_id=?", (rows[20]["employee_number"],)).fetchone()
    assert emp["hourly_rate"] == 99.0
    e21 = conn.execute("SELECT employee_id FROM EMPLOYEE WHERE hr_employee_id=?", (rows[21]["employee_number"],)).fetchone()[0]
    names = [r[0] for r in conn.execute("SELECT r.role_name FROM EMPLOYEE_ROLE er JOIN ROLE r USING(role_id) WHERE er.employee_id=?", (e21,))]
    assert names == ["Stock Clerk"]


def test_missing_employees_are_not_deleted(conn, tmp_path, clean_rows):
    imp.run_import(conn, write(tmp_path, clean_rows), today=TODAY)
    imp.run_import(conn, write(tmp_path, clean_rows[:10], "small.csv"), today=TODAY)
    assert count(conn, "EMPLOYEE") == 60


# ---------------------------------------------------------------- row rules on the error file
@pytest.fixture
def error_run(conn):
    s = imp.run_import(conn, HERE / "hr_export_with_errors.csv", today=TODAY)
    with open(HERE / "hr_export_with_errors.csv", newline="") as f:
        line_of = {}
        for i, r in enumerate(csv.DictReader(f), start=2):
            line_of.setdefault(r["employee_number"], []).append(i)
    return conn, s, line_of


def test_error_file_summary(error_run):
    conn, s, _ = error_run
    assert (s["status"], s["rows_read"], s["rows_loaded"], s["rows_rejected"], s["warnings"]) == ("PARTIAL", 73, 62, 11, 2)
    assert count(conn, "EMPLOYEE") == 62


@pytest.mark.parametrize("emp_no,occurrence,code", [
    ("E2001", 0, "MISSING_FIELD"),      # V01
    ("E1005", 1, "DUPLICATE_ID"),       # V02 (second occurrence)
    ("E2003", 0, "BAD_EMAIL"),          # V03
    ("E2004", 0, "DUPLICATE_EMAIL"),    # V03
    ("E2005", 0, "BAD_DATE"),           # V04 invalid
    ("E2006", 0, "BAD_DATE"),           # V04 future
    ("E2007", 0, "BAD_VALUE"),          # V05
    ("E2008", 0, "BAD_HOURS"),          # V06
    ("E2009", 0, "UNKNOWN_STORE"),      # V07
    ("E2010", 0, "UNKNOWN_ROLE"),       # V08
    ("E2011", 0, "MISSING_LICENSE"),    # V09
    ("E2012", 0, "EXPIRED_LICENSE"),    # V09 warning
    ("E2013", 0, "BAD_PHONE"),          # V10 warning
])
def test_each_rule_fires_on_its_row(error_run, emp_no, occurrence, code):
    conn, s, line_of = error_run
    line = line_of[emp_no][occurrence]
    assert (line, code) in errors(conn, s["batch_id"])


def test_rejected_rows_not_loaded_but_warning_rows_are(error_run):
    conn, _, _ = error_run
    loaded = {r[0] for r in conn.execute("SELECT hr_employee_id FROM EMPLOYEE")}
    assert not {"E2001", "E2003", "E2004", "E2005", "E2006", "E2007", "E2008", "E2009", "E2010", "E2011"} & loaded
    assert {"E2012", "E2013"} <= loaded
    assert conn.execute("SELECT phone FROM EMPLOYEE WHERE hr_employee_id='E2013'").fetchone()[0] is None
    # the first E1005 row (valid) is kept, the repeated one is not
    assert conn.execute("SELECT COUNT(*) FROM EMPLOYEE WHERE hr_employee_id='E1005'").fetchone()[0] == 1


def test_batch_row_and_error_report(error_run, tmp_path):
    conn, s, _ = error_run
    b = conn.execute("SELECT * FROM IMPORT_BATCH WHERE batch_id=?", (s["batch_id"],)).fetchone()
    assert (b["status"], b["rows_read"], b["rows_loaded"], b["rows_rejected"]) == ("PARTIAL", 73, 62, 11)
    assert b["finished_at"] is not None
    out = tmp_path / "report.csv"
    imp.write_error_report(conn, s["batch_id"], out)
    lines = out.read_text().strip().splitlines()
    assert len(lines) == 1 + 13 and "WARNING" in out.read_text()


# ---------------------------------------------------------------- transforms and defaults
def test_transformations(conn, tmp_path, clean_rows):
    r = dict(clean_rows[0])
    r.update(email="  Mixed.Case@Example.COM ", phone="(613) 555-0142", first_name="  Ana   Maria ", status="active", max_hours="")
    imp.run_import(conn, write(tmp_path, [r]), today=TODAY)
    e = conn.execute("SELECT * FROM EMPLOYEE").fetchone()
    assert e["email"] == "mixed.case@example.com" and e["phone"] == "+16135550142"
    assert e["first_name"] == "Ana Maria" and e["employment_status"] == "ACTIVE"
    assert e["max_weekly_hours"] == 44.0              # default from MAX_WEEKLY_HOURS rule
    assert e["notify_channel"] == "EMAIL" and e["last_batch_id"] is not None


def test_first_role_is_primary_and_manager_flag(conn, tmp_path, clean_rows):
    r = dict(clean_rows[0])
    imp.run_import(conn, write(tmp_path, [r]), today=TODAY)
    prim = conn.execute("SELECT r.role_name FROM EMPLOYEE_ROLE er JOIN ROLE r USING(role_id) WHERE er.is_primary=1").fetchone()[0]
    assert prim == "Shift Lead"
    assert conn.execute("SELECT app_role FROM EMPLOYEE").fetchone()[0] == "MANAGER"


# ---------------------------------------------------------------- batch checks
def test_b1_missing_column_fails_batch(conn, tmp_path, clean_rows):
    fields = [c for c in imp.EXPECTED_COLUMNS if c != "email"]
    rows = [{k: v for k, v in r.items() if k != "email"} for r in clean_rows]
    s = imp.run_import(conn, write(tmp_path, rows, fields=fields), today=TODAY)
    assert s["status"] == "FAILED" and count(conn, "EMPLOYEE") == 0
    assert ("BAD_HEADER" in [c for _, c in errors(conn, s["batch_id"])])


def test_b1_unreadable_file_fails_batch(conn, tmp_path):
    s = imp.run_import(conn, tmp_path / "does_not_exist.csv", today=TODAY)
    assert s["status"] == "FAILED"


def test_b2_empty_file_fails_batch(conn, tmp_path):
    s = imp.run_import(conn, write(tmp_path, []), today=TODAY)
    assert s["status"] == "FAILED" and "EMPTY_FILE" in [c for _, c in errors(conn, s["batch_id"])]


def test_b3_too_many_rejects_loads_nothing(conn, tmp_path, clean_rows):
    rows = [dict(r) for r in clean_rows[:10]]
    for r in rows[:3]:                                  # 30% rejected
        r["store_name"] = "Nowhere"
    s = imp.run_import(conn, write(tmp_path, rows), today=TODAY)
    assert s["status"] == "FAILED" and s["rows_loaded"] == 0 and count(conn, "EMPLOYEE") == 0
    codes = [c for _, c in errors(conn, s["batch_id"])]
    assert "TOO_MANY_REJECTS" in codes and codes.count("UNKNOWN_STORE") == 3


def test_b3_threshold_is_configurable(conn, tmp_path, clean_rows):
    rows = [dict(r) for r in clean_rows[:10]]
    for r in rows[:3]:
        r["store_name"] = "Nowhere"
    s = imp.run_import(conn, write(tmp_path, rows), max_reject_rate=0.5, today=TODAY)
    assert s["status"] == "PARTIAL" and count(conn, "EMPLOYEE") == 7


# ---------------------------------------------------------------- load rules
def test_failed_load_rolls_back(conn, tmp_path, clean_rows, monkeypatch):
    real = imp.load
    def boom(c, batch_id, records):
        real(c, batch_id, records[:5])
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(imp, "load", boom)
    with pytest.raises(RuntimeError):
        imp.run_import(conn, write(tmp_path, clean_rows), today=TODAY)
    assert count(conn, "EMPLOYEE") == 0 and count(conn, "EMPLOYEE_ROLE") == 0   # nothing half-loaded
    assert conn.execute("SELECT status FROM IMPORT_BATCH").fetchone()[0] == "FAILED"


def test_import_log_tables_in_schema(conn):
    assert count(conn, "STORE") == 3 and count(conn, "ROLE") == 5

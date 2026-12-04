"""Constraint and importer-to-CLI integration tests for the weekly solver."""
from collections import Counter
from contextlib import closing
from datetime import date, time, timedelta
from importlib import import_module
from pathlib import Path

import pytest

from scheduler.__main__ import main
from scheduler.demo import DEMO_STORE, demo_database
from scheduler.inputs import Demand, Week, load_week, open_database
from scheduler.solver import solve

IMPORTER = import_module("import.hr_import")
SAMPLE = Path(__file__).resolve().parents[1] / "import" / "hr_export_clean.csv"
MONDAY = date(2026, 12, 7)


@pytest.fixture(name="roster")
def fixture_roster(tmp_path):
    """Import the checked-in fictional HR file into a temporary database."""
    path = tmp_path / "roster.db"
    with closing(IMPORTER.connect(path)) as conn:
        IMPORTER.init_db(conn)
        result = IMPORTER.run_import(conn, SAMPLE, today=MONDAY)
        assert result["status"] == "SUCCESS"
        assert result["rows_loaded"] == 60
    return path


@pytest.fixture(name="demo")
def fixture_demo(roster):
    """Expose a disposable database containing the synthetic schedule inputs."""
    with closing(open_database(roster)) as source, demo_database(source) as conn:
        yield conn


def test_week_from_hr_import(demo):
    """Check all 21 demands and audit the assignments against source records."""
    week = load_week(demo, DEMO_STORE, MONDAY)
    result = solve(week)
    assert result.status == "OPTIMAL"
    assert len(week.limits) == 19
    assert len(week.demands) == 21
    assert set(demand.day for demand in week.demands) == {
        MONDAY + timedelta(days=day) for day in range(7)
    }
    assert Counter(demand for demand, _ in result.assignments) == dict.fromkeys(week.demands, 1)
    assert len({(demand.day, employee) for demand, employee in result.assignments}) == 21
    hours = Counter()
    for demand, employee in result.assignments:
        row = demo.execute("""
            SELECT e.employment_status, e.max_weekly_hours, s.store_name,
                   r.requires_license, er.license_number, er.license_expiry
            FROM EMPLOYEE e JOIN STORE s USING(store_id)
            JOIN EMPLOYEE_ROLE er USING(employee_id) JOIN ROLE r USING(role_id)
            WHERE employee_id = ? AND role_name = ?
            """, (employee, demand.role)).fetchone()
        assert row["store_name"] == DEMO_STORE and row["employment_status"] == "ACTIVE"
        if row["requires_license"]:
            assert row["license_number"] and date.fromisoformat(row["license_expiry"]) >= demand.day
        hours[employee] += demand.paid
        assert hours[employee] <= min(4400, row["max_weekly_hours"] * 100)


def test_role_status_licence_and_time_off(demo):
    """Make only one pharmacist eligible on Monday and inspect candidate IDs."""
    def monday_pharmacists():
        week = load_week(demo, DEMO_STORE, MONDAY)
        return next(ids for demand, ids in zip(week.demands, week.candidates, strict=True)
                    if demand.day == MONDAY and demand.role == "Pharmacist")

    employees = {row["hr_employee_id"]: row["employee_id"] for row in demo.execute(
        "SELECT hr_employee_id, employee_id FROM EMPLOYEE"
    )}
    first, second, third = (employees[key] for key in ("E1002", "E1003", "E1004"))
    assert set(monday_pharmacists()) == {first, third}
    demo.execute("UPDATE EMPLOYEE SET employment_status='TERMINATED' WHERE employee_id=?",
                 (third,))
    assert monday_pharmacists() == (first,)
    demo.execute("UPDATE TIME_OFF_REQUEST SET status='PENDING'")
    assert set(monday_pharmacists()) == {first, second}
    demo.execute("UPDATE EMPLOYEE_ROLE SET license_expiry='2026-12-06' WHERE employee_id=?",
                 (first,))
    assert monday_pharmacists() == (second,)
    demo.execute("UPDATE EMPLOYEE_ROLE SET license_number=NULL WHERE employee_id=?", (second,))
    assert monday_pharmacists() == ()
    assert solve(load_week(demo, DEMO_STORE, MONDAY)).status == "INFEASIBLE"


@pytest.mark.parametrize("change", [
    "end_time='16:59'",
    "effective_to='2026-12-06'",
    "effective_from='2026-12-08'",
    "availability_type='UNAVAILABLE'",
])
def test_availability_requires_full_effective_window(demo, change):
    """Exclude a pharmacist with insufficient or unavailable Monday hours."""
    employee = demo.execute(
        "SELECT employee_id FROM EMPLOYEE WHERE hr_employee_id='E1002'"
    ).fetchone()[0]
    demo.execute(f"UPDATE AVAILABILITY SET {change} WHERE employee_id=?", (employee,))
    assert all(employee not in ids for ids in load_week(demo, DEMO_STORE, MONDAY).candidates)


def test_unavailability_overrides_preference(demo):
    """A partial unavailable window overrides a full preferred window."""
    demo.execute("UPDATE AVAILABILITY SET availability_type='PREFERRED'")
    demo.execute("""
        INSERT INTO AVAILABILITY
            (employee_id, day_of_week, start_time, end_time, availability_type,
             effective_from, submitted_at)
        SELECT employee_id, 1, '12:00', '13:00', 'UNAVAILABLE', '2026-12-07', '2026-12-01'
        FROM EMPLOYEE WHERE hr_employee_id='E1002'
        """)
    employee = demo.execute(
        "SELECT employee_id FROM EMPLOYEE WHERE hr_employee_id='E1002'"
    ).fetchone()[0]
    assert all(employee not in ids for ids in load_week(demo, DEMO_STORE, MONDAY).candidates)


def _week(days, *, cap=5600, rest=0, consecutive=7):
    demands = tuple(Demand(MONDAY + timedelta(days=day), "Day", "Cashier",
                           time(9), time(17), 800, 1, 1) for day in days)
    return Week("America/Toronto", demands, ((1,),) * len(demands), {1: cap}, rest, consecutive)


@pytest.mark.parametrize("week", [
    _week([0, 1], cap=1599),
    _week([0, 0]),
    _week([0, 1], rest=1601),
    _week(range(7), consecutive=6),
])
def test_joint_constraints_make_covered_slots_infeasible(week):
    """Individual candidates cannot violate hours, overlap, rest or consecutive-day rules."""
    result = solve(week)
    assert result.status == "INFEASIBLE"
    assert not result.assignments


def test_exact_hour_and_rest_boundaries():
    """The weekly paid-hour cap and minimum rest are inclusive."""
    result = solve(_week([0, 1], cap=1600, rest=1600))
    assert result.status == "OPTIMAL"
    assert len(result.assignments) == 2


def test_cli_demo_and_missing_staffing(roster, capsys):
    """Display a weekly schedule and preserve the source database."""
    args = ["--db", str(roster), "--week", MONDAY.isoformat()]
    assert main([*args, "--demo"]) == 0
    output = capsys.readouterr().out
    assert "OPTIMAL" in output and "21 assignments" in output
    assert "load through solution" in output
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    assert "No staffing requirements" in capsys.readouterr().err

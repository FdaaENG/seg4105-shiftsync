# ShiftSync

**Constraint-Based Employee Scheduling System**  
SEG4105 term project · Phase 2: Design Deliverables · Group: 19

## Overview

ShiftSync is a scheduling application for a three-store retail and pharmacy chain with approximately 60 employees. It uses constraint programming with Google OR-Tools CP-SAT to generate weekly employee schedules.

Schedules account for employee availability, time-off requests, roles and skills, required staffing, and working-hour limits. Managers review and edit draft schedules before publishing. Employees can view their shifts and receive updates.

## Project Objectives

- Reduce schedule creation time from approximately six hours to under one hour per store per week.
- Eliminate hard-rule violations in published schedules.
- Reduce overtime costs by 15%.

## Key Capabilities

- Generate weekly schedules while considering staffing and employee constraints.
- Let managers review and edit schedules before publication.
- Let employees view their shifts and receive schedule updates.

## Technology

-  
- 

## Repository Structure

```text

```

## Project Details

- **Budget:** 
- **Timeline:** 

## Phase 2 scheduling prototype

From the repository root, with Python 3.14 (the version used for verification):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-solver.txt
python import/hr_import.py --init --db import/solver-demo.db --file import/hr_export_clean.csv
python -m scheduler --db import/solver-demo.db --store "Downtown Pharmacy" --week 2026-12-07 --demo
```

Use a fresh database path for `--init`. The demo prints a Monday-to-Sunday schedule
and three timings using the fictional HR roster. The solver opens SQLite read-only.
`--demo` replaces scheduling inputs for Downtown Pharmacy on a disposable in-memory
copy. It creates one 09:00–17:00 shift per day, with eight paid hours and exactly one
Pharmacist, Cashier, and Stock Clerk per shift. Demo availability covers those shift
hours every day except for E1002, who is available on Monday only. E1003 has approved
Monday time off for the sample week. The fixture uses the sample HR roles, licences,
employment status, and hour limits as imported.

Omit `--demo` when using a database with populated `SHIFT_DEFINITION`,
`STAFFING_REQUIREMENT`, `AVAILABILITY`, and any applicable `TIME_OFF_REQUEST` rows.
Week-specific staffing overrides matching recurring requirements. A shift needs full
coverage by effective AVAILABLE/PREFERRED windows, and overlapping UNAVAILABLE
windows and approved time off block assignment. Employees with no positive
availability are ineligible. Licences must be valid through the local shift date.

The prototype enforces minimum and optional maximum staffing, prevents overlapping
assignments, and applies employee weekly limits and applicable hard rules for weekly
hours, rest, and consecutive working days. It uses same-day shifts and local wall
times. Rest and consecutive-day checks apply within the requested week. Contract
hours and soft rules are outside the model. The objective minimizes assignment
count subject to coverage. The CLI returns 0 for a solution, 1 for proven
infeasibility, 2 for an input error, and 3 for other solver outcomes.

```powershell
python -m pylint --persistent=n scheduler tests/test_solver.py
python -m pytest -q import/test_hr_import.py
python -m pytest -q --cov=scheduler --cov=hr_import --cov-branch --cov-report=term-missing
```

See [Sections 11.1 and 11.2](reports/sections-11.1-11.2.md) for the verification
commands, results, and benchmark scope.

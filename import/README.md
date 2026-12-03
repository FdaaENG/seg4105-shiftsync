# ShiftSync HR/Payroll import (Process 1.0)

Schema-on-write ETL that loads employee data from an HR/Payroll CSV into the ShiftSync database,
following Sections 12.1.3 (rules) and 12.2 (pipeline) of the Phase 2 report.

## Repository layout
```
data/schema.sql              14-table schema (SQLite for tests, PostgreSQL target)
import/hr_import.py          the importer (Python 3, standard library only)
import/gen_sample_data.py    makes the two sample files (fictional data, fixed random seed)
import/hr_export_clean.csv   60 employees, 3 stores: loads with no errors
import/hr_export_with_errors.csv   same 60 + 13 problem rows, one per rule (V01-V10)
import/test_hr_import.py     29 pytest tests
```

## Quick start (for Member 2)
```
cd import
python hr_import.py --init --db test.db --file hr_export_clean.csv
```
`--init` creates the tables from `../data/schema.sql` and adds placeholder stores, roles and rules.
After this, `test.db` holds 60 employees and their roles, ready for the solver prototype:
`EMPLOYEE` (active employees, contract hours, max weekly hours), `EMPLOYEE_ROLE` (roles and licences), `STORE`, `ROLE`.
Only schedule employees with `employment_status = 'ACTIVE'` and skip pharmacist licences that have expired.

Try the error file and get the manager's error report:
```
python hr_import.py --init --db test2.db --file hr_export_with_errors.csv --report errors.csv
```
Expected: `PARTIAL | read 73, loaded 62, rejected 11, warnings 2`.

## Tests
```
pip install pytest pytest-cov
pytest -v
pytest --cov=hr_import --cov-report=term-missing     # 29 tests, 90% line coverage
```

## Behaviour in one paragraph
Each run writes an `IMPORT_BATCH` row. Rows are read into a temporary staging table, checked by rules
V01-V10, transformed, and loaded with an idempotent upsert on `hr_employee_id` in one transaction. Problems go to
`IMPORT_ERROR` (`source_row` = line number in the file, header = line 1). More than 20% rejected rows, a missing
column, an unreadable file or an empty file makes the batch FAILED and loads nothing. Running the same file
twice changes nothing. Employees missing from a file are never deleted.

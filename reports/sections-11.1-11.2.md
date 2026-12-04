# 11.1 Static Code Analysis

Pylint 4.1.5 was run with its default checks on Windows using Python 3.14.7.
The scheduling package and its tests scored **10.00/10** with no reported
diagnostics. During development, the employee constraint code was simplified
by extracting the consecutive-day calculation. Fixture naming, line lengths,
and line endings were also corrected. The staffing demand dataclass has a
local suppression for Pylint's seven-attribute threshold because its eight
fields represent the dated shift and its staffing bounds.
[Solver Pylint output](11.1-solver-pylint.txt)

The existing HR importer, sample generator, and tests scored **6.62/10** as a
group. Pylint reported 35 branches and 96 statements in the importer row
validator, an implicit file encoding, and exception wrapping without explicit
chaining. Other findings included long lines, missing docstrings, fixture-name
shadowing, and an unused import. These findings were recorded as the baseline
for the existing HR code. The import sources and schema were reused as checked in.
[HR Pylint output](11.1-hr-pylint.txt)

```powershell
python -m pylint --persistent=n scheduler tests/test_solver.py
python -m pylint --persistent=n import/hr_import.py import/gen_sample_data.py import/test_hr_import.py
```

# 11.2 Dynamic Code Analysis

With pytest 9.2.0, all **29 existing HR import tests passed** in 6.62 seconds.
The combined run passed **42 tests** in 12.74 seconds, including **13 solver
tests**. The combined coverage score was **89%** with branch measurement
enabled using pytest-cov 7.1.0 and coverage.py 7.18.0. The CP-SAT model module
recorded **99%** and the SQLite input module **90%** on that measure.
The coverage log lists missing lines and partial branches.
[HR test output](11.2-hr-pytest.txt) · [Coverage output](11.2-coverage.txt)

The integration tests use the existing importer to load the fictional HR file
into temporary SQLite databases. They check store and active status, role and
licence eligibility, full availability windows and unavailable overrides,
approved versus pending time off, exact coverage, and paid weekly hours.
Unit cases verify that overlap, insufficient rest, excess consecutive days,
and weekly hour violations can make the model infeasible even when each slot
has a candidate. A CLI test verifies schedule output and confirms the demo
preserves the source database.

```powershell
python -m pytest -q import/test_hr_import.py
python -m pytest -q --cov=scheduler --cov=hr_import --cov-branch --cov-report=term-missing
```

## One-week schedule and performance

The demo used OR-Tools 9.15.6755 with one search worker. Importing the clean
sample loaded 60 records with zero rejections and zero warnings. Downtown
Pharmacy had 19 active employees. For December 7–13, 2026, the solver returned
`OPTIMAL` and filled all **21 requirements**, with one Pharmacist, Cashier,
and Stock Clerk on each of the seven synthetic shifts.
[Schedule output](11.2-demo-schedule.txt)

Five fresh CLI processes completed in **2.514–3.663 seconds**, including Python
startup, module imports, database loading, model construction, solving, and
output. The median was **2.813 seconds**. Solver-reported CP-SAT time was
**0.024–0.045 seconds**. All five runs met the **under-five-minute** requirement
for this one-store, one-week fixture. The measurement excludes the separate
HR import. The fixture uses same-day shifts and applies rest and consecutive-day
limits within the selected week.
[Raw timing measurements](11.2-timing.txt)

Run from the repository root using a fresh database path.

```powershell
python import/hr_import.py --init --db import/solver-demo.db --file import/hr_export_clean.csv
$run = { python -m scheduler --db import/solver-demo.db --store 'Downtown Pharmacy' --week 2026-12-07 --demo }
& $run
1..5 | ForEach-Object {
    $elapsed = Measure-Command { $script:sample = & $run }
    if ($LASTEXITCODE -ne 0) { throw "Demo failed" }
    "Run $_ | CLI process: $($elapsed.TotalSeconds.ToString('F6')) s | $($sample[-1])"
}
```

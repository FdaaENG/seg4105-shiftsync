"""Build and solve a weekly hard-constraint scheduling model."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import combinations
from time import perf_counter

from ortools.sat.python import cp_model

from scheduler.inputs import Demand


@dataclass(frozen=True)
class Result:
    """Solver outcome, dated assignments and measured runtime."""

    status: str
    assignments: tuple[tuple[Demand, int], ...]
    solve_seconds: float
    elapsed_seconds: float


def _limit_consecutive_days(model, slots, maximum):
    daily = defaultdict(list)
    for demand, chosen in slots:
        daily[demand.day].append(chosen)
    worked = {}
    for day, choices in daily.items():
        worked[day] = model.new_bool_var(f"worked_{day}")
        model.add_max_equality(worked[day], choices)
    first_day = min(daily)
    monday = first_day - timedelta(days=first_day.weekday())
    for first in range(7 - maximum):
        window = [worked.get(monday + timedelta(days=offset), 0)
                  for offset in range(first, first + maximum + 1)]
        model.add(sum(window) <= maximum)


def _limit_employee(model, slots, limit, week):
    model.add(sum(demand.paid * chosen for demand, chosen in slots) <= limit)
    ordered = sorted(slots, key=lambda slot: (slot[0].day, slot[0].start))
    rest = timedelta(seconds=week.rest * 36)
    for (left, left_var), (right, right_var) in combinations(ordered, 2):
        gap = datetime.combine(right.day, right.start) - datetime.combine(left.day, left.end)
        if gap < rest:
            model.add_at_most_one(left_var, right_var)

    if week.consecutive < 7:
        _limit_consecutive_days(model, slots, week.consecutive)


def solve(week):
    """Return a feasible schedule or the explicit CP-SAT outcome."""
    started = perf_counter()
    model = cp_model.CpModel()
    by_employee = defaultdict(list)
    choices = []
    for index, (demand, eligible) in enumerate(zip(week.demands, week.candidates, strict=True)):
        coverage = []
        for employee in eligible:
            chosen = model.new_bool_var(f"slot_{index}_employee_{employee}")
            coverage.append(chosen)
            by_employee[employee].append((demand, chosen))
            choices.append((demand, employee, chosen))
        model.add(sum(coverage) >= demand.minimum)
        if demand.maximum is not None:
            model.add(sum(coverage) <= demand.maximum)
    for employee, slots in by_employee.items():
        _limit_employee(model, slots, week.limits[employee], week)

    # When demand allows a range, prefer meeting it with fewer assignments.
    model.minimize(sum(chosen for _, _, chosen in choices))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 295
    status = solver.solve(model)
    assignments = ()
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        assignments = tuple((demand, employee) for demand, employee, chosen in choices
                            if solver.value(chosen))
    return Result(solver.status_name(status), assignments, solver.wall_time,
                  perf_counter() - started)

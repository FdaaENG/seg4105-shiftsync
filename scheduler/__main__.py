"""Command-line entry point for a single store-week."""
import argparse
from contextlib import closing
from datetime import date
import sqlite3
from time import perf_counter

from scheduler.demo import DEMO_STORE, demo_database
from scheduler.inputs import load_week, open_database
from scheduler.solver import solve


def main(argv=None):
    """Display the schedule and timings, and return a status-specific exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--store", default=DEMO_STORE)
    parser.add_argument("--week", required=True, type=date.fromisoformat, metavar="YYYY-MM-DD")
    parser.add_argument("--demo", action="store_true",
                        help="use synthetic Downtown scheduling data")
    args = parser.parse_args(argv)
    if args.demo and args.store != DEMO_STORE:
        parser.error(f"--demo requires {DEMO_STORE}")

    started = perf_counter()
    try:
        with closing(open_database(args.db)) as source:
            if args.demo:
                with demo_database(source) as synthetic:
                    week = load_week(synthetic, args.store, args.week)
            else:
                week = load_week(source, args.store, args.week)
        result = solve(week)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(2, f"Input error: {error}\n")

    elapsed = perf_counter() - started
    print(f"{args.store} | week of {args.week} | {week.timezone} | {result.status}")
    print(f"{len(week.limits)} active employees | {len(week.demands)} requirements | "
          f"{len(result.assignments)} assignments")
    for demand, employee in result.assignments:
        print(f"{demand.day}  {demand.start:%H:%M}-{demand.end:%H:%M}  "
              f"{demand.shift}  {demand.role}  employee #{employee}")
    print(f"CP-SAT {result.solve_seconds:.6f} s | "
          f"model and solve {result.elapsed_seconds:.6f} s | "
          f"load through solution {elapsed:.6f} s")
    if result.status == "INFEASIBLE":
        print("No schedule satisfies all hard constraints.")
        return 1
    return 0 if result.status in ("OPTIMAL", "FEASIBLE") else 3


if __name__ == "__main__":
    raise SystemExit(main())

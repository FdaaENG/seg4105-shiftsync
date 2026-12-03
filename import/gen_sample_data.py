#!/usr/bin/env python3
"""Generates synthetic HR/Payroll extracts for testing (all names and numbers are fictional)."""
import csv
import random
from hr_import import EXPECTED_COLUMNS

rng = random.Random(4105)
FIRST = ["Amira", "Liam", "Sofia", "Noah", "Maya", "Ethan", "Priya", "Lucas", "Chloe", "Omar", "Hana", "Jack", "Zara",
         "Mateo", "Ines", "Daniel", "Leila", "Owen", "Nadia", "Samuel", "Yuki", "Ava", "Hugo", "Fatima", "Ben", "Elena",
         "Kofi", "Ruth", "Tariq", "Isla", "Marcus", "Aisha", "Felix", "Grace", "Ivan", "Julia", "Kwame", "Lena", "Mohamed", "Nora"]
LAST = ["Haddad", "Chen", "Okafor", "Tremblay", "Singh", "Martin", "Nguyen", "Roy", "Silva", "Cohen", "Kim", "Murphy",
        "Ali", "Lavoie", "Ahmed", "Fraser", "Gagnon", "Patel", "Bouchard", "Reid", "Santos", "Wong", "Diallo", "Hart", "Ivanov"]
STORES = ["Downtown Pharmacy", "Westside Pharmacy", "Eastgate Retail"]

# per store: (roles, contract_type, hours options, hourly rate range, is_manager)
PLAN = [
    ("Shift Lead", "Full-time", [40], (27, 30), "Y", 1),
    ("Pharmacist", "Full-time", [37.5, 40], (58, 66), "N", 3),
    ("Pharmacy Technician;Cashier", "Part-time", [24, 32, 37.5], (23, 27), "N", 3),
    ("Cashier", "Part-time", [16, 20, 24, 28, 32], (16.5, 19), "N", 6),
    ("Cashier;Stock Clerk", "Part-time", [16, 20, 24], (16.5, 19), "N", 3),
    ("Stock Clerk", "Casual", [8, 12, 16], (16.5, 18), "N", 4),
]


def make_clean():
    rows, n = [], 1000
    for store in STORES:
        for roles, ctype, hours, (lo, hi), mgr, count in PLAN:
            for _ in range(count):
                n += 1
                fn, ln = rng.choice(FIRST), rng.choice(LAST)
                licensed = roles.startswith("Pharmacist")
                rows.append({
                    "employee_number": f"E{n}", "first_name": fn, "last_name": ln,
                    "email": f"{fn}.{ln}.{n}@shiftsync-demo.example".lower(),
                    "phone": f"613-555-{rng.randint(100, 199):04d}",
                    "hire_date": f"{rng.randint(2015, 2025)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                    "status": "Leave" if n == 1007 else ("Terminated" if n == 1040 else "Active"),
                    "contract_type": ctype, "contract_hours": rng.choice(hours),
                    "max_hours": 44 if ctype == "Full-time" and n % 2 else "",
                    "hourly_rate": f"{rng.uniform(lo, hi):.2f}", "store_name": store, "roles": roles,
                    "license_number": f"PH-{rng.randint(100000, 999999)}" if licensed else "",
                    "license_expiry": f"{rng.choice([2027, 2028])}-{rng.randint(1, 12):02d}-28" if licensed else "",
                    "is_manager": mgr})
    return rows


def bad_rows(clean):
    base = dict(clean[3])  # a valid template row
    def row(**kw):
        r = dict(base); r.update(kw); return r
    return [
        row(employee_number="E2001", email=""),                                                   # V01 missing email
        row(employee_number="E1005", email="dup.id@shiftsync-demo.example"),                      # V02 duplicate employee_number
        row(employee_number="E2003", email="not-an-email"),                                       # V03 bad email
        row(employee_number="E2004", email=clean[9]["email"]),                                    # V03 duplicate email
        row(employee_number="E2005", email="e2005@shiftsync-demo.example", hire_date="2022-13-40"),  # V04 bad date
        row(employee_number="E2006", email="e2006@shiftsync-demo.example", hire_date="2030-01-01"),  # V04 future hire date
        row(employee_number="E2007", email="e2007@shiftsync-demo.example", status="Retired"),    # V05 bad status
        row(employee_number="E2008", email="e2008@shiftsync-demo.example", contract_hours=50, max_hours=40),  # V06 hours
        row(employee_number="E2009", email="e2009@shiftsync-demo.example", store_name="Northgate Pharmacy"),  # V07 store
        row(employee_number="E2010", email="e2010@shiftsync-demo.example", roles="Barista"),     # V08 role
        row(employee_number="E2011", email="e2011@shiftsync-demo.example", roles="Pharmacist", license_number="", license_expiry=""),  # V09 missing
        row(employee_number="E2012", email="e2012@shiftsync-demo.example", roles="Pharmacist", license_number="PH-123456", license_expiry="2025-01-31"),  # V09 expired (warning)
        row(employee_number="E2013", email="e2013@shiftsync-demo.example", phone="12-34"),       # V10 bad phone (warning)
    ]


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=EXPECTED_COLUMNS); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    clean = make_clean()
    write("hr_export_clean.csv", clean)
    write("hr_export_with_errors.csv", clean + bad_rows(clean))
    print(len(clean), "clean rows;", len(clean) + 13, "rows in the error file")

#!/usr/bin/env python3
"""Generates schema.sql, data_dictionary.csv and the ERD sources from model.py (single source of truth).

Run from anywhere:  python data/tools/generate.py          (add --render to also draw PNG/SVG with Graphviz)
Edit model.py, run this script, and the SQL, dictionary and ERDs stay in sync.
"""
import csv
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
sys.path.insert(0, str(HERE))
from model import T, FK, CHECKS, ORDER  # noqa: E402

COL = {"D1": "#e8f1fb", "D2": "#fdf1d8", "D3": "#ece6f7", "D4": "#e4f3e6", "D5": "#fbe4e4", "D6": "#e6f4f4"}
HDR = {"D1": "#9dc3e8", "D2": "#f0c870", "D3": "#bfaee6", "D4": "#98d1a0", "D5": "#eea5a5", "D6": "#9ad0d0"}


def make_sql():
    out = ["-- ShiftSync relational schema (schema-on-write). Portable SQL: runs on SQLite (prototype/tests)",
           "-- and PostgreSQL (target; replace 'INTEGER PRIMARY KEY' with 'INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY').",
           "PRAGMA foreign_keys = ON;", ""]
    for name in ORDER:
        t = T[name]; lines = []
        pks = [c[0] for c in t["cols"] if "PK" in c[2]]
        for (cn, ty, key, nul, desc) in t["cols"]:
            s = f"  {cn} {ty}"
            if len(pks) == 1 and cn == pks[0]:
                s = f"  {cn} INTEGER PRIMARY KEY"
            elif not nul:
                s += " NOT NULL"
            if "UK" in key:
                s += " UNIQUE"
            lines.append(s)
        if len(pks) > 1:
            lines.append(f"  PRIMARY KEY ({', '.join(pks)})")
        for (tb, col), par in FK.items():
            if tb == name:
                ppk = [c[0] for c in T[par]["cols"] if "PK" in c[2]][0]
                lines.append(f"  FOREIGN KEY ({col}) REFERENCES {par}({ppk})")
        for col, cond in CHECKS.get(name, []):
            lines.append(f"  CHECK ({col} {cond})")
        for k, v in t["extra"]:
            lines.append(f"  {k} {v}")
        out.append(f"-- {t['purpose']}  [DFD store {t['store']}]")
        out.append(f"CREATE TABLE {name} (\n" + ",\n".join(lines) + "\n);\n")
    out += ["CREATE INDEX idx_availability_emp ON AVAILABILITY(employee_id, day_of_week);",
            "CREATE INDEX idx_timeoff_emp_dates ON TIME_OFF_REQUEST(employee_id, start_date, end_date);",
            "CREATE INDEX idx_assignment_sched ON SHIFT_ASSIGNMENT(schedule_id);",
            "CREATE INDEX idx_assignment_emp_date ON SHIFT_ASSIGNMENT(employee_id, shift_date);"]
    (OUT / "schema.sql").write_text("\n".join(out) + "\n")


def make_csv():
    with open(OUT / "data_dictionary.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table", "dfd_store", "field", "type", "key", "nullable", "description"])
        for n in ORDER:
            for c in T[n]["cols"]:
                w.writerow([n, T[n]["store"], c[0], c[1], c[2], "YES" if c[3] else "NO", c[4]])


def node(name, compact):
    t = T[name]; s = t["store"]
    rows = [f'<TR><TD COLSPAN="3" BGCOLOR="{HDR[s]}" ALIGN="CENTER"><B>{name}</B>  <FONT POINT-SIZE="9">[{s}]</FONT></TD></TR>']
    cols = t["cols"]; hidden = 0
    if compact:
        keep, extra = [], 0
        for c in cols:
            if c[2] or extra < 2:
                keep.append(c); extra += (0 if c[2] else 1)
        hidden = len(cols) - len(keep); cols = keep
    for cn, ty, key, nul, _ in cols:
        k = key.replace(", ", ",")
        kk = f'<FONT POINT-SIZE="9"><B>{k}</B></FONT>' if k else "&nbsp;"
        nm = f"<U>{cn}</U>" if "PK" in key else cn
        ty2 = ty.replace("DECIMAL", "DEC").replace("VARCHAR", "VCHAR")
        rows.append(f'<TR><TD ALIGN="LEFT" PORT="{cn}">{kk}</TD><TD ALIGN="LEFT">{nm}</TD><TD ALIGN="LEFT"><FONT POINT-SIZE="9" COLOR="#555555">{ty2}</FONT></TD></TR>')
    if hidden:
        rows.append(f'<TR><TD></TD><TD COLSPAN="2" ALIGN="LEFT"><FONT POINT-SIZE="9" COLOR="#777777"><I>+ {hidden} more attributes</I></FONT></TD></TR>')
    return f'  {name} [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="2" BGCOLOR="{COL[s]}">{"".join(rows)}</TABLE>>];'


def make_erd(compact, path):
    L = ['digraph erd {', '  graph [rankdir=LR, splines=true, nodesep=0.35, ranksep=1.3, fontname="DejaVu Sans", pad=0.3, bgcolor=white, newrank=true];',
         '  node [shape=plain, fontname="DejaVu Sans", fontsize=10];', '  edge [color="#333333", arrowsize=0.9, penwidth=1.1];']
    L += [node(n, compact) for n in ORDER]
    nullable = {(tb, c[0]): c[3] for tb in T for c in T[tb]["cols"]}
    for (tb, col), par in FK.items():
        one = "tee" + ("odot" if nullable[(tb, col)] else "tee")
        L.append(f'  {par} -> {tb} [dir=both, arrowtail={one}, arrowhead=crowodot];')
    L.append('}')
    Path(path).write_text("\n".join(L))


if __name__ == "__main__":
    make_sql(); make_csv()
    make_erd(True, OUT / "erd_compact.dot"); make_erd(False, OUT / "erd_full.dot")
    print("wrote schema.sql, data_dictionary.csv, erd_compact.dot, erd_full.dot")
    if "--render" in sys.argv:
        for n in ("erd_compact", "erd_full"):
            subprocess.run(["dot", "-Tpng", "-Gdpi=130", str(OUT / f"{n}.dot"), "-o", str(OUT / f"{n}.png")], check=True)
            subprocess.run(["dot", "-Tsvg", str(OUT / f"{n}.dot"), "-o", str(OUT / f"{n}.svg")], check=True)
        print("rendered PNG and SVG")

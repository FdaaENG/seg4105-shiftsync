# Draws the ShiftSync data pipeline diagram (Section 12.2). Run: python3 make_pipeline.py
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

W, H = 12.6, 7.4
fig, ax = plt.subplots(figsize=(W, H)); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
FONT = "DejaVu Sans"
BLUE, YEL, GREY, PINK = "#d9e8f6", "#f6e9a2", "#eeeeee", "#fde2e2"

def panel(x0, x1, title, color):
    ax.add_patch(FancyBboxPatch((x0, 0.45), x1-x0, 6.35, boxstyle="round,pad=0,rounding_size=0.12", fc="none", ec=color, lw=1.2, ls="--" if color=="#8a6d1d" else "-"))
    ax.text((x0+x1)/2, 6.98, title, ha="center", va="center", fontsize=8.5, fontweight="bold", color=color, family=FONT)

def box(cx, cy, text, fc=BLUE, w=1.75, h=0.62, ec="#333333", style="round,pad=0,rounding_size=0.08", fs=7.3):
    ax.add_patch(FancyBboxPatch((cx-w/2, cy-h/2), w, h, boxstyle=style, fc=fc, ec=ec, lw=1.1))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, family=FONT, linespacing=1.18)
    return dict(l=(cx-w/2, cy), r=(cx+w/2, cy), t=(cx, cy+h/2), b=(cx, cy-h/2))

def arrow(p, q, color="#333333", ls="-", rad=0.0, label=None, lpos=None, lcolor=None, fs=6.6):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=9, color=color, lw=1.1, ls=ls, connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    if label:
        lx, ly = lpos if lpos else ((p[0]+q[0])/2, (p[1]+q[1])/2+0.13)
        ax.text(lx, ly, label, ha="center", va="center", fontsize=fs, color=lcolor or color, family=FONT, linespacing=1.1)

# ---- stage panels (columns) ----
cols = [(0.20,1.95),(2.30,4.05),(4.40,6.15),(6.50,8.25),(8.60,10.35),(10.70,12.45)]
panel(*cols[0], "1  SOURCES", "#8a6d1d")
panel(*cols[1], "2  INGEST & VALIDATE", "#1f4e79")
panel(*cols[3], "4  GENERATE", "#1f4e79")
panel(*cols[4], "5  PUBLISH & REPORT", "#1f4e79")
panel(*cols[5], "6  USERS", "#8a6d1d")
ax.text(5.275, 6.98, "3  STORE", ha="center", va="center", fontsize=8.5, fontweight="bold", color="#2e6b3f", family=FONT)

# ---- column 1: sources ----
hr  = box(1.075, 6.0, "HR/Payroll export\n(CSV file or API)", YEL, style="square,pad=0")
err = box(1.075, 4.2, "Rejected / warned\nrows: IMPORT_ERROR\n+ error report", PINK, h=0.80, ec="#aa3333", style="square,pad=0")
app = box(1.075, 1.3, "Employee & Manager\napps: availability,\ntime-off, swaps,\nrequirements, rules", YEL, h=0.95, style="square,pad=0")

# ---- column 2: ETL ----
e1 = box(3.175, 6.0, "1. Extract\nread file, open\nIMPORT_BATCH")
st = box(3.175, 5.1, "Staging table\n(raw rows, text)", GREY, style="square,pad=0")
e2 = box(3.175, 4.2, "2. Validate\nV01-V10, B1-B3")
e3 = box(3.175, 3.3, "3. Transform\nnormalise, map keys")
e4 = box(3.175, 2.4, "4. Load\nupsert on hr_employee_id\n(one transaction)")
iv = box(3.175, 1.3, "Form checks + DB\nconstraints (CHECK,\nFK, UNIQUE) -> D2,\nD3, D4, D6", h=0.85)
arrow(hr["r"], e1["l"]); arrow(e1["b"], st["t"]); arrow(st["b"], e2["t"]); arrow(e2["b"], e3["t"]); arrow(e3["b"], e4["t"])
arrow(e2["l"], err["r"], color="#aa3333", ls="--")
arrow(app["r"], iv["l"])

# ---- column 3: database ----
ax.add_patch(FancyBboxPatch((4.40, 0.70), 1.75, 6.05, boxstyle="round,pad=0,rounding_size=0.1", fc="#f1f8f2", ec="#2e6b3f", lw=1.3))
ax.text(5.275, 6.45, "Operational database\n(relational, 14 tables)", ha="center", va="center", fontsize=7.6, fontweight="bold", family=FONT, linespacing=1.15)
rows = [("D5  Schedules & Shifts","#eea5a5",5.55),("D6  Swap Requests","#9ad0d0",4.65),("D4  Shift Definitions\n& Scheduling Rules","#98d1a0",3.75),("D3  Staffing\nRequirements","#bfaee6",2.85),("D1  Employees, Roles\n& Contracts","#9dc3e8",1.95),("D2  Availability &\nTime-Off Requests","#f0c870",1.05)]
for t, c, y in rows:
    ax.add_patch(Rectangle((4.52, y-0.34), 1.51, 0.68, fc=c, ec="#333333", lw=1.0))
    ax.text(5.275, y, t, ha="center", va="center", fontsize=7.0, family=FONT, linespacing=1.12)
arrow(e4["r"], (4.52, 1.95))
arrow(iv["r"], (4.52, 1.05))

# ---- column 4: generate (flows upward) ----
g1 = box(7.375, 3.5, "Build model\nread D1-D4; only\nAPPROVED time-off", h=0.75)
g2 = box(7.375, 4.65, "CP-SAT solver\nhard + soft\nconstraints", h=0.75)
g3 = box(7.375, 5.8, "Hard-rule check\n(zero violations)\nwrites D5 draft", h=0.75)
arrow((6.15, 3.5), g1["l"]); arrow(g1["t"], g2["b"]); arrow(g2["t"], g3["b"])
arrow(g3["l"], (6.03, 5.55))
arrow((8.25, 5.8), (8.25, 4.65), color="#aa3333", ls="--", rad=-0.55)
ax.text(7.50, 5.22, "re-solve on\nviolation", ha="left", va="center", fontsize=6.2, color="#aa3333", family=FONT, linespacing=1.1)

# ---- column 5: publish & report ----
n1 = box(9.475, 4.2, "6.0 Notifications\nemail / SMS / push\n(contacts from D1)", h=0.75)
r1 = box(9.475, 2.5, "5.0 Review, edit\n& publish", h=0.75)
rp = box(9.475, 1.0, "7.0 Overtime &\ncoverage reports", h=0.62)
arrow((6.15, 2.7), (9.475-0.875, 2.7), label="D5 draft, D6 approved swaps", lpos=(7.375, 2.9), fs=6.2)
arrow((9.475-0.875, 2.3), (6.15, 2.3), label="published (D5)", lpos=(7.375, 2.12), fs=6.2)
arrow((6.15, 1.0), rp["l"], label="D5, D1", lpos=(7.375, 1.18), fs=6.2)
arrow(r1["t"], n1["b"], label="publish /\nchange event", lpos=(9.98, 3.35), fs=6.2)

# ---- column 6: users ----
emp = box(11.575, 4.2, "Employee\npublished schedule,\nnotifications", YEL, h=0.75, style="square,pad=0")
mgr = box(11.575, 1.8, "Manager\ndraft + conflicts,\nreports, import errors", YEL, h=0.75, style="square,pad=0")
arrow(n1["r"], emp["l"]); arrow((10.35, 2.62), (10.70, 4.05)); arrow((10.35, 2.38), (10.70, 1.95)); arrow(rp["r"], (10.70, 1.60))

ax.text(0.2, 0.2, "Solid arrows = data flow.  Dashed red = error / re-solve path.  Rules V01-V10 and B1-B3 are listed in Section 12.1.3.", fontsize=6.8, color="#555555", family=FONT, va="center")
fig.savefig("data_pipeline.png", dpi=190, bbox_inches="tight", facecolor="white")
fig.savefig("data_pipeline.svg", bbox_inches="tight", facecolor="white")
print("saved")

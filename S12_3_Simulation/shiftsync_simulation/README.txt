ShiftSync — Phase 2 Section 12.3 simulation package

CONTENTS
- monte_carlo.py: runnable simulation using 15 Section 6 activities
- activity_estimates.csv: O/M/P estimates and conventional PERT summaries
- simulation_results.csv: 100,000 simulated project duration observations
- duration_distribution.png: histogram (recommended report Figure 1)
- criticality.png: simulated criticality chart (optional report Figure 2)
- simulation_summary.txt: short plain-text summary
- summary.json: machine-readable results

INSTRUCTIONS
1. Install dependencies: pip install numpy matplotlib
2. Run: python monte_carlo.py --iterations 100000 --seed 4105
3. Paste Section_12_3_Report.md content into report Section 12.3.
4. Insert duration_distribution.png after the results table.
5. Cite the simulation as your own group's analysis; document input assumptions.

IMPORTANT
The O/M/P ranges are proposed planning assumptions, not observed outcomes.
The 49.55% on-time probability is CONDITIONAL on these assumptions.
Maintain the fixed 16-week approved baseline in the report.

"""ShiftSync Phase 2: modified-PERT Monte Carlo project duration simulation.
Run: python monte_carlo.py --iterations 100000 --seed 4105
Outputs: summary.json, simulation_results.csv, duration_distribution.png,
criticality.png, activity_estimates.csv, simulation_summary.txt.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt

# O, M, P values are proposed planning estimates in weeks, not observed data.
ACTIVITIES = {
    'A': ('Gather scheduling requirements', [], 1, 2, 3),
    'B': ('Validate rules and approve requirements', ['A'], .5, 1, 1.5),
    'C': ('System architecture and data design', ['B'], 1, 2, 3),
    'D': ('Interface and workflow design', ['B'], .5, 1, 2),
    'E': ('Design integration and approval', ['C', 'D'], .5, 1, 1.5),
    'N': ('HR data mapping and export preparation', ['B'], 1, 2, 3),
    'F': ('HR import and hard-constraint solver', ['E', 'N'], 1, 2, 3),
    'G': ('Manager interface and soft-goal optimization', ['F'], 1, 2, 3),
    'H': ('Employee interface, shift swaps and tuning', ['G'], 1, 2, 3),
    'O': ('Test planning and test-data preparation', ['E'], 1, 2, 3),
    'P': ('Notifications and reporting modules', ['F'], 1, 2, 3),
    'J': ('System and constraint testing', ['H', 'O', 'P'], .5, 1, 1.5),
    'K': ('Performance/security testing and sign-off', ['J'], .5, 1, 1.5),
    'L': ('One-store pilot and feedback', ['K'], .5, 1, 1.5),
    'M': ('Three-store rollout and go-live', ['L'], .5, 1, 1.5),
}
ORDER = list(ACTIVITIES)
BASELINE_WEEKS = 16

def run(iterations, seed):
    rng = np.random.default_rng(seed)
    durations = {}
    es, ef, predecessor_choice = {}, {}, {}
    for code, (_, preds, optimistic, most_likely, pessimistic) in ACTIVITIES.items():
        # Beta-PERT: shapes 1 + 4*(M-O)/(P-O), 1 + 4*(P-M)/(P-O).
        alpha = 1 + 4 * (most_likely - optimistic) / (pessimistic - optimistic)
        beta = 1 + 4 * (pessimistic - most_likely) / (pessimistic - optimistic)
        durations[code] = optimistic + (pessimistic - optimistic) * rng.beta(alpha, beta, size=iterations)
        if preds:
            predecessor_finishes = np.stack([ef[p] for p in preds], axis=0)
            winner = np.argmax(predecessor_finishes, axis=0)
            es[code] = np.max(predecessor_finishes, axis=0)
            predecessor_choice[code] = np.array(preds, dtype=object)[winner]
        else:
            es[code] = np.zeros(iterations)
            predecessor_choice[code] = np.full(iterations, '', dtype=object)
        ef[code] = es[code] + durations[code]

    finish = ef['M']
    # Reconstruct the controlling predecessor chain in every trial.
    critical_count = {code: 0 for code in ACTIVITIES}
    for t in range(iterations):
        node = 'M'
        while node:
            critical_count[node] += 1
            node = predecessor_choice[node][t]
    criticality = {code: critical_count[code] / iterations for code in ACTIVITIES}
    summary = {
        'iterations': iterations,
        'random_seed': seed,
        'distribution': 'Modified beta-PERT with lambda=4',
        'deadline_weeks': BASELINE_WEEKS,
        'mean_weeks': float(np.mean(finish)),
        'median_weeks': float(np.median(finish)),
        'std_dev_weeks': float(np.std(finish, ddof=1)),
        'p10_weeks': float(np.percentile(finish, 10)),
        'p50_weeks': float(np.percentile(finish, 50)),
        'p80_weeks': float(np.percentile(finish, 80)),
        'p90_weeks': float(np.percentile(finish, 90)),
        'p95_weeks': float(np.percentile(finish, 95)),
        'probability_16_weeks_or_less': float(np.mean(finish <= BASELINE_WEEKS)),
        'criticality': criticality,
    }
    return finish, durations, summary


def save_outputs(folder, finish, durations, summary):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    with (folder / 'activity_estimates.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['ID', 'Activity', 'Predecessors', 'Optimistic', 'Most_likely', 'Pessimistic', 'PERT_expected', 'PERT_variance'])
        for code, (name, preds, o, m, p) in ACTIVITIES.items():
            writer.writerow([code, name, ', '.join(preds) or '-', o, m, p, (o + 4*m + p)/6, ((p-o)/6)**2])
    with (folder / 'simulation_results.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['trial', 'total_duration_weeks'])
        for i, weeks in enumerate(finish, 1):
            writer.writerow([i, f'{weeks:.6f}'])
    plt.figure(figsize=(10, 5.6))
    plt.hist(finish, bins=65, edgecolor='white', linewidth=.35)
    plt.axvline(16, color='red', linestyle='--', linewidth=2, label='Deadline: 16 weeks')
    plt.axvline(summary['mean_weeks'], color='black', linestyle='-', linewidth=1.6, label=f"Mean: {summary['mean_weeks']:.2f} weeks")
    plt.axvline(summary['p80_weeks'], color='darkorange', linestyle=':', linewidth=2, label=f"P80: {summary['p80_weeks']:.2f} weeks")
    plt.xlabel('Simulated project completion time (weeks)')
    plt.ylabel('Number of simulation trials')
    plt.title(f"ShiftSync: project schedule risk ({summary['iterations']:,} simulations)")
    plt.legend()
    plt.grid(alpha=.2, axis='y')
    plt.tight_layout()
    plt.savefig(folder / 'duration_distribution.png', dpi=180)
    plt.close()

    names = sorted(ORDER, key=lambda c: summary['criticality'][c])
    values = [summary['criticality'][c] * 100 for c in names]
    plt.figure(figsize=(10, 6.3))
    plt.barh(names, values)
    plt.xlabel('Share of simulations on a controlling critical path (%)')
    plt.ylabel('Activity ID')
    plt.title('ShiftSync: activity criticality index')
    plt.xlim(0, 105)
    plt.grid(alpha=.2, axis='x')
    plt.tight_layout()
    plt.savefig(folder / 'criticality.png', dpi=180)
    plt.close()
    s = summary
    lines = [
        'ShiftSync - Monte Carlo schedule simulation',
        f"Iterations: {s['iterations']:,}, seed: {s['random_seed']}",
        f"Sampling: {s['distribution']}",
        f"Mean: {s['mean_weeks']:.3f} weeks; median: {s['median_weeks']:.3f} weeks",
        f"Standard deviation: {s['std_dev_weeks']:.3f} weeks",
        f"P10: {s['p10_weeks']:.3f}; P80: {s['p80_weeks']:.3f}; P90: {s['p90_weeks']:.3f}; P95: {s['p95_weeks']:.3f} weeks",
        f"P(complete <= 16 weeks): {s['probability_16_weeks_or_less']*100:.2f}%",
        'Criticality: ' + ', '.join(f"{k}={v*100:.1f}%" for k, v in sorted(s['criticality'].items())),
    ]
    (folder / 'simulation_summary.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print('\n'.join(lines))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--iterations', type=int, default=100000)
    parser.add_argument('--seed', type=int, default=4105)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    results = run(args.iterations, args.seed)
    save_outputs(args.output, *results)

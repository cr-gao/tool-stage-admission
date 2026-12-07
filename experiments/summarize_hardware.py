"""Summarize measured runs, retaining each paired seed as a replicate."""
import argparse
import json
import statistics as s
from pathlib import Path
import pandas as pd

p = argparse.ArgumentParser()
p.add_argument('root', type=Path)
a = p.parse_args()
rows = []
for manifest in sorted(a.root.glob('seed*/manifest.json')):
    m = json.loads(manifest.read_text())
    rs = [json.loads(x) for x in manifest.with_name('requests.jsonl').read_text().splitlines()]
    workers = [t['worker'] for r in rs for t in r['tool_records']]
    events = sorted([(w['start_mono_s'], 1) for w in workers] + [(w['end_mono_s'], -1) for w in workers])
    active = peak = 0
    for _, delta in events:
        active += delta
        peak = max(peak, active)
    rows.append({'run': manifest.parent.name, 'seed': m['seed'], 'k': m['k'],
                 **m['summary'], 'nr_throttled': m['monitor']['nr_throttled'],
                 'peak_worker_overlap': peak,
                 'worker_wall_s': s.mean(w['wall_s'] for w in workers),
                 'worker_cpu_s': s.mean(w['cpu_s'] for w in workers),
                 'llm_wall_s': s.mean(r['llm_s'] for r in rs),
                 'scheduled_p95_s': float(pd.Series([r['scheduled_latency_s'] for r in rs]).quantile(.95)),
                 'max_generator_lag_s': max(r['generator_lag_s'] for r in rs)})
df = pd.DataFrame(rows)
df.to_csv(a.root.parent / 'summary.csv', index=False)
print(df[['seed','k','n_correct','p50_s','p95_s','scheduled_p95_s','peak_worker_overlap','worker_wall_s','worker_cpu_s','nr_throttled']].to_string(index=False))
print('\nMeans across runs (not pooled quantiles):')
print(df.groupby('k')[['p50_s','p95_s','worker_wall_s','worker_cpu_s','llm_wall_s','mean_tool_queue_s']].mean().to_string())

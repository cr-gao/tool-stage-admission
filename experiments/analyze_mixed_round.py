"""Per-class latency and tool accounting for a completed mixed-workload round."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def analyze(root):
    rows = []
    for p in sorted(root.glob('*/manifest.json')):
        if p.parent.name.startswith('warmup_'):
            continue
        m = json.loads(p.read_text())
        recs = [json.loads(x) for x in p.with_name('requests.jsonl').read_text().splitlines()]
        for cls in ['all'] + sorted({r['workload_class'] for r in recs}):
            subset = [r for r in recs if cls == 'all' or r['workload_class'] == cls]
            workers = [t['worker'] for r in subset for t in r['tool_records']]
            rows.append(dict(run=p.parent.name, pattern=m['pattern'], seed=m['seed'], k=m['k'], workload_class=cls,
                             n=len(subset), correct=sum(r['correct'] for r in subset), errors=sum(r['error'] is not None for r in subset),
                             p50_s=float(np.median([r['scheduled_latency_s'] for r in subset])),
                             p95_s=float(np.percentile([r['scheduled_latency_s'] for r in subset],95)),
                             mean_n_wait_s=float(np.mean([r['admit_mono_s']-r['wake_mono_s'] for r in subset])),
                             mean_k_wait_s=float(np.mean([r['tool_queue_s'] for r in subset])),
                             mean_llm_s=float(np.mean([r['llm_s'] for r in subset])),
                             worker_wall_s=float(np.mean([w['wall_s'] for w in workers])),
                             worker_cpu_s=float(np.mean([w['cpu_s'] for w in workers])),
                             run_throttled=m['monitor']['nr_throttled'], run_cpu_equivalents=m['monitor']['cpu_cores_used']))
    df = pd.DataFrame(rows)
    df.to_csv(root / 'class_summary.csv', index=False)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    patterns = ['heavy','shuffled','bursty']
    for ax, cls in zip(axes, ['small','large']):
        for k, color, offset in [(64,'#4c78a8',-.12),(20,'#e67722',.12)]:
            for i, pattern in enumerate(patterns):
                values = df[(df.workload_class==cls)&(df.k==k)&(df.pattern==pattern)].p95_s
                if len(values):
                    ax.scatter([i+offset]*len(values),values,color=color,alpha=.55,s=30)
                    ax.plot([i+offset-.07,i+offset+.07],[values.mean()]*2,color=color,lw=3)
            ax.plot([],[],color=color,label=f'K={k}')
        ax.set(title=f'{cls.capitalize()} requests',xticks=range(3),xticklabels=['All heavy','50/50 shuffled','50/50 clustered'],ylabel='Scheduled-arrival p95 (seconds)')
        ax.set_ylim(bottom=0)
        ax.grid(axis='y',alpha=.2)
        ax.legend()
    fig.suptitle('Fixed N=48, 20 requests/s, pandas 2.3.3\nDots: individual seeds; bars: mean of two run p95s')
    fig.savefig(root / 'class_p95.png', dpi=160)
    plt.close(fig)
    # Align actual worker activity and cumulative throttling to scheduled arrivals.
    fig, axes = plt.subplots(3, 2, figsize=(11, 8), sharex=True, constrained_layout=True)
    for col, k in enumerate([64, 20]):
        tag = f'bursty_s1_K{k}'
        recs = [json.loads(x) for x in (root / tag / 'requests.jsonl').read_text().splitlines()]
        origin = min(r['scheduled_mono_s'] for r in recs)
        for cls, color in [('small', '#4c78a8'), ('large', '#e67722')]:
            subset = [r for r in recs if r['workload_class'] == cls]
            axes[0, col].scatter([r['scheduled_mono_s']-origin for r in subset],
                                 [r['scheduled_latency_s'] for r in subset], s=7, color=color, label=cls)
        events = sorted((w[key]-origin, delta) for r in recs for t in r['tool_records']
                        for w in [t['worker']] for key, delta in [('start_mono_s',1),('end_mono_s',-1)])
        axes[1, col].step([e[0] for e in events], np.cumsum([e[1] for e in events]), where='post')
        samples = [json.loads(x) for x in (root / f'telemetry_{tag}' / 'cgroup.jsonl').read_text().splitlines()]
        samples = [s for s in samples if s['monotonic_s'] >= origin and s.get('cpu.stat')]
        counts = [int(dict(line.split() for line in s['cpu.stat'].splitlines())['nr_throttled']) for s in samples]
        axes[2, col].plot([s['monotonic_s']-origin for s in samples], np.array(counts)-counts[0])
        axes[0, col].set_title(f'K={k}')
        axes[0, col].legend()
        axes[2, col].set_xlabel('Seconds since first scheduled arrival')
    for row, label in enumerate(['Request latency (s)', 'Active tool workers', 'Cumulative throttled periods']):
        ymax = max(ax.get_ylim()[1] for ax in axes[row])
        for ax in axes[row]:
            ax.set_ylim(0, ymax)
            ax.set_ylabel(label)
            ax.grid(alpha=.2)
    fig.suptitle('Clustered 50/50 workload, seed 1: observed timing and quota pressure\nFixed N=48; traces show association, not GPU-kernel attribution')
    fig.savefig(root / 'clustered_timeline.png', dpi=160)
    plt.close(fig)
    print(df[['pattern','seed','k','workload_class','n','correct','p95_s','mean_n_wait_s','mean_k_wait_s','run_throttled']].to_string(index=False))


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    analyze(p.parse_args().root)

"""Analyze compact confirmation exports; pair runs, not individual sessions."""
import argparse
import gzip
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd


def resource_stats(path):
    if not path.exists():return None
    first=last=None;peak=0;durations=[]
    with gzip.open(path,'rt') as stream:
        for line in stream:
            row=json.loads(line)
            if first is None:first=row
            last=row;peak=max(peak,int(row['cgroup'].get('memory.current') or 0))
            durations.append(row['collection_s'])
    if first is None:return None
    def counts(row,key):
        return {k:int(v) for k,v in (s.split() for s in (row['cgroup'].get(key) or '').splitlines())}
    a,b=counts(first,'cpu.stat'),counts(last,'cpu.stat');elapsed=last['mono_s']-first['mono_s']
    def psi(row,key):
        value=row['cgroup'].get(key) or ''
        return {s.split()[0]:int(s.split('total=')[1]) for s in value.splitlines()}
    result=dict(sample_span_s=elapsed,cpu_cores=(b['usage_usec']-a['usage_usec'])/1e6/elapsed,
                throttled_period_fraction=(b['nr_throttled']-a['nr_throttled'])/max(1,b['nr_periods']-a['nr_periods']),
                peak_cgroup_memory_gib=peak/2**30,sampler_p95_ms=float(np.percentile(durations,95)*1000))
    for key in ['cpu.pressure','memory.pressure','io.pressure']:
        x,y=psi(first,key),psi(last,key)
        result[key+'_some_fraction']=(y.get('some',0)-x.get('some',0))/1e6/elapsed
    ma,mb=counts(first,'memory.events'),counts(last,'memory.events')
    result['memory_event_deltas']={k:mb[k]-ma.get(k,0) for k in mb}
    return result


def analyze(root,figures):
    cells={};frames={}
    for path in sorted(root.glob('*/sessions.csv.gz')):
        name=path.parent.name
        df=pd.read_csv(path);frames[name]=df
        summary=json.loads((path.parent/'summary.json').read_text())
        if len(df)!=summary['n'] or int(df.correct.sum())!=summary['correct'] or int(df.error.notna().sum())!=summary['errors']:
            raise ValueError('Export/summary mismatch: '+name)
        origin=df.scheduled_mono_s.min();relative=df.scheduled_mono_s-origin
        center=df[(relative>=30)&(relative<270)]
        bins=[]
        for lo in range(0,300,60):
            subset=df[(relative>=lo)&(relative<lo+60)]
            if len(subset):bins.append(dict(arrival_start_s=lo,n=len(subset),mean_n_wait_s=float(subset.n_wait_s.mean()),p95_s=float(subset.latency_s.quantile(.95))))
        cells[name]=dict(n=len(df),correct=int(df.correct.sum()),errors=int(df.error.notna().sum()),
            tool_errors=int(df.tool_errors.sum()),span_s=summary['span_s'],
            completion_rate_rps=len(df)/summary['span_s'],p50_s=summary['p50_s'],p95_s=summary['p95_s'],
            central_arrival_window=dict(start_s=30,end_s=270,n=len(center),p95_s=float(center.latency_s.quantile(.95))),
            queue_growth_s_per_arrival_s=float(np.polyfit(relative,df.n_wait_s,1)[0]),
            stage_means={k:float(df[k].mean()) for k in ['n_wait_s','k_wait_s','tool_wall_s','tool_cpu_s','llm_s','budget_s','minor_faults','major_faults','involuntary_switches','completion_tokens']},
            arrival_bins=bins,resources=resource_stats(path.parent/'resources.jsonl.gz'))
    pairs=[]
    for group,seeds in [('high',range(10,16)),('low',range(16,19)),('unprofiled',[19])]:
        for seed in seeds:
            a,b=[cells[f'confirm_{group}_s{seed}_K{k}'] for k in [20,48]]
            pairs.append(dict(group=group,seed=seed,p95_gain=1-a['p95_s']/b['p95_s'],
                p50_gain=1-a['p50_s']/b['p50_s'],completion_rate_gain=a['completion_rate_rps']/b['completion_rate_rps']-1,
                central_p95_gain=1-a['central_arrival_window']['p95_s']/b['central_arrival_window']['p95_s']))
    high=[x for x in pairs if x['group']=='high'];gains=np.array([x['p95_gain'] for x in high])
    rng=np.random.default_rng(20261208)
    boot=np.median(rng.choice(gains,size=(20000,len(gains)),replace=True),axis=1)
    # Descriptive sensitivity: few sequential paired runs, not independent requests.
    signs=list(itertools.product([-1,1],repeat=len(gains)))
    p=sum(abs(np.mean(gains*np.array(s)))>=abs(np.mean(gains))-1e-12 for s in signs)/len(signs)
    status=json.loads((root/'status.json').read_text())
    gate=(status['exit_code']==0 and status['completed']==status['total']==len(cells)==21
          and all(x['correct']==x['n'] and not x['errors'] and not x['tool_errors'] for x in cells.values())
          and sum(gains>0)>=5 and np.median(gains)>=.05
          and np.median([x['completion_rate_gain'] for x in high])>=-.02
          and next(x['p95_gain'] for x in pairs if x['group']=='unprofiled')>0)
    report=dict(cells=cells,pairs=pairs,publish_gate_passed=bool(gate),
        high_median_p95_gain=float(np.median(gains)),
        paired_bootstrap_median_gain_95_interval=np.quantile(boot,[.025,.975]).tolist(),
        paired_signflip_two_sided_p=p,
        statistical_caveat='Six sequential paired seeds; bootstrap and sign-flip are exploratory run-level summaries, not a guarantee of independence or a steady-state claim.',
        correctness_scope='Row/group/count-checksum invariants; neither every numeric intermediate nor LLM prose is graded.',
        interpretation='Both offered loads overload the observed end-to-end pipeline. Latency includes growing N queues and drain. No SLO was specified; completion rate is not SLO goodput.')
    (root/'analysis.json').write_text(json.dumps(report,indent=2))
    figures.mkdir(parents=True,exist_ok=True)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(2,2,figsize=(11,8))
    for i,seed in enumerate(range(10,16)):
        vals=[cells[f'confirm_high_s{seed}_K{k}']['p95_s'] for k in [48,20]]
        axs[0,0].plot([0,1],vals,'o-',label=f'Seed {seed}')
    axs[0,0].set(xticks=[0,1],xticklabels=['K=48','K=20'],ylabel='Scheduled-arrival p95 (s)',title='Six high-load pairs; N=48, 16 sessions/s')
    axs[0,0].legend(fontsize=8,ncol=2)
    for k in [48,20]:
        df=frames[f'confirm_high_s10_K{k}'];origin=df.scheduled_mono_s.min()
        t=np.arange(0,650,1)
        backlog=np.searchsorted(np.sort(df.scheduled_mono_s-origin),t)-np.searchsorted(np.sort(df.end_mono_s-origin),t)
        axs[0,1].plot(t,backlog,label=f'K={k}')
    axs[0,1].axvline(300,color='gray',linestyle=':',label='~arrival stream ends')
    axs[0,1].set(xlabel='Seconds since first scheduled arrival',ylabel='Arrived but unfinished sessions',title='Overload and drain (seed 10)');axs[0,1].legend(fontsize=8)
    labels=['Tool wall','Tool CPU','K wait','LLM']
    for j,k in enumerate([48,20]):
        vals=[np.mean([cells[f'confirm_high_s{s}_K{k}']['stage_means'][key] for s in range(10,16)]) for key in ['tool_wall_s','tool_cpu_s','k_wait_s','llm_s']]
        axs[1,0].bar(np.arange(4)+(j-.5)*.35,vals,width=.35,label=f'K={k}')
    axs[1,0].set(xticks=np.arange(4),xticklabels=labels,ylabel='Seconds per session',title='Execution cost and admission waiting');axs[1,0].legend()
    # CPU time overlaps wall time; these bars are not additive.
    for j,k in enumerate([48,20]):
        vals=[np.mean([cells[f'confirm_high_s{s}_K{k}']['resources'][key] for s in range(10,16)])*100 for key in ['throttled_period_fraction','cpu.pressure_some_fraction']]
        axs[1,1].bar(np.arange(2)+(j-.5)*.35,vals,width=.35,label=f'K={k}')
    axs[1,1].set(xticks=[0,1],xticklabels=['Quota periods throttled','CPU PSI some'],ylabel='Percent (different denominators)',title='Container CPU-pressure evidence');axs[1,1].legend()
    fig.suptitle('Long-run CPU-tool admission confirmation — controlled scaled-data workflow')
    fig.tight_layout();fig.savefig(figures/'confirmation.png',dpi=180);fig.savefig(figures/'confirmation.pdf');plt.close(fig)
    print(json.dumps({k:v for k,v in report.items() if k not in ['cells','pairs']},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--figures',type=Path,required=True)
    a=p.parse_args();analyze(a.root,a.figures)

"""Per-run stage decomposition, cap binding and backlog for the final matrix."""
import argparse,csv,json,gzip,statistics as st
from pathlib import Path

def occupancy(intervals,limit,lo,hi):
 events=[]
 for start,end in intervals:
  start=max(lo,start);end=min(hi,end)
  if end>start:events.extend([(start,1),(end,-1)])
 events.sort();active=0;peak=0;area=0;bound=0;previous=lo
 for t,delta in events:
  area+=active*(t-previous);bound+=(t-previous) if active>=limit else 0
  active+=delta;peak=max(peak,active);previous=t
 return dict(peak=peak,mean=area/max(hi-lo,1e-9),at_cap_fraction=bound/max(hi-lo,1e-9))

def analyze(cell):
 summary=json.loads((cell/'summary.json').read_text());config=summary['config']
 records=[json.loads(f.read_text()) for f in sorted(cell.glob('s[0-9]*.json'))]
 if not records and (cell/'session-records.jsonl.gz').exists():
  with gzip.open(cell/'session-records.jsonl.gz','rt') as stream:records=[json.loads(line) for line in stream]
 assert records and len(records)==summary['n']
 assert all(r['correct'] and not r['error'] for r in records)
 origin=min(r['scheduled_mono_s'] for r in records);end=max(r['end_mono_s'] for r in records);offered_end=max(r['scheduled_mono_s'] for r in records)
 values=[];tools=[];models=[]
 for r in records:
  ts=r['tool_calls'];ms=r['model_calls'];tool=sum(t['end_mono_s']-t['start_mono_s'] for t in ts);kwait=sum(t['queue_s'] for t in ts);llm=sum(m['end_mono_s']-m['start_mono_s'] for m in ms)
  lag=r['wake_mono_s']-r['scheduled_mono_s'];nwait=r['n_wait_s']
  values.append(dict(latency_s=r['latency_s'],schedule_lag_s=lag,n_wait_s=nwait,k_wait_s=kwait,tool_wall_s=tool,tool_cpu_s=sum(t['cpu_s'] for t in ts),llm_s=llm,other_s=r['latency_s']-lag-nwait-kwait-tool-llm,worker_startup_s=r['worker']['startup_s']))
  tools.extend((t['start_mono_s'],t['end_mono_s']) for t in ts);models.extend(ms)
 noccup=occupancy([(r['admit_mono_s'],r['end_mono_s']) for r in records],config['n_cap'],origin,offered_end)
 koccup=occupancy(tools,config['k'],origin,offered_end)
 windows=[]
 for offset in range(0,int(end-origin)+1,30):
  lo=origin+offset;hi=lo+30
  completed=[r for r in records if lo<=r['end_mono_s']<hi];arrived=[r for r in records if lo<=r['scheduled_mono_s']<hi]
  windows.append(dict(offset_s=offset,arrivals=len(arrived),completions=len(completed),backlog_at_end=sum(r['scheduled_mono_s']<hi and r['end_mono_s']>=hi for r in records),not_admitted_at_end=sum(r['scheduled_mono_s']<hi and r['admit_mono_s']>=hi for r in records)))
 (cell/'queue-windows.json').write_text(json.dumps(windows,indent=2))
 return dict(cell=cell.name,n=summary['n'],correct=summary['correct'],rate=config['rate'],n_cap=config['n_cap'],k=config['k'],seed=config['seed'],style=config.get('workflow_style','short'),p50_s=summary['p50_s'],p95_s=summary['p95_s'],completion_rate=summary['n']/(end-origin),drain_s=end-offered_end,n_peak=noccup['peak'],n_mean=noccup['mean'],n_at_cap_fraction=noccup['at_cap_fraction'],k_peak=koccup['peak'],k_mean=koccup['mean'],k_at_cap_fraction=koccup['at_cap_fraction'],**{'mean_'+k:st.mean(v[k] for v in values) for k in values[0]},completion_tokens_mean=st.mean(m['usage']['completion_tokens'] for m in models),length_finishes=sum(m.get('finish_reason')=='length' for m in models),model_calls=len(models))

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 rows=[analyze(f.parent) for f in sorted(a.input.glob('*/summary.json')) if list(f.parent.glob('s[0-9]*.json')) or (f.parent/'session-records.jsonl.gz').exists()]
 (a.out/'analysis.json').write_text(json.dumps(rows,indent=2))
 with (a.out/'cells.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,axes=plt.subplots(2,3,figsize=(14,8),sharey='row')
 for si,style in enumerate(['short','report']):
  rates=sorted({r['rate'] for r in rows if r['style']==style and not r['cell'].startswith('smoke')})
  for ri,rate in enumerate(rates):
   ax=axes[si,ri]
   for n,k in [(48,48),(48,32),(32,32),(48,20)]:
    cells=sorted([r for r in rows if r['style']==style and r['rate']==rate and r['n_cap']==n and r['k']==k],key=lambda r:r['seed'])
    ax.plot([r['seed'] for r in cells],[r['p95_s'] for r in cells],'o-',label=f'N{n}/K{k}')
   ax.set(title=f'{style}: {rate:.2f} req/s',xlabel='Paired seed',ylabel='Session p95 (s)');ax.legend(fontsize=8)
 fig.tight_layout();fig.savefig(a.out/'paired-policy.png',dpi=180);plt.close(fig)
if __name__=='__main__':main()

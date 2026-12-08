"""Analyze final-round records; run with --input and --out directories."""
import argparse,json,statistics as st,collections,gzip
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 summaries={f.parent.name:json.loads(f.read_text()) for f in a.input.glob('*/summary.json')};phase={}
 for mode in ['reload','preload']:
  for k in [1,20,48]:
   cells=[]
   for d in sorted(a.input.glob(f'phase_{mode}_K{k}_s*')):
    raw=d/'operations.jsonl'
    stream=raw.open() if raw.exists() else gzip.open(d/'operations.jsonl.gz','rt')
    with stream:rows=[json.loads(l) for l in stream]
    parts=collections.defaultdict(list)
    assert all(r['answers']==json.loads((a.input/'manifest.json').read_text())['reference'] for r in rows)
    for r in rows:
     for x in r['phases']:parts[x['name']].append(x)
    cells.append(dict(wall_s=st.mean(r['end_mono_s']-r['start_mono_s'] for r in rows),cpu_s=st.mean(r['cpu_s'] for r in rows),ops_s=summaries[d.name]['ops_s'],phases={n:dict(wall_s=st.mean(x['end_mono_s']-x['start_mono_s'] for x in xs),cpu_s=st.mean(x['cpu_s'] for x in xs),minor_faults=st.mean(x['minor_faults'] for x in xs),involuntary_switches=st.mean(x['involuntary_switches'] for x in xs)) for n,xs in parts.items()}))
   phase[f'{mode}_{k}']=cells
 result=dict(summaries=summaries,phase=phase);(a.out/'analysis.json').write_text(json.dumps(result,indent=2))
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,axs=plt.subplots(1,2,figsize=(10,4))
 for mode in ['reload','preload']:
  for ax,metric in zip(axs,['wall_s','cpu_s']):
   ax.plot([1,20,48],[st.mean(c[metric] for c in phase[f'{mode}_{k}']) for k in [1,20,48]],'o-',label=mode);ax.set(xlabel='Concurrent workers K',ylabel=metric.replace('_',' '));ax.legend()
 fig.tight_layout();fig.savefig(a.out/'phase_cost.png',dpi=180);plt.close(fig)
 fig,axs=plt.subplots(1,2,figsize=(10,4))
 for index,ax in enumerate(axs):
  for label in ['base','cap','nonly']:
   y=[summaries[f'policy_r{index}_s{s}_{label}']['p95_s'] for s in range(3)];ax.plot(range(3),y,'o-',label={'base':'N48 K48','cap':'N48 K20','nonly':'N32 K32'}[label])
  ax.set(xlabel='Paired seed index',ylabel='Session p95 (s)',title=f"Offered rate {json.loads((a.input/'policy.json').read_text())['rates'][index]:.2f}/s",xticks=[0,1,2]);ax.legend()
 fig.tight_layout();fig.savefig(a.out/'policy.png',dpi=180);plt.close(fig)
 fig,ax=plt.subplots(figsize=(8,4));labels=['alone','overlap20','separate20','overlap48','separate48']
 for i,label in enumerate(labels):ax.scatter([i]*3,[summaries[f'placement_s{s}_{label}']['p95_s'] for s in range(3)])
 ax.set(xticks=range(5),xticklabels=labels,ylabel='Inference p95 (s)',ylim=(0,.42));fig.tight_layout();fig.savefig(a.out/'placement.png',dpi=180);plt.close(fig)
if __name__=='__main__':main()

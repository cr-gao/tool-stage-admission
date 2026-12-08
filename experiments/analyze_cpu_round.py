"""Stream raw CPU-round evidence into compact per-run summaries and timelines."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import statistics

try:
    import orjson
    loads = orjson.loads
except ImportError:
    loads = json.loads


def lines(path):
    with path.open('rb') as stream:
        for line in stream:
            yield loads(line)


def kv(text):
    if not isinstance(text, str):
        return {}
    result = {}
    for line in text.splitlines():
        parts = line.replace(':', '').split()
        if len(parts) >= 2:
            try:
                result[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return result


def proc_stat(text):
    if not isinstance(text, str) or ')' not in text:
        return None
    fields = text.rsplit(')', 1)[1].split()
    if len(fields) < 20:
        return None
    return {'state': fields[0], 'ticks': int(fields[11])+int(fields[12]),
            'start': int(fields[19])}


def psi(text):
    if not isinstance(text, str):
        return {}
    return {line.split()[0]: int(dict(p.split('=') for p in line.split()[1:])['total'])
            for line in text.splitlines()}


def summarize(folder):
    m=loads((folder/'manifest.json').read_bytes())
    d=m['cgroup_delta']; span=m['span_including_drain_s']
    row={'run':folder.parent.name,'profile':m['profile'],'version':m['workers'][0]['pandas'],
         'k':m['k'],'threads':m['parser_threads'],'n':m['n'],'correct':m['correct'],
         'rps':m['throughput_rps'],'p95_worker_s':m['p95_worker_s'],'p95_client_s':m['p95_client_s'],
         'cpu_per_op_s':m['mean_worker_cpu_s'],'cpu_equivalents':d['usage_usec']/1e6/span,
         'throttled_periods':d['nr_throttled'],'periods':d.get('nr_periods'),
         'throttled_usec':d.get('throttled_usec')}
    sums=defaultdict(float); start=None; end=0
    for r in lines(folder/'requests.jsonl'):
        if start is None:start=r['start_mono_s']
        end=max(end,r['end_mono_s'])
        for name in ['wall_s','cpu_s','minor_faults','major_faults','voluntary_switches','involuntary_switches']:
            sums[name]+=r[name]
        for phase in r['phases']:
            sums['phase_'+phase['name']]+=phase['wall_s']
    row.update({f'mean_{k}':v/m['n'] for k,v in sums.items()})
    first=None; last=None; peaks=defaultdict(int); timeline=[]
    for r in lines(folder/'cgroup.jsonl'):
        if first is None:first=r
        last=r
        mem=kv(r['memory.stat']);cpu=kv(r['cpu.stat'])
        for key in ['anon','file','pagetables','kernel']:
            if key in mem:peaks[key]=max(peaks[key],mem[key])
        if isinstance(r['memory.current'],str):peaks['current']=max(peaks['current'],int(r['memory.current']))
        timeline.append({'t':r['monotonic_s']-start,'cpu_usage_usec':cpu.get('usage_usec'),
                         'nr_throttled':cpu.get('nr_throttled'),'memory_anon':mem.get('anon'),
                         'memory_file':mem.get('file'),'cpu_psi':psi(r['cpu.pressure']).get('some')})
    row.update({f'peak_cgroup_{k}_gib':v/1024**3 for k,v in peaks.items()})
    for key in ['cpu.pressure','memory.pressure','io.pressure']:
        before,after=psi(first[key]),psi(last[key])
        for kind in before.keys() & after.keys():
            row[f'{key}_{kind}_pct']=100*(after[kind]-before[kind])/1e6/(last['monotonic_s']-first['monotonic_s'])
    for key in ['pgfault','pgmajfault','pgscan','pgsteal','workingset_refault_file','workingset_refault_anon']:
        before,after=kv(first['memory.stat']),kv(last['memory.stat'])
        row['cgroup_'+key+'_delta']=after[key]-before[key] if key in before and key in after else None
    before,after=kv(first['memory.events']),kv(last['memory.events'])
    row.update({'memory_event_'+k:after[k]-before[k] for k in before.keys()&after.keys()})
    thread_previous={}; sched_runtime=0; sched_wait=0; sched_samples=0
    counts=[]; active=[]; runnable=[]; collection=[]; pss=[]; io_first={};io_last={}
    driver_cpu_ticks=0; worker_cpu_ticks=0; migrations=0
    for r in lines(folder/'proc.jsonl'):
        total=0; busy=0; running=0; total_pss=0; valid_pss=False
        collection.append(r['collection_s'])
        for p in r['processes']:
            worker=p['role']=='tool_worker'
            if worker and isinstance(p.get('smaps_rollup'),str):
                total_pss+=kv(p['smaps_rollup']).get('Pss',0);valid_pss=True
            if worker:
                io=kv(p['io']);io_first.setdefault(p['pid'],io);io_last[p['pid']]=io
            for t in p['threads']:
                st=proc_stat(t['stat'])
                if st is None:continue
                key=(p['pid'],t['tid'],st['start'])
                raw=t['schedstat']; ss=[int(v) for v in raw.split()] if isinstance(raw,str) else None
                prev=thread_previous.get(key)
                if worker:
                    total+=1;running+=st['state']=='R'
                if prev:
                    delta=max(0,st['ticks']-prev[0])
                    if worker:
                        busy+=delta>0;worker_cpu_ticks+=delta
                        if ss is not None and prev[1] is not None:
                            sched_runtime+=max(0,ss[0]-prev[1][0]);sched_wait+=max(0,ss[1]-prev[1][1]);sched_samples+=1
                    else:driver_cpu_ticks+=delta
                thread_previous[key]=(st['ticks'],ss)
        counts.append(total);runnable.append(running)
        if len(counts)>1:active.append(busy)
        if valid_pss:pss.append(total_pss/1024**2)
    row.update(mean_worker_threads=statistics.mean(counts),max_worker_threads=max(counts),
               mean_active_worker_threads=statistics.mean(active),mean_runnable_worker_threads=statistics.mean(runnable),
               worker_sched_runtime_s=sched_runtime/1e9,worker_sched_wait_s=sched_wait/1e9,
               worker_sched_wait_fraction=sched_wait/(sched_wait+sched_runtime) if sched_wait+sched_runtime else None,
               schedstat_samples=sched_samples,schedstat_nonzero_runtime=sched_runtime>0,
               worker_pss_peak_gib=max(pss) if pss else None,
               proc_sampler_mean_s=statistics.mean(collection),proc_sampler_max_s=max(collection),
               worker_cpu_observed_s=worker_cpu_ticks/m['proc_clk_tck'],driver_cpu_observed_s=driver_cpu_ticks/m['proc_clk_tck'])
    for key in ['read_bytes','write_bytes','rchar']:
        row['workers_'+key]=sum(io_last[pid].get(key,0)-before.get(key,0) for pid,before in io_first.items())
    return row,timeline


def plot_summary(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    out=root/'analysis'
    df=pd.read_csv(out/'per_run.csv')
    legacy=df[df.version=='2.3.3']
    fig,axes=plt.subplots(2,3,figsize=(12,6.5),constrained_layout=True)
    for col,(profile,title) in enumerate([('csv_groupby','CSV parse + groupby'),('frame_groupby','Preloaded groupby'),('sql_scan','SQLite scan + sum')]):
        data=legacy[legacy.profile==profile]
        grouped=data.groupby('k')
        g=grouped.mean(numeric_only=True)
        ax=axes[0,col]
        ax.plot(g.index,g.rps,'o-',color='#4c78a8')
        ax.fill_between(g.index,grouped.rps.min(),grouped.rps.max(),alpha=.15,color='#4c78a8')
        ax.set(title=title,ylabel='Completed operations / second')
        ax=axes[1,col]
        ax.plot(g.index,g.mean_wall_s,'o-',label='Worker wall time',color='#e67722')
        ax.plot(g.index,g.cpu_per_op_s,'s--',label='Worker CPU time',color='#4c78a8')
        ax.set(ylabel='Mean seconds / operation',xlabel='Concurrent tool calls (K)')
        ax.legend(fontsize=8)
    for ax in axes.flat:
        ax.set_xticks([1,4,8,16,20,32]);ax.set_ylim(bottom=0);ax.grid(alpha=.2)
    fig.suptitle('Tool-only scaling under a shared 22-CPU quota\nPandas 2.3.3; five repetitions; shading shows min–max throughput')
    fig.savefig(out/'legacy_scaling.png',dpi=160);plt.close(fig)
    modern=df[df.version=='3.1.2'].groupby(['k','threads']).mean(numeric_only=True).reset_index()
    modern['throttled_pct']=100*modern.throttled_periods/modern.periods
    fig,axes=plt.subplots(1,2,figsize=(9,4),constrained_layout=True)
    for ax,metric,title,cmap in zip(axes,['rps','throttled_pct'],['Throughput (operations/s)','Throttled quota periods (%)'],['Blues','Oranges']):
        matrix=modern.pivot(index='k',columns='threads',values=metric)
        ax.imshow(matrix.to_numpy(),cmap=cmap,aspect='auto',vmin=0)
        for i in range(len(matrix)):
            for j in range(len(matrix.columns)):
                v=matrix.iloc[i,j]
                ax.text(j,i,f'{v:.1f}',ha='center',va='center',color='white' if v>matrix.to_numpy().max()*.6 else 'black')
        ax.set(xticks=range(len(matrix.columns)),xticklabels=matrix.columns,
               yticks=range(len(matrix)),yticklabels=matrix.index,
               xlabel='Configured parser threads / tool',ylabel='Concurrent tool calls (K)',title=title)
    fig.suptitle('Modern pandas: per-tool parallelism can reduce aggregate throughput\nPandas 3.1.2; means of three repetitions; no LLM running')
    fig.savefig(out/'native_threads.png',dpi=160);plt.close(fig)


def main():
    import pandas as pd
    p=argparse.ArgumentParser();p.add_argument('root',type=Path)
    p.add_argument('--plot-only',action='store_true');a=p.parse_args()
    if a.plot_only:
        plot_summary(a.root)
        return
    out=a.root/'analysis';out.mkdir(exist_ok=True)
    rows=[]
    for m in sorted(a.root.glob('*/measure/manifest.json')):
        if m.parent.parent.name.startswith('smoke'):continue
        row,timeline=summarize(m.parent);rows.append(row)
        pd.DataFrame(timeline).to_csv(out/(row['run']+'_timeline.csv'),index=False)
        print(row['run'],row['n'],flush=True)
    df=pd.DataFrame(rows);df.to_csv(out/'per_run.csv',index=False)
    df.groupby(['version','profile','threads','k']).mean(numeric_only=True).to_csv(out/'group_means.csv')
    (out/'analysis_notes.json').write_text(json.dumps({'run_count':len(rows),'calls':int(df.n.sum()),'correct':int(df.correct.sum()),
        'limitations':['Thread activity means CPU-tick advancement between snapshots, not simultaneous execution.',
                       'schedstat waits exclude unobserved intervals and do not separately identify quota wait.',
                       'PSS sampled approximately every 2s; peaks are lower bounds.',
                       'Cgroup file/anon include other processes; CPU cache and DRAM bandwidth unmeasured.',
                       'Means are across runs; throughput includes final drain; closed-loop tool-only workload.']},indent=2))


if __name__=='__main__':main()

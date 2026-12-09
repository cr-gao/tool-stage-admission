"""Bounded size calibration then paired K tests of a controlled real-LLM workflow.

Scaled DABstep payments are a synthetic volume study, not new benchmark tasks.
Selection uses isolated CPU demand and memory, never the observed benefit of K.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from collections import Counter


def workflow(scale, rows, counts):
    return [
        {'code': "import json\ndf=read_table('payments.csv')\nordered=df.sort_values(['merchant','eur_amount'])\ngroups=ordered.groupby('merchant').size()\nprint(json.dumps({'rows':len(ordered),'groups':len(groups)}))\ndel df,ordered,groups",
         'expected': json.dumps({'rows': rows*scale, 'groups': len(counts)})},
        {'code': "df=read_table('payments.csv')\nagg=df.groupby('merchant').agg(n=('eur_amount','size'),mean_amount=('eur_amount','mean')).reset_index()\njoined=df.merge(agg,on='merchant',validate='many_to_one')\nprint(json.dumps({'joined_rows':len(joined),'count_checksum':int(joined['n'].sum())}))\ndel df,agg,joined",
         'expected': json.dumps({'joined_rows': rows*scale, 'count_checksum':sum(v*v for v in counts.values())*scale*scale})},
    ]


def main():
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--base',type=Path,required=True)
    parser.add_argument('--confirm-from',type=Path,default=os.environ.get('CONFIRM_FROM'))
    args=parser.parse_args();base=args.base.resolve()
    out=base/'runs'/time.strftime('heavy_workflow_%Y%m%d_%H%M%S',time.gmtime());out.mkdir(parents=True)
    statusfile=base/'artifacts/supervisor-status.json';done=0;total=21;start=time.monotonic()
    def status(stage,code=None):
        row=dict(stage=stage,completed=done,total=total,exit_code=code,output=str(out))
        tmp=statusfile.with_suffix('.tmp');tmp.write_text(json.dumps(row));tmp.replace(statusfile)
        (out/'status.json').write_text(json.dumps(row))
    def run(tag,data,n,k,rate,requests,seed,profile=True):
        nonlocal done
        if time.monotonic()-start>4*3600:raise RuntimeError('Four-hour batch budget reached')
        if shutil.disk_usage(base).free<5*2**30:raise RuntimeError('Disk reserve below 5 GiB')
        status(tag)
        cmd=[sys.executable,'-m','experiments.real_sessions','--data',str(data),'--out',str(out/tag),
             '--requests',str(requests),'--n-cap',str(n),'--k',str(k),'--rate',str(rate),'--seed',str(seed)]
        if profile:cmd.append('--profile')
        with (out/(tag+'.log')).open('w') as log:
            proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:rc=proc.wait(timeout=1800)
            except BaseException:
                import signal
                os.killpg(proc.pid,signal.SIGKILL);proc.wait();raise
        if rc:raise RuntimeError(tag+' driver failed')
        summary=json.loads((out/tag/'summary.json').read_text())
        if summary['correct']!=requests or summary['errors']:raise RuntimeError(tag+' output validation failed')
        done+=1;status(tag+'_complete');return summary
    try:
        if args.confirm_from:
            previous=args.confirm_from.resolve()
            prior=json.loads((previous/'protocol.json').read_text())
            data=base/'heavy_inputs'/previous.name/str(prior['selected']['scale'])
            if not (data/'tasks.json').is_file():raise RuntimeError('Frozen source inputs unavailable')
            n=prior['n'];high=prior['rates'][1];low=prior['rates'][0]
            total=21
            plan=[dict(tag='warmup',k=20,rate=high,requests=96,seed=9,profile=False)]
            for seed in range(10,16):
                for k in ([20,n] if seed%2==0 else [n,20]):
                    plan.append(dict(tag=f'confirm_high_s{seed}_K{k}',k=k,rate=high,requests=4800,seed=seed,profile=True))
            for seed in range(16,19):
                for k in ([20,n] if seed%2==0 else [n,20]):
                    plan.append(dict(tag=f'confirm_low_s{seed}_K{k}',k=k,rate=low,requests=3000,seed=seed,profile=True))
            for k in [n,20]:
                plan.append(dict(tag=f'confirm_unprofiled_s19_K{k}',k=k,rate=high,requests=4800,seed=19,profile=False))
            protocol=dict(prior=prior,source_round=str(previous),n=n,plan=plan,
                analysis='Pair by seed. Report all-request latency and fixed scheduled-arrival windows 30-270 seconds separately; include queue-growth and drain time, not just aggregate throughput.',
                publish_gate='All tool outputs correct, zero session errors; K20 improves high-load p95 in >=5/6 profiled pairs with median improvement >=5%, median batch goodput loss <=2%; unprofiled pair must agree in direction. Low-load control reported regardless of outcome.',
                interpretation='Confirmation of frozen scaled payments workflow, not autonomous-agent accuracy. No further size/cap selection.')
            (out/'protocol.json').write_text(json.dumps(protocol,indent=2))
            for name in ['run_heavy_round.py','real_sessions.py','session_worker.py','context_budget.py']:
                shutil.copy2(Path(__file__).with_name(name),out/name)
            for job in plan:run(data=data,n=n,**job)
            status('heavy_confirmation_complete',0);return
        status('heavy_data_preparation')
        import pandas as pd
        source=base/'real_tasks/inputs/dab/payments.csv'
        frame=pd.read_csv(source,usecols=['merchant','eur_amount','day_of_year','has_fraudulent_dispute'])
        counts=Counter(frame.merchant);block=frame.to_csv(index=False,header=False).encode()
        data_root=base/'heavy_inputs'/out.name;data_root.mkdir(parents=True)
        selected=None;candidates=[]
        memory_limit=int(Path('/sys/fs/cgroup/memory.max').read_text())
        quota,period=map(int,Path('/sys/fs/cgroup/cpu.max').read_text().split());cores=quota/period
        for scale in [16,64,128]:
            data=data_root/str(scale);inputs=data/'inputs/dab';inputs.mkdir(parents=True)
            with (inputs/'payments.csv').open('wb') as f:
                f.write((','.join(frame.columns)+'\n').encode())
                for _ in range(scale):f.write(block)
            (inputs/'payments.csv').chmod(0o444)
            task=dict(id='payments_scaled',family='dab',split='calibration',files=['payments.csv'],
                      shared_inputs=True,question='Describe the transaction counts from the two analysis stages.',
                      workflow=workflow(scale,len(frame),counts),expected='')
            (data/'tasks.json').write_text(json.dumps([task],indent=2))
            summary=run('size_'+str(scale),data,1,1,100,3,0)
            records=[json.loads(f.read_text()) for f in (out/('size_'+str(scale))).glob('s[0-9]*.json')]
            peak_kib=max(t['maxrss_kib'] for r in records for t in r['tool_calls'])
            candidate=dict(scale=scale,rows=len(frame)*scale,cpu_s=summary['mean_tool_cpu_s'],
                           peak_worker_mib=peak_kib/1024,summary=summary)
            candidates.append(candidate)
            # Reserve at least 40% of container RAM for model, runtime, page cache.
            safe_n=min(48,int(memory_limit*.6/(peak_kib*1024)))
            if candidate['cpu_s']>=1.0 and safe_n>=32:
                selected=(data,candidate,safe_n);break
        if selected is None:raise RuntimeError('No size meets >=1 CPU-second/session and N>=32 memory budget; inspect size calibration')
        data,candidate,n=selected
        n=min(48,n);caps=sorted(set([8,20,n]));rates=[min(16,cores*x/candidate['cpu_s']) for x in [.6,1.1]]
        total=done+len(caps)*len(rates)*3
        protocol=dict(candidates=candidates,selected=candidate,n=n,caps=caps,rates=rates,cpu_quota=cores,
                      source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                      interpretation='Scaled repeated public rows; fixed validated tools interleaved with two real LLM calls. Warm shared immutable input files. Not autonomous agent accuracy.',
                      selection='First of scales 16/64/128 with >=1 isolated tool CPU second and memory-safe N>=32; do not select on K effect.',
                      caveat='Profiler enabled consistently; overhead not separately isolated. Full PMU cache/DRAM counters unavailable.')
        (out/'protocol.json').write_text(json.dumps(protocol,indent=2))
        for name in ['run_heavy_round.py','real_sessions.py','session_worker.py','context_budget.py']:
            shutil.copy2(Path(__file__).with_name(name),out/name)
        for seed in range(3):
            for rate_index,rate in enumerate(rates):
                for k in (caps if seed%2==0 else list(reversed(caps))):
                    run(f'load_r{rate_index}_s{seed}_K{k}',data,n,k,rate,96,seed)
        status('heavy_workflow_complete',0)
    except BaseException as exc:
        (out/'failure.txt').write_text(str(exc));status('heavy_workflow_failed',1);raise


if __name__=='__main__':main()

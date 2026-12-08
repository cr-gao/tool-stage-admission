"""Persistent worker reload/preload diagnostic; setup is explicitly outside timing."""
import argparse
import concurrent.futures
import json
import multiprocessing as mp
import os
from pathlib import Path
import threading
import time

STATE=None


def init(path,mode,cpus,enabled,barrier):
    global STATE, WARM_BARRIER
    WARM_BARRIER=barrier
    if cpus:os.sched_setaffinity(0,{int(x) for x in cpus.split(',')})
    import pandas as pd
    if hasattr(pd.options.mode,'max_threads'):pd.options.mode.max_threads=1
    start=time.monotonic()
    frame=pd.read_csv(path) if mode=='preload' else None
    STATE=(path,frame,enabled,time.monotonic()-start)


def invoke(_):
    from experiments.payment_phases import Phases,execute
    path,frame,enabled,setup=STATE;p=Phases(enabled)
    begin=time.monotonic();cpu=time.process_time()
    answers=[execute(path,i,p,frame) for i in [1,2]]
    return dict(pid=os.getpid(),start_mono_s=begin,end_mono_s=time.monotonic(),cpu_s=time.process_time()-cpu,
                setup_s=setup,answers=answers,phases=p.rows,affinity=sorted(os.sched_getaffinity(0)))


def warm_invoke(i):
    result=invoke(i)
    WARM_BARRIER.wait(timeout=300)
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--mode',choices=['reload','preload'],default='reload');p.add_argument('--k',type=int,required=True)
    p.add_argument('--duration',type=float,default=45);p.add_argument('--cpus',default='');p.add_argument('--no-phases',action='store_true')
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    expected=json.loads((a.data/'reference.json').read_text())
    from experiments.real_sessions import light_sampler
    stop=threading.Event()
    sampler=threading.Thread(target=light_sampler,args=(a.out,stop),daemon=True)
    ctx=mp.get_context('spawn');barrier=ctx.Barrier(a.k)
    with ctx.Pool(a.k,initializer=init,initargs=(str(a.data/'inputs/dab/payments.csv'),a.mode,a.cpus,not a.no_phases,barrier)) as pool:
        warm=pool.map(warm_invoke,range(a.k),chunksize=1)
        assert len({r['pid'] for r in warm})==a.k
        (a.out/'warmup.json').write_text(json.dumps(warm))
        sampler.start();start=time.monotonic();deadline=start+a.duration
        def client(i):
            rows=[]
            while time.monotonic()<deadline:
                r=pool.apply(invoke,(i,));rows.append(r)
            return rows
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=a.k) as executor:
                rows=[r for batch in executor.map(client,range(a.k)) for r in batch]
        finally:stop.set();sampler.join(timeout=5)
        span=time.monotonic()-start
    correct=sum(r['answers']==expected for r in rows)
    with (a.out/'operations.jsonl').open('w') as f:
        for r in rows:f.write(json.dumps(r)+'\n')
    summary=dict(n=len(rows),correct=correct,span_s=span,ops_s=len(rows)/span,
                 mode=a.mode,k=a.k,phases=not a.no_phases,
                 setup_outside_timing=True,preloaded_worker_count=len({r['pid'] for r in rows}),
                 interpretation='Closed-loop persistent-worker diagnostic; not session latency or end-to-end preload speedup.')
    (a.out/'summary.json').write_text(json.dumps(summary,indent=2))
    if correct!=len(rows) or any(r['answers']!=expected for r in warm):raise RuntimeError('Diagnostic correctness failure')


if __name__=='__main__':main()

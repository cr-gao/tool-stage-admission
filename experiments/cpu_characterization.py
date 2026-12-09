"""Bounded tool-only saturation runs; procfs telemetry, no privileged counters.

Profiles are existing analysis operations and a preload ablation, not a new
production benchmark. Closed-loop clients measure service scaling, not agent
arrival latency. Run this module on Linux; workers use spawn.
"""
import argparse
import concurrent.futures
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sqlite3
import threading
import time

FRAME = None
CONFIG = None


def read_file(path):
    try:
        return Path(path).read_text().strip()
    except OSError as exc:
        return {'error': type(exc).__name__}


def counters(text):
    if not isinstance(text, str):
        return {}
    return {k: int(v) for k, v in (line.split() for line in text.splitlines())}


def operation():
    import pandas as pd
    profile, fixtures, _ = CONFIG
    phases = []
    start = time.monotonic()
    if profile == 'sql_scan':
        with sqlite3.connect(f'file:{fixtures}/tpch.db?mode=ro', uri=True) as con:
            answer = con.execute('SELECT SUM(l_extendedprice * l_quantity) FROM lineitem').fetchone()[0]
        phases.append({'name': 'sqlite_open_scan_sum', 'wall_s': time.monotonic()-start})
    else:
        if profile == 'csv_groupby':
            frame = pd.read_csv(Path(fixtures) / 'events_large.csv')
            phases.append({'name': 'read_parse', 'wall_s': time.monotonic()-start})
        else:
            frame = FRAME
        start = time.monotonic()
        answer = frame.groupby('user_id').value.sum().max()
        phases.append({'name': 'groupby', 'wall_s': time.monotonic()-start})
    return float(answer), phases


def initialize(config, ready):
    global CONFIG, FRAME
    import pandas as pd
    CONFIG = config
    profile, fixtures, threads = config
    if hasattr(pd.options.mode, 'max_threads'):
        pd.options.mode.max_threads = threads
    if profile == 'frame_groupby':
        FRAME = pd.read_csv(Path(fixtures) / 'events_large.csv')
    answer, _ = operation()  # Every worker executes a real warmup before timing.
    ready.put({'pid': os.getpid(), 'answer': answer, 'pandas': pd.__version__,
               'parser_threads': getattr(pd.options.mode, 'max_threads', None)})


def invoke(_):
    import resource
    before = resource.getrusage(resource.RUSAGE_SELF)
    start, cpu = time.monotonic(), time.process_time()
    answer, phases = operation()
    end, used = time.monotonic(), time.process_time()-cpu
    after = resource.getrusage(resource.RUSAGE_SELF)
    return {'pid': os.getpid(), 'start_mono_s': start, 'end_mono_s': end,
            'wall_s': end-start, 'cpu_s': used, 'answer': answer, 'phases': phases,
            'minor_faults': after.ru_minflt-before.ru_minflt,
            'major_faults': after.ru_majflt-before.ru_majflt,
            'voluntary_switches': after.ru_nvcsw-before.ru_nvcsw,
            'involuntary_switches': after.ru_nivcsw-before.ru_nivcsw,
            'maxrss_kib_lifetime': after.ru_maxrss}


def sample(stop, out, pids, interval):
    """Record unavailable fields explicitly; procfs zeros are not validated PMU data."""
    with (out/'proc.jsonl').open('w') as stream:
        last_pss = -math.inf
        while not stop.is_set():
            started = time.monotonic()
            rec = {'monotonic_s': started, 'processes': []}
            pss = started-last_pss >= 2
            for pid in pids:
                base = Path('/proc') / str(pid)
                proc = {'pid': pid, 'role': 'driver' if pid == os.getpid() else 'tool_worker',
                        'stat': read_file(base/'stat'), 'status': read_file(base/'status'),
                        'io': read_file(base/'io'), 'threads': []}
                if pss:
                    proc['smaps_rollup'] = read_file(base/'smaps_rollup')
                    proc['numa_maps'] = read_file(base/'numa_maps')
                for tid in (base/'task').glob('*'):
                    proc['threads'].append({'tid': int(tid.name), 'stat': read_file(tid/'stat'),
                                            'schedstat': read_file(tid/'schedstat'),
                                            'status': read_file(tid/'status')})
                rec['processes'].append(proc)
            if pss:
                last_pss = started
            rec['collection_s'] = time.monotonic()-started
            stream.write(json.dumps(rec)+'\n')
            stop.wait(max(0, interval-rec['collection_s']))


def sample_cgroup(stop, out):
    with (out/'cgroup.jsonl').open('w') as stream:
        while not stop.is_set():
            rec = {'monotonic_s': time.monotonic()}
            for name in ('cpu.stat','cpu.pressure','memory.current','memory.stat',
                         'memory.events','memory.pressure','io.stat','io.pressure'):
                rec[name] = read_file(Path('/sys/fs/cgroup')/name)
            stream.write(json.dumps(rec)+'\n')
            stop.wait(.02)


def measure(pool, workers, a, out, detailed):
    import numpy as np
    out.mkdir()
    stop = threading.Event()
    threads = []
    if detailed:
        threads = [threading.Thread(target=sample, args=(stop,out,[os.getpid()]+[w['pid'] for w in workers],a.interval)),
                   threading.Thread(target=sample_cgroup, args=(stop,out))]
        for thread in threads:
            thread.start()
    baseline = counters(read_file('/sys/fs/cgroup/cpu.stat'))
    start = time.monotonic()
    deadline = start+a.duration
    def client(i):
        records = []
        while time.monotonic() < deadline:
            sent = time.monotonic()
            r = pool.apply(invoke, (i,))
            r.update(client=i, dispatch_mono_s=sent, received_mono_s=time.monotonic())
            r['client_wall_s'] = r['received_mono_s']-sent
            records.append(r)
        return records
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=a.k) as clients:
            batches = list(clients.map(client, range(a.k)))
    finally:
        end = time.monotonic()
        final = counters(read_file('/sys/fs/cgroup/cpu.stat'))
        stop.set()
        for thread in threads:
            thread.join()
    records = sorted([r for batch in batches for r in batch], key=lambda r:r['start_mono_s'])
    expected = workers[0]['answer']
    correct = sum(math.isclose(r['answer'], expected, rel_tol=1e-9, abs_tol=1e-6) for r in records)
    (out/'requests.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    summary = {'profile': a.profile, 'k': a.k, 'parser_threads': a.parser_threads,
               'duration_target_s': a.duration, 'span_including_drain_s': end-start,
               'detailed': detailed, 'interval_s': a.interval, 'n': len(records),
               'correct': correct, 'throughput_rps': len(records)/(end-start),
               'p95_worker_s': float(np.percentile([r['wall_s'] for r in records],95)),
               'p95_client_s': float(np.percentile([r['client_wall_s'] for r in records],95)),
               'mean_worker_cpu_s': float(np.mean([r['cpu_s'] for r in records])),
               'cgroup_delta': {k:final[k]-v for k,v in baseline.items() if k in final},
               'workers': workers, 'proc_clk_tck': os.sysconf('SC_CLK_TCK'),
               'load_model': 'closed-loop saturation; one outstanding call per worker/client'}
    (out/'manifest.json').write_text(json.dumps(summary,indent=2))
    if not records or correct != len(records):
        raise RuntimeError('Correctness gate failed')
    return summary


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--fixtures',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--profile',choices=['csv_groupby','frame_groupby','sql_scan'],required=True)
    p.add_argument('--k',type=int,required=True)
    p.add_argument('--parser-threads',type=int,default=1)
    p.add_argument('--duration',type=float,default=60)
    p.add_argument('--interval',type=float,default=.2)
    p.add_argument('--pilot',action='store_true')
    a=p.parse_args()
    if a.k < 1 or a.duration <= 0 or a.interval <= 0:
        p.error('K, duration and interval must be positive')
    a.out.mkdir(parents=True,exist_ok=False)
    # Independent numerical reference, computed before the measured interval.
    if a.profile == 'sql_scan':
        with sqlite3.connect(f'file:{a.fixtures.resolve()}/tpch.db?mode=ro', uri=True) as con:
            expected = math.fsum(price*qty for price,qty in con.execute('SELECT l_extendedprice,l_quantity FROM lineitem'))
    else:
        import numpy as np
        import pandas as pd
        reference = pd.read_csv(a.fixtures/'events_large.csv',usecols=['user_id','value'])
        expected = float(np.bincount(reference.user_id.to_numpy(),weights=reference.value.to_numpy()).max())
        del reference
    (a.out/'reference.json').write_text(json.dumps({'answer':expected,'method':'Python fsum' if a.profile=='sql_scan' else 'numpy bincount'}))
    ctx=mp.get_context('spawn'); ready=ctx.Queue()
    with ctx.Pool(a.k, initializer=initialize,
                  initargs=((a.profile,str(a.fixtures.resolve()),a.parser_threads),ready)) as pool:
        workers=[ready.get(timeout=180) for _ in range(a.k)]
        assert len({w['pid'] for w in workers}) == a.k
        assert all(math.isclose(w['answer'],expected,rel_tol=1e-9,abs_tol=1e-6) for w in workers)
        if a.pilot:
            summaries=[]
            for rep in range(5):
                for detailed in ([False,True] if rep%2==0 else [True,False]):
                    summaries.append(measure(pool,workers,a,a.out/f'pair{rep}_{int(detailed)}',detailed))
            (a.out/'pilot.json').write_text(json.dumps(summaries,indent=2))
        else:
            measure(pool,workers,a,a.out/'measure',True)


if __name__ == '__main__':
    main()

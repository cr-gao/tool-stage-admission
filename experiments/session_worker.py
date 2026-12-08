"""Unprivileged per-session Python interpreter for bounded data-analysis tools.

Only benchmark helpers are exposed for file access. AST checks reduce accidental
side effects; they are not a security boundary for hostile Python programs.
"""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import time
import threading


def validate(code):
    tree=ast.parse(code)
    forbidden={'open','exec','eval','compile','getattr','setattr','delattr','globals','locals','vars','__import__','input','breakpoint','help','exit','quit'}
    for node in ast.walk(tree):
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            names=[a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import) else [(node.module or '').split('.')[0]]
            if any(n not in {'pandas','numpy','math','statistics','json','re','scipy'} for n in names):raise ValueError('Import not allowed')
        if isinstance(node,ast.Name) and (node.id in forbidden or node.id.startswith('_')):raise ValueError('Name not allowed')
        if isinstance(node,ast.Attribute) and (node.attr.startswith('_') or node.attr.startswith('read_') or node.attr in {'to_csv','to_json','to_excel','to_pickle','to_parquet','to_sql','to_hdf','load','save','dump','memmap','fromfile','frombuffer','ctypes','system','popen'}):raise ValueError('Use provided input helpers; file/network output is disabled')
    return tree


def main():
    import resource
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from payment_phases import Phases, execute
    worker_boot=time.monotonic()
    if os.environ.get("TOOL_CPU_SET"):
        os.sched_setaffinity(0,{int(x) for x in os.environ["TOOL_CPU_SET"].split(",")})
    import numpy as np
    import pandas as pd
    import scipy.stats
    import math
    import statistics
    import re
    import decimal
    # Resolve common lazy imports before the filesystem view is restricted.
    pd.to_datetime(['2023-01-01'])
    pd.DataFrame({'a':[1.,2.],'b':[2.,3.]}).corr()
    np.quantile([1.,2.],.5)
    # DataFrame/Series display imports formatters lazily; resolve before chroot.
    preview=pd.DataFrame({'a':[1.,2.],'b':['x','y']})
    str(preview.head());str(preview.dtypes);preview.info(buf=io.StringIO())
    preview.describe(include='all').to_string()
    # Load libraries before restricting the worker to its task workspace.
    workspace=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    memory_out=open(sys.argv[3],'w',buffering=1) if len(sys.argv)>3 else None
    smaps=open('/proc/self/smaps_rollup') if memory_out else None
    if os.getuid()!=0:raise RuntimeError('Worker requires root only for chroot/drop setup')
    os.chroot(workspace);os.chdir('/')
    os.setgroups([]);os.setgid(65534);os.setuid(65534)
    resource.setrlimit(resource.RLIMIT_AS,(8*1024**3,8*1024**3))
    resource.setrlimit(resource.RLIMIT_CPU,(180,180))
    resource.setrlimit(resource.RLIMIT_FSIZE,(16*1024**2,16*1024**2))
    root=Path('/inputs')
    phase={'value':'idle'}
    def memory_sample():
        start=time.monotonic()
        try:
            smaps.seek(0);text=smaps.read()
        except OSError:text=None
        memory_out.write(json.dumps({'mono_s':start,'phase':phase['value'],'smaps_rollup':text,
                         'collection_s':time.monotonic()-start})+'\n')
    def memory_sampler():
        while True:
            time.sleep(2)
            memory_sample()
    if memory_out:
        # Ensure even short sessions have a complete initial memory record.
        memory_sample()
        threading.Thread(target=memory_sampler,daemon=True).start()
    if hasattr(pd.options.mode,'max_threads'):pd.options.mode.max_threads=1
    cache={};reads=[];phase_metrics=Phases(os.environ.get('PHASE_TIMING','1')=='1')
    def payment_stage(index):return execute(root/'payments.csv',int(index),phase_metrics)
    def path(name):
        p=(root/name).resolve()
        if p.parent!=root or not p.is_file():raise ValueError('Only listed benchmark files allowed')
        return p
    def read_table(name):
        p=path(name);start=time.monotonic();cpu=time.process_time();hit=mode=='cache' and name in cache
        if hit:frame=cache[name]
        else:
            frame=pd.read_csv(p)
            if mode=='cache':cache[name]=frame
        result=frame.copy(deep=True)  # identical mutation semantics in reload/cache modes
        reads.append({'file':name,'cache_hit':hit,'wall_s':time.monotonic()-start,'cpu_s':time.process_time()-cpu})
        return result
    def read_text(name,start=0,limit=12000):return path(name).read_text()[max(0,int(start)):max(0,int(start))+min(20000,int(limit))]
    def read_json(name):return json.loads(path(name).read_text())
    env={'pd':pd,'np':np,'read_table':read_table,'read_text':read_text,'read_json':read_json,'payment_stage':payment_stage}
    print(json.dumps({'ready':True,'pid':os.getpid(),'pandas':pd.__version__,'startup_s':time.monotonic()-worker_boot,'affinity':sorted(os.sched_getaffinity(0))}),flush=True)
    for line in sys.stdin:
        phase['value']='tool'
        request=json.loads(line);reads.clear();phase_metrics.rows.clear();start=time.monotonic();cpu=time.process_time()
        before=resource.getrusage(resource.RUSAGE_SELF);output=io.StringIO();error=None
        try:
            tree=validate(request['code'])
            with contextlib.redirect_stdout(output):
                if tree.body and isinstance(tree.body[-1],ast.Expr):
                    final=tree.body.pop()
                    exec(compile(tree,'<tool>','exec'),env)
                    value=eval(compile(ast.Expression(final.value),'<tool>','eval'),env)
                    if value is not None:print(value)
                else:exec(compile(tree,'<tool>','exec'),env)
        except Exception as exc:error=f'{type(exc).__name__}: {exc}'[:1000]
        after=resource.getrusage(resource.RUSAGE_SELF)
        phase['value']='idle'
        print(json.dumps({'output':output.getvalue()[-12000:],'error':error,'pid':os.getpid(),
              'start_mono_s':start,'end_mono_s':time.monotonic(),'cpu_s':time.process_time()-cpu,
              'maxrss_kib':after.ru_maxrss,'minor_faults':after.ru_minflt-before.ru_minflt,'major_faults':after.ru_majflt-before.ru_majflt,
              'involuntary_switches':after.ru_nivcsw-before.ru_nivcsw,'reads':list(reads),
              'phases':list(phase_metrics.rows),'cache_bytes':sum(int(x.memory_usage(deep=True).sum()) for x in cache.values())}),flush=True)


if __name__=='__main__':main()

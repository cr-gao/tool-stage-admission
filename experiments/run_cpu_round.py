"""Sequential, detached-friendly CPU characterization supervisor and progress."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import time


def assess_pilot(path):
    rows=json.loads((path/'pilot.json').read_text())
    ratios={'p95': [], 'cpu_per_op': [], 'throughput_loss': []}
    for i in range(0,len(rows),2):
        off=next(r for r in rows[i:i+2] if not r['detailed'])
        on=next(r for r in rows[i:i+2] if r['detailed'])
        ratios['p95'].append(on['p95_client_s']/off['p95_client_s']-1)
        ratios['cpu_per_op'].append((on['cgroup_delta']['usage_usec']/on['n'])/(off['cgroup_delta']['usage_usec']/off['n'])-1)
        ratios['throughput_loss'].append(1-on['throughput_rps']/off['throughput_rps'])
    medians={k:statistics.median(v) for k,v in ratios.items()}
    return {'paired_relative_changes':ratios,'medians':medians,'limit':.03,
            'passed':all(v<=.03 for v in medians.values())}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,default=Path('/root/autodl-tmp/hardware-investigation'))
    p.add_argument('--name',default='cpu_characterization_round1')
    a=p.parse_args();base=a.base.resolve();out=base/'runs'/a.name
    out.mkdir(parents=True,exist_ok=False)
    statusfile=base/'artifacts/supervisor-status.json'
    done=0;total=130;started=time.time()
    def status(stage,code=None):
        data={'stage':stage,'completed':done,'total':total,'exit_code':code,
              'started_epoch_s':started,'updated_epoch_s':time.time(),'output':str(out)}
        tmp=statusfile.with_suffix('.tmp');tmp.write_text(json.dumps(data));tmp.replace(statusfile)
        (out/'status.json').write_text(json.dumps(data))
    env=os.environ.copy()
    for name in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
        env[name]='1'
    def run(tag,profile,k,variant='legacy',threads=1,duration=60,interval=.2,pilot=False):
        nonlocal done
        if shutil.disk_usage(base).free < 5*1024**3:
            raise RuntimeError('Less than 5 GiB disk space remains; preserving collected evidence')
        status(tag)
        runenv=env.copy()
        runenv['PYTHONPATH']=str(base/'diagnostics/pandas233') if variant=='legacy' else ''
        command=[sys.executable,'-m','experiments.cpu_characterization','--fixtures',str(base/'fixtures'),
                 '--out',str(out/tag),'--profile',profile,'--k',str(k),'--parser-threads',str(threads),
                 '--duration',str(duration),'--interval',str(interval)]
        if pilot:command.append('--pilot')
        with (out/f'{tag}.log').open('w') as log:
            proc=subprocess.Popen(command,env=runenv,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                rc=proc.wait(timeout=900)
            except BaseException:
                import signal
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                raise
            if rc:raise RuntimeError(f'{tag} failed with exit {rc}; see its log')
        done+=1
        status(tag+'_complete')
    try:
        status('cpu_preflight')
        files=list(Path('experiments').glob('*cpu*.py'))+[Path('experiments/hardware_probe.py')]
        (out/'source-sha256.json').write_text(json.dumps({str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in files},indent=2))
        for f in files:shutil.copy2(f,out/f.name)
        (out/'fixture-sha256.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (base/'fixtures').glob('*')},indent=2))
        subprocess.run([sys.executable,'experiments/hardware_probe.py','--out',str(out/'capabilities.json')],check=True,env=env)
        for variant in ['legacy','modern']:
            venv=env.copy();venv['PYTHONPATH']=str(base/'diagnostics/pandas233') if variant=='legacy' else ''
            with (out/f'{variant}-versions.txt').open('w') as f:
                subprocess.run([sys.executable,'-c','import pandas,numpy,sys,sqlite3; print(sys.version); print(pandas.__version__,numpy.__version__,sqlite3.sqlite_version)'],env=venv,stdout=f,check=True)
        for profile in ['csv_groupby','frame_groupby','sql_scan']:
            run('smoke_'+profile,profile,2,duration=2)
        for interval in [.2,1.0]:
            tag=f'pilot_{interval}'
            run(tag,'csv_groupby',20,duration=20,interval=interval,pilot=True)
            assessment=assess_pilot(out/tag)
            (out/f'{tag}_assessment.json').write_text(json.dumps(assessment,indent=2))
            if assessment['passed']:break
        else:
            raise RuntimeError('Profiler overhead gate failed at both intervals; review pilots before scaling')
        conditions=[(profile,k,rep) for profile in ['csv_groupby','frame_groupby','sql_scan']
                    for k in [1,4,8,16,20,32] for rep in range(5)]
        random.Random(20261207).shuffle(conditions)
        thread_conditions=[(k,t,rep) for k in [8,20,32] for t in [1,2,4,6] for rep in range(3)]
        random.Random(20261208).shuffle(thread_conditions)
        total=done+len(conditions)+len(thread_conditions)
        (out/'protocol.json').write_text(json.dumps({'legacy_conditions':conditions,'modern_parser_conditions':thread_conditions,
            'interval_s':interval,'duration_s':60,'native_thread_env':{k:env[k] for k in env if k.endswith('NUM_THREADS')},
            'load_model':'closed-loop saturation, no LLM; service scaling, not open-loop latency',
            'profiles':'CSV+groupby, persistent-frame groupby ablation, SQLite scan/sum; synthetic fixtures, not production traces',
            'limitations':['No cache/DRAM hardware counters','Pilot overhead gate uses legacy CSV K20; overhead may differ for short SQL calls','No GPU inference running; does not attribute end-to-end interference']},indent=2))
        for profile,k,rep in conditions:
            run(f'{profile}_K{k}_r{rep}',profile,k,interval=interval)
        for k,t,rep in thread_conditions:
            run(f'modern_csv_K{k}_T{t}_r{rep}','csv_groupby',k,'modern',t,interval=interval)
        status('cpu_round_complete',0)
    except BaseException as exc:
        (out/'failure.txt').write_text(f'{type(exc).__name__}: {exc}\n')
        status('cpu_round_failed',1)
        raise


if __name__=='__main__':
    main()

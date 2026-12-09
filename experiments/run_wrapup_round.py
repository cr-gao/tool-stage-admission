"""Final controlled N/K matrix. No outcome-dependent configuration selection."""
import hashlib,json,os,signal,subprocess,sys,time,shutil,threading
from pathlib import Path
BASE=Path(os.environ.get('BASE','/root/autodl-tmp/hardware-investigation'))

def main():
 out=BASE/'runs'/time.strftime('wrapup_%Y%m%d_%H%M%S');out.mkdir(parents=True)
 done=0;model=None;gpu=None;halt=threading.Event();telemetry=None;begin=time.monotonic()
 configs=[('N48K48',48,48),('N48K32',48,32),('N32K32',32,32),('N48K20',48,20)]
 protocol=dict(rates=[3.9553666836,6.2626639157,9.0],styles=['short','report'],seeds=[60,61,62],offered_duration_s=240,configs=configs,correctness='Deterministic tools only; model prose ungraded',selection='Fixed in advance. All four configs rerun, cyclic counterbalanced order. No positive-result stopping.',interpretation='Shared CPU quota; higher offered load may overload. Capacity and steady-state not assumed.')
 (out/'protocol.json').write_text(json.dumps(protocol,indent=2))
 def status(stage,code=None):
  d=dict(stage=stage,completed=done,total=74,exit_code=code,output=str(out));(out/'status.json').write_text(json.dumps(d));(BASE/'artifacts/supervisor-status.json').write_text(json.dumps(d))
 def frequency():
  with (out/'cpu-frequency.jsonl').open('w') as f:
   while not halt.is_set():
    try:
     text=Path('/proc/cpuinfo').read_text();mhz=[float(x.split(':')[1]) for x in text.splitlines() if x.startswith('cpu MHz')]
     f.write(json.dumps(dict(mono_s=time.monotonic(),mhz=mhz,note='Host-visible instantaneous MHz; not per-tool frequency or exclusive CPU measurement.'))+'\n');f.flush()
    except OSError:pass
    halt.wait(5)
 def cell(tag,n,k,rate,count,seed,style):
  nonlocal done
  if time.monotonic()-begin>43200:raise RuntimeError('12-hour batch budget reached')
  if shutil.disk_usage(BASE).free<3*2**30:raise RuntimeError('3 GiB disk reserve reached')
  status(tag)
  args=[sys.executable,'-m','experiments.real_sessions','--data',str(BASE/'final_inputs'),'--out',str(out/tag),'--n-cap',str(n),'--k',str(k),'--rate',str(rate),'--requests',str(count),'--seed',str(seed),'--profile','--workflow-style',style]
  with (out/(tag+'.log')).open('w') as log:
   proc=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   try:rc=proc.wait(timeout=1800)
   except BaseException:os.killpg(proc.pid,signal.SIGKILL);proc.wait();raise
  if rc:raise RuntimeError(tag+' process failed')
  summary=json.loads((out/tag/'summary.json').read_text())
  if summary['correct']!=count or summary['errors']:raise RuntimeError(tag+' correctness failed')
  done+=1
 try:
  status('wrapup_model_start')
  for p in Path('experiments').glob('*.py'):shutil.copy2(p,out/p.name)
  (out/'manifest.json').write_text(json.dumps(dict(code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('experiments').glob('*.py')},data_reference=json.loads((BASE/'final_inputs/reference.json').read_text()),python=sys.version),indent=2))
  with (out/'hardware.txt').open('w') as f:subprocess.run(['bash','-c','lscpu; nvidia-smi; cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /proc/sys/kernel/sched_schedstats'],stdout=f,stderr=subprocess.STDOUT,check=True)
  cmd=['vllm','serve',str(BASE/'model'),'--served-model-name','qwen3-8b','--host','127.0.0.1','--port','8000','--max-model-len','16384','--max-num-seqs','64','--gpu-memory-utilization','.85','--default-chat-template-kwargs','{"enable_thinking":false}']
  model=subprocess.Popen(cmd,stdout=(out/'model.log').open('w'),stderr=subprocess.STDOUT,start_new_session=True);os.environ['EXPERIMENT_MODEL_PID']=str(model.pid)
  import urllib.request
  for _ in range(180):
   if model.poll() is not None:raise RuntimeError('Model exited during startup')
   try:urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2);break
   except Exception:time.sleep(5)
  else:raise RuntimeError('Model startup timeout')
  telemetry=threading.Thread(target=frequency,daemon=True);telemetry.start()
  gpu=subprocess.Popen(['nvidia-smi','--query-gpu=timestamp,utilization.gpu,utilization.memory,memory.used,power.draw,clocks.sm,clocks.mem','--format=csv','-l','2'],stdout=(out/'gpu.csv').open('w'),stderr=(out/'gpu-errors.log').open('w'))
  for style in protocol['styles']:cell('smoke_'+style,1,1,.5,3,0,style)
  for si,seed in enumerate(protocol['seeds']):
   styles=protocol['styles'] if si%2==0 else list(reversed(protocol['styles']))
   for style in styles:
    rates=list(enumerate(protocol['rates']));rates=rates if si%2==0 else list(reversed(rates))
    for ri,rate in rates:
     shift=(si+ri+(style=='report'))%4;order=configs[shift:]+configs[:shift]
     for label,n,k in order:cell(f'{style}_r{ri}_s{seed}_{label}',n,k,rate,round(rate*240),seed,style)
  status('wrapup_analysis')
  subprocess.run([sys.executable,'-m','experiments.analyze_wrapup_round','--input',str(out),'--out',str(out/'analysis')],check=True)
  status('wrapup_complete',0)
 except BaseException as exc:
  (out/'failure.txt').write_text(repr(exc));status('wrapup_failed',1);raise
 finally:
  halt.set()
  if telemetry:telemetry.join(timeout=6)
  if gpu and gpu.poll() is None:gpu.terminate();gpu.wait(timeout=10)
  if model and model.poll() is None:
   os.killpg(model.pid,signal.SIGTERM)
   try:model.wait(timeout=30)
   except subprocess.TimeoutExpired:os.killpg(model.pid,signal.SIGKILL);model.wait()
if __name__=='__main__':main()

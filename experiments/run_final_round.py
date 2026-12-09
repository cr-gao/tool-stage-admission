"""Bounded final mechanism and policy batch."""
import os,json,time,subprocess,sys,shutil,signal
from pathlib import Path
BASE=Path(os.environ.get('BASE','/root/autodl-tmp/hardware-investigation'))
def main():
 out=BASE/'runs'/time.strftime('final_%Y%m%d_%H%M%S');out.mkdir(parents=True)
 done=0;model=None;started=time.monotonic();data=BASE/'final_inputs'
 def status(stage,code=None):
  d=dict(stage=stage,completed=done,total=done if code==0 else 65,exit_code=code,output=str(out));(out/'status.json').write_text(json.dumps(d));(BASE/'artifacts').mkdir(exist_ok=True);(BASE/'artifacts/supervisor-status.json').write_text(json.dumps(d))
 def run(tag,module,args,env=None):
  nonlocal done
  if time.monotonic()-started>21600:raise RuntimeError('Six-hour budget exhausted')
  if shutil.disk_usage(BASE).free<3*2**30:raise RuntimeError('Disk reserve reached')
  status(tag)
  with (out/(tag+'.log')).open('w') as f:
   p=subprocess.Popen([sys.executable,'-m',module]+args,stdout=f,stderr=subprocess.STDOUT,env=env,start_new_session=True)
   try:rc=p.wait(timeout=1800)
   except BaseException:os.killpg(p.pid,signal.SIGKILL);p.wait();raise
  if rc:raise RuntimeError(tag+' failed')
  done+=1
  return json.loads((out/tag/'summary.json').read_text()) if (out/tag/'summary.json').exists() else None
 def server(cpus=None):
  nonlocal model
  if model:
   os.killpg(model.pid,signal.SIGTERM)
   try:model.wait(timeout=30)
   except subprocess.TimeoutExpired:os.killpg(model.pid,signal.SIGKILL);model.wait()
  cmd=['vllm','serve',str(BASE/'model'),'--served-model-name','qwen3-8b','--host','127.0.0.1','--port','8000','--max-model-len','16384','--max-num-seqs','64','--gpu-memory-utilization','.85','--default-chat-template-kwargs','{"enable_thinking":false}']
  if cpus:cmd=['taskset','-c',cpus]+cmd
  model=subprocess.Popen(cmd,stdout=(out/('model_'+str(time.time())+'.log')).open('w'),stderr=subprocess.STDOUT,start_new_session=True)
  os.environ['EXPERIMENT_MODEL_PID']=str(model.pid)
  import urllib.request
  for _ in range(180):
   if model.poll() is not None:raise RuntimeError('Model exited')
   try:urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2);return
   except Exception:time.sleep(5)
  raise RuntimeError('Model timeout')
 def sessions(tag,n,k,rate,count,seed,profile=True):
  args=['--data',str(data),'--out',str(out/tag),'--n-cap',str(n),'--k',str(k),'--rate',str(rate),'--requests',str(count),'--seed',str(seed)]
  if profile:args+=['--profile']
  r=run(tag,'experiments.real_sessions',args)
  if r['correct']!=count or r['errors']:raise RuntimeError('Session correctness failed: '+tag)
  return r
 try:
  status('prepare')
  import pandas as pd
  from experiments.payment_phases import expected
  src=BASE/'real_tasks/inputs/dab/payments.csv'
  if not src.exists():
   from experiments.prepare_heavy_inputs import prepare
   prepare(BASE/'real_tasks')
  frame=pd.read_csv(src,usecols=['merchant','eur_amount','day_of_year','has_fraudulent_dispute']);refs=expected(frame,16)
  inputs=data/'inputs/dab';inputs.mkdir(parents=True,exist_ok=True)
  with (inputs/'payments.csv').open('w') as f:
   frame.to_csv(f,index=False)
   for _ in range(15):frame.to_csv(f,index=False,header=False)
  (inputs/'payments.csv').chmod(0o444);(data/'reference.json').write_text(json.dumps(refs))
  task=dict(id='payments',family='dab',split='calibration',shared_inputs=True,files=['payments.csv'],question='Describe the validated payment analysis.',workflow=[dict(code='import json\nprint(json.dumps(payment_stage('+str(i+1)+')))',expected=json.dumps(r)) for i,r in enumerate(refs)])
  (data/'tasks.json').write_text(json.dumps([task]))
  for p in Path('experiments').glob('*.py'):shutil.copy2(p,out/p.name)
  import hashlib
  (out/'manifest.json').write_text(json.dumps(dict(source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),scale=16,reference=refs,python=sys.version,code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('experiments').glob('*.py')}),indent=2))
  with (out/'hardware.txt').open('w') as f:
   subprocess.run(['bash','-c','lscpu; nvidia-smi; cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /proc/sys/kernel/sched_schedstats; df -h /root/autodl-tmp'],stdout=f,stderr=subprocess.STDOUT,check=True)
  server()
  sessions('smoke',1,1,1,3,0)
  overhead=[]
  for seed in range(3):
   pair={}
   for enabled in ([False,True] if seed%2==0 else [True,False]):
    os.environ['PHASE_TIMING']='1' if enabled else '0'
    pair[str(enabled)]=sessions(f'overhead_{seed}_{enabled}',48,20,8,96,seed,enabled)
   overhead.append(pair)
  import statistics
  instrument=statistics.median(p['True']['p95_s']/p['False']['p95_s']-1 for p in overhead)<=.03
  (out/'overhead.json').write_text(json.dumps(dict(pairs=overhead,primary_instrumented=instrument)))
  for seed in range(3):
   for mode in (['reload','preload'] if seed%2==0 else ['preload','reload']):
    for k in ([1,20,48] if seed%2==0 else [48,20,1]):
     tag=f'phase_{mode}_K{k}_s{seed}'
     run(tag,'experiments.phase_diagnostic',['--data',str(data),'--out',str(out/tag),'--mode',mode,'--k',str(k),'--duration','45'])
  os.environ['PHASE_TIMING']='1' if instrument else '0'
  pilot={n:sessions(f'cal_N{n}',n,n,12,480,31,instrument) for n in [24,32,48]}
  best=max(pilot,key=lambda n:pilot[n]['correct']/pilot[n]['span_s'])
  capped=sessions('cal_cap',48,20,12,480,31,instrument)
  capacity=min([r['correct']/r['span_s'] for r in pilot.values()]+[capped['correct']/capped['span_s']]);rates=[.6*capacity,.95*capacity]
  (out/'policy.json').write_text(json.dumps(dict(pilot=pilot,best_n=best,rates=rates,capped=capped)))
  for seed in range(3):
   for index,rate in enumerate(rates):
    policies=[('base',48,48),('cap',48,20),('nonly',best,best)]
    for label,n,k in (policies if seed%2==0 else list(reversed(policies))):sessions(f'policy_r{index}_s{seed}_{label}',n,k,rate,round(rate*240),seed+40,instrument)
  # Same cardinality tool sets; same NUMA node; no SMT sibling overlap.
  fixed=lambda tag,k,cpus,count:run(tag,'experiments.fixed_inference',['--data',str(data),'--out',str(out/tag),'--k',str(k),'--tool-cpus',cpus,'--count',str(count)])
  baseline=fixed('infer_unrestricted',0,'',36);chosen=None
  for count in [4,8]:
   server('0-'+str(count-1));r=fixed('infer_cal_'+str(count),0,'',36)
   if r['p95_s']<=baseline['p95_s']*1.1:chosen=count;break
  if chosen is None:
   (out/'placement_skipped.json').write_text('Inference-only affinity calibration exceeded 10% penalty for both sizes; no artificial bottleneck introduced.')
  else:
   overlap=','.join(map(str,range(20)));separate=','.join(map(str,range(chosen,chosen+20)))
   (out/'placement.json').write_text(json.dumps(dict(inference_cpus=list(range(chosen)),overlap=overlap,separate=separate,shared_quota=True,schedstat_available=False)))
   for seed in range(3):
    conditions=[('alone',0,''),('overlap20',20,overlap),('separate20',20,separate),('overlap48',48,overlap),('separate48',48,separate)]
    for label,k,cpus in (conditions if seed%2==0 else list(reversed(conditions))):fixed(f'placement_s{seed}_{label}',k,cpus,120)
  status('final_complete',0)
 except BaseException as e:
  (out/'failure.txt').write_text(repr(e));status('final_failed',1);raise
 finally:
  if model and model.poll() is None:os.killpg(model.pid,signal.SIGTERM)
if __name__=='__main__':main()

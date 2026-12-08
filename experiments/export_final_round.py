"""Export mixed phase/session/inference results using the results branch layout."""
import argparse,csv,gzip,hashlib,json,shutil
from pathlib import Path

def csv_file(path,rows):
 rows=list(rows)
 if not rows:return
 with gzip.open(path,'wt',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader()
  for row in rows:w.writerow({k:json.dumps(v) if isinstance(v,(dict,list)) else v for k,v in row.items()})

def export(source,out):
 out.mkdir(parents=True,exist_ok=False)
 for name in ['status.json','manifest.json','hardware.txt','policy.json','overhead.json','placement.json','placement_skipped.json']:
  if (source/name).exists():shutil.copy2(source/name,out/name)
 manifest=json.loads((source/'manifest.json').read_text())
 (out/'executed-source-sha256.json').write_text(json.dumps(manifest['code_sha256'],indent=2))
 (out/'code-reference.json').write_text(json.dumps(dict(repository='https://github.com/cr-gao/tool-stage-admission',branch='research/hardware-contention',commit='8f3bda7',note='Post-run code reference; exact executed hashes are recorded separately.'),indent=2))
 (out/'protocol.json').write_text(json.dumps(dict(note='Post-run description reconstructed from executed runner and per-cell configs; not a pre-run frozen protocol.',runner='experiments/run_final_round.py',phases=dict(modes=['reload','preload'],k=[1,20,48],repeats=3,duration_s=45),policy=dict(configs=[[48,48],[48,20],[32,32]],rates_source='policy.json',seeds=[40,41,42]),placement=dict(fixed_rate=1,requests=120,repeats=3),correctness='Deterministic tool outputs only; LLM prose ungraded.'),indent=2))
 for f in sorted(source.glob('*/summary.json')):
  cell=f.parent;dest=out/cell.name;dest.mkdir();shutil.copy2(f,dest/f.name)
  records=sorted(cell.glob('s[0-9]*.json'))
  def sessions():
   for path in records:
    r=json.loads(path.read_text());ts=r['tool_calls'];ms=r['model_calls']
    row={k:r.get(k) for k in ['id','task_id','correct','error','scheduled_mono_s','wake_mono_s','admit_mono_s','start_mono_s','end_mono_s','latency_s','n_wait_s']}
    row.update(tool_cpu_s=sum(t['cpu_s'] for t in ts),tool_wall_s=sum(t['end_mono_s']-t['start_mono_s'] for t in ts),k_wait_s=sum(t['queue_s'] for t in ts),llm_s=sum(m['end_mono_s']-m['start_mono_s'] for m in ms),tool_calls=len(ts),tool_errors=sum(bool(t['error']) for t in ts),prompt_tokens=sum(m['usage']['prompt_tokens'] for m in ms),completion_tokens=sum(m['usage']['completion_tokens'] for m in ms),minor_faults=sum(t['minor_faults'] for t in ts),major_faults=sum(t['major_faults'] for t in ts),involuntary_switches=sum(t['involuntary_switches'] for t in ts),maxrss_kib=max((t['maxrss_kib'] for t in ts),default=0),worker_startup_s=r['worker']['startup_s'])
    yield row
  if records:
   csv_file(dest/'sessions.csv.gz',sessions())
   with gzip.open(dest/'tool-phases.jsonl.gz','wt') as stream:
    for path in records:
     r=json.loads(path.read_text())
     for i,t in enumerate(r['tool_calls']):stream.write(json.dumps(dict(id=r['id'],call=i,start_mono_s=t['start_mono_s'],end_mono_s=t['end_mono_s'],queue_s=t['queue_s'],cpu_s=t['cpu_s'],phases=t.get('phases',[])))+'\n')
  for name in ['operations.jsonl','warmup.json']:
   if (cell/name).exists():
    with (cell/name).open('rb') as inp,gzip.open(dest/(name+'.gz'),'wb') as z:shutil.copyfileobj(inp,z)
  if (cell/'model_calls.json').exists():
   calls=json.loads((cell/'model_calls.json').read_text());csv_file(dest/'model_calls.csv.gz',({k:v for k,v in r.items() if k!='output'} for r in calls))
  if (cell/'tools').exists():export_tools=cell/'tools';shutil.copytree(export_tools,dest/'tools',ignore=shutil.ignore_patterns('*.log','resources.jsonl','operations.jsonl','warmup.json'))
  else:export_tools=None
  for src,dst in [(cell,dest)]+([(export_tools,dest/'tools')] if export_tools else []):
   if export_tools and src==export_tools:
    for name in ['operations.jsonl','warmup.json']:
     if (src/name).exists():
      with (src/name).open('rb') as inp,gzip.open(dst/(name+'.gz'),'wb') as z:shutil.copyfileobj(inp,z)
   if (src/'resources.jsonl').exists():
    with (src/'resources.jsonl').open() as inp,gzip.open(dst/'resources.jsonl.gz','wt') as z:
     previous=-float('inf');last=None
     for line in inp:
      r=json.loads(line);last={k:r[k] for k in ['mono_s','cgroup','collection_s']}
      if r['mono_s']-previous>=1:z.write(json.dumps(last)+'\n');previous=r['mono_s']
     if last and last['mono_s']!=previous:z.write(json.dumps(last)+'\n')
 (out/'payload-sha256.json').write_text(json.dumps({str(p.relative_to(out)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()},indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args();export(a.source,a.output)

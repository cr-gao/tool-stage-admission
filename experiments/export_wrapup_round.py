"""Stream a local wrap-up backup into the established per-cell results layout."""
import argparse,csv,gzip,hashlib,json,re,tarfile
from pathlib import Path

def export(archive,out):
 out.mkdir(parents=True,exist_ok=False);streams={};writers={};counts={};correct={};summaries={}
 try:
  with tarfile.open(archive,'r|gz') as tar:
   for member in tar:
    if not member.isfile():continue
    parts=Path(member.name).parts
    if '..' in parts or Path(member.name).is_absolute():raise ValueError('Unsafe archive path')
    src=tar.extractfile(member);name=parts[-1]
    if len(parts)==2 and re.fullmatch(r's\d+\.json',name):
     cell=parts[0];r=json.load(src);dest=out/cell;dest.mkdir(exist_ok=True)
     if cell not in streams:
      streams[cell]=gzip.open(dest/'session-records.jsonl.gz','wt');counts[cell]=correct[cell]=0
      f=gzip.open(dest/'sessions.csv.gz','wt',newline='');writers[cell]=(f,None)
     r.pop('answer',None);r.pop('memory_samples',None)
     for m in r['model_calls']:
      for key in ['request_messages','response','tools']:m.pop(key,None)
     for t in r['tool_calls']:
      for key in ['code','output']:t.pop(key,None)
     streams[cell].write(json.dumps(r,separators=(',',':'))+'\n');counts[cell]+=1;correct[cell]+=bool(r['correct'])
     ts=r['tool_calls'];ms=r['model_calls'];row={k:r[k] for k in ['id','correct','error','scheduled_mono_s','wake_mono_s','admit_mono_s','start_mono_s','end_mono_s','latency_s','n_wait_s']}
     row.update(k_wait_s=sum(t['queue_s'] for t in ts),tool_wall_s=sum(t['end_mono_s']-t['start_mono_s'] for t in ts),tool_cpu_s=sum(t['cpu_s'] for t in ts),llm_s=sum(m['end_mono_s']-m['start_mono_s'] for m in ms),completion_tokens=sum(m['usage']['completion_tokens'] for m in ms))
     f,w=writers[cell]
     if w is None:w=csv.DictWriter(f,fieldnames=list(row));w.writeheader();writers[cell]=(f,w)
     w.writerow(row)
    elif len(parts)==2 and name=='resources.jsonl':
     dest=out/parts[0];dest.mkdir(exist_ok=True);last=None;previous=-float('inf')
     with gzip.open(dest/'resources.jsonl.gz','wt') as z:
      for line in src:
       r=json.loads(line);last={k:r[k] for k in ['mono_s','cgroup','collection_s']}
       if r['mono_s']-previous>=1:z.write(json.dumps(last)+'\n');previous=r['mono_s']
      if last and last['mono_s']!=previous:z.write(json.dumps(last)+'\n')
    elif len(parts)==2 and name in ['summary.json','queue-windows.json']:
     dest=out/parts[0];dest.mkdir(exist_ok=True);data=src.read();(dest/name).write_bytes(data)
     if name=='summary.json':summaries[parts[0]]=json.loads(data)
    elif len(parts)==1 and name in ['protocol.json','status.json','manifest.json','hardware.txt']:(out/name).write_bytes(src.read())
    elif len(parts)==1 and name in ['gpu.csv','cpu-frequency.jsonl']:
     with gzip.open(out/(name+'.gz'),'wb') as z:
      for line in src:z.write(line)
 finally:
  for s in streams.values():s.close()
  for f,w in writers.values():f.close()
 assert len(summaries)==74 and set(counts)==set(summaries)
 for c,s in summaries.items():assert counts[c]==s['n'] and correct[c]==s['correct']==s['n'] and s['errors']==0
 manifest=json.loads((out/'manifest.json').read_text())
 (out/'executed-source-sha256.json').write_text(json.dumps(manifest['code_sha256'],indent=2))
 (out/'backup-provenance.json').write_text(json.dumps(dict(local_archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),sessions=sum(counts.values()),cells=len(counts),exclusions=['prompts','generated prose','per-session memory samples','workspaces','logs','source files'],retained='Per-session timing, tool phases, usage, correctness, worker metadata; cgroup samples ~1 Hz and endpoints; GPU/frequency telemetry.'),indent=2))
 print('Validated',sum(counts.values()),'sessions across',len(counts),'cells')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('archive',type=Path);p.add_argument('output',type=Path);a=p.parse_args();export(a.archive,a.output)

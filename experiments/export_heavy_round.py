"""Stream completed workflow evidence into a compact, auditable results payload.

No GPU or scientific-Python imports. Original prompt/tool traces stay on the host.
"""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import shutil


def export(source, output):
    output.mkdir(parents=True, exist_ok=False)
    for name in ['protocol.json', 'status.json']:
        shutil.copy2(source/name, output/name)
    manifest={}
    for path in source.glob('*.py'):
        manifest[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    (output/'executed-source-sha256.json').write_text(json.dumps(manifest,indent=2))
    for summary in sorted(source.glob('*/summary.json')):
        cell=summary.parent; dest=output/cell.name;dest.mkdir()
        shutil.copy2(summary,dest/'summary.json')
        fields=['id','task_id','correct','error','scheduled_mono_s','wake_mono_s','admit_mono_s',
                'start_mono_s','end_mono_s','latency_s','n_wait_s','tool_cpu_s','tool_wall_s',
                'k_wait_s','llm_s','budget_s','tool_calls','tool_errors','prompt_tokens',
                'completion_tokens','minor_faults','major_faults','involuntary_switches','maxrss_kib']
        with gzip.open(dest/'sessions.csv.gz','wt',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
            for path in sorted(cell.glob('s[0-9]*.json')):
                r=json.loads(path.read_text());ts=r['tool_calls'];ms=r['model_calls']
                row={k:r.get(k) for k in fields}
                row.update(tool_cpu_s=sum(t['cpu_s'] for t in ts),
                    tool_wall_s=sum(t['end_mono_s']-t['start_mono_s'] for t in ts),
                    k_wait_s=sum(t['queue_s'] for t in ts),
                    llm_s=sum(m['end_mono_s']-m['start_mono_s'] for m in ms),
                    budget_s=sum(m.get('context_budget',{}).get('budgeting_s',0) for m in ms),
                    tool_calls=len(ts),tool_errors=sum(bool(t['error']) for t in ts),
                    prompt_tokens=sum(m['usage']['prompt_tokens'] for m in ms),
                    completion_tokens=sum(m['usage']['completion_tokens'] for m in ms),
                    minor_faults=sum(t['minor_faults'] for t in ts),
                    major_faults=sum(t['major_faults'] for t in ts),
                    involuntary_switches=sum(t['involuntary_switches'] for t in ts),
                    maxrss_kib=max((t.get('maxrss_kib',0) for t in ts),default=0))
                writer.writerow(row)
        raw=cell/'resources.jsonl'
        if raw.exists():
            # Keep container counters at ~1 Hz, plus both endpoints. Full process
            # samples remain remote; exported memory peaks are sampling lower bounds.
            with raw.open() as inp,gzip.open(dest/'resources.jsonl.gz','wt',compresslevel=1) as out:
                previous=-float('inf');last=None
                for line in inp:
                    row=json.loads(line)
                    last={k:row[k] for k in ['mono_s','cgroup','collection_s']}
                    if row['mono_s']-previous>=1:
                        out.write(json.dumps(last)+'\n');previous=row['mono_s']
                if last and last['mono_s']!=previous:out.write(json.dumps(last)+'\n')
        print(cell.name,flush=True)
    hashes={str(p.relative_to(output)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in output.rglob('*') if p.is_file()}
    (output/'payload-sha256.json').write_text(json.dumps(hashes,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('source',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();export(args.source,args.output)

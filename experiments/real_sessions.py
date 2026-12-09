"""Real model/tool sessions and deterministic tool replay with isolated state."""
import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import re
import time
import threading

ACTIVE_PIDS=set()


def light_sampler(out,stop):
    model=int(os.environ.get('EXPERIMENT_MODEL_PID','0'))
    inference=set();refresh=0
    with (out/'resources.jsonl').open('w') as stream:
        while not stop.is_set():
            start=time.monotonic()
            if model and start-refresh>=2:
                inference={model}
                for _ in range(2):
                    for pid in list(inference):
                        raw=read_proc(pid,f'task/{pid}/children') or ''
                        inference.update(int(x) for x in raw.split())
                refresh=start
            row={'mono_s':start,'cgroup':{},'processes':[]}
            for name in ['cpu.stat','cpu.pressure','memory.current','memory.events','memory.pressure','io.pressure']:
                try:row['cgroup'][name]=Path('/sys/fs/cgroup',name).read_text()
                except OSError:row['cgroup'][name]=None
            for pid in inference|{os.getpid()}:
                row['processes'].append({'pid':pid,'role':'inference' if pid in inference else 'driver' if pid==os.getpid() else 'tool',
                                         'stat':read_proc(pid,'stat'),'main_thread_schedstat':read_proc(pid,'schedstat')})
            row['collection_s']=time.monotonic()-start
            stream.write(json.dumps(row)+'\n');stop.wait(max(0,.5-row['collection_s']))


def score(task,answer):
    text=answer.strip()
    # Models may explain their work before the explicit final-answer line.
    markers=list(re.finditer(r'(?m)^\s*ANSWER:\s*',text))
    if markers:text=text[markers[-1].end():].strip()
    def equal(a,b,tol):
        try:return math.isclose(float(a),float(b),rel_tol=0,abs_tol=tol)
        except ValueError:return ' '.join(a.lower().split())==' '.join(b.lower().split())
    if task['family']=='infi':
        found=dict(re.findall(r'@([\w]+)\[([^\]]+)\]',text))
        return all(k in found and equal(str(v),found[k],.0051) for k,v in task['expected'])
    expected=task['expected']
    if ',' in expected:
        return {x.strip() for x in expected.split(',')}=={x.strip() for x in text.split(',')}
    return equal(expected,text,5e-6)


def read_proc(pid,name):
    try:return Path(f'/proc/{pid}/{name}').read_text()
    except OSError:return None


async def sample_session(proc,record,stop):
    # No all-thread scans. PSS at 2 seconds; procfs actual duration retained.
    while not stop.is_set():
        start=time.monotonic()
        record['memory_samples'].append({'mono_s':start,'phase':record['phase'],
            'smaps_rollup':read_proc(proc.pid,'smaps_rollup'),'status':read_proc(proc.pid,'status'),
            'collection_s':time.monotonic()-start})
        try:await asyncio.wait_for(stop.wait(),2)
        except asyncio.TimeoutError:pass


async def session(task,rid,client,limiter,a,replay=None):
    rec={'id':rid,'task_id':task['id'],'family':task['family'],'phase':'startup',
         'model_calls':[],'tool_calls':[],'memory_samples':[],'answer':'','correct':False,
         'error':None,'start_mono_s':time.monotonic(),'mode':a.mode}
    import shutil
    work=a.out/'workspaces'/rid;work.mkdir(parents=True);work.chmod(0o755)
    inputs=work/'inputs';inputs.mkdir()
    for name in task['files']:
        src=a.data/'inputs'/task['family']/name
        if task.get('shared_inputs'):
            os.link(src,inputs/name)  # Immutable inputs, shared page cache; no per-session copying.
        else:shutil.copyfile(src,inputs/name)
        (inputs/name).chmod(0o444)
    inputs.chmod(0o555)
    env={k:os.environ[k] for k in ['PATH','LD_LIBRARY_PATH','TOOL_CPU_SET','PHASE_TIMING'] if k in os.environ}
    env.update(HOME=str(work),TMPDIR=str(work),OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    proc=None;monitor=None;stop=asyncio.Event()
    try:
        import sys
        proc=await asyncio.create_subprocess_exec(sys.executable,'-I',str(Path(__file__).with_name('session_worker.py').resolve()),
              str(work.resolve()),a.mode,*([str((a.out/f'{rid}_memory.jsonl').resolve())] if a.profile else []),cwd=work,env=env,
              stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
              start_new_session=True)
        ready=json.loads(await asyncio.wait_for(proc.stdout.readline(),60));rec['worker']=ready
        ACTIVE_PIDS.add(proc.pid)
        async def tool(code):
            queued=time.monotonic();rec['phase']='K_wait'
            async with limiter:
                start=time.monotonic();rec['phase']='tool'
                proc.stdin.write((json.dumps({'code':code})+'\n').encode());await proc.stdin.drain()
                result=json.loads(await asyncio.wait_for(proc.stdout.readline(),45))
            result.update(code=code,queue_s=start-queued,received_mono_s=time.monotonic())
            rec['tool_calls'].append(result)
            return {'output':result['output'],'error':result['error']}
        if replay:
            for original in replay['tool_calls']:
                rec['phase']='recorded_LLM_wait'
                # Reproduce recorded inter-tool gap, capped by original session budget.
                index=len(rec['tool_calls'])
                gap=original['start_mono_s']-(replay['tool_calls'][index-1]['received_mono_s'] if index else replay['start_mono_s'])
                await asyncio.sleep(min(60,max(0,gap)))
                value=await tool(original['code'])
                if value!={'output':original['output'],'error':original['error']}:
                    raise RuntimeError('Replay tool output mismatch')
            rec['correct']=True;rec['answer']='tool outputs match recorded reference'
        elif task.get('workflow'):
            # Controlled tool code with real interleaved model interpretation.
            from experiments.context_budget import fit_context, server_count
            report=getattr(a,'workflow_style','short')=='report'
            output_tokens=384 if report else 96
            instruction=('Write a structured analytical report of 220-260 words about each supplied validated output. Explain the reported fields, distinguish what the checks establish from what remains unknown, and suggest follow-up checks. Use only supplied facts; do not invent measurements or generate code.' if report else 'Reply with one short sentence describing the supplied counts. Do not generate code.')
            messages=[{'role':'system','content':'You interpret validated payment-analysis outputs. '+instruction},
                      {'role':'user','content':task['question']}]
            rec['correct']=True
            for step in task['workflow']:
                value=await tool(step['code'])
                matched=value['error'] is None and value['output'].strip()==step['expected']
                rec['correct']=rec['correct'] and matched
                if not matched:raise RuntimeError('Validated workflow output mismatch')
                messages.append({'role':'user','content':'Analysis result: '+value['output']})
                async def count_context(m,t):return await server_count(client,m,t)
                messages,budget=await fit_context(messages,[],count_context,output_tokens)
                start=time.monotonic();rec['phase']='LLM'
                response=await client.chat.completions.create(model='qwen3-8b',messages=messages,temperature=0,seed=0,max_tokens=output_tokens)
                msg=response.choices[0].message
                rec['model_calls'].append({'start_mono_s':start,'end_mono_s':time.monotonic(),
                    'request_messages':json.loads(json.dumps(messages)), 'usage':response.usage.model_dump(),
                    'max_tokens':output_tokens,'finish_reason':response.choices[0].finish_reason,'context_budget':budget,'response':msg.model_dump(exclude_none=True)})
                messages.append({'role':'assistant','content':msg.content or ''})
            rec['answer']=messages[-1]['content']
            rec['correctness_scope']='Deterministic tool outputs only; LLM prose is not graded.'
        else:
            messages=[{'role':'system','content':
              'You are a data analyst. Use python to inspect data and solve the task. Variables persist between calls. '
              'Available helpers: read_table(filename) returns a fresh pandas DataFrame for a CSV, read_json(filename) returns JSON, '
              'read_text(filename,start=0,limit=12000) reads documents. pd and np are available. Use these helpers for ALL file access. '
              'Do not import OS/network libraries or write files. Print results or put an expression last. '
              'Before calculating, inspect actual column names, dtypes, and a few rows; never guess schema names. '
              'For documented datasets, first read the available manual and readme to learn field meanings and calculation rules. '
              'read_json returns Python lists/dicts, not DataFrames; inspect type and structure before indexing. '
              'Write valid Python with top-level statements at column zero. After an error, inspect its cause and change the code; '
              'never repeat an unchanged failing call. Reuse variables and loaded data across calls. '
              'Use only the requested output format, including @field[value] syntax if requested. '
              'Use as many calls as needed, at most 8. Do not invent results. End with ANSWER: followed by exactly the requested format.'},
              {'role':'user','content':task['question']+'\nAvailable files: '+', '.join(task['files'])}]
            schema=[{'type':'function','function':{'name':'python','description':'Execute Python analysis with persistent variables and read_table/read_json/read_text helpers.','parameters':{'type':'object','properties':{'code':{'type':'string'}},'required':['code']}}}]
            tokens=0
            for turn in range(9):
                rec['phase']='context_budget'
                from experiments.context_budget import fit_context, server_count
                output_budget=min(1536,12288-tokens)
                async def count_context(m,t):return await server_count(client,m,t)
                messages,budget=await fit_context(messages,schema,count_context,output_budget)
                rec['phase']='LLM';start=time.monotonic()
                response=await client.chat.completions.create(model='qwen3-8b',messages=messages,tools=schema,
                    temperature=0,seed=0,max_tokens=output_budget,parallel_tool_calls=False,
                    tool_choice='none' if len(rec['tool_calls'])>=8 else 'auto')
                message=response.choices[0].message;usage=response.usage.model_dump() if response.usage else {}
                tokens+=usage.get('completion_tokens',0)
                rec['model_calls'].append({'start_mono_s':start,'end_mono_s':time.monotonic(),'usage':usage,
                    'request_messages':json.loads(json.dumps(messages)),'tools':schema,
                    'max_tokens':output_budget,'context_budget':budget,
                    'tool_choice':'none' if len(rec['tool_calls'])>=8 else 'auto',
                    'response':message.model_dump(exclude_none=True)})
                messages.append(message.model_dump(exclude_none=True))
                if not message.tool_calls:
                    rec['answer']=message.content or '';rec['correct']=score(task,rec['answer']);break
                for call in message.tool_calls:
                    if len(rec['tool_calls'])>=8:raise RuntimeError('Tool call budget exhausted')
                    if call.function.name!='python':raise ValueError('Unknown tool')
                    try:code=json.loads(call.function.arguments)['code'];result=await tool(code)
                    except (json.JSONDecodeError,KeyError) as exc:result={'error':str(exc)}
                    messages.append({'role':'tool','tool_call_id':call.id,'content':json.dumps(result)})
                if tokens>=12288:raise RuntimeError('Token budget exhausted')
            else:raise RuntimeError('Turn budget exhausted')
    except BaseException as exc:
        rec['correct']=False
        rec['error']=f'{type(exc).__name__}: {exc}'[:1000]
        if isinstance(exc,asyncio.CancelledError):rec['error']='Session timeout/cancellation'
    finally:
        rec['end_mono_s']=time.monotonic();rec['phase']='finished';stop.set()
        if monitor:await monitor
        if proc and proc.returncode is None:
            import signal
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            await proc.wait()
        if proc:ACTIVE_PIDS.discard(proc.pid)
        (a.out/f'{rid}.json').write_text(json.dumps(rec,indent=2))
    return rec


async def run(a):
    from openai import AsyncOpenAI
    from agentserve.loadgen import arrival_times
    a.out.mkdir(parents=True,exist_ok=False)
    tasks=json.loads((a.data/'tasks.json').read_text())
    tasks=[t for t in tasks if a.split=='all' or t['split']==a.split]
    if a.ids:tasks=[t for t in tasks if t['id'] in a.ids.split(',')]
    if not tasks:raise ValueError('No tasks selected')
    traces=[json.loads(p.read_text()) for p in a.replay.glob('s[0-9]*.json')] if a.replay else []
    traces=[r for r in traces if r.get('correct') and len(r.get('tool_calls',[]))>=2]
    if a.replay and not traces:raise ValueError('No correct multi-tool traces available; replay not fabricated')
    n= a.requests or len(tasks);schedule=arrival_times(a.rate,n,a.seed)
    sem=asyncio.Semaphore(a.n_cap);limiter=asyncio.Semaphore(a.k)
    origin=time.monotonic();sample_stop=threading.Event();sampler=None
    if a.profile:
        sampler=threading.Thread(target=light_sampler,args=(a.out,sample_stop),daemon=True);sampler.start()
    async with AsyncOpenAI(base_url='http://127.0.0.1:8000/v1',api_key='local',timeout=120,max_retries=0) as client:
        async def one(i):
            await asyncio.sleep(max(0,origin+schedule[i]-time.monotonic()));wake=time.monotonic()
            async with sem:
                admit=time.monotonic();trace=traces[i%len(traces)] if traces else None
                task=next(t for t in tasks if t['id']==trace['task_id']) if trace else tasks[i%len(tasks)]
                rec=await asyncio.wait_for(session(task,f's{i:03d}',client,limiter,a,trace),240)
            rec.update(scheduled_mono_s=origin+schedule[i],wake_mono_s=wake,admit_mono_s=admit,
                       latency_s=rec['end_mono_s']-origin-schedule[i],n_wait_s=admit-wake)
            (a.out/f's{i:03d}.json').write_text(json.dumps(rec,indent=2));return rec
        records=await asyncio.gather(*(one(i) for i in range(n)))
    sample_stop.set()
    if sampler:sampler.join(timeout=5)
    import numpy as np
    summary={'n':n,'correct':sum(r['correct'] for r in records),'errors':sum(r['error'] is not None for r in records),
             'span_s':time.monotonic()-origin,
             'p50_s':float(np.median([r['latency_s'] for r in records])),
             'p95_s':float(np.percentile([r['latency_s'] for r in records],95)),
             'mean_session_s':float(np.mean([r['end_mono_s']-r['start_mono_s'] for r in records])),
             'mean_tool_cpu_s':float(np.mean([sum(t['cpu_s'] for t in r['tool_calls']) for r in records])),
             'mean_tool_wall_s':float(np.mean([sum(t['end_mono_s']-t['start_mono_s'] for t in r['tool_calls']) for r in records])),
             'mean_tool_calls':float(np.mean([len(r['tool_calls']) for r in records])),
             'config':{k:str(v) if isinstance(v,Path) else v for k,v in vars(a).items()}}
    (a.out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary),flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--split',choices=['all','calibration','evaluation'],default='all');p.add_argument('--ids',default='')
    p.add_argument('--mode',choices=['cache','reload'],default='reload');p.add_argument('--requests',type=int,default=0)
    p.add_argument('--rate',type=float,default=.1);p.add_argument('--n-cap',type=int,default=1);p.add_argument('--k',type=int,default=1)
    p.add_argument('--seed',type=int,default=0);p.add_argument('--profile',action='store_true');p.add_argument('--replay',type=Path)
    p.add_argument('--workflow-style',choices=['short','report'],default='short')
    asyncio.run(run(p.parse_args()))

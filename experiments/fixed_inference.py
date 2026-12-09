"""Fixed offered inference trace with optional independent validated tool load."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


async def run(a):
    from openai import AsyncOpenAI
    from experiments.real_sessions import light_sampler
    a.out.mkdir(parents=True,exist_ok=False)
    requests=[dict(model='qwen3-8b',messages=[{'role':'system','content':'Explain the supplied data-analysis result in one short sentence.'},
                {'role':'user','content':f'For merchant group {i%12}, 2211776 transactions were analyzed with matching row counts. Summarize this validation.'}],
                temperature=0,seed=0,max_tokens=96) for i in range(a.count)]
    (a.out/'request-trace.json').write_text(json.dumps(requests))
    toolproc=None;tool_log=None;stop=threading.Event();sampler=threading.Thread(target=light_sampler,args=(a.out,stop),daemon=True)
    async with AsyncOpenAI(base_url='http://127.0.0.1:8000/v1',api_key='local',timeout=120,max_retries=0) as client:
        for r in requests[:12]:await client.chat.completions.create(**r)
        try:
            if a.k:
                tool_log=(a.out/'tools.log').open('w')
                toolproc=subprocess.Popen([sys.executable,'-m','experiments.phase_diagnostic','--data',str(a.data),
                    '--out',str(a.out/'tools'),'--k',str(a.k),'--duration',str(a.count/a.rate+20),
                    '--cpus',a.tool_cpus],stdout=tool_log,stderr=subprocess.STDOUT,start_new_session=True)
                # Do not start model timing until tool setup/warmup completes.
                for _ in range(180):
                    if (a.out/'tools/resources.jsonl').exists():break
                    if toolproc.poll() is not None:raise RuntimeError('Tool background exited before measurement')
                    await asyncio.sleep(1)
                else:raise RuntimeError('Tool readiness timeout')
            origin=time.monotonic();sampler.start()
            async def issue(i,request):
                scheduled=origin+i/a.rate
                await asyncio.sleep(max(0,scheduled-time.monotonic()))
                start=time.monotonic();first=None;pieces=[];usage=None
                async for part in await client.chat.completions.create(**request,stream=True,stream_options={'include_usage':True}):
                    if part.usage:usage=part.usage.model_dump()
                    if part.choices and part.choices[0].delta.content:
                        if first is None:first=time.monotonic()
                        pieces.append(part.choices[0].delta.content)
                end=time.monotonic()
                return dict(scheduled_mono_s=scheduled,start_mono_s=start,end_mono_s=end,
                            ttft_s=None if first is None else first-start,latency_s=end-start,
                            schedule_lag_s=start-scheduled,usage=usage,output=''.join(pieces))
            rows=await asyncio.gather(*(issue(i,r) for i,r in enumerate(requests)))
            (a.out/'model_calls.json').write_text(json.dumps(rows))
            if toolproc:
                rc=await asyncio.to_thread(toolproc.wait,timeout=180)
                if rc:raise RuntimeError('Background validated tools failed')
            import statistics
            latency=sorted(r['latency_s'] for r in rows)
            (a.out/'summary.json').write_text(json.dumps(dict(n=len(rows),p50_s=statistics.median(latency),
                p95_s=latency[int(.95*(len(rows)-1))],ttft_median_s=statistics.median(r['ttft_s'] for r in rows if r['ttft_s'] is not None),
                tool_k=a.k,tool_cpus=a.tool_cpus,rate=a.rate,trace_policy='Fixed requests/offsets; actual outputs and tokens recorded.'),indent=2))
        finally:
            stop.set()
            if sampler.is_alive():sampler.join(timeout=5)
            if toolproc and toolproc.poll() is None:
                import signal
                os.killpg(toolproc.pid,signal.SIGKILL);toolproc.wait()
            if tool_log:tool_log.close()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--k',type=int,default=0);p.add_argument('--tool-cpus',default='');p.add_argument('--count',type=int,default=120)
    p.add_argument('--rate',type=float,default=1)
    asyncio.run(run(p.parse_args()))

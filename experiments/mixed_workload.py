"""Controlled mixed-size agent requests with identical work across paired K runs."""
import argparse
import asyncio
import json
import random
from dataclasses import asdict
from pathlib import Path

import httpx
import pandas as pd
from langchain_openai import ChatOpenAI

from agentserve.agent import build_agent, run_task
from agentserve.loadgen import run_open_loop, summarize
from agentserve.monitor import Sampler
from agentserve.workloads import make_tasks


def schedule_classes(n, pattern, seed, block=40):
    if n <= 0 or block <= 0:
        raise ValueError('request count and block size must be positive')
    if pattern == 'heavy':
        return ['large'] * n
    if n % (2 * block):
        raise ValueError('request count must be divisible by twice the block size')
    classes = (['large'] * block + ['small'] * block) * (n // (2 * block))
    if pattern == 'shuffled':
        random.Random(seed + 1000).shuffle(classes)
    elif pattern != 'bursty':
        raise ValueError(pattern)
    return classes


async def run(a):
    if a.rate <= 0 or a.n_cap <= 0 or not 1 <= a.k <= 64:
        raise ValueError('rate and N must be positive; K must be between 1 and 64')
    classes = schedule_classes(a.requests, a.pattern, a.seed, a.block)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    banks = {size: make_tasks(Path(a.fixtures), 'analysis', size, 10, a.seed) for size in set(classes)}
    counts = {size: 0 for size in banks}
    tasks = []
    for size in classes:
        tasks.append(banks[size][counts[size] % 10])
        counts[size] += 1
    (out / 'tasks.json').write_text(json.dumps([asdict(t) for t in tasks], indent=2))
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8100', timeout=600) as executor, httpx.AsyncClient(base_url='http://127.0.0.1:8000') as metrics:
        (await executor.post('/admin/k', json={'k': a.k})).raise_for_status()
        model = ChatOpenAI(base_url='http://127.0.0.1:8000/v1', api_key='x', model='qwen3-8b', temperature=0, seed=0, max_tokens=512, timeout=600, max_retries=0)
        agents = {size: build_agent(model, 'analysis', bank[0].fixture, executor) for size, bank in banks.items()}
        async def request(task, rid):
            size = 'large' if Path(task.fixture).stem == 'events_large' else 'small'
            rec = await run_task(agents[size], task, rid)
            rec['workload_class'] = size
            return rec
        sampler = Sampler(metrics, Path('/sys/fs/cgroup/cpu.stat'))
        await sampler.start()
        try:
            records = await run_open_loop(tasks, a.rate, a.requests, a.n_cap, request, a.seed)
        finally:
            monitor = await sampler.stop()
        (out / 'requests.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in records))
        (out / 'samples.jsonl').write_text(''.join(json.dumps(s) + '\n' for s in sampler.samples))
        pd.DataFrame([{k:v for k,v in r.items() if k not in ('tool_records','llm_spans')} for r in records]).to_csv(out / 'requests.csv', index=False)
        manifest = {'schema_version': 2, **vars(a), 'summary':summarize(records, 10), 'monitor':monitor,
                    'by_class':{c:summarize([r for r in records if r['workload_class']==c],10) for c in banks}}
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        print(json.dumps(manifest, indent=2))
        if manifest['summary']['n_error'] or manifest['summary']['n_correct'] != a.requests:
            raise RuntimeError('Correctness gate failed; inspect saved records')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--fixtures', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--pattern', choices=['heavy','shuffled','bursty'], required=True)
    p.add_argument('--seed', type=int, required=True)
    p.add_argument('--k', type=int, required=True)
    p.add_argument('--requests', type=int, default=400)
    p.add_argument('--rate', type=float, default=20)
    p.add_argument('--n-cap', type=int, default=48)
    p.add_argument('--block', type=int, default=40)
    asyncio.run(run(p.parse_args()))

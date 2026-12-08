"""Bound rendered chat context using the serving model's tokenizer."""
import copy
import json
import time


async def fit_context(messages, tools, count, output_tokens, context_limit=16384):
    """Keep system/task and tool-call pairing; shorten observations before history.

    Full observations remain in session tool traces. No answers are summarized or
    invented. A safety margin covers small serving-template differences.
    """
    messages = copy.deepcopy(messages)
    edits = []
    started = time.monotonic()
    while True:
        info = await count(messages, tools)
        limit = min(context_limit, info['max_model_len'])
        if info['count'] + output_tokens + 256 <= limit:
            return messages, {'prompt_tokens': info['count'], 'context_limit': limit,
                              'reserved_output_tokens': output_tokens, 'edits': edits,
                              'budgeting_s': time.monotonic() - started}
        candidates = [(len(m.get('content') or ''), i) for i, m in enumerate(messages)
                      if m['role'] == 'tool' and len(m.get('content') or '') > 512]
        if candidates:
            size, index = max(candidates)
            content = messages[index]['content']
            try:
                value = json.loads(content)
            except (ValueError, TypeError):
                value = {'output': content}
            if not isinstance(value, dict):
                value = {'output': content}
            output = str(value.get('output', ''))
            keep = max(64, len(output) // 4)
            value['output'] = output[:keep] + '\n[Observation shortened for context; inspect smaller slices if needed.]\n' + output[-keep:]
            shortened = json.dumps(value)
            if len(shortened) < size:
                messages[index]['content'] = shortened
                edits.append({'kind': 'shorten_observation', 'message': index, 'before_chars': size, 'after_chars': len(shortened)})
                continue
        # Drop only complete old assistant/tool exchanges, never orphan a reply.
        starts = [i for i, m in enumerate(messages) if i >= 2 and m['role'] == 'assistant']
        if len(starts) > 1:
            begin, end = starts[:2]
            del messages[begin:end]
            edits.append({'kind': 'drop_old_exchange', 'messages': end - begin})
            continue
        raise ValueError('System/task and latest exchange cannot fit the context budget')


async def server_count(client, messages, tools):
    return await client.post('http://127.0.0.1:8000/tokenize', cast_to=dict,
                             body={'model': 'qwen3-8b', 'messages': messages, 'tools': tools,
                                   'add_generation_prompt': True,
                                   'chat_template_kwargs': {'enable_thinking': False}})


async def smoke():
    from openai import AsyncOpenAI
    async with AsyncOpenAI(base_url='http://127.0.0.1:8000/v1', api_key='local', max_retries=0) as client:
        tools = [{'type': 'function', 'function': {'name': 'python', 'parameters': {'type': 'object', 'properties': {'code': {'type': 'string'}}}}}]
        messages = [{'role': 'system', 'content': 'Answer briefly.'}, {'role': 'user', 'content': 'Report that the tool returned data.'},
                    {'role': 'assistant', 'tool_calls': [{'id': 'budget-check', 'type': 'function', 'function': {'name': 'python', 'arguments': '{"code":"print(data)"}'}}]},
                    {'role': 'tool', 'tool_call_id': 'budget-check', 'content': json.dumps({'output': 'row,12345,abcdef\n' * 12000, 'error': None})}]
        async def count(m, t): return await server_count(client, m, t)
        bounded, audit = await fit_context(messages, tools, count, 1536)
        assert audit['edits']
        response = await client.chat.completions.create(model='qwen3-8b', messages=bounded, tools=tools,
                                                        tool_choice='none', temperature=0, max_tokens=64)
        assert response.usage.prompt_tokens + 1536 <= audit['context_limit']
        print(json.dumps({'context_smoke': 'passed', 'audit': audit, 'actual_prompt_tokens': response.usage.prompt_tokens}))


if __name__ == '__main__':
    import asyncio
    asyncio.run(smoke())

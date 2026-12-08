import pytest
import asyncio
import json
from experiments.context_budget import fit_context
from experiments.real_sessions import score
from experiments.session_worker import validate


def test_named_fields_and_numeric_tolerances():
    task={'family':'infi','expected':[['mean','34.65']]}
    assert score(task,'ANSWER: @mean[34.65]')
    assert not score(task,'@mean[34.67]')
    assert not score(task,'34.65')
    assert score({'family':'dab','expected':'0.123217'},'ANSWER: 0.123217')
    assert score({'family':'dab','expected':'741, 709'},'709,741')
    assert not score({'family':'dab','expected':'NL'},'NL is the answer')
    assert score({'family':'dab','expected':'NL'},'The result is NL.\n\nANSWER: NL')
    assert not score({'family':'dab','expected':'NL'},'NL was a candidate.\nANSWER: BE')
    assert not score({'family':'dab','expected':'NL'},'ANSWER: NL\nANSWER: BE')


def test_analysis_code_and_guardrails():
    validate("df=read_table('payments.csv')\nprint(df.groupby('merchant').size())")
    validate("import scipy.stats\nnp.mean([1,2,3])")
    validate("pd.to_datetime(['2023-01-01'])")
    for code in ["import os", "open('/etc/passwd')", "pd.read_csv('https://example.com')", "df.__class__", "eval('1')"]:
        with pytest.raises(ValueError):validate(code)


def test_context_budget_preserves_task_pairing_and_original_observations():
    messages=[{'role':'system','content':'rules'}, {'role':'user','content':'task'},
              {'role':'assistant','tool_calls':[{'id':'a'}]},
              {'role':'tool','tool_call_id':'a','content':json.dumps({'output':'abc ' * 10000,'error':None})}]
    original=json.dumps(messages)
    async def count(m,t):return {'count':len(json.dumps(m))+len(json.dumps(t)), 'max_model_len':4096}
    bounded,audit=asyncio.run(fit_context(messages,[],count,512))
    assert audit['prompt_tokens']+512+256<=4096
    assert bounded[:3]==messages[:3]
    assert bounded[3]['tool_call_id']=='a'
    assert json.loads(bounded[3]['content'])['error'] is None
    assert json.dumps(messages)==original
    assert audit['edits']


def test_context_budget_removes_whole_old_exchange_and_rejects_oversized_task():
    base=[{'role':'system','content':'rules'}, {'role':'user','content':'task'}]
    messages=base+[{'role':'assistant','content':'x'*5000,'tool_calls':[{'id':'old'}]},
                   {'role':'tool','tool_call_id':'old','content':'ok'},
                   {'role':'assistant','tool_calls':[{'id':'new'}]},
                   {'role':'tool','tool_call_id':'new','content':'ok'}]
    async def count(m,t):return {'count':len(json.dumps(m)), 'max_model_len':2048}
    bounded,audit=asyncio.run(fit_context(messages,[],count,512))
    assert bounded==base+messages[-2:]
    assert audit['edits'][0]['kind']=='drop_old_exchange'
    with pytest.raises(ValueError,match='cannot fit'):
        asyncio.run(fit_context([{'role':'system','content':'x'*4000}],[],count,512))


def test_heavy_workflow_oracles_and_operations():
    import pandas as pd
    from collections import Counter
    from experiments.run_heavy_round import workflow
    import contextlib,io
    base=pd.DataFrame({'merchant':['a','b','a'],'eur_amount':[2.,4.,8.], 'day_of_year':[1,2,3],'has_fraudulent_dispute':[False,True,False]})
    frame=pd.concat([base]*3,ignore_index=True)
    env={'pd':pd,'read_table':lambda name:frame.copy()}
    for step in workflow(3,len(base),Counter(base.merchant)):
        validate(step['code'])
        output=io.StringIO()
        with contextlib.redirect_stdout(output):exec(step['code'],env)
        assert output.getvalue().strip()==step['expected']

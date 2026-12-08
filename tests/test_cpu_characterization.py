import json
import queue
import sqlite3

import pytest

from experiments import cpu_characterization as cpu
from experiments.run_cpu_round import assess_pilot


def test_profiles_have_known_answers(tmp_path):
    (tmp_path/'events_large.csv').write_text('user_id,value\n1,3\n1,4\n2,6\n')
    with sqlite3.connect(tmp_path/'tpch.db') as con:
        con.execute('CREATE TABLE lineitem(l_extendedprice REAL,l_quantity REAL)')
        con.executemany('INSERT INTO lineitem VALUES (?,?)',[(2,3),(4,5)])
    for profile,expected in [('csv_groupby',7),('frame_groupby',7),('sql_scan',26)]:
        ready=queue.Queue()
        cpu.initialize((profile,str(tmp_path),1),ready)
        assert ready.get()['answer']==expected
        assert cpu.operation()[0]==expected


def test_unavailable_accounting_is_not_zero(tmp_path):
    assert cpu.counters(cpu.read_file(tmp_path/'missing'))=={}
    assert cpu.counters('usage_usec 12\nnr_throttled 3')=={'usage_usec':12,'nr_throttled':3}


@pytest.mark.parametrize('overhead,passed',[(.01,True),(.05,False)])
def test_profiler_gate_checks_cpu_per_completed_operation(tmp_path,overhead,passed):
    rows=[]
    for _ in range(5):
        for enabled in [False,True]:
            rows.append({'detailed':enabled,'p95_client_s':1,'throughput_rps':10,'n':100,
                         'cgroup_delta':{'usage_usec':1000*(1+overhead if enabled else 1)}})
    (tmp_path/'pilot.json').write_text(json.dumps(rows))
    assert assess_pilot(tmp_path)['passed']==passed

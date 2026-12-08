"""Linux integration gate: privilege drop, persistent state, parser and PSS."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile


def main():
    p=argparse.ArgumentParser();p.add_argument('--base',type=Path,required=True);a=p.parse_args()
    root=Path(tempfile.mkdtemp(prefix='multistep-worker-smoke-', dir=a.base/'artifacts'))
    for mode in ['reload','cache']:
        work=root/mode;work.mkdir();inputs=work/'inputs';inputs.mkdir()
        (inputs/'sample.csv').write_text('user_id,value\n1,3\n1,4\n2,6\n');(inputs/'sample.csv').chmod(0o444)
        inputs.chmod(0o555)
        env=os.environ.copy()
        for key in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:env[key]='1'
        proc=subprocess.Popen([sys.executable,'-I',str(Path(__file__).with_name('session_worker.py').resolve()),
             str(work.resolve()),mode,str((root/f'{mode}.jsonl').resolve())],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
        commands=["df=read_table('sample.csv')\nprint(df.head())\nprint(df.dtypes)\nprint(df.describe())\ndf.info()\nvalue=df.groupby('user_id').value.sum().max()\nprint(value)",
                  "print(value)\nprint(read_table('sample.csv').value.sum())\nprint(pd.to_datetime(['2023-01-01'])[0].year)"]
        try:
            # communicate closes stdin, keeping this integration gate bounded.
            stdout,stderr=proc.communicate(''.join(json.dumps({'code':c})+'\n' for c in commands),timeout=60)
            if proc.returncode:raise RuntimeError(stderr)
            rows=[json.loads(line) for line in stdout.splitlines()]
            assert rows[0]['ready'] and len(rows)==3
            assert not rows[1]['error'] and not rows[2]['error'],rows
            assert '7' in rows[1]['output'] and '13' in rows[2]['output'] and '2023' in rows[2]['output']
            assert rows[2]['reads'][0]['cache_hit']==(mode=='cache')
            samples=[json.loads(line) for line in (root/f'{mode}.jsonl').read_text().splitlines()]
            assert samples and 'Pss:' in samples[0]['smaps_rollup']
            print(mode,'integration passed',flush=True)
        finally:
            if proc.poll() is None:proc.kill();proc.wait()


if __name__=='__main__':main()

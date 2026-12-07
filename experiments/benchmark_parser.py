"""Isolated CSV parsing diagnostic; run when the serving batch is idle."""
import argparse
import json
import time
from pathlib import Path
import pandas as pd

p = argparse.ArgumentParser()
p.add_argument('csv', type=Path)
p.add_argument('--out', type=Path, required=True)
a = p.parse_args()
rows = []
settings = [None, 1, 6] if hasattr(pd.options.mode, 'max_threads') else [None]
for threads in settings:
    if threads is not None:
        pd.options.mode.max_threads = threads
    for rep in range(5):
        cpu, start = time.process_time(), time.monotonic()
        frame = pd.read_csv(a.csv)
        parsed = time.monotonic()
        answer = frame.groupby('user_id').value.sum().max()
        ended = time.monotonic()
        rows.append({'pandas': pd.__version__, 'threads': getattr(pd.options.mode, 'max_threads', None),
                     'rep': rep, 'rows': len(frame), 'read_s': parsed-start,
                     'compute_s': ended-parsed, 'wall_s': ended-start,
                     'cpu_s': time.process_time()-cpu, 'answer': float(answer)})
        print(json.dumps(rows[-1]), flush=True)
a.out.write_text(json.dumps(rows, indent=2))

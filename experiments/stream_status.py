"""Read-only status stream for an SSH-connected local notifier."""
import json
import time
from pathlib import Path

base = Path('/root/autodl-tmp/hardware-investigation/artifacts')
previous = None
while True:
    try:
        state = json.loads((base / 'supervisor-status.json').read_text())
        if state['stage'] == 'batch' and state['exit_code'] is None:
            state = json.loads((base / 'batch-status.json').read_text())
    except (OSError, ValueError, KeyError) as exc:
        state = {'stage': 'status_unavailable', 'error': type(exc).__name__, 'exit_code': None}
    if state != previous:
        print(json.dumps(state), flush=True)
        previous = state
    if state.get('exit_code') is not None:
        break
    time.sleep(15)

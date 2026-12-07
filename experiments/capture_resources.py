"""Run a command with independent cgroup (20 ms) and GPU (1 s) samples."""
import argparse
import json
import subprocess
import threading
import time
from pathlib import Path


def sample_cpu(stop, path):
    with path.open("w", buffering=1) as out:
        while not stop.is_set():
            rec = {"monotonic_s": time.monotonic(), "epoch_s": time.time()}
            for name in ("cpu.stat", "cpu.pressure", "memory.current", "memory.events"):
                try:
                    rec[name] = Path("/sys/fs/cgroup", name).read_text().strip()
                except OSError as exc:
                    rec[name] = None
                    rec[name + "_error"] = str(exc)
            out.write(json.dumps(rec) + "\n")
            stop.wait(0.02)


def sample_gpu(stop, path):
    with path.open("w", buffering=1) as out:
        while not stop.is_set():
            rec = {"monotonic_s": time.monotonic(), "epoch_s": time.time()}
            try:
                p = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,utilization.memory,memory.used,power.draw,clocks.sm,clocks.mem,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3)
                rec.update(returncode=p.returncode, csv=p.stdout.strip(), error=p.stderr.strip())
            except (OSError, subprocess.TimeoutExpired) as exc:
                rec.update(csv=None, error=str(exc))
            out.write(json.dumps(rec) + "\n")
            stop.wait(1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    a.out.mkdir(parents=True, exist_ok=True)
    stop = threading.Event()
    threads = [threading.Thread(target=fn, args=(stop, a.out / name), daemon=True)
               for fn, name in [(sample_cpu, "cgroup.jsonl"), (sample_gpu, "gpu.jsonl")]]
    for thread in threads:
        thread.start()
    try:
        result = subprocess.run(command)
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=5)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

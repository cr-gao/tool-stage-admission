"""Read-only capability inventory. Does not alter host or container controls."""
import argparse
import ctypes
import errno
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path


def read(path):
    try:
        return {"value": Path(path).read_text().strip(), "error": None}
    except OSError as exc:
        return {"value": None, "error": str(exc)}


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30)
        return {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"returncode": None, "error": str(exc)}


def perf_permission():
    # perf_event_open for this process: disabled CPU cycles, exclude kernel/hypervisor.
    # Probe access without collecting host-wide counters; syscall number is x86_64 only.
    if platform.machine() != "x86_64":
        return {"status": "not_tested", "reason": "probe supports x86_64 only"}
    import struct
    attr = ctypes.create_string_buffer(128)
    struct.pack_into("IIQQQQQ", attr, 0, 0, 128, 0, 0, 0, 0, 1 | (1 << 5) | (1 << 6))
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.syscall(298, ctypes.byref(attr), 0, -1, -1, 0)
    if fd < 0:
        code = ctypes.get_errno()
        return {"status": "unavailable", "errno": code, "error": errno.errorcode.get(code)}
    os.close(fd)
    return {"status": "available"}


def collect():
    paths = ["/proc/self/cgroup", "/proc/self/status", "/proc/self/mountinfo",
             "/proc/sys/kernel/perf_event_paranoid", "/proc/sys/kernel/kptr_restrict",
             "/proc/driver/nvidia/params", "/sys/fs/cgroup/cpu.max",
             "/sys/fs/cgroup/cpu.stat", "/sys/fs/cgroup/cpuset.cpus.effective",
             "/sys/fs/cgroup/cpuset.mems.effective", "/sys/fs/cgroup/memory.max"]
    out = {"schema_version": 1, "epoch_s": time.time(), "monotonic_s": time.monotonic(),
           "platform": platform.platform(), "python": platform.python_version(),
           "files": {p: read(p) for p in paths}, "affinity": sorted(os.sched_getaffinity(0)),
           "cgroup_cpu_max_writable": os.access("/sys/fs/cgroup/cpu.max", os.W_OK),
           "sched_tracepoint_visible": Path("/sys/kernel/tracing/events/sched/sched_switch").exists(),
           "perf_event_open": perf_permission(),
           "tools": {k: shutil.which(k) for k in ["perf", "nsys", "ncu", "nvcc", "nvidia-smi"]},
           "commands": {}}
    for key, args in {
        "gpu": ["nvidia-smi", "--query-gpu=name,uuid,driver_version,memory.total", "--format=csv"],
        "gpu_topology": ["nvidia-smi", "topo", "-m"],
        "cpu_topology": ["lscpu", "-J"],
        "cpu_map": ["lscpu", "-p=CPU,CORE,SOCKET,NODE"],
        "disk": ["df", "-h", "/", "/root/autodl-tmp"],
        "packages": [os.sys.executable, "-m", "pip", "freeze"],
    }.items():
        out["commands"][key] = command(args)
    out["limits"] = ["Visible cgroup root may hide ancestor limits.",
                     "GPU counter permissions recorded from driver settings; no Nsight capture attempted.",
                     "Epoch timestamps come from the remote host; use monotonic time for durations."]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(collect(), indent=2))
    print(args.out)

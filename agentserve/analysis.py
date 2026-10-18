import json
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def collect_runs(root: Path) -> pd.DataFrame:
    rows = []
    for m in sorted(Path(root).glob("*/manifest.json")):
        man = json.loads(m.read_text())
        reqs = pd.read_csv(m.parent / "requests.csv")
        rows.append({
            "run": m.parent.name,
            "k": man["k"], "n_cap": man["n_cap"], "rate": man["rate"],
            "family": man["family"], "scale": man.get("scale"),
            **man["summary"],
            **{k: v for k, v in man.get("monitor", {}).items() if k in ("engine_idle_frac", "cpu_cores_used", "nr_throttled", "mean_running", "max_waiting")},
            "mean_tool_queue_s": reqs.tool_queue_s.mean(),
            "mean_tool_exec_s": reqs.tool_exec_s.mean(),
            "mean_llm_s": reqs.llm_s.mean(),
        })
    return pd.DataFrame(rows)


def plot_latency_vs_k(df: pd.DataFrame, out: Path) -> Path:
    df = df.sort_values("k")
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6))
    axes[0].plot(df.k, df.p50_s, "o-", label="p50")
    axes[0].plot(df.k, df.p95_s, "s-", label="p95")
    axes[0].set_xscale("log", base=2)
    axes[0].set_xlabel("tool-stage limit K")
    axes[0].set_ylabel("request latency (s)")
    axes[0].legend()
    axes[1].plot(df.k, df.goodput_rps, "o-")
    axes[1].set_xscale("log", base=2)
    axes[1].set_xlabel("tool-stage limit K")
    axes[1].set_ylabel("goodput (correct req/s within SLO)")
    axes[2].plot(df.k, df.mean_tool_queue_s, "o-", label="tool queue wait")
    axes[2].plot(df.k, df.mean_tool_exec_s, "s-", label="tool exec")
    axes[2].plot(df.k, df.mean_llm_s, "^-", label="LLM")
    axes[2].set_xscale("log", base=2)
    axes[2].set_xlabel("tool-stage limit K")
    axes[2].set_ylabel("mean seconds per request")
    axes[2].legend()
    fig.suptitle(f"{df.family.iloc[0]}/{df.scale.iloc[0]}  rate={df.rate.iloc[0]} req/s  N={df.n_cap.iloc[0]}")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return Path(out)


def plot_timeline(requests_csv: Path, out: Path, max_requests: int = 40) -> Path:
    df = pd.read_csv(requests_csv).sort_values("t_arrival")
    total = len(df)
    start = max(0, (total - max_requests) // 2)
    df = df.iloc[start:start + max_requests]
    t0 = df.t_arrival.min()
    fig, ax = plt.subplots(figsize=(10, 0.22 * len(df) + 1.2))
    for y, r in enumerate(df.itertuples()):
        a, s, e = r.t_arrival - t0, r.t_admit - t0, r.t_end - t0
        ax.barh(y, s - a, left=a, color="#bbbbbb")
        ax.barh(y, r.llm_s, left=s, color="#4c72b0")
        ax.barh(y, r.tool_queue_s, left=s + r.llm_s, color="#dd8452")
        ax.barh(y, r.tool_exec_s, left=s + r.llm_s + r.tool_queue_s, color="#55a868")
        ax.barh(y, max(0.0, e - s - r.llm_s - r.tool_queue_s - r.tool_exec_s), left=s + r.llm_s + r.tool_queue_s + r.tool_exec_s, color="#eeeeee")
    ax.set_yticks([])
    ax.set_xlabel(f"seconds since arrival of request {start} (requests {start}-{start + len(df) - 1} of {total})")
    ax.set_title("per-request stage breakdown (bars start at arrival; stages stacked by total time, not chronological)", fontsize=9)
    ax.legend(["admission wait (N)", "LLM", "tool queue (K)", "tool exec", "other"], loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return Path(out)


def plot_grid(df: pd.DataFrame, out: Path, metrics=("p50_s", "p95_s", "mean_tool_exec_s", "mean_llm_s")) -> Path:
    fig, axes = plt.subplots(1, len(metrics), figsize=(4.2 * len(metrics), 3.8))
    for ax, metric in zip(axes, metrics):
        table = df.pivot_table(index="n_cap", columns="k", values=metric).sort_index(ascending=False)
        im = ax.imshow(table.values, cmap="viridis_r", aspect="auto")
        ax.set_xticks(range(len(table.columns)), [str(c) for c in table.columns])
        ax.set_yticks(range(len(table.index)), [str(i) for i in table.index])
        ax.set_xlabel("tool-stage limit K")
        ax.set_ylabel("global cap N")
        ax.set_title(metric)
        for i in range(table.shape[0]):
            for j in range(table.shape[1]):
                v = table.values[i, j]
                if v == v:
                    ax.text(j, i, f"{v:.2f}", ha="center", va="center", color="white", fontsize=8)
        fig.colorbar(im, ax=ax, fraction=0.046)
    fig.suptitle(f"{df.family.iloc[0]}/{df.scale.iloc[0]}  rate={df.rate.iloc[0]} req/s")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return Path(out)

import json

import pandas as pd

from agentserve.analysis import collect_runs, plot_latency_vs_k, plot_timeline


def write_run(root, name, k, recs):
    d = root / name
    d.mkdir()
    pd.DataFrame(recs).to_csv(d / "requests.csv", index=False)
    (d / "manifest.json").write_text(json.dumps({"k": k, "n_cap": 8, "rate": 2.0, "family": "analysis", "scale": "large",
        "summary": {"p50_s": 1.0, "p95_s": 2.0, "goodput_rps": 1.5, "tool_fraction": 0.5, "n": len(recs), "n_correct": len(recs), "n_error": 0},
        "monitor": {"engine_idle_frac": 0.25, "cpu_cores_used": 3.5, "nr_throttled": 7, "mean_running": 2.0, "max_waiting": 0.0}}))


def rec(i, k):
    return {"request_id": f"r{i}", "task_id": "t", "t_arrival": i, "t_admit": i, "t_start": i, "t_end": i + 1.0,
            "latency_s": 1.0, "n_llm_calls": 2, "llm_s": 0.5, "n_tool_calls": 1, "tool_queue_s": 0.1 * k, "tool_exec_s": 0.3,
            "correct": True, "error": None}


def test_collect_runs_returns_one_row_per_run_with_summary_columns(tmp_path):
    write_run(tmp_path, "K1", 1, [rec(0, 1), rec(1, 1)])
    write_run(tmp_path, "K4", 4, [rec(0, 4)])
    df = collect_runs(tmp_path)
    assert list(df.sort_values("k").k) == [1, 4]
    assert {"p50_s", "p95_s", "goodput_rps", "tool_fraction", "n_cap", "rate", "run"} <= set(df.columns)
    assert df.set_index("k").loc[4, "mean_tool_queue_s"] == 0.4
    assert df.set_index("k").loc[4, "engine_idle_frac"] == 0.25 and df.set_index("k").loc[4, "cpu_cores_used"] == 3.5


def test_plots_write_png_files(tmp_path):
    write_run(tmp_path, "K1", 1, [rec(0, 1), rec(1, 1)])
    write_run(tmp_path, "K4", 4, [rec(0, 4)])
    out1 = plot_latency_vs_k(collect_runs(tmp_path), tmp_path / "lat.png")
    out2 = plot_timeline(tmp_path / "K1" / "requests.csv", tmp_path / "tl.png")
    assert out1.exists() and out2.exists()


def test_plot_grid_writes_heatmaps_over_n_and_k(tmp_path):
    from agentserve.analysis import plot_grid
    for n in (8, 16):
        for k in (1, 4):
            write_run(tmp_path, f"N{n}_K{k}", k, [rec(0, k)])
            m = tmp_path / f"N{n}_K{k}" / "manifest.json"
            d = json.loads(m.read_text()); d["n_cap"] = n; m.write_text(json.dumps(d))
    out = plot_grid(collect_runs(tmp_path), tmp_path / "grid.png")
    assert out.exists()

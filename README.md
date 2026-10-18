# results branch

Raw run outputs and rendered figures for the `tool-stage-admission` harness. This branch is an
orphan: it shares no history with `main` and only carries data.

- `runs/<tag>/<cell>/requests.csv` one row per request; `manifest.json` arguments, summary, monitor data.
- `figures/<tag>/` `summary.csv`, `grid.png` or `latency_vs_k.png`, `timeline_*.png`.

Every tag is described in `docs/EXPERIMENT_LOG.md` on `main`. Regenerate figures with
`python -m agentserve figures --runs runs/<tag> --out figures/<tag>`.

# results branch

Raw run outputs and rendered figures for the `tool-stage-admission` harness. This branch is an
orphan: it shares no history with `main` and only carries data.

- `runs/<tag>/<cell>/requests.csv` one row per request; `manifest.json` arguments, summary, monitor data.
- `figures/<tag>/` `summary.csv`, `grid.png` or `latency_vs_k.png`, `timeline_*.png`.

Every tag is described in `docs/EXPERIMENT_LOG.md` on `main`. Regenerate figures with
`python -m agentserve figures --runs runs/<tag> --out figures/<tag>`.


## Long-run heavy-workflow confirmation (2026-12-08)

`runs/heavy_confirmation_20261208/` contains the completed 21-stage confirmation
and `figures/heavy_confirmation_20261208/confirmation.png` (also PDF) its analysis.
All 85,296 sessions, including 96 warmup, passed row/group/join-checksum checks.
At fixed N=48 and 16 offered sessions/s, K=20 improved p95 in all six seed pairs
(median 16.9%) and mean batch completion rate rose from 7.954/s to 8.701/s.
The unprofiled pair agreed. Both offered rates overload the observed pipeline;
these are finite-batch queue-growth/drain results, not stationary latency or SLO
success rates. LLM prose and every numerical intermediate are not graded.

Code and the single detailed experiment log are in
[research/hardware-contention at 7b767fc](https://github.com/cr-gao/tool-stage-admission/tree/7b767fc).
Recompute locally with `python -m experiments.analyze_heavy_confirmation
<results-directory> --figures <figure-directory>` using that checkout.
Source hashes, frozen protocol, model/environment metadata and payload hashes
are included. Cgroup traces retain ~1 Hz samples and both endpoints; complete
process traces and model/tool transcripts remain on AutoDL. Previously discarded
small-data agent pilots are not published here. No code history is merged into
this orphan results branch.

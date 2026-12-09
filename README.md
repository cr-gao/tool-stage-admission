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


## Phase, preload and inference-placement characterization (2026-12-08)

[`runs/final_20261209_041345/`](runs/final_20261209_041345/) contains all 64 completed cells, with per-cell summaries, compact session/phase measurements and cgroup traces. [`figures/final_20261209_041345/`](figures/final_20261209_041345/) contains the phase-cost, paired-policy and placement plots plus summary.csv. No monolithic tar archive is required.

Preload retains the high-concurrency CPU penalty; fixed low-rate inference placement shows no improvement. Current policy results do not establish an advantage over tuned N-only; the fixed-K N48/K32 comparison is pending. See the run README for interpretation and provenance limits.

Recompute with [research/hardware-contention at 01950c9](https://github.com/cr-gao/tool-stage-admission/tree/01950c9):
```sh
python -m experiments.analyze_final_round --input runs/final_20261209_041345 --out figures/final_20261209_041345
```


## Final controlled N/K wrap-up (2026-12-09)

[runs/wrapup_20261209_064808/](runs/wrapup_20261209_064808/) contains 74 completed cells, 110,688 measured sessions plus six smoke sessions. [figures/wrapup_20261209_064808/](figures/wrapup_20261209_064808/) contains paired policy plots and the per-cell summary table. Four N/K settings, three loads, two LLM output demands, three paired seeds.

Fixed-K results show that a higher N hurts short-output CPU-heavy overload but helps longer inference overlap. N48/K20 improves short-output overloaded p95 over N32/K32 in all three seeds; long-output K seldom binds. Claims are restricted to the measured configurations and finite-batch loads. See the run README and code-reference.json for reproduction and limitations.

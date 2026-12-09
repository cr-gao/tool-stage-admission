Final controlled N/K wrap-up: 74 jobs, 110,688 formal sessions plus 6 smoke sessions. All deterministic tool checks passed.

Each cell: summary.json, sessions.csv.gz (one row per session), session-records.jsonl.gz (compact timing/phase/usage/worker records), resources.jsonl.gz (~1 Hz cgroup samples plus endpoints), queue-windows.json. Generated prose, prompts and per-session memory samples are omitted; full backup is retained locally. Global GPU and host-visible frequency traces are compressed at tag root. Frequency snapshots are not per-tool frequency measurements.

Protocol is the original pre-run protocol. Manifest records exact executed source hashes and reference answers. Code-reference.json identifies post-run reproducibility code, not a pre-run commit. This run reused final_inputs from final_20261209_041345; dataset lineage is documented in dataset-provenance.json.

Recompute using the linked code checkout:
python -m experiments.analyze_wrapup_round --input runs/wrapup_20261209_064808 --out figures/wrapup_20261209_064808

Findings: fixed K32, increasing N from32 to48 worsens short-output overloaded latency but substantially improves long-output overlap. At short9/s N48/K20 beats N32/K32 in all three paired seeds (p95 gains7.3%,2.8%,27.9%). At long output K rarely binds, so benefits of N48 must not be attributed to K. These are tested configurations, not proof of globally optimal policies. High-load runs accumulate queues; finite-batch completion rates and p95 are not stationary SLO metrics. LLM prose is ungraded. See the single EXPERIMENT_LOG.md on the code branch for full interpretation.

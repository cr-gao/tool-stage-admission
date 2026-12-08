Final mechanism characterization: 64 completed jobs.

Layout follows heavy_confirmation_20261208:
- <session-cell>/sessions.csv.gz: one row per session; tool-phases.jsonl.gz retains phase timestamps/counters.
- <phase-cell>/operations.jsonl.gz and warmup.json.gz: persistent-worker diagnostic records.
- <inference-cell>/model_calls.csv.gz: timing, usage and schedule offsets, excluding generated prose; tools/ contains independent background diagnostics.
- resources.jsonl.gz: cgroup data at approximately 1 Hz plus endpoints. Full process sampling and transcripts excluded.
- summary.json per cell; analysis.json at tag root. Figures in figures/final_20261209_041345/.

Recompute using research/hardware-contention at 01950c9:
python -m experiments.analyze_final_round --input runs/final_20261209_041345 --out figures/final_20261209_041345
Exporter: python -m experiments.export_final_round <original-run> <new-output>

The protocol.json is explicitly a post-run description, not falsely represented as a pre-run frozen protocol. Dataset source hash matches the preceding pinned DABstep provenance; expansion factor and references are in manifest.json. Model revision is not copied from a different machine without verification. Current host hardware is in hardware.txt; Python and pandas versions are in environment.json.

Findings: high tool concurrency raises wall and CPU costs after parsing is removed. Low-rate inference placement shows no improvement. Tested policies do not establish superiority over tuned N-only; N48/K32 fixed-K comparison remains pending. Correctness covers deterministic tool outputs, not generated prose.

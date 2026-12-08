# Final mechanism characterization

64 jobs completed successfully. `measurements.tar.gz` preserves per-session records, diagnostic operations, resources, summaries and executed Python sources; excludes workspaces and logs. Extract into a separate directory. Analysis: `python -m experiments.analyze_final_round --input <extracted> --out <analysis>`.

CPU cap reduces excessive tool concurrency. Preload retains the penalty; fixed low-rate inference placement shows no improvement. Current policy cells do not establish an advantage over tuned N-only. N48/K32 is pending for a fixed-K comparison. Full interpretation is in the code branch EXPERIMENT_LOG.md. Correctness validates deterministic tools, not LLM prose.

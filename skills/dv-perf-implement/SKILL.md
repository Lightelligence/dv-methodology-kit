---
name: dv-perf-implement
description: Implement performance monitors, checkers, stimulus and evidence adapters for approved slots. Use for instrumentation and qualification work.
---

# dv-perf-implement

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Read the approved slots and [measurement contract](../../templates/perf/measurement.md) (including frozen model fidelity, clock/DVFS corner, hop segments, and percentile algorithm). Map each slot to an existing test, sequence, monitor event, checker and actual DUT behavior coverpoint. Report missing definitions before coding.
2. Follow [dv-dev](../dv-dev/SKILL.md) for edits and its simulation authorization checks. Reuse existing monitors. Correlate across interfaces, count losses, retries and un-drained/in-flight transactions, emit per-flow IDs and optional hop-by-hop segments, and distinguish offered load from DUT acceptance. Implement warm-up, steady-state window and drain exactly as reviewed.
3. Have the project adapter emit [run records](../../templates/perf/evidence.json) (with optional `hop_latencies` summary) plus raw per-transaction JSONL/CSV sample artifacts from observed configuration, simulator exit and metrics. A trusted collector freezes `evidence/index.json`. Never fabricate records or change a target to pass.
4. Qualify timestamps, byte counts, correlation, statistics, boundaries, negative cases, invalid stimulus, censored samples and an independent cross-check. Run `skills/dv-perf-closure/scripts/verify_samples.py` on qualification raw samples to verify percentile computation, steady-state convergence, fairness and hop reconciliation. Report performed checks, run IDs, missing evidence and the code diff for [independent review](../dv-perf-review/SKILL.md).

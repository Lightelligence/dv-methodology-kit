---
name: dv-perf-implement
description: Implement performance monitors, checkers, stimulus and evidence adapters for approved slots. Use for instrumentation and qualification work.
---

# dv-perf-implement

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Read the approved slots and contracts. Map each slot to an existing test, sequence, monitor event, checker and actual behavior coverpoint. Report missing definitions before coding.
2. Follow [dv-dev](../dv-dev/SKILL.md) for edits and its simulation authorization checks. Reuse existing monitors. Correlate across interfaces, count losses and retries, and distinguish offered load from DUT acceptance. Implement warm-up, window and drain exactly as reviewed.
3. Have the project adapter emit [run records](../../templates/perf/evidence.json) from observed configuration, simulator exit, metrics and raw artifacts. A trusted collector freezes the index. Never fabricate records or change a target to pass.
4. Qualify timestamps, byte counts, matching, statistics and boundaries. Include negative cases, invalid stimulus and an independent cross-check. Report performed checks, run IDs, missing evidence and the code diff for [independent review](../dv-perf-review/SKILL.md).

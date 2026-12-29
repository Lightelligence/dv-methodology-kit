---
name: dv-perf-review
description: Independently review performance requirements, measurement implementations and regression evidence. Use for read-only investigation of false passes.
---

# dv-perf-review

Use the [policy](../../rules/performance.md), [input guide](../../templates/perf/README.md),
and [fake-pass anti-pattern catalog](references/fake-pass-antipatterns.md) with the project rules.

1. Stay read-only. Trace spec and topology to every mandatory slot and walk [perf-audit-checklist.md](../dv-perf-plan/references/perf-audit-checklist.md). Compare plan changes with the last reviewed baseline for deleted scenarios, relaxed criteria, or weakened model fidelity assumptions (0-cycle credits, ideal memory, disabled low-power). Flag missing review records.
2. Audit the implementation and evidence against all 12 items in [fake-pass-antipatterns.md](references/fake-pass-antipatterns.md): offered load vs DUT response, sustained occupancy vs momentary peak, warm-up convergence, censored/dropped/in-flight samples, percentile computation, per-flow starvation/fairness, stimulus-only coverage, and clock/boundary conversions.
3. Independently verify raw samples and waveforms:
   - Run `skills/dv-perf-closure/scripts/verify_samples.py` on raw JSONL/CSV transaction samples (with `--evidence <run.json>`) to recompute P50/P95/P99/P99.9/Max, check steady-state split-window drift, verify zero censored/un-drained samples, check per-flow Jain's fairness, and reconcile hop-by-hop latency sums.
   - Cross-check selected measurements against independent counters or [wave-inspector](../wave-inspector/SKILL.md) with authorized waveform access. For AXI, use the [xverif plugin](../../integrations/xverif.md) to compare `axi.statistics` counts and `axi.analysis` latency or outstanding transactions with the approved measurement window. Keep partial captures and unsupported metrics open.
4. Inspect qualification checks (threshold boundaries, insufficient load, empty samples, injected failures), collection provenance and revisions. Report severity, location, observed evidence, affected slots, owner and proposed resolution. List anything that could not be independently checked. Leave approval and waiver decisions to the designated owners.

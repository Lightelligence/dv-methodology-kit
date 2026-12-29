---
name: dv-perf-review
description: Independently review performance requirements, measurement implementations and regression evidence. Use for read-only investigation of false passes.
---

# dv-perf-review

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Stay read-only. Trace spec and topology to every mandatory slot. Compare plan changes with the last reviewed baseline for deleted scenarios or relaxed criteria. Flag missing review records.
2. Check actual offered load and DUT behavior. Trace boundaries, clock conversions, retries, missing samples, filters, percentile definitions, loss and data integrity. Look for stimulus-only coverage and empty captures.
3. Cross-check selected measurements against raw samples, independent counters or [wave-inspector](../wave-inspector/SKILL.md) with authorized waveform access. For AXI, use the [xverif plugin](../../integrations/xverif.md) to compare `axi.statistics` counts and `axi.analysis` latency or outstanding transactions with the approved measurement window. Keep partial captures and unsupported metrics open. Check threshold boundaries, insufficient load, empty samples and injected failures in the qualification record.
4. Inspect collection provenance and revisions. Report severity, location, observed evidence, affected slots, owner and proposed resolution. List anything that could not be independently checked. Leave approval and waiver decisions to the designated owners.

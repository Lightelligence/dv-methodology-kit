---
name: dv-perf-plan
description: Build a performance verification plan from specs, topology and existing VPs. Use for scope audits and mandatory scenario design before implementation.
---

# dv-perf-plan

Use the [policy](../../rules/performance.md), [input guide](../../templates/perf/README.md),
and [audit checklist](references/perf-audit-checklist.md) with the project rules.

1. Read the architecture and design baselines, workload inventory and existing [testplan](../dv-spec-to-testplan/SKILL.md). Identify each critical path, shared resource, clock/DVFS domain, and external model boundary (PHY/SerDes, memory controller, link partner).
2. Walk all 8 dimensions in [perf-audit-checklist.md](references/perf-audit-checklist.md): goodput & packet-size/IMIX sweep, latency tails & hop-by-hop breakdown, sustained concurrency & BDP/credit turnaround, contention/QoS/fairness/HoL, model fidelity & clock/DVFS, transient/recovery, low-power wakeup coupling, and cross-platform layering (RTL / Emulation / Arch-Model correlation). For each missing workload, undefined threshold, fidelity assumption or proposed N/A, report the source, uncertainty, decision owner and impact. Never invent a budget.
3. Draft `plan.json` and a complete [measurement contract](../../templates/perf/measurement.md) per distinct method (freezing model fidelity, clock corner, boundaries, hop segments, warm-up/steady-state convergence, percentile algorithm, and raw sample schema). Connect each requirement to a VP and each mandatory slot to its scenario, configuration, seed, platform and owner. Separate generator validity (`validity`) from DUT acceptance (`acceptance`). For multi-subsystem / full-chip rollout, also draft [correlation.json](../../templates/perf/correlation.json) (platform layering + RTL↔Arch-Model correlation pairs) and [tiers.json](../../templates/perf/tiers.json) (`pr` / `nightly` / `milestone` tiers + RTL/DV change-impact rules).
4. Deliver the draft, open questions and uncovered requirements to Architecture and the DV Lead. Leave approvals to the reviewers. Keep the approved baseline unchanged. Hand off to [implementation](../dv-perf-implement/SKILL.md) after review.

---
name: dv-perf-plan
description: Build a performance verification plan from specs, topology and existing VPs. Use for scope audits and mandatory scenario design before implementation.
---

# dv-perf-plan

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Read the architecture and design baselines, workload inventory and existing [testplan](../dv-spec-to-testplan/SKILL.md). Identify each critical path and its shared resources.
2. Build an audit matrix by path and metric. Cover baseline, sustained load, contention and recovery where relevant. For each missing workload, undefined threshold or proposed N/A, report the source, uncertainty, decision owner and impact. Never invent a budget.
3. Draft plan.json and a [measurement contract](../../templates/perf/measurement.md) per distinct method. Connect each requirement to a VP and each mandatory slot to its scenario, configuration, seed, platform and owner. Separate generator validity from DUT acceptance.
4. Deliver the draft, open questions and uncovered requirements to Architecture and the DV Lead. Leave approvals to the reviewers. Keep the approved baseline unchanged. Hand off to [implementation](../dv-perf-implement/SKILL.md) after review.

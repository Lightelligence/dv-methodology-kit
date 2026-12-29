---
trigger: model_decision
description: Apply when planning, implementing or reviewing performance measurements, checking waveform evidence, or evaluating performance closure.
---

# Performance verification policy

Apply these rules to performance work alongside [the DV guardrails](AGENTS.md).
Use the [input guide](../templates/perf/README.md) for the offline evidence check.

## Q1 — Agree on scope

Architecture owns budgets. DV Lead and subsystem owners review coverage against
specs, topology and workloads. Audit throughput, goodput, latency tails, sustained
concurrency, utilization, QoS, fairness, congestion, scaling, recovery and energy
where applicable. Record mandatory requirements or reviewed N/A with rationale.
Flag missing targets for decision. A script cannot detect a path omitted from the inventory.

Assign an owner and source to each requirement. Freeze the scenario, configuration,
seed, platform, measurement boundaries, window, sample sufficiency, integrity checks
and numeric criteria before execution. Scope or budget changes require a new
reviewed baseline. Keep earlier failures visible.

## Q2 — Qualify the measurement

DV owns monitor and checker qualification against the reviewed plan and TB version.
Test known intervals and byte counts, event matching, statistics, filtering, boundary
values and missing samples. Inject failures and invalid workloads. Cross-check actual
behavior against an independent counter, monitor or waveform. For FSDB evidence,
follow the [xverif plugin checks](../integrations/xverif.md). Record raw evidence.
Implementation and independent review remain separate responsibilities.

## Q3 — Account for every required run

Measure offered traffic separately from DUT response. Low generator load invalidates
a run. Insufficient DUT capacity with adequate stimulus fails a capacity requirement.
A momentary occupancy peak cannot prove sustained concurrency.

Use every approved execution slot as the denominator. Preserve all attempts.
Multiple current results for one slot block closure until reviewed resolution.
Track issues, owners, next actions and due dates. Escalate spec gaps to Architecture
and RTL defects to Design.

## Q4 — Review the release candidate

Require current evidence for every slot. Resolve outstanding issues and document
risks for the release authority. A waiver remains a separate decision and never
increases the verified pass count. The offline checker has no waiver bypass.

Separate write access to approved inputs, gate code and collected outputs. Run a
reviewed gate in trusted project CI. Verify review records, collection provenance,
independent checks and sign-off decisions outside this tool. Only the release
authority can approve release.

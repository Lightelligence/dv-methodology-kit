---
trigger: model_decision
description: Apply when planning, implementing or reviewing performance measurements, checking waveform evidence, or evaluating performance closure.
---

# Performance verification policy

Apply these rules to performance work alongside [the DV guardrails](AGENTS.md).
Use the [input guide](../templates/perf/README.md) for the offline evidence check.

## Q1 — Agree on scope and model fidelity

Architecture owns budgets. DV Lead and subsystem owners review coverage against
specs, topology and workloads. Audit throughput, effective goodput (including
packet-size / IMIX sweep), latency tails (with hop-by-hop breakdown), sustained
concurrency, BDP / credit turnaround, utilization, QoS, fairness, HoL blocking,
congestion, scaling, error/link recovery, low-power wakeup penalty and energy
where applicable. Record mandatory requirements or reviewed N/A with rationale.
Flag missing targets for decision. A script cannot detect a path omitted from
the inventory.

Assign an owner and source to each requirement. Freeze the scenario,
configuration, seed, platform (and cross-platform correlation scope across RTL,
Emulation/FPGA and Architecture Perf Model), clock/DVFS corner, external model
fidelity assumptions (PHY/SerDes/FEC latency, memory controller timing/refresh,
link-partner credit turnaround), measurement boundaries, warm-up/steady-state
window, sample sufficiency, integrity checks and numeric criteria before
execution. Scope, fidelity or budget changes require a new reviewed baseline.
Keep earlier failures visible.

## Q2 — Qualify the measurement

DV owns monitor and checker qualification against the reviewed plan and TB
version. Test known intervals and byte counts, event matching, statistics,
filtering, boundary values, censored/unmatched/in-flight samples and missing
samples. Inject failures and invalid workloads. Independently recompute tail
statistics and steady-state convergence from raw transaction samples where
available, and cross-check actual behavior against an independent counter,
monitor or waveform. For FSDB evidence, use the companion `xverif` MCP plugin
(installed separately via `Lightelligence/dv-plugins`) after verifying LSF
placement. Record raw evidence.
Implementation and independent review remain separate responsibilities.

## Q3 — Account for every required run and regression drift

Measure offered traffic separately from DUT response. Low generator load or
non-converged warm-up invalidates a run. Insufficient DUT capacity with
adequate stimulus fails a capacity requirement. A momentary occupancy peak
cannot prove sustained concurrency, and multi-flow aggregation cannot hide
per-flow starvation.

Use every approved execution slot as the denominator. Preserve all attempts.
Multiple current results for one slot block closure until reviewed resolution.
Track both absolute acceptance budgets and relative baseline drift so margin
erosion is surfaced before budget violation. Track issues, owners, next actions
and due dates. Escalate spec gaps to Architecture and RTL defects to Design.

## Q4 — Review the release candidate

Require current evidence for every slot. Resolve outstanding issues and document
risks for the release authority. Verify cross-platform correlation
(`RTL ↔ Emulation/FPGA ↔ Arch Perf Model`) against bounded error tolerances so
architecture-level projections remain calibrated to current RTL. Use tiered CI
execution (`pr` / `nightly` / `milestone` with change-impact routing) for fast
feedback, but never treat a non-milestone tier pass as full milestone closure.

A waiver remains a separate, structured decision (`waivers.json`) with explicit
approver, approval record, quantified risk, mitigation, expiry date, milestone
expiry and disallowed sign-off milestones (such as `TAPE_OUT`). Expired or
revoked waivers block risk acceptance, and active waivers never increase the
verified pass count or bypass `evidence_gate`.

Separate write access to approved inputs, gate/verifier code and collected
outputs. Agents must never modify collected performance evidence records or
alter frozen plan, release, qualification, waiver, correlation, tier,
measurement contract or gate/verifier files without explicit engineer and DV
Lead approval. Run a reviewed gate in trusted project CI. Verify review records,
collection provenance, independent checks and sign-off decisions outside this
tool. Only the release authority can approve release.

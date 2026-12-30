# Spec Ambiguity & VP Decomposition Checklist (`dv-spec-to-testplan`)

Use this checklist before writing TB code or DV testcases. Every applicable
lens must either produce concrete VPs/ambiguities or be explicitly marked
Out-of-Scope with rationale.

## 1. Ten-Lens Spec Ambiguity Scan

| # | Lens | What to Hunt For |
| :--- | :--- | :--- |
| 1 | **Cross-Section Contradictions** | Conflicting reset defaults, register bit widths/positions, strap polarities, signal names, or mode tables across Architecture/Design/RDL/Integration specs. |
| 2 | **Reset & Power-Up Semantics** | Unspecified POR vs warm/soft/domain reset scope, reset polarity, minimum hold cycles, async assert / sync deassert expectations, and post-reset clean credit/FIFO state. |
| 3 | **Boundary & Capacity Limits** | Unspecified min/max payload/MTU, burst-length limits, 4KB/alignment crossings, FIFO empty/full/almost-full thresholds, counter wrap/saturation, and address decode edges. |
| 4 | **Error, Illegal Access & Timeout** | Missing behavior on malformed packets, illegal CSR writes/reads, bus error responses (`SLVERR`/`DECERR`), ECC/FEC single- vs double-bit errors, timeout containment, and sticky vs self-clearing status bits. |
| 5 | **Clocking, CDC & Low-Power Coupling** | Unstated clock-ratio bounds, DVFS corners, clock-gating/power-gating/L0s/L1 wakeup latency, and retention state across low-power transitions. *(Note: Lint/CDC sign-off runs as RTL jobs, but functional clock/power assumptions affecting DV stimulus and checkers must still be resolved here.)* |
| 6 | **Ordering, Concurrency & Flow Control** | Unspecified posted vs non-posted ordering, ID reuse/collision rules, multi-initiator arbitration fairness/QoS, backpressure stalls, and credit-return/starvation handling. |
| 7 | **CSR / Register Semantics** | Missing access policy (`RW`, `RO`, `W1C`, `RW1S`, `WO`, `RC`), write-mask/byte-enable behavior, reserved-bit reads/writes, lock/shadow registers, and HW-vs-SW write priority. |
| 8 | **Security, Privilege & Isolation** | Unspecified privilege/namespace/PASID/TrustZone filtering, fault containment between tenants/VFs, and unauthorized register/DMA access handling. |
| 9 | **Debug, Observability & Telemetry** | Missing specification of error counters, interrupt masking/coalescing, debug status snapshots, trace triggers, and perf-counter increment conditions. |
| 10 | **Block ↔ Subsystem ↔ Top Boundary** | Implicit assumptions about what a neighboring block, top-level tie-off, firmware boot sequence, or external link partner guarantees. Always record ownership explicitly so nothing falls between block and top DV. |

## 2. Nine-Category VP Completeness Matrix

| Category | Required Verification Focus (DV Testcases / Formal / GLS / Emu) |
| :--- | :--- |
| `Positive` | Nominal datapaths, supported mode matrices, valid config sweeps, expected outputs. |
| `Boundary` | Min/max payload & burst, alignment/4KB boundary, FIFO empty/full/wrap, counter wrap, address edges. |
| `Negative` | Error injection, malformed inputs, illegal CSR access, timeout containment, fault isolation. |
| `Reset/Recovery` | POR, mid-traffic soft/domain reset, error/link recovery without hung credits or stale state. |
| `Clock/LowPower` | Frequency-ratio corners, dynamic CG/PG/L0s/L1 entry/exit, retention and wakeup behavior. |
| `Concurrency/Perf` | Multi-route overlap, arbiter contention, backpressure stress; quantitative budgets must link to `PERF-xxx` in `dv-perf-plan`. |
| `CSR/Register` | Reset values, access semantics, byte-enables, lock/alias/reserved bits (coordinate with `ral-csr-selfcheck`). |
| `Security/Isolation` | Privilege/access-control enforcement, illegal cross-domain access blocking, fault containment. |
| `Debug/Telemetry` | Interrupts, error/status logging, counters, debug hooks and observability registers. |

## 3. Verification Method Selection (DV Scope Only)

All DV Verification Points map to one of the four DV execution methods (Lint and CDC belong to RTL jobs, not the DV VP matrix; simulation VPs always map to DV testcases, never RTL unit tests):

- **`Sim`**: Dynamic RTL simulation DV testcases (UVM / directed / constrained-random).
- **`Emu`**: Emulation / FPGA DV testcases for long-window traffic, firmware boot, refresh/thermal/recovery tails.
- **`GLS`**: Gate-level simulation DV testcases for post-synthesis/post-P&R reset, X-propagation, and timing-sensitive init/recovery.
- **`Formal`**: Formal property verification (FPV) for deadlock/livelock freedom, arbitration fairness, protocol invariants, X-prop, and exhaustive corner proofs.

## 4. Eight "Paper Testplan" Anti-Patterns to Reject

1. **Happy-Path-Only Plan**: 100% `Positive` VPs with zero `Boundary`, `Negative`, or `Reset/Recovery` coverage.
2. **Manual-Wave-Only P0 Checker**: Putting `"manual waveform inspection"`, `"visual check"`, or `"log review"` in `Checker / SVA` for a `P0` VP.
3. **Unanchored VP (Missing Spec Ref)**: Writing VPs with `Spec Ref = TBD` or invented behavior not traceable to any spec section/requirement.
4. **Silent Waiver Laundering**: Marking a hard or failing VP `Waived` without named approver and written rationale.
5. **Silent Baseline Deletion / Downgrade**: Deleting a mandatory VP or downgrading `P0 -> P2` during testplan updates without baseline diff review.
6. **Copy-Paste Umbrella VP**: Bundling 10 independent features into one vague VP row ("verify all error modes") that cannot be closed atomically.
7. **Unregistered "Implemented" Testcase**: Marking a VP `Implemented` or `Verified` when its referenced DV testcase does not exist in the project's test registry.
8. **Unlinked Performance Claim**: Including numeric latency/throughput targets in `Concurrency/Perf` VPs without linking to a `PERF-xxx` requirement governed by `dv-perf-plan` / `dv-perf-closure`.

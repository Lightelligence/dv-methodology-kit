# Performance Verification Audit Checklist (`dv-perf-plan`)

Use this matrix during Q1 planning to ensure no critical hardware, modeling, or
statistical dimension is silently omitted. Every applicable dimension must map
to `MANDATORY` requirements or a reviewed `N/A` entry with explicit rationale.

| # | Audit Dimension | Mandatory Questions / Failure Modes to Catch | Example Metrics & Criteria |
| :--- | :--- | :--- | :--- |
| 1 | **Throughput, Goodput & Packet-Size Sweep** | Does the plan cover **64B / min-frame pps** (header/arbiter bottleneck), **max-frame / Jumbo** (bandwidth bottleneck), **IMIX**, and **unaligned / 4KB-crossing** bursts? Is effective goodput separated from raw line-rate (FEC/Flit/TLP/CRC/IFG)? | `effective_goodput_gbps >= X`, `min_pkt_pps >= Y`, `protocol_efficiency_pct >= Z` |
| 2 | **Latency Tails & Hop-by-Hop Breakdown** | Are Mean, P50, P95, **P99**, P99.9, and Max defined with an explicit percentile algorithm? Are intermediate **hop segments** recorded so regressions localize immediately instead of only flagging end-to-end failure? | `p99_latency_ns <= B`, per-hop `mean/p99` sum reconciles with end-to-end |
| 3 | **Sustained Concurrency & BDP / Credit Turnaround** | Does the DUT sustain required outstanding transactions across the **entire steady-state window** (not a momentary peak)? Is link-partner **credit-return turnaround latency** modeled realistically for the target BDP (not 0-cycle)? | `sustained_outstanding >= N`, `credit_starvation_cycles <= K` |
| 4 | **Contention, QoS, Fairness & HoL Blocking** | Under multi-initiator / multi-VC / mixed-priority contention, is per-flow starvation prevented? Are **Jain's Fairness Index**, **max inter-grant gap**, and **high-vs-low priority interference (Noisy Neighbor)** checked? | `jains_fairness >= 0.95`, `max_inter_grant_ns <= G`, `hi_prio_p99_delta <= D` |
| 5 | **Model Fidelity, Clocking, CDC & DVFS** | Are **PHY/SerDes/FEC latency**, **DDR/HBM refresh + bank conflict**, **clock frequency ratios / DVFS corners** (Nominal/Turbo/Low-V), and **PLL ±ppm drift / async CDC** explicitly declared? Flag any ideal SRAM or 0-cycle stub! | Explicit fidelity block in `measurement.md`; separate slots per critical clock corner |
| 6 | **Transient, Backpressure & Error Recovery** | How fast does throughput/latency recover after **link retrain, FEC error burst, ECC scrub, credit pause, or partial reset**? Does burst absorption prevent unintended drops? | `recovery_time_to_95pct_us <= R`, `unexpected_loss == 0` |
| 7 | **Low-Power / Power-Perf Coupling** | With **CG / PG / PCIe L0s-L1 / UCIe L1** enabled, what is the **first-packet wakeup latency** and steady-state throughput penalty vs always-on? | `wakeup_first_pkt_latency_ns <= W`, `lp_throughput_penalty_pct <= P` |
| 8 | **Cross-Platform Layering & Model Correlation** | Which slots run on **RTL** (microarchitecture exact, short window), **Emulation/FPGA** (long tail, refresh, real traces), and **Arch Perf Model**? Is there a **RTL ↔ Arch Model correlation slot** (error <= ±X%)? | `rtl_vs_arch_model_err_pct <= 5%`, platform explicitly tagged per slot |

## Planning Guardrails
- Never invent numeric targets. Record missing budgets as open decisions for Architecture / DV Lead.
- Every `MANDATORY` slot must separate **Stimulus Validity** (`validity`: offered load, sample count, convergence, correlation) from **DUT Acceptance** (`acceptance`: latency, goodput, concurrency, fairness, zero data mismatch/loss).
- Freeze `measurement.md` and record its SHA-256 in `plan.json` before execution begins.

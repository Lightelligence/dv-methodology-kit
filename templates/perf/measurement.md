# Measurement contract — review and freeze before executing

## 1. Identity & Approval
- Requirement ID / VP / Spec source & revision:
- Scenario / Configuration / Platform (RTL / Emulation / FPGA / Arch-Model) / Seed policy:
- Owner / Independent Reviewer / Review record:

## 2. Model Fidelity & Physical Environment Assumptions
- Clock domains, frequencies, ratios, DVFS corner (Nominal / Turbo / Low-V), async CDC & PLL ±ppm drift:
- PHY / SerDes / PCS / FEC / gearbox latency model (cycle-accurate vs fixed stub, exact cycles/ns):
- Memory / external slave model fidelity (DDR/HBM timing + refresh + bank conflict vs ideal SRAM):
- Link partner credit-return turnaround latency, BDP sizing, flow-control (PFC/PAUSE/credit) assumptions:
- Low-power features state (CG / PG / L0s / L1 / UCIe L1 enabled vs disabled; wakeup latency impact):

## 3. Workload, Packet-Size / Granularity & Traffic Validity
- Offered load definition, generator calibration, backpressure handling and validity threshold (separate from DUT accepted load):
- Payload / frame size sweep (64B min-frame pps, Jumbo/max burst, IMIX, unaligned / 4KB-crossing):
- Protocol overhead breakdown (line-rate vs effective goodput: FEC / Flit / TLP / CRC / IFG / credit):

## 4. Boundaries, Correlation & Hop-by-Hop Breakdown
- Start and end observation points (first-bit vs last-beat, interface signals, timestamp resolution):
- Hop-by-hop latency breakdown segments (e.g., `ingress -> arb/noc -> egress -> phy`) and reconciliation tolerance:
- Transaction ID correlation across interfaces; retries, drops, timeouts, unmatched and in-flight/censored sample policy (never silently drop):

## 5. Window, Steady-State Convergence & Statistics
- Warm-up duration/count, steady-state convergence criterion (split-window drift <= X%), observation window, drain completeness:
- Minimum effective sample count and multi-seed / repeat policy:
- Metric, unit, target and comparison (`min`/`max`/`eq`); exact percentile algorithm (`nearest-rank` vs `linear`) for P50/P95/P99/P99.9/Max:
- Multi-flow fairness / starvation / HoL criteria (Jain's Fairness Index, max inter-grant gap, noisy-neighbor delta) and transient recovery criterion (time to 95% steady-state):

## 6. Integrity, Qualification & Provenance
- Data integrity checker, expected traffic and actual DUT behavior coverage (never stimulus-only):
- Qualification tests (all 8 base checks + raw-sample recomputation + independent counter/waveform cross-check):
- Relevant RTL/TB/VIP/config revisions, raw sample artifact schema (JSONL/CSV), trusted collector and change-rebaseline triggers:
- Unresolved questions & open risk items:

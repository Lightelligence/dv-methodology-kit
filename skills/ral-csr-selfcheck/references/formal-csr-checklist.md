# Formal CSR Verification & Anti-False-Proof Checklist (Track 1: CSR RTL)

Formal CSR (e.g., Synopsys **VC Formal CSR App**) verifies **Spec (`.rdl` / IP-XACT) ↔ CSR RTL Code** exhaustively. It does **not** verify UVM RAL or DV testbench code — always pair it with Track 2 (`audit_ral.py` + Frontdoor DV testcases) locked to the exact same `.rdl` revision.

## 1. Scope Covered Exhaustively by Formal CSR (on CSR RTL)
- [ ] **Reset values**: Hard (POR) and soft/warm reset values of every non-volatile register field.
- [ ] **Software access semantics**: `RW`, `RO`, `WO`, `W1C`, `W0C`, `W1S`, `W0S`, `RC`, `RS`, reserved bits (RAZ/WI or spec-defined).
- [ ] **Byte-enable (`WSTRB`) / sub-word writes**: Writing enabled bytes never corrupts or clears adjacent disabled bytes (critical for `W1C`/`W0C` sticky status registers).
- [ ] **Address decode & non-interference**: Writing register A never modifies register B; unmapped address holes and illegal accesses (write to RO, read from WO) return spec-compliant bus responses (`OKAY` vs `SLVERR`/`DECERR`) without hanging.
- [ ] **Lock / Write-Protect & Sticky semantics**: Locked fields block SW writes until the specified unlock/reset event; sticky fields survive soft reset as specified.
- [ ] **HW/SW concurrent write priority**: Simultaneous `hw_we`/`hwset`/`hwclr` and SW write on the same cycle resolves deterministically per spec.

## 2. Six Formal CSR "False-Proof" Traps to Audit Before Sign-off
| # | Trap | Why It Lies | Required Proof |
| :--- | :--- | :--- | :--- |
| 1 | **`Bounded` Treated as `Proven`** | A property only proved for N=10 cycles can still fail after reset sequence or lock transition. | Require `Proven` status for sign-off; investigate every `Bounded` / `Undetermined` property. |
| 2 | **Over-Constrained Bus `assume`** | Tight `assume` constraints block back-to-back writes, partial `WSTRB`, or unmapped addresses, hiding real RTL decode bugs. | Audit all custom `assume` statements and verify companion cover properties (`write`, `read`, `wstrb`, `illegal_addr`) are `Covered` (non-vacuous). |
| 3 | **SW-Only Proof Ignoring HW Side** | Only verifying bus reads/writes while tying off or abstracting `hw_we`/`hwset`/`hwclr` misses HW-vs-SW race bugs. | Verify HW update ports are actively driven in Formal or explicitly tracked for dynamic DV closure. |
| 4 | **Spec Revision Drift (RTL vs DV)** | Formal CSR runs on RDL rev A while UVM RAL was generated from RDL rev B. | Record exact `.rdl`/`.yaml` git SHA for both Formal CSR and UVM RAL generation. |
| 5 | **Top-Level Integration Override** | Block-level Formal passed with default parameters/tie-offs, but top-level integration overrides `BASE_ADDR`, clock gating, or address decoder width. | Always run Track 2 Subsystem/Top Frontdoor connectivity + cross-bridge DV testcases. |
| 6 | **Mistaking CSR Access for Functional Effect** | Proving a CSR flop updates does not prove downstream RTL (DMA/IRQ/FSM) actually obeys the CSR bit. | Verify downstream hardware behavior with dedicated functional DV testcases. |

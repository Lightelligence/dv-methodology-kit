# XinAnRiver Ethernet Quirk Card (4x200G)

> Cross-check live details in `$XWIKI_DIR/de/eth-sys.md`. Project-specific integration facts & recurring DV traps only.

## 1. Instance, Modes & Address Map
- **Wrapper**: `u_eth_sys_wrapper` — 4x200G ports, 2x112G SerDes lanes per port.
- **Dual Datapath Modes (`eth_c2c_axi_sel`)**:
  - `0`: **PAXI 3.0 normal mode** (`PAXI3.0 > RCLINK > CESOC`).
  - `1`: **PAXI 1.5 C2C mode** (`PAXI1.5 > MPCS_LL`).
  - **Known Spec Discrepancy**: Spec §5.1 vs §7.4 disagree on default `eth_c2c_axi_sel` — always confirm RTL reset strap and TB config explicitly rather than assuming a default.
- **Port APB Register Map**:
  - Base: `0x10_8070_0000 + N * 0x4_0000` (for port `N in 0..3`).
  - Four 64 KB sub-blocks per port: `PAXI`, `RCLINK`, `MAC`, `ETH_SYS_SoC`.
- **Per-Port SRAM Map**:
  - 8 KB SRAM per port at `0x10_4020_0000 + N * 0x2000`.

## 2. AXI & Protocol Integration Boundaries
- **UV Ethernet IP AXI Restrictions**:
  - Vendor UV Ethernet IP supports **neither non-unique AXI IDs nor interleaved read data**.
  - The Ethernet subsystem wrapper performs ID-uniqueness and read-interleave conversion at the eNOC <-> ETH boundary. Any violation causes silent corruption or protocol assertion failures.
- **Posted AXI Writes**:
  - Subsystem uses posted AXI writes (`AWCACHE = 4'b0001`). Do not write scoreboard/SVA assumptions requiring write-response (`B`) ordering to guarantee far-end visibility without an explicit fence/readback.
- **OEFH GPU-ID Field**:
  - GPU-ID is carried in `user[9:0]`.
  - **Known Open Gap**: G13 SA collision handling is an open spec/design gap — flag it in testplans/reviews instead of inventing unapproved expected behavior.

## 3. Debug / Review Checklist Hooks
- On ETH->NoC or NoC->ETH data corruption/deadlock: check `eth_c2c_axi_sel` mode consistency, AXI ID uniqueness / read interleave conversion at wrapper boundary, and `AWCACHE=4'b0001` posted-write ordering.
- On ETH FEC / retry / reset-recovery coverage holes: inspect `iod_ethernet_fec_fault_isolation_cg`, `iod_ethernet_retry_layer_delivery_cg`, and `iod_ethernet_reset_recovery_cg` before creating new tests.

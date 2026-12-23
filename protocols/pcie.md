# XinAnRiver PCIe Quirk Card (Gen5 x8 EP)

> Cross-check live details in `$XWIKI_DIR/de/sys-pcie.md`. Project-specific integration facts & recurring DV traps only.

## 1. Instance & Integration Parameters
- **Wrapper**: `u_sys_pcie_async_wrapper` (DWC PCIe EP 6.35a + AkroStar Gen5 PHY x4).
- **Clocking / Reset Straps**:
  - `CX_PIPE_PCLK_MODE = 2`.
  - `app_hold_phy_rst = 1` during early bring-up until PHY/controller handshake releases it.
  - CRSC scratch bit 31 soft-PERST mask quirk (`3f4a2e01` convention — verify mask state before asserting domain/soft PERST).
- **Payload & Burst Caps**:
  - **512 B MPS / MRRS** strap configuration.
  - **1 KiB AXI burst cap** (`CC_SLV_MTU = 1024`, `CC_SLV_BURST_LEN = 32` beats at 256-bit / 32 B per beat). Issuing >32-beat bursts stalls the PCIe AXI bridge and downstream sysDMA.
- **NoC Timeout Bits**:
  - Bits **6 and 7** correspond to `pcie_dbi_s` and `pcie_s` timeout reporting. Check these first on silent hang / APB/DBI stall signatures.

## 2. High-Frequency DV & VIP Traps
- **Host VIP Posted `MEM_WR` Pacing Trap**:
  - Synopsys PCIe Host VIP returns `ACCEPT` when a posted `MEM_WR` is **enqueued**, not when it completes on the wire.
  - Firing unpaced back-to-back posted `MEM_WR` transactions saturates credits/queues and starves concurrent `MEM_RD` and `target_appl0` `CplD` completions (often manifesting as false timeout or `UVM_FATAL` / watchdog expiry).
  - *Mitigation*: pace posted writes or fence with non-posted reads / explicit credit/completion checkpoints.
- **Benign `Killed` in VIP `%I-` Logs**:
  - Synopsys PCIe sequencer prints benign `%I-` informational lines containing the word `Killed` during normal shutdown/abort transitions; never treat `%I-` matches as fatal LSF kills (`parse_vcs_log.py` filters these).
- **Route 4 Address Disjointness**:
  - Keep PCIe Inbound BAR2 regions strictly disjoint from sysDMA and UCIe4 Outbound windows when running multi-route overlap tests.

## 3. Debug / Review Checklist Hooks
- On PCIe hang/timeout: check `app_hold_phy_rst`, LTSSM state, NoC timeout bits `[7:6]`, burst length `<= 32` beats (`<= 1 KiB`), and Host VIP posted-write pacing before blaming RTL.
- On soft-PERST / reset recovery tests: verify CRSC scratch bit 31 mask and confirm `a_pcie_domain_resets_follow_pcie_por` / `a_no_request_after_link_violation` assertions have real attempts and zero failures.

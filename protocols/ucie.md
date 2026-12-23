# XinAnRiver UCIe Quirk Card (5x UAXI R110 x16)

> Cross-check live details in `$XWIKI_DIR/de/ucie-sys.md`. Project-specific integration facts & recurring DV traps only.

## 1. Instance, Interfaces & CSR Map
- **Instances**: 5x `sys_ucie_async_wrapper` (UVIP UAXI R110 x16, max 16 GT/s).
- **Datapath / Control Interfaces**:
  - **AXI4**: 256-bit data, 48-bit address, 14-bit ID on `plclk`.
  - **APB3**: 200 MHz `pclk`.
- **CSR Space (`0x0000 .. 0xFFFF` per instance)**:
  - Sub-regions: `UAXI_Core`, `UCIe_Adapter`, `UCIe_PHY`, `UCIe_Pfmn`, `UCIE_SYS_CSR`.
- **Known Spec Naming Discrepancy**:
  - Spec mixes `ucie_freq_state` vs `ucie_state` — verify against generated RDL/RTL signal name before writing SVA, RAL accesses, or testplans.

## 2. Clocking, Reset & DFS Handshake Rules
- **Common Reference Clock (`ucie_refclk`)**:
  - Both dies **must** share a common 100 MHz `ucie_refclk`; frequency/clock mismatch overflows the Rx FIFO.
- **Reset Hold & Release**:
  - `ucie_rst_n` hold and post-release wait must be **>= 32 cycles of the slowest active clock**. Shortening reset in fast-sim or gatesim (`+SKIP_DPLL_LOCK`) risks leaving adapter/PHY state machines out of sync.
- **DFS 4-Phase Frequency Switch (`phy_dfs_freq`)**:
  - Encoding: `0` = 250 MHz (4 GT/s), `1` = 500 MHz (8 GT/s), `2` = 750 MHz (12 GT/s), `3` = 1 GHz (16 GT/s), `7` = 100 MHz reset.
  - Verify full 4-phase handshake completion before launching post-DFS traffic.
- **Shared REXT Arbiter**:
  - Calibration/REXT resource is shared across instances via `phy_id[2:0]` arbitration; concurrent bring-up sequences must tolerate arbiter wait states.

## 3. Debug / Review Checklist Hooks
- On B2B UCIe link-up failure: confirm `UCIE_B2B_TRAIN_SIM_OPTS` inheritance in `iod_top_tests.bzl`, common 100 MHz `ucie_refclk`, >=32-cycle `ucie_rst_n` settle, and REXT arbiter grant (`phy_id[2:0]`).
- On UCIe coverage exclusions: adapter/PHY unexercised exclusions live in dedicated files (`cov_ucie.el`, `cov_ucie_adp_phy_unexercised.el`, `cov_ucie_adp_phy_unexercised_line.el`) — never mix into other IP `.el` files.

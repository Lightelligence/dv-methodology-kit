# XinAnRiver AXI4 / eNOC / sysDMA Quirk Card

> Project-specific interconnect conventions & recurring DV traps across eNOC, Main NoC, sysDMA, PCIe, ETH, and UCIe boundaries.

## 1. Bus Geometry & Transaction Rules
- **Data Width**: 256-bit AXI4 beats (**32 B/beat**).
- **Posted-Write Convention**:
  - `AWCACHE = 4'b0001` is used for posted AXI writes across high-bandwidth paths (e.g., ETH/NoC).
  - Early `B` response does **not** prove destination memory visibility; read-after-write ordering tests must account for posted semantics or use explicit completion fences.
- **32-Beat (1 KiB) Burst Cap**:
  - Shared `sysDMA` channels (`CH_H2N` / `CH_N2H`) and PCIe AXI bridge enforce a **32-beat (1 KiB)** maximum burst length (`CC_SLV_MTU = 1024`, `CC_SLV_BURST_LEN = 32`).
  - Generating bursts >32 beats stalls PCIe AXI bridge and sysDMA. Always constrain `ARLEN`/`AWLEN <= 31` (or split in DMA descriptor config) unless specifically testing illegal-burst error containment.

## 2. Interconnect Boundary Conversions & Routing
- **eNOC <-> ETH Conversion Boundary**:
  - UV Ethernet IP cannot handle non-unique AXI IDs or interleaved read data (`RID` interleaving). Verify the subsystem converter absorbs both before crossing into ETH IP.
- **Route 4 Disjoint Address Map**:
  - Multi-route tests (`route4_*` / five-route / overlap tests) must maintain strictly disjoint address windows across **sysDMA**, **PCIe Inbound BAR2**, and **UCIe4 Outbound** to avoid false scoreboard aliasing or destination corruption.
- **NoC Timeout Diagnostics**:
  - When a NoC slave hangs, check timeout status bits immediately (e.g., bits 6/7 for `pcie_dbi_s` and `pcie_s`) and inspect `a_main_noc_request_level_known` SVA status.

## 3. Debug / Review Checklist Hooks
- On multi-route scoreboard mismatch: first verify disjoint address allocation across concurrent masters/routes, `AWCACHE=4'b0001` posted-write fences, and 32-beat burst limits.
- On AXI/NoC coverage closure: check `iod_main_noc_master_slave_space_access_cg` and `iod_route_overlap_mix_cg` before writing redundant directed traffic.

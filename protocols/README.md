# Layer 4 Protocol Quirk Cards (`protocols/`)

## Rules for This Directory
1. **Project-specific facts only — zero textbook filler.** Models already know IEEE/AMBA/PCIe/Ethernet/UCIe fundamentals. Only record XinAnRiver-specific parameters, address maps, VIP quirks, RTL integration constraints, spec discrepancies, and historical bug patterns.
2. **On-demand loading only.** Read only the card(s) matching the subsystem under debug, review, testplanning, or coverage closure. Never bulk-load all cards.
3. **Wiki is the live source of truth.** Cross-check against `$XWIKI_DIR` (e.g., `docs/xwiki/de/` and `docs/xwiki/dv/`) when RTL or spec versions advance, and promote new stable findings back to both `$XWIKI_DIR` and the matching card.

## Available Cards
- [`pcie.md`](./pcie.md) — Gen5 x8 EP (`u_sys_pcie_async_wrapper`), DWC EP 6.35a + AkroStar PHY, PCLK/reset straps, 1 KiB burst cap, Host VIP posted-write pacing trap, CRSC soft-PERST mask quirk.
- [`ethernet.md`](./ethernet.md) — 4x200G Ethernet (`u_eth_sys_wrapper`), PAXI 3.0 vs PAXI 1.5 C2C modes, UV IP AXI ID/interleave conversion boundary, APB/SRAM maps, OEFH GPU-ID gap.
- [`ucie.md`](./ucie.md) — 5x UCIe (`sys_ucie_async_wrapper`, UVIP UAXI R110 x16), 256-bit AXI4/APB3 interfaces, common 100 MHz `ucie_refclk`, 32-cycle reset hold, DFS 4-phase handshake, shared REXT arbiter.
- [`axi_noc.md`](./axi_noc.md) — eNOC / Main NoC 256-bit beat conventions, posted-write `AWCACHE=4'b0001`, shared sysDMA 32-beat (1 KiB) burst cap, ID-uniqueness boundary, Route 4 disjoint address map.

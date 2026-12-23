# RTL Design & Review Checklist

Shared Layer 4 checklist used by `dv-review` (and RTL-touching changes). Load on demand when diffs touch `hw/rtl/**` or synthesizable `.sv`/`.v` files.

## 1. Reset, Clocks & CDC
- [ ] Reset polarity (`rst_n` vs `rst`), async-assert / sync-deassert convention, and reset values of all control/valid/FSM flops are consistent and glitch-free.
- [ ] Clock domain crossings use approved synchronizers / async FIFOs (no raw multi-bit buses crossing domains; no combinational logic before 2FF sync).
- [ ] Clock gating uses approved ICG cells, never raw `assign gclk = clk & en`.

## 2. Handshake, Backpressure & Queues
- [ ] Valid-ready interfaces follow protocol rules: `valid` does not depend combinationally on `ready`, and payload stays stable while `valid && !ready`.
- [ ] FIFO/buffer full/empty/almost-full thresholds cannot overflow or underflow under back-to-back writes/reads or skid-buffer stalls.
- [ ] Arbiters and credit counters cannot deadlock or starve under asymmetric traffic.

## 3. Widths, Arithmetic, FSMs & Synthesizability
- [ ] No unintended implicit width truncation, signed/unsigned mixing, or wrap-around bugs in counters/address decoders.
- [ ] Combinational `always_comb` blocks assign all outputs on every path (zero unintended latches); `case`/`unique case` handles `default` safely.
- [ ] No simulation-only constructs (`#delay`, `initial` for functional state, `$display` outside `` `ifndef SYNTHESIS ``) in production RTL.
- [ ] Complies with lowRISC `VerilogCodingStyle.md`; no edits to vendor RTL or generated collateral in place.

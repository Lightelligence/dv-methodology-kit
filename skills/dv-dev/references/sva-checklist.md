# SVA & Protocol Assertion Checklist

Inspect new or modified SystemVerilog Assertions against these common verification pitfalls:

## 1. Clocking, Sampling & Reset Gating
- [ ] Every concurrent property specifies an explicit clocking event (`@(posedge clk)`).
- [ ] Every concurrent property uses `disable iff (!rst_n)` (matching actual reset polarity, active-low vs active-high) so async reset assertion/deassertion does not create false failures.
- [ ] Post-reset settling window is respected if signals come out of reset X/unknown (no spurious cycle-0 fire; check `reset-release-settle-check` for gatesim).

## 2. Vacuous Pass Prevention
- [ ] Implication (`|->` / `|=>`) antecedents are actually exercised in simulation — add matching `cover property` for every critical antecedent/consequent so vacuous passes cannot hide dead assertions.
- [ ] Avoid overly broad `##[0:$]` unbounded ranges that never fail before end-of-simulation; bound latencies (`##[1:MAX_LAT]`) or add a final-phase/drain check.
- [ ] Distinguish `|->` (same-cycle) vs `|=>` (next-cycle) carefully around registered vs combinational handshakes.

## 3. Unknown (`X`/`Z`) & Stability Checks
- [ ] Guard control/handshake signals (`valid`, `ready`, `req`, `ack`) with `!$isunknown(...)` after reset release.
- [ ] For valid-ready protocols (AXI/APB/stream), verify payload stability while `valid && !ready` (`$stable(...)`) and verify handshake completion.

## 4. Bind & Placement Hygiene
- [ ] Keep verification assertions in `hw/dv/**` bind modules/interfaces, not mixed into production `hw/rtl/**` unless project policy explicitly places inline RTL assertions there.
- [ ] Guard synthesis with `` `ifndef SYNTHESIS `` / `` `ifdef ASSERT_ON `` when assertions live near RTL.
- [ ] Ensure every assertion has an informative `$error` message including key signal values/IDs so `parse_vcs_log.py` extracts actionable first errors.

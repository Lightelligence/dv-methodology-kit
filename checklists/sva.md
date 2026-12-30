# SVA & Protocol Assertion Checklist

Shared Layer 4 checklist used by `dv-dev` and `dv-review`. Load on demand only when authoring or reviewing SVA properties, bind modules, or protocol checkers.

## 1. Clocking, Sampling & Reset Gating
- [ ] Every concurrent property specifies an explicit clocking event (`@(posedge clk)`).
- [ ] Every concurrent property uses `disable iff (!rst_n)` (matching actual reset polarity, or file-level `default disable iff`) so async reset does not create false fires.
- [ ] Post-reset settling window and `$rose`/`$fell` first-cycle edges after reset release are handled cleanly (check `reset-release-settle-check` for GLS).
- [ ] Multi-clock or async CDC assertions avoid sampling unsynchronized signals across unrelated clock domains without explicit synchronization semantics.

## 2. Vacuous Pass Prevention
- [ ] Every critical implication (`|->` / `|=>`) has a companion `cover property` so dead antecedents cannot pass vacuously.
- [ ] Latency windows are bounded (`##[1:MAX_LAT]`) rather than unbounded `##[0:$]` that silently pass at `$finish`.
- [ ] Same-cycle (`|->`) vs next-cycle (`|=>`) matches registered vs combinational handshake semantics.

## 3. Unknown (`X`/`Z`) & Handshake Stability
- [ ] Control/handshake signals (`valid`, `ready`, `req`, `ack`) are checked with `!$isunknown(...)` after reset release.
- [ ] Comparisons against `'x`/`'z` literals always use 4-state `===`/`!==` (never 2-state `==`/`!=`, which masks X).
- [ ] Payload/address/ID stability is verified while `valid && !ready` (`$stable(...)`).

## 4. Bind Hygiene & Actionable Diagnostics
- [ ] Verification-only SVA bind modules live under DV directories, not mixed into production RTL unless explicitly required.
- [ ] Assertions near RTL are guarded with `` `ifndef SYNTHESIS `` / `` `ifdef ASSERT_ON ``.
- [ ] Every assertion `$error` prints key identifiers/values so `parse_vcs_log.py` extracts actionable first errors.
- [ ] No existing assertion is weakened, gated off, or deleted without explicit root-cause proof and engineer approval.

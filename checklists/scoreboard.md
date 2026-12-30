# Scoreboard & Checker Integrity Checklist

Shared Layer 4 checklist used by `dv-dev` and `dv-review`. Load on demand when touching scoreboards, predictors, reference models, or end-of-test checks.

## 1. Anti-False-Pass & Checker Effectiveness
- [ ] No existing comparison, `uvm_error`, `uvm_fatal`, or assertion was deleted, downgraded to `uvm_info`/`uvm_warning`, or masked by an unapproved waiver/catcher.
- [ ] End-of-test `check_phase` asserts that all expected queues/trackers are drained AND that expected activity actually occurred (`checked > 0`, not passing vacuously on zero traffic).
- [ ] Error counters (`mismatches`, `error_count`) cannot overflow silently or be reset before `report_phase`.
- [ ] Any **newly added** scoreboard check or predictor rule has a documented effectiveness check (negative DV testcase or controlled fault injection proving it actually raises `uvm_error` on bad data/order/count).

## 2. Ordering, IDs & Partial Masks
- [ ] Out-of-order / multi-ID streams key queues by `(port, id/tag, addr)` rather than assuming a single global FIFO.
- [ ] Byte enables / `WSTRB` / partial masks / unaligned beats are modeled identically to the DUT specification.
- [ ] Compare-time semantics (enqueue vs retire, posted vs non-posted) match actual observation boundaries.

## 3. Reset & Mid-Test Recovery
- [ ] In-flight queues and predictor state flush cleanly on soft/hard reset without falsely failing post-reset traffic or hiding pre-reset drops.
- [ ] Mismatch diagnostics print transaction ID, address, expected vs actual words, and simulation timestamp.

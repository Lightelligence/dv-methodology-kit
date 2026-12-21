# UVM Implementation Pitfall Checklist

Inspect changed UVM code against these high-frequency ASIC DV failure modes before proposing compile/sim:

## 1. Factory, Registration & ConfigDB
- [ ] Every new class registers with `` `uvm_object_utils `` or `` `uvm_component_utils `` (with `_param_` variant for parameterized classes) and has matching constructor defaults.
- [ ] Package include order and `BUILD` dependencies include all new `.sv`/`.svh` files; no duplicate include guards or missing `` `ifndef `` guards.
- [ ] `uvm_config_db::get` return values are checked with `uvm_fatal` (not silently ignored when mandatory).

## 2. Phases & Objections
- [ ] Objections are raised/dropped symmetrically (no leak causing timeout, no premature drop killing in-flight transactions).
- [ ] Drain time (if set) is bounded and justified; background forever-loops (monitors, responders, reactive slaves) do **not** hold objections indefinitely.
- [ ] Reset handling cleanly kills/restarts driver/monitor/scoreboard worker threads (`disable fork` scoped inside `fork ... join` wrapper so sibling processes are not killed).

## 3. Transactions, Cloning & Aliasing
- [ ] Monitors **clone** or allocate a fresh transaction before calling `ap.write(tr)` — never reuse a mutable transaction handle across beats/packets.
- [ ] `do_copy`, `do_compare`, `do_pack`/`do_unpack`, and `convert2string` cover every added field (avoid relying solely on slow field macros or missing fields in deep copy).
- [ ] Randomization (`randomize()`) return status is always checked (`if (!req.randomize() with { ... }) \`uvm_fatal(...)`).

## 4. Scoreboard, Reference Model & RAL
- [ ] Out-of-order / multi-ID / masked transactions key queues by ID/tag/address properly; compare-time rules are explicit.
- [ ] End-of-test `check_phase` verifies all expected queues/trackers are drained (no silently dropped packets passing because nothing arrived).
- [ ] For RAL/CSR tests, verify mirror/predicted values after reset, RO/W1C/RW1S field policies, and frontdoor vs backdoor synchronization.

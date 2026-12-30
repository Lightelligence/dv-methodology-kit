# UVM Implementation & Review Checklist

Shared Layer 4 checklist used by `dv-dev` and `dv-review`. Load on demand only when authoring or reviewing UVM DV testcases, testbenches, sequences, agents, or RAL code.

## 1. Factory, Registration & ConfigDB
- [ ] Every new non-virtual class registers with `` `uvm_object_utils `` or `` `uvm_component_utils `` (`_param_` variant for parameterized classes) and has matching constructor defaults.
- [ ] Package include order and build/filelist dependencies include all new `.sv`/`.svh` files; proper `` `ifndef `` include guards exist on every `.svh`.
- [ ] Mandatory `uvm_config_db::get` calls check the return value and raise `uvm_fatal` on failure (never cast to `void'`).

## 2. Phases, Objections & Concurrency
- [ ] Objections are raised and dropped symmetrically (no leak causing timeout; no premature drop killing in-flight transactions).
- [ ] Drain times are bounded and justified; forever-loops (monitors, responders, reactive slaves) never hold objections indefinitely.
- [ ] `disable fork` is wrapped in an isolating `fork ... join` block so sibling processes are not killed on reset or timeout teardown.
- [ ] Parallel `fork ... join_none` loops bind loop indices into `automatic` variables before spawning threads.

## 3. Transactions, Cloning, RNG & Hygiene
- [ ] Monitors clone or allocate a fresh transaction before `ap.write(tr)` (never reuse a mutable handle across beats/packets).
- [ ] `do_copy`, `do_compare`, `do_pack`/`do_unpack`, and `convert2string` cover every added field.
- [ ] Every `randomize()` call checks its return value (`if (!req.randomize() ...) \`uvm_fatal(...)`; never `void'(req.randomize())`).
- [ ] Preserve UVM seed stability: avoid direct `$urandom`/`$random` in sequences/components unless justified, avoid hardcoded wall-time `#Nns` waits (use clock/event sync), and never leave `force` statements or absolute host paths in production sequences.
- [ ] New covergroups sample **actual DUT/interface/monitor behavior**, never just sequence randomization knobs.

## 4. Pacing, VIP Queues & RAL
- [ ] Posted-write generators pace against downstream committed progress (not just VIP `ACCEPT`) so shared TX queues do not starve non-posted reads or completions.
- [ ] RAL/CSR DV testcases validate reset values, RO/W1C/RW1S field policies, mirror sync, and map alias warnings (hand off alias warnings to `ral-csr-selfcheck`).

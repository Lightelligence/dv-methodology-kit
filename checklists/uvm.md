# UVM Implementation & Review Checklist

Shared Layer 4 checklist used by `dv-dev` and `dv-review` (**in-house code only; never apply to vendor IP/VIP**). Baseline: `lowRISC/style-guides` `DVCodingStyle.md` + `dv_macros.svh` / `cmn_macros.svh`.

## 1. Factory, Registration & ConfigDB
- [ ] Every new non-virtual class registers with `` `uvm_object_utils `` or `` `uvm_component_utils `` (`_param_` variant for parameterized classes), uses `` `uvm_object_new `` / `` `uvm_component_new `` (no extra constructor args), and instantiates UVM objects via `type_id::create(...)`.
- [ ] Package include order and build/filelist dependencies include all new `.sv`/`.svh` files; proper `` `ifndef `` include guards exist on every `.svh`.
- [ ] Use `uvm_config_db` exclusively (no `uvm_resource_db` or deprecated `set_config_*`/`get_config_*`); mandatory `uvm_config_db::get` calls check the return value and raise `uvm_fatal` on failure (never cast to `void'`).

## 2. Phases, Objections, Sequences & Concurrency
- [ ] Objections are raised and dropped symmetrically (no leak causing timeout; no premature drop killing in-flight transactions).
- [ ] Drain times are bounded and justified; forever-loops (monitors, responders, reactive slaves) never hold objections indefinitely.
- [ ] Sequences use `pre_start()`/`post_start()` instead of `pre_body()`/`post_body()` so subsequences run hooks too.
- [ ] `disable fork` is wrapped in an isolating `fork ... join` block so sibling processes are not killed on reset or timeout teardown.
- [ ] Parallel `fork ... join_none` loops bind loop indices into `automatic` variables before spawning threads.

## 3. Transactions, Cloning, RNG & Hygiene
- [ ] Monitors clone or allocate a fresh transaction before `ap.write(tr)` (never reuse a mutable handle across beats/packets).
- [ ] `do_copy`, `do_compare`, `do_pack`/`do_unpack`, and `convert2string` cover every added field.
- [ ] Every `randomize()` call uses `` `DV_CHECK_RANDOMIZE_FATAL `` / `` `CMN_CHECK_RANDOMIZE_FATAL `` or `if (!req.randomize()) \`uvm_fatal(...)` — **never** `void'(req.randomize())` or `assert(req.randomize())`.
- [ ] Never use forbidden tasks (`$random`, `$dist_*`, `$psprintf`, `$srandom`); inside UVM classes use `` `uvm_info ``/`` `uvm_error ``/`` `uvm_fatal `` instead of `$display`; avoid hardcoded `#Nns` delays (use clock/event sync); anchor any chip-level/GLS backdoor probe on module I/O ports or anchored buffers.
- [ ] New covergroups sample **actual DUT/interface/monitor behavior** (not stimulus knobs) and never rely on `illegal_bins` as a sole checker.

## 4. Pacing, VIP Queues & RAL
- [ ] Posted-write generators pace against downstream committed progress (not just VIP `ACCEPT`) so shared TX queues do not starve non-posted reads or completions.
- [ ] RAL/CSR DV testcases validate reset values, RO/W1C/RW1S field policies, mirror sync, and map alias warnings (hand off alias warnings to `ral-csr-selfcheck`).

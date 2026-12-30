# In-House SystemVerilog / UVM Style Reference (`lowRISC/style-guides`)

> **Scope Boundary**: Applies strictly to **in-house** DV and RTL code. **Never** apply these style/lint rules to vendor IP, commercial VIP, or `third_party/` code.

Reference baseline: [lowRISC/style-guides](https://github.com/lowRISC/style-guides) (`DVCodingStyle.md` for DV, `VerilogCodingStyle.md` for RTL).

## 1. Standard UVM Component Naming & Handles
| Component | Standard Handle / Style |
| :--- | :--- |
| Virtual interface | `virtual <if_name>_if <if_name>_vif;` |
| Environment / Env cfg / Env cov | `<dut>_env env;`, `rand <dut>_env_cfg cfg;`, `<dut>_env_cov cov;` |
| Agent / Agent cfg / Agent cov | `<dut>_agent m_<dut>_agent;`, `rand <dut>_agent_cfg m_<dut>_agent_cfg;`, `<dut>_agent_cov cov;` |
| Driver / Monitor / Scoreboard | `<dut>_driver driver;`, `<dut>_monitor monitor;`, `<dut>_scoreboard scoreboard;` |
| Virtual sequencer / Sequencer | `<dut>_virtual_sequencer virtual_sequencer;`, `<dut>_sequencer <dut>_sequencer;` |
| Constraint names | Suffix with `_c` (e.g., `constraint burst_len_c { ... }`) |

## 2. Macros (`dv_macros.svh` / `cmn_macros.svh`)
- Prefer `dv_macros.svh` (or project equivalent `cmn_macros.svh`) for concise, checked boilerplate:
  - `` `uvm_object_new `` / `` `uvm_component_new `` for standard constructors (no extra args beyond `name`/`parent`).
  - `` `DV_CHECK_RANDOMIZE_FATAL `` / `` `CMN_CHECK_RANDOMIZE_FATAL `` (or explicit `if (!obj.randomize()) \`uvm_fatal(...)`) — **never** `assert(obj.randomize())` or `void'(obj.randomize())`.
  - `` `DV_CHECK_* `` / `` `CMN_CHECK_* `` comparison helpers for uniform diagnostic formatting.
- Use `UVM_DEFAULT` in field automation macros (`uvm_field_*`) and instantiate UVM objects via `<type>::type_id::create(...)` inside `build_phase()` / `body()` (not `new()`, except TLM ports and covergroups).

## 3. Forbidden SystemVerilog (IEEE 1800) Tasks & Side-Effect Rules (UVM-1.2 Compatible)
- **Never** place side-effect calls (especially `randomize()`) inside `assert(...)` — disabling assertions skips execution completely!
- **Forbidden system tasks**:
  - `$random`, `$dist_*` → breaks SystemVerilog (IEEE 1800) random stability (use `randomize()` or `$urandom` / `$urandom_range`).
  - `$psprintf` → non-LRM (use `$sformatf`).
  - `$srandom` → non-LRM (use `process::self().srandom()`).

## 4. Configuration, Sequences, Logging & Coverage (UVM-1.2)
- **ConfigDB**: Use `uvm_config_db` exclusively (never `uvm_resource_db` or deprecated `set_config_*`/`get_config_*`), pass config objects rather than bare scalars, avoid wildcards, and always check `get()` return value.
- **Sequences**: Use `pre_start()` / `post_start()` instead of `pre_body()` / `post_body()` (ensures subsequences execute hooks) and `get_starting_phase()` instead of direct `starting_phase` access in UVM-1.2; prefer clock-cycle waits over absolute `#Nns` delays for Emulation/GLS portability.
- **Wait & Fork**: Always wrap `disable fork;` inside an isolating `fork : isolation_fork begin fork ... join_any disable fork; end join` block.
- **Logging**: Inside UVM classes, use `` `uvm_info `` / `` `uvm_error `` / `` `uvm_fatal `` (single-line, parse-friendly) instead of `$display` or `uvm_report_*`.
- **Functional Coverage**: Never rely on `illegal_bins` as a sole checker (coverage may be disabled or simulators may still pass); pair illegal conditions with a scoreboard check or SVA. Sample actual DUT/monitor behavior, never stimulus knobs alone.

## 5. Chip-Level / GLS-Safe Backdoor Probing
- Anchor backdoor probes/forces on **module I/O ports** or explicit anchored buffers (preserved across synthesis) — never on internal nets, internal clocks, or internal resets.

# Targeted VCS / FSDB Waveform Playbook (`xverif` / Verdi NPI)

Use this playbook during Step 4 of `dv-triage-debug` whenever log and source inspection cannot conclusively prove root cause.

## 1. Golden Rules
- **Never dump wide hierarchies or full-sim waveforms.** Always bound queries by:
  1. Exact `fsdb` + matching `daidir` from the failing run (verified against `seed` and `run_id` from `parse_vcs_log.py`).
  2. A tight signal set (**3–8 signals** per query round).
  3. A tight time window $[T_{\text{err}} - \Delta t, T_{\text{err}}]$ (start with 20–50 cycles before $T_{\text{err}}$, widen only if needed).
- Use the companion `xverif` MCP plugin (`xverif_debug_session_open` / `xverif_debug_query` / `xverif_debug_session_close`) after confirming LSF placement. Record the exact run, signal paths, units, sampled values, and any truncation.
- If session cleanup fails, preserve the error and consult `xverif-admin`. Never force-close other sessions or delete shared state.

## 2. Standard First-Divergence Backtrace Method
Work strictly backward from symptom to cause across architectural boundaries:

1. **Boundary 0 — Failing Checker / Assertion / Scoreboard Input**
   - Sample clock, reset, enable/valid, and compared fields at $T_{\text{err}}$ and the preceding 10–20 cycles.
   - Confirm whether the failure is a real DUT mismatch, X/Z propagation, sampling-edge race, or reset-release settling artifact.
2. **Boundary 1 — Module / VIP Interface Handshake**
   - Check `valid`/`ready` (or protocol request/response) pairs, IDs, `last`, strobe/mask, and backpressure (`protocol.handshake.inspect` where applicable).
   - Determine whether the **bad value entered** the block or was **created inside** the block.
3. **Boundary 2 — Internal Producer (FSM / FIFO / Arbiter / CSR)**
   - Inspect state register, pointer/credit counters, and relevant CSR config registers.
   - Use `signal.changes` in a bounded window or `trace.active_driver` in a combined `fsdb` + `daidir` session to jump directly to the cycle where the signal first went wrong.
4. **Stop Condition (First Divergence)**
   - Stop at the earliest cycle $T_{\text{div}} \le T_{\text{err}}$ where inputs to a module/FSM are spec-compliant, yet its output/next-state violates spec (or where stimulus/TB violated the interface contract).

## 3. Specialized Failure Playbooks

### A. Hang / Deadlock / `PH_TIMEOUT`
1. **Check UVM Objections First** (from log or `+UVM_OBJECTION_TRACE`): distinguish a **TB objection leak** (sequence/driver forgot `drop_objection`) from a **DUT stall** (scoreboard waiting on missing completion/response).
2. **Jump Backward to Last Handshake ($T_{\text{last}}$)**: do not stare at $T_{\text{timeout}}$. Use `signal.changes` backward on key `valid && ready` strobes to find $T_{\text{last}}$ — the final cycle any forward progress occurred.
3. **Inspect Stall Signature at $[T_{\text{last}}, T_{\text{last}} + 50\text{ cycles}]$**:
   - `valid == 1 && ready == 0` permanently → trace downstream backpressure / full FIFO / credit starvation.
   - `valid == 0` permanently while upstream expects responses → trace missing completion, dropped tag/ID, or deadlocked arbiter/FSM.

### B. X-Propagation & GLS Timing Violations
1. **Distinguish Unresolved Path vs Real `X`/`Z`**: verify `xverif` resolved the exact hierarchy path before claiming RTL `X`.
2. **Trace First `X` Origin**: step backward from $T_{\text{err}}$ with `signal.changes` / `trace.active_driver` to find the earliest flop/RAM/port that turned `X`:
   - Unreset control flop or read-before-write SRAM → RTL/init bug.
   - GLS `$setuphold` / `$recovery` / `$removal` violation at $T_x \le T_{\text{err}}$ → hand off to `reset-release-settle-check` / `netlist-structural-check`.
   - `X` driven from TB/VIP interface → TB stimulus/reset-release race.

### C. Suspect Fake-Pass Verification (`verdict == "SUSPECT_PASS"`)
When `parse_vcs_log.py` flags `fake_pass_flags` (or when auditing a suspicious green run):
1. Verify reset actually asserted and deasserted cleanly, clocks toggled at expected period, and DUT exited reset into active mode.
2. Verify actual interface transactions occurred (`valid && ready` handshakes > 0) and reached the target egress/scoreboard boundary — not an idle bench that hit `$finish` early.
3. Hand off full spoiler-free testpoint waveform compliance audit to `wave-inspector`.

### D. Intermittent / Flaky Failures
- Always verify **same-seed deterministic repro** first (`+ntb_random_seed=<seed>`).
- If the same seed reproduces reliably → proceed with normal backtrace.
- If the same seed alternates PASS/FAIL → suspect uninitialized DPI-C memory, `$random`, host-time dependence, or simulator race rather than a deterministic RTL bug.

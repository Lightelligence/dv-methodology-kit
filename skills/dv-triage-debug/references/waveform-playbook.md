# Targeted FSDB Waveform Playbook (`xverif` / Verdi NPI)

Use this playbook during Step 4 of `dv-triage-debug` whenever log and source inspection cannot conclusively prove root cause.

## 1. Golden Rules
- **Never dump wide hierarchies or full-sim waveforms.** Always bound queries by:
  1. Exact FSDB + `daidir`/KDB from the failing run (verified against `seed` and `run_id`).
  2. A tight signal set (**3–8 signals** per query round).
  3. A tight time window $[T_{\text{err}} - \Delta t, T_{\text{err}}]$ (start with e.g. 20–50 cycles before $T_{\text{err}}$, widen only if needed).
- **Use `xverif` MCP** (`xverif_tools` → `xverif_debug_get_schema` → `xverif_debug_session_open` → `xverif_debug_query` → `xverif_debug_session_close`). Do not open ad-hoc Verdi/NPI sessions on login hosts.
- **Session hygiene**: Always close your debug session when done. If a session stalls or returns a transport/LSF error, run `xverif_debug_session_doctor` and `xverif_debug_session_gc` before retrying.
- **Orphaned native session recovery (`SESSION_CLEANUP_FAILED`)**: If `xverif_debug_session_open` rejects with `backend_error_code=SESSION_CLEANUP_FAILED` referencing an expired native session ID (e.g., an old UDS session on another LSF host under `~/.xdebug/engine/sessions/<id>_*/` with `lifecycle_state: "cleanup_failed"`), `xverif_debug_session_gc` alone will report `removed_count: 0` because MCP `gc` only tracks sessions owned by the current MCP server. Diagnose via `xdebug --json -` (`session.list` / `session.doctor`), verify no live LSF job owns it (`bjobs`), and retire/close it before reopening:
  - Primary: `printf '{"api_version":"xdebug.v1","action":"session.close","target":{"session_id":"<id>"},"args":{"mode":"force","retire_unreachable":true}}' | xdebug --json -`
  - Fallback (if the installed `xdebug` frontend binary predates `retire_unreachable` forwarding): inspect `server_host` in `~/.xdebug/engine/sessions/<id>_*/state.json` and run `session.close` (`mode="force"`) on that host via `bsub -K -q syn -m <server_host>`.

## 2. First-Divergence Backtrace Method
Work strictly backward from symptom to cause across architectural boundaries:

1. **Boundary 0 — Failing Checker / Assertion / Scoreboard Input**
   - Sample clock, reset, enable/valid, and compared fields at $T_{\text{err}}$ and the preceding 10–20 cycles.
   - Confirm whether the failure is a real DUT mismatch, X/Z propagation, sampling-edge race, or reset-release settling artifact.
2. **Boundary 1 — Module / VIP Interface Handshake**
   - Check `valid`/`ready` (or protocol request/response) pairs, IDs, `last`, strobe/mask, and backpressure.
   - Determine whether the **bad value entered** the block or was **created inside** the block.
3. **Boundary 2 — Internal Producer (FSM / FIFO / Arbiter / CSR)**
   - Inspect state register, pointer/credit counters, and relevant CSR config registers.
   - Use value-change queries (`transitions` / `prev_change` / `active_driver` per `xverif_debug_list_actions`) to jump directly to the cycle where the signal first went wrong.
4. **Stop Condition (First Divergence)**
   - Stop when you find the earliest cycle $T_{\text{div}} \le T_{\text{err}}$ where inputs to a module/state machine are spec-compliant, yet its output/next-state violates spec (or where stimulus/TB violated the interface contract).

## 3. Distinguishing Common False Leads
- **X / Unresolved vs Real X**: Distinguish `xverif` unresolved/untraced paths from actual RTL `X`/`Z` values; check whether reset deassertion or uninitialized memory caused the `X`.
- **Cascading Errors**: If $T_{\text{err}}$ is a timeout/hang, jump backward to the **last completed handshake** ($T_{\text{last}}$) rather than staring at the end of simulation.
- **Clock/Reset Crossing**: Always check reset polarity, async-reset sync-release timing, and clock gating enable in the window before $T_{\text{div}}$.

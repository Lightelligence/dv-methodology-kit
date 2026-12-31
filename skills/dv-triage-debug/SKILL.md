---
name: dv-triage-debug
description: >-
  Closed-loop single-case ASIC DV simulation and waveform debugging workflow
  for VCS / UVM-1.2 / SVA / GLS. Use when diagnosing a failing VCS simulation,
  compile/elaboration failure, assertion failure, scoreboard mismatch, protocol
  error, hang/timeout, suspect fake pass, or tracing an FSDB waveform back to
  first divergence using xverif/Verdi NPI.
---

# DV Triage & Waveform Debug (`dv-triage-debug`)

Follow this 6-step evidence-first loop. Keep raw logs and wide waveform dumps out of context, and **never accept a fake pass**.

## Step 1: Deterministic Log First-Error & Anti-Fake-Pass Extraction
Never read a large VCS/UVM log wholesale. Run the stdlib VCS log parser first:

```bash
python3 skills/dv-triage-debug/scripts/parse_vcs_log.py <path/to/sim.log>
```

Extract and record:
- `verdict` & `stage`: `FAIL | SUSPECT_PASS | PASS | INCOMPLETE_OR_UNKNOWN` and `env_license | compile | elab | runtime_uvm | runtime_sva | timeout | suspect_pass | pass | unknown`
- **`fake_pass_flags`** (CRITICAL): If `verdict == "SUSPECT_PASS"` (e.g., `$finish` at `0ns`, `+UVM_TESTNAME` with zero UVM activity, `0 transactions checked`, `-assert disable`/`$assertoff`/demoted `UVM_ERROR`, or GLS timing violations in a passing run), **treat it as a blocked investigation — NEVER report it as PASS.** Audit the checker/stimulus and run [wave-inspector](../wave-inspector/SKILL.md) on the FSDB.
- `first_error`: exact message, line number, UVM/SVA/VCS/DPI ID, hierarchy path, source `file:line`, and simulation time $T_{\text{err}}$.
- `metadata`: DV testcase (`uvm_testname`), sequence, seed, `rerun_selector`, `fsdb_files`, `daidir_paths`, `ral_alias_warning_count`, `gls_timing_violation_count`, and `recommended_specialists`.
- `cascade_summary`: distinguish the **first causal failure** from downstream cascading errors.

If the log path is unknown, inspect the project's regression manifest (e.g., `.simmer/results.json`) — never guess by `mtime` or `latest` when multiple runs exist.

## Step 2: Lock Repro Identity, Provenance & Determinism
Before reading RTL/TB or opening waveforms, verify the artifact belongs to the exact run under investigation:
- Checkout `git rev-parse --short HEAD` (and dirty diff if any)
- Bench/target, DV testcase selector, seed, simulator (`VCS`), run ID, and log/FSDB/`daidir` paths
- Check whether this is an environment/license/LSF issue (`No license key` from wrong queue, missing project EDA env, stale/locked VCOMP) before blaming RTL or TB.
- For **intermittent/flaky failures**, confirm same-seed deterministic reproduction first; if the exact same seed behaves non-deterministically, suspect uninitialized DPI-C state, `$random`, host-time dependence, or simulator race.

## Step 3: Pinpoint Source Location & Known Context
Inspect only the relevant slices around the failing checker, assertion, scoreboard, or sequence:
- Check `$XWIKI_DIR/index.md` (when `XWIKI_DIR` is set) before deep source diving — never read or mutate `$XWIKI_DIR/.git`.
- Prefer `soc-lsp` (or bounded file reads) to locate the failing `uvm_error`/`uvm_fatal`, SVA property, or RTL driver.
- Formulate 1–3 explicit, falsifiable hypotheses before touching waveforms.
- Identify the **3–8 signals** and **bounded time window** $[T_{\text{err}} - \Delta t, T_{\text{err}}]$ that distinguish those hypotheses.
- Follow `recommended_specialists` from `parse_vcs_log.py`:
  - `SUSPECT_PASS` or passing DV testcase needing false-pass waveform audit → [wave-inspector](../wave-inspector/SKILL.md)
  - GLS reset polarity, timing violation, or settling failure → [netlist-structural-check](../netlist-structural-check/SKILL.md) / [reset-release-settle-check](../reset-release-settle-check/SKILL.md)
  - UVM RAL map alias warnings → [ral-csr-selfcheck](../ral-csr-selfcheck/SKILL.md)
  - Live LSF simulation hang/stall check → [sim-heartbeat-monitor](../sim-heartbeat-monitor/SKILL.md)

## Step 4: Targeted FSDB Backtrace via `xverif` (`xdebug`)
When logs and source alone cannot prove root cause, read [waveform-playbook.md](./references/waveform-playbook.md) (including its dedicated Hang/Deadlock, X-Prop/GLS, and Anti-Fake-Pass playbooks) and trace backward to **First Divergence**:
- Use the companion `xverif` MCP plugin (after confirming LSF placement) with the exact `fsdb` and matching `daidir` from `parse_vcs_log.py`. If unavailable, identify the missing evidence and continue log/source analysis.
- Query only the bounded time window and small signal set (3–8 signals); step backward from checker/monitor boundary → interface handshake → producer FSM/FIFO/CSR until you locate the **earliest cycle $T_{\text{div}}$ where observed behavior diverges from spec**.
- Never dump full-hierarchy signal lists or unconstrained time ranges. Always close the session you opened, including on errors.

## Step 5: Root-Cause Classification & Evidence Check
Read [root-cause-rubric.md](./references/root-cause-rubric.md) and format the final report using [templates/bug_report.md](../../templates/bug_report.md). Classify the confirmed failure strictly as one of:
- `RTL Bug` | `TB / Checker / Stimulus Bug` | `Spec Ambiguity / Mismatch` | `Env / Build / Infra Issue` | `Fake Pass / Unverified`

Separate **Confirmed Facts** (with file:line, $T$, signal values, log line numbers) from **Hypotheses**. If evidence is incomplete, state explicitly what remains unconfirmed.

## Step 6: Minimal Fix Proposal & Explicit Check Gate
- Propose the smallest fix addressing the proven root cause (respecting [dv-dev](../dv-dev/SKILL.md) write-time rules for in-house code; never editing vendor IP/VIP). Never silence failures by deleting/weakening assertions, scoreboards, or adding unjustified waivers.
- Editing code does **not** authorize re-running simulation automatically. Present the exact single-case VCS repro command (via the project's approved build MCP or LSF wrapper configured in `.dv-kit/profile.json`) and wait for explicit engineer confirmation unless already authorized in this session.
- After an authorized rerun finishes, re-run `parse_vcs_log.py --strict` and verify `verdict == "PASS"` with **zero `fake_pass_flags`** (plus checked transaction count > 0) before declaring the fix verified.

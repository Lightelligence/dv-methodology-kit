---
name: dv-triage-debug
description: >-
  Closed-loop single-case ASIC DV simulation and waveform debugging workflow.
  Use when diagnosing a failing VCS/UVM simulation, compile/elaboration failure,
  assertion failure, scoreboard mismatch, protocol error, hang/timeout, or when
  tracing an FSDB waveform back to first divergence using xverif/Verdi NPI.
---

# DV Triage & Waveform Debug (`dv-triage-debug`)

Follow this 6-step evidence-first loop. Keep raw logs and wide waveform dumps out of context.

## Step 1: Deterministic Log First-Error Extraction
Never read a large VCS/UVM log wholesale. Run the stdlib log parser first:

```bash
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-triage-debug/scripts/parse_vcs_log.py" <path/to/sim.log>
```

Extract and record:
- `stage`: `env_license | compile | elab | runtime_uvm | runtime_sva | timeout | pass | unknown`
- `first_error`: exact message, line number, UVM/SVA ID, hierarchy path, and simulation time $T_{\text{err}}$
- `repro`: test name, bench, seed, simulator, command/selector, run directory, FSDB path (if present)
- `cascade_summary`: distinguish the **first causal failure** from downstream cascading errors (e.g., subsequent scoreboard timeouts or fatal quit counts)

If the log path is unknown, inspect `.simmer/results.json` via `python3 util/dv/simmer_status.py` or `discover_regression_artifacts` — never guess by `mtime` or `latest` when multiple runs exist.

## Step 2: Lock Repro Identity & Artifact Provenance
Before reading RTL/TB or opening waveforms, verify the artifact belongs to the exact run under investigation:
- Checkout `git rev-parse --short HEAD` (and dirty diff if any)
- Target/bench, test selector, seed, simulator (`VCS`), run ID, and log/FSDB paths
- Check whether this is an environment/license issue (e.g., `No license key` from wrong LSF queue, missing `env/digital_env.sh`, stale/locked VCOMP) before blaming RTL or TB.

## Step 3: Pinpoint Source Location & Known Context
Inspect only the relevant slices around the failing checker, assertion, scoreboard, or sequence:
- For non-trivial bugs, check persistent verification memory in `$XWIKI_DIR/index.md` (when `XWIKI_DIR` is set) before deep source diving — never read or mutate `$XWIKI_DIR/.git`.
- Prefer `soc-lsp` (or `batch_search` / bounded `read_file`) to locate the failing `uvm_error`/`uvm_fatal`, SVA property, or RTL driver.
- Formulate 1–3 explicit, falsifiable hypotheses before touching waveforms.
- Identify the **3–8 signals** and **bounded time window** $[T_{\text{err}} - \Delta t, T_{\text{err}}]$ that distinguish those hypotheses.
- Hand off narrow specialist symptoms rather than forcing them into generic debug:
  - Passing run needing false-pass waveform audit → `wave-inspector`
  - Gatesim/GLS reset polarity or settling failure → `netlist-structural-check` / `reset-release-settle-check`
  - UVM RAL map alias warnings → `ral-csr-selfcheck`
  - Live LSF simulation hang/stall check → `sim-heartbeat-monitor`

## Step 4: Targeted FSDB Backtrace via `xverif` (`xdebug`)
When logs and source alone cannot prove root cause, read [waveform-playbook.md](./references/waveform-playbook.md) and trace backward to **First Divergence**:
- Follow the [xverif plugin workflow](../../integrations/xverif.md) with the exact FSDB and matching design database. If unavailable, identify the missing evidence and continue log and source analysis.
- Query only the bounded time window and small signal set; step backward from checker/monitor boundary → interface handshake → producer FSM/FIFO/CSR until you locate the **earliest cycle where observed behavior diverges from spec**.
- Never dump full-hierarchy signal lists or unconstrained time ranges. Close only the session opened for this analysis, including on errors.

## Step 5: Root-Cause Classification & Evidence Check
Read [root-cause-rubric.md](./references/root-cause-rubric.md) and format the final report using [templates/bug_report.md](../../templates/bug_report.md). Classify the confirmed failure strictly as one of:
- `RTL Bug` | `TB / Checker / Stimulus Bug` | `Spec Ambiguity / Mismatch` | `Env / Build / Infra Issue`

Separate **Confirmed Facts** (with file:line, $T$, signal values, log line numbers) from **Hypotheses**. If evidence is incomplete, state explicitly what remains unconfirmed. For durable root causes, optionally emit a concise `xwiki writeback candidate` (write back only when authorized).

## Step 6: Minimal Fix Proposal & Explicit Check Gate
- Propose the smallest fix addressing the proven root cause. Never silence failures by deleting/weakening assertions, scoreboards, or adding unjustified waivers.
- Editing code does **not** authorize re-running simulation automatically. Present the exact single-case repro command — preferring registered `soc-build-bazel.soc_sim` when `kit` is active (with `adapters/xinanriver/run_dv_single.sh sim ...` under `bsub -q syn` as standalone RHEL fallback) — and wait for explicit engineer confirmation unless already authorized in this session.
- After an authorized rerun passes, record before/after evidence (commit/diff, exact command, seed, run ID, log path, first-error cleared).

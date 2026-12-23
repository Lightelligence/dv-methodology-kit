---
name: dv-dev
description: >-
  Closed-loop UVM testbench, sequence, scoreboard, checker, and SVA development
  workflow for ASIC DV. Use when authoring or modifying SystemVerilog DV tests,
  UVM components, sequences, assertions, bind files, or Bazel test registrations.
---

# UVM & SVA Development Flow (`dv-dev`)

Follow this 4-step workflow for every DV authoring or modification task.

## Step 1: Discover Existing Architecture & Scope Before Editing
Before writing code, inspect the local DV structure (prefer `soc-lsp` for SystemVerilog symbols, or `batch_search` + bounded `read_file`):
1. Identify base classes, packages, factory macros, config objects, and `BUILD` / `.bzl` registration files.
   - For XinAnRiver IOD tests/sequences, also obey `iod-test-rules`:
     - Sequences: `hw/dv/verification_ip/environment_packages/sys_env_pkg/src/iod/`
     - Tests: `hw/dv/project_benches/sys/tb/tests/iod_top_tests.bzl`
2. Present a concise **Change Plan** listing:
   - Files to create/modify (only within writable paths; never edit vendor RTL/VIP or generated outputs)
   - Scenarios covered (positive, boundary, negative, reset/recovery)
   - Checker/assertion/scoreboard impact (confirm no existing check is weakened)

## Step 2: Implement With Targeted Anti-Pitfall Self-Check
Load only the shared Layer 4 checklist relevant to what you are writing:
- UVM tests, sequences, monitors, drivers, or RAL → [checklists/uvm.md](../../checklists/uvm.md)
- SVA properties, bind wrappers, or protocol assertions → [checklists/sva.md](../../checklists/sva.md)
- Scoreboards, predictors, or end-of-test checkers → [checklists/scoreboard.md](../../checklists/scoreboard.md)
- DPI-C / C++ reference models → [checklists/dpi.md](../../checklists/dpi.md)
- Keep non-vendor SystemVerilog compliant with lowRISC `DVCodingStyle.md` (and `VerilogCodingStyle.md` for RTL).
- If any Bazel file (`BUILD`, `*.bzl`) changed, run `bazel run //:buildifier_fix` (non-EDA, runs locally).

## Step 3: Static Review & Check Menu (No Auto-Simulation)
After completing edits:
1. Run static self-checks (diff review, `BUILD`/package include completeness, checklist pass).
2. **Never launch `soc_sim`, `soc_regress`, `simmer`, or `vcs` automatically after editing.**
3. Read [check-menu.md](./references/check-menu.md) and present the structured **Check Menu** tailored to the edited files, clearly separating:
   - Recommended quick/static checks (`soc_flist`, `soc_lint`, `soc_comp`)
   - Explicit-approval execution checks (`soc_sim` / single-case `run_dv_single.sh`, `soc_regress`, `soc_coverage`)

## Step 4: Execute Only Selected Checks & Close With Evidence
- Run **only** the checks explicitly selected by the engineer — preferring registered `soc-build-bazel` MCP tools when `kit` is active (`adapters/xinanriver/run_dv_single.sh` under `bsub -q syn` as standalone RHEL fallback).
- Record handoff evidence using [templates/evidence.md](../../templates/evidence.md): exact command/tool used, target/selector, seed, commit SHA, log/artifact paths, and clearly list **Passed / Failed / Skipped / Not Run** items.
- Never report a compile-only pass (`soc_comp` / `--no-run`) as simulation validation.

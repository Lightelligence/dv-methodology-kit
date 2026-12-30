---
name: dv-dev
description: >-
  Closed-loop UVM testbench, DV testcase, sequence, scoreboard, checker, and SVA
  development workflow for ASIC DV. Use when authoring or modifying SystemVerilog
  DV testcases, UVM components, sequences, assertions, bind files, or test
  registrations across Codex, Claude Code, Antigravity, and OpenCode.
---

# UVM & SVA Development Flow (`dv-dev`)

Follow this 4-step workflow for every DV authoring or modification task. All
simulation verification work maps to **DV testcases** (never RTL unit tests).

## Step 1: Discover Existing Architecture, Anchor VP & Present Change Plan
Before writing code, inspect the local DV structure (prefer `soc-lsp` for SystemVerilog symbols, or search + bounded file reads):
1. Check project adapter configuration (`adapters/<project>/profile.json`, if present) for test registry paths (such as Bazel `.bzl` files or UVM test directories), sequence roots, and bench naming conventions.
2. Identify base classes, packages, factory macros, config objects, and test registration files so new DV testcases reuse existing benches and sequences cleanly.
3. Present a concise **Change Plan** listing:
   - **Traceability Anchor**: `VP ID(s)` (from [dv-spec-to-testplan](../dv-spec-to-testplan/SKILL.md)) or `Bug/Jira ID` and DV method (`Sim` / `Emu` / `GLS` / `Formal`).
   - **Files to create/modify** (only within writable paths; never edit vendor RTL/VIP or generated outputs).
   - **Scenarios covered** (positive, boundary, negative, reset/recovery) and actual DUT behavior coverpoints (never stimulus-only coverage).
   - **Checker Effectiveness Plan**: confirm no existing check is weakened, and state how any **new** scoreboard check or SVA will be proven to catch real faults (e.g., negative DV testcase / fault injection + companion SVA `cover property` hit > 0).

## Step 2: Implement With Write-Time Guardrails (First-Pass Clean)
Enforce these rules **while writing SV/UVM/SVA code** (aligned 1-to-1 with `check_dv_diff.py` so code passes pre-flight on the first try):

**Mandatory Write-Time Rules (Zero-Error Contract):**
- **Factory registration**: Every non-virtual UVM class (`uvm_test`, `uvm_sequence`, `uvm_component`, `uvm_scoreboard`, `uvm_monitor`, `uvm_driver`, `uvm_agent`, `uvm_env`) MUST include `` `uvm_component_utils `` or `` `uvm_object_utils `` (`_param_` for parameterized classes).
- **Checked calls**: Always check return values of `.randomize()` and `uvm_config_db#(...)::get(...)` with `if (!...) \`uvm_fatal(...)` — **never** bare calls or `void'(...)`.
- **4-state X/Z comparisons**: Always use `===` / `!==` or `$isunknown(...)` against `'x`/`'z` literals — never 2-state `==` / `!=`.
- **SVA safety**: Every `assert property` MUST have `disable iff (<rst>)` (or file-level `default disable iff`), bounded latency windows (`##[1:MAX]`, never `##[N:$]`), and a companion `cover property` for every implication (`|->` / `|=>`).
- **Checker integrity**: Never delete or downgrade existing `` `uvm_error `` / `` `uvm_fatal `` / `assert property` / `$error` / `$fatal`, and never add `force`, `uvm_report_catcher`, `set_report_severity_override`, `UVM_NO_ACTION`, or `set_max_quit_count` without explicit approval.
- **Headers, concurrency & hygiene**:
  - Put `` `ifndef `` include guards on every new `.svh` and `` `include `` it in its owning package `.sv`.
  - Wrap `disable fork;` inside an isolating `fork ... join` block; capture `for`-loop indices into `automatic` locals inside `fork ... join_none`.
  - Preserve UVM RNG seed stability (avoid `$urandom`/`$random`) and avoid hardcoded `#Nns` wall-time delays (use clock-edge or event sync).

Load the matching Layer 4 checklist for deeper domain rules when needed:
- UVM DV testcases, sequences, monitors, drivers, or RAL → [checklists/uvm.md](../../checklists/uvm.md)
- SVA properties, bind wrappers, or protocol assertions → [checklists/sva.md](../../checklists/sva.md)
- Scoreboards, predictors, or end-of-test checkers → [checklists/scoreboard.md](../../checklists/scoreboard.md)
- DPI-C / C++ reference models → [checklists/dpi.md](../../checklists/dpi.md)
- If the repository uses Bazel and `BUILD`/`*.bzl` changed, format with `bazel run //:buildifier_fix` (local, non-EDA).

## Step 3: Zero-License Static Pre-Flight & Check Menu (No Auto-Simulation)
After completing edits:
1. Run the deterministic zero-license pre-flight checker [check_dv_diff.py](scripts/check_dv_diff.py) on changed files or the git diff:
   ```bash
   python3 skills/dv-dev/scripts/check_dv_diff.py --repo <repo_dir> --strict
   ```
   Resolve all `ERROR` findings (unchecked `randomize()` / `uvm_config_db::get`, X-equality `==`, unbounded SVA `##[N:$]`, missing `disable iff`, missing UVM factory macros, removed checkers, unapproved `force`/catchers) and review all `WARN` findings before offering EDA runs.
2. **Never launch `sim`, `regress`, `simmer`, `vcs`, or `xrun` automatically after editing.**
3. Read [check-menu.md](./references/check-menu.md) and present the tailored **Check Menu**, clearly separating:
   - Zero-license / compile-only static checks (`check_dv_diff.py`, build/filelist, compile/elaborate)
   - Explicit-approval execution checks (single-case DV sim, multi-seed repeat, `+wave`, negative/checker kill-test, GLS/Formal, regression, coverage)

## Step 4: Execute Only Selected Checks & Close With Evidence
- Run **only** the checks explicitly selected by the engineer using the project's approved build/scheduler workflow (e.g., `soc-build-bazel` MCP or the project's LSF wrapper under the approved license queue; never bare EDA tools on login hosts).
- Record handoff evidence using [templates/evidence.md](../../templates/evidence.md): exact command/tool used, target/DV testcase, seed(s), commit SHA, log/artifact paths, and clearly list **Passed / Failed / Skipped / Not Run** items.
- Never report a compile-only pass (`--no-run`) as simulation validation, and never claim a new checker is verified from a positive-only run without negative/cover evidence.

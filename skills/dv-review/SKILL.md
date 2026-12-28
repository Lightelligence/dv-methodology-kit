---
name: dv-review
description: >-
  Read-only ASIC DV and RTL diff/MR code review workflow. Use when reviewing
  local changes, commits, branches, or GitLab MRs touching UVM testbenches,
  SVA assertions, scoreboards, DPI-C models, RTL, or Bazel DV targets;
  automatically routes to the matching Layer 4 checklists and audits checker
  integrity, boundary violations, and evidence gaps without running EDA.
---

# ASIC DV / RTL Code Review (`dv-review`)

For performance criteria, measurement or evidence changes, also use [dv-perf-review](../dv-perf-review/SKILL.md).

Default strictly to **read-only** inspection. Do not modify source files or launch EDA tools during review.

## Step 1: Classify the Diff Deterministically First
Run the stdlib diff classifier on the target scope (working tree, staged diff, commit range, or MR branch vs `origin/main`):

```bash
# Working tree vs HEAD
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-review/scripts/classify_diff.py" --repo .

# Branch or commit range (e.g., MR review)
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-review/scripts/classify_diff.py" --repo . --base origin/main --head HEAD
```

Inspect the JSON output for:
- `checklists`: exact Layer 4 checklist paths to mount (`uvm`, `sva`, `scoreboard`, `dpi`, `rtl`)
- `boundary_flags`: edits to protected paths (`third_party/claude_kit`, vendor/VIP, generated outputs, `.el`/waiver/exclusion files)
- `checker_risk_hits`: diff hunks that delete, comment out, or downgrade `uvm_error`, `uvm_fatal`, `assert property`, `expect`, or scoreboard comparisons
- `bazel_changed`: whether `BUILD` / `*.bzl` changed (requires `bazel run //:buildifier_fix` verification)

## Step 2: Load Only the Matched Layer 4 Checklists
Read only the checklists reported by `classify_diff.py` (never load all five blindly):
- `uvm` → [checklists/uvm.md](../../checklists/uvm.md)
- `sva` → [checklists/sva.md](../../checklists/sva.md)
- `scoreboard` → [checklists/scoreboard.md](../../checklists/scoreboard.md)
- `dpi` → [checklists/dpi.md](../../checklists/dpi.md)
- `rtl` → [checklists/rtl.md](../../checklists/rtl.md)

For XinAnRiver IOD tests/sequences, also verify `iod-test-rules` placement (`sys_env_pkg/src/iod/` and `iod_top_tests.bzl`) and lowRISC style compliance (`DVCodingStyle.md` / `VerilogCodingStyle.md`).

## Step 3: Inspect High-Risk Hunks & Surrounding Context
Read targeted diffs and surrounding definitions (`soc-lsp` or bounded `read_file` slices) rather than dumping entire files:
1. **Checker & Anti-False-Pass Audit**: Any deleted/weakened assertion, scoreboard check, `uvm_error` downgrade, or `force` inside DUT is a **P0 Blocker** unless explicitly justified by proven root-cause evidence.
2. **Protocol, Reset & Concurrency Audit**: Check handshake stability, reset polarity/gating, `fork ... join_none` automatic capture, `disable fork` scoping, posted-write pacing, and transaction cloning.
3. **Boundary & Build Audit**: Confirm zero edits to vendor RTL/VIP, generated files, or `third_party/claude_kit`, and confirm every new `.sv`/`.svh` is wired into its package and `BUILD` file.
4. **Specialist Handoff**:
   - If the diff adds/changes `.rdl`/RAL maps → recommend `ral-csr-selfcheck`.
   - If a passing test's waveform compliance needs independent audit → recommend `wave-inspector`.
   - If formal delivery/sign-off audit is requested → delegate to read-only `soc-reviewer`.

## Step 4: Emit Structured Findings & Separate Evidence Gaps
Format the review using [templates/review_report.md](../../templates/review_report.md):
- Rank every finding by severity (**P0 Blocker** / **P1 Major** / **P2 Minor** / **P3 Nit**) with exact `file:line`, concrete evidence from the diff, impact, and minimal fix direction.
- Separate **code correctness findings** from **missing verification evidence**. Never claim sign-off when required checks (`buildifier`, `soc_flist`, `soc_lint`, `soc_comp`, `soc_sim`) were skipped or only compile-tested.

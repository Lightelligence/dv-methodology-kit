---
name: dv-review
description: >-
  Read-only ASIC DV and RTL diff/MR code review workflow. Use when reviewing
  local changes, commits, branches, or MRs/PRs touching UVM testbenches, DV
  testcases, SVA assertions, scoreboards, DPI-C models, RTL, or testplan/build
  files; runs zero-license deterministic diff classification and in-house static
  checks, routes matched checklists, and audits checker integrity, VP
  traceability, boundary violations, and evidence gaps without launching EDA.
---

# ASIC DV / RTL Code Review (`dv-review`)

For performance criteria, measurement or evidence changes, also use [dv-perf-review](../dv-perf-review/SKILL.md).

Default strictly to **read-only** inspection. Do not modify source files or launch EDA tools during review.

> **Scope Boundary**: Style and static SV/UVM/SVA checks (`lowRISC/style-guides` `DVCodingStyle.md` + `dv_macros.svh`/`cmn_macros.svh`, UVM-1.2 compatible) apply **strictly to in-house code**. Any edit inside vendor IP, commercial VIP, or generated outputs is a **P0 Boundary Blocker** rather than a style nit.

## Step 1: Run Deterministic Zero-License Diff & Static Scanners First
Run both stdlib scanners on the target scope (working tree, staged diff, commit range, or branch vs `origin/main`):

```bash
# 1. Classify diff, route checklists & specialists, flag boundary / checker-weakening risks
python3 skills/dv-review/scripts/classify_diff.py --repo . --base origin/main --head HEAD

# 2. Zero-license in-house SV/UVM/SVA static pre-flight (auto-skips vendor/VIP paths)
python3 skills/dv-dev/scripts/check_dv_diff.py --repo . --base origin/main --head HEAD
```

*(Omit `--base`/`--head` to inspect the local working tree vs `HEAD`, or pass `--staged`.)*

Inspect both JSON outputs for:
- `checklists` & `recommended_specialists`: exact Layer 4 checklists (`uvm`, `sva`, `scoreboard`, `dpi`, `rtl`) and specialists (`dv-perf-review`, `ral-csr-selfcheck`, `dv-spec-to-testplan`, GLS checks) to mount.
- `boundary_flags`: edits to protected paths (vendor/VIP, generated outputs, pinned kits, `.el`/waiver files, collected `perf` evidence, or frozen `perf` governance files).
- `checker_risk_hits`: removed checkers/assertions, `uvm_error` downgrades to warning/info, added `force`, or added `uvm_report_catcher`/`set_report_severity_override`/`UVM_NO_ACTION`/`set_max_quit_count`.
- `check_dv_diff.py` findings: `assert(randomize())` side-effects, unchecked `randomize()`/`uvm_config_db::get`, forbidden SV tasks (`$random`/`$dist_*`/`$psprintf`/`$srandom`), deprecated config APIs, X-equality `==`, unbounded SVA `##[N:$]`, missing `disable iff` / companion `cover property`, missing UVM factory macros.
- `bazel_changed`: whether `BUILD`/`*.bzl` changed (verify formatting if repo uses Bazel).

## Step 2: Load Only the Matched Checklists & Style Reference
Read only the checklists reported by `classify_diff.py` (never bulk-load unrelated checklists):
- `uvm` → [checklists/uvm.md](../../checklists/uvm.md) + [lowrisc-dv-style.md](../dv-dev/references/lowrisc-dv-style.md) (in-house only)
- `sva` → [checklists/sva.md](../../checklists/sva.md)
- `scoreboard` → [checklists/scoreboard.md](../../checklists/scoreboard.md)
- `dpi` → [checklists/dpi.md](../../checklists/dpi.md)
- `rtl` → [checklists/rtl.md](../../checklists/rtl.md)

Check project adapter rules (`adapters/<project>/profile.json`, if present) for project-specific placement and naming conventions.

## Step 3: Deep Review of High-Risk Hunks, VP Traceability & False-Pass Risks
Read targeted diffs and surrounding definitions (`soc-lsp` or bounded file slices) rather than dumping entire files:
1. **Checker Integrity & Anti-False-Pass Audit**: Any deleted/weakened assertion, scoreboard check, `uvm_error` downgrade, report catcher suppression, or unapproved `force` is a **P0 Blocker** unless justified by proven root-cause evidence. Reject `check_phase` vacuous passes (`checked == 0`), stimulus-only covergroups, and `illegal_bins` used as a sole checker.
2. **VP Traceability & New Checker Effectiveness**: Confirm the diff actually covers its claimed `VP ID(s)` (including Negative/Boundary cases, not just happy-path) and that any **newly added** scoreboard/SVA check has a negative DV testcase, fault-injection check, or companion `cover property` proving it can catch real failures.
3. **Protocol, Reset, GLS & Concurrency Audit**: Check handshake stability, reset polarity/gating, `fork ... join_none` automatic capture, `disable fork` isolation, posted-write pacing, transaction cloning, and GLS-safe backdoor probe anchors (module I/O ports, not internal nets).
4. **Boundary & Build Audit**: Confirm zero unauthorized edits to vendor IP/VIP, generated outputs, `.el` waivers, or frozen `perf` baselines/evidence, and confirm every new `.sv`/`.svh` is wired into its package and build/filelist.
5. **Specialist Routing**:
   - `ral-csr-selfcheck` for `.rdl` / RAL changes
   - `dv-perf-review` for performance criteria, monitors, or evidence changes
   - `dv-spec-to-testplan` (`audit_testplan.py --baseline --strict`) for testplan edits
   - `wave-inspector` when a passing DV testcase's waveform compliance needs independent red-team verification

## Step 4: Emit Structured Findings & Separate Evidence Gaps
Format the review using [templates/review_report.md](../../templates/review_report.md):
- Rank every finding by severity (**P0 Blocker** / **P1 Major** / **P2 Minor** / **P3 Nit**) with exact `file:line`, concrete diff evidence, impact, and minimal fix direction.
- Separate **code correctness findings** from **missing verification evidence**. Never claim sign-off when required checks (static pre-flight, build/filelist, compile, DV testcase sim, negative/checker verification) were skipped or only compile-tested.

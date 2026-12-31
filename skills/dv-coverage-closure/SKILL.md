---
name: dv-coverage-closure
description: >-
  Structured ASIC DV code and functional coverage closure workflow for VCS/URG/VDB.
  Use when analyzing URG reports or VCS VDB coverage databases, auditing waiver
  inflation and fake-coverage risks, triaging low-scoring modules/covergroups/assertions,
  classifying coverage holes, enforcing coverage thresholds/baseline deltas, or
  auditing `.el` exclusion files safely.
---

# Coverage Closure Workflow (`dv-coverage-closure`)

Close code and functional coverage systematically using deterministic summaries,
anti-fake-coverage checks, and evidence-backed hole classification. Use the
[coverage closure rubric](references/coverage-closure-rubric.md) alongside project
rules. **Never** run bare `urg`/`vcs`/`verdi` on a login host, **never** dump raw
URG HTML/text files wholesale into context, and **never** add `.el` exclusions
without root-cause proof and explicit engineer approval.

## Step 1: Summarize Coverage, Audit Exclusions & Check Anti-Fake-Coverage First
Choose the matching read-only inspection path:

### Path A: Existing URG Text Report Directory and/or `.el` Exclusion Directory
Run [summarize_coverage.py](scripts/summarize_coverage.py) first (use project paths from `adapters/<project>/profile.json` if present):

```bash
python3 skills/dv-coverage-closure/scripts/summarize_coverage.py \
  --report-dir <path/to/urg_report_dir> \
  --el-dir <path/to/coverage_el_dir> \
  --top 15 \
  [--unwaived-report-dir <path/to/raw_urg_report_dir>] \
  [--baseline <prev_coverage_summary.json>] \
  [--min-line 90 --min-branch 85 --min-group 90 --strict]
```

Optional flags:
- `--metric line|cond|toggle|fsm|branch|assert|score`: sort worst DUT modules by a specific metric.
- `--filter <substring>`: focus on one subsystem (e.g., `pcie`, `eth`, `ucie`, `noc`).
- `--include-tb`: include UVM/VIP/TB packages in rankings (filtered out by default so DUT holes surface first).
- `--exclude-manifest <file>`: explicit exclusion file list if not named `coverage_top_exclude.f`.
- `--max-waiver-inflation <pct>`: flag metrics where `.el` exclusions inflate score by more than `<pct>` points.

### Path B: Live VDB Inspection via `xverif` (`xcov`) MCP
When you need exact uncovered lines, branches, FSM arcs, or covergroup bins inside a `.vdb` (without running bare `urg`):
1. Verify the companion `xverif` MCP plugin is installed and LSF placement is active, then call `xverif_cov_session_open` with a unique name and the verified merged `vdb` path. If unavailable, report the gap and continue with Path A.
2. Inspect available actions via `xverif_cov_list_actions` / `xverif_cov_get_schema`.
3. Run targeted queries (`xverif_cov_query`) scoped to the top low-scoring module/instance/covergroup from Step 1.
4. Keep this inspection read-only. Close the exact session with `xverif_cov_session_close` even on errors.

## Step 2: Audit Scope, Exclusions & Anti-Fake-Coverage Flags Before Chasing Holes
Walk [coverage-closure-rubric.md](references/coverage-closure-rubric.md) against the JSON output:
1. **Verify Scope (`-cm_hier`)**: confirm intentionally excluded vendor IP subtrees are configured in the project's hierarchy config so they are neither misreported as DUT holes nor accidentally waiving in-house logic.
2. **Audit `fake_coverage_flags`**:
   - Any `assertion_failures`, `unattempted_assertions` (`Without Attempts > 0`), `uncovered_cover_properties`, or unsampled (`--`) / `0%` functional covergroups must be resolved before claiming closure.
3. **Audit `el_audit` & `waiver_inflation`**:
   - Fix any `vc_formal_syntax_risks`, `manifest_missing_files`, `unlisted_el_files`, `unjustified_exclusions` (missing/placeholder `ANNOTATION`), and audit every `assertion_exclusions` entry.
   - Review `waiver_inflation` (waived minus unwaived) and `baseline_diff.regressions` (any metric drop vs previous snapshot).
4. Load any matching project-local protocol/integration quirk notes (if maintained in the consuming chip repo) when a hole involves subsystem-specific protocol constraints.

## Step 3: Classify Every Top Coverage Hole
For each top uncovered item (module/FSM/branch/assertion/covergroup bin), inspect the exact RTL/SV/TB source lines and assign **exactly one** category from [coverage-closure-rubric.md](references/coverage-closure-rubric.md):
- **`Stimulus Gap`** → add targeted DV testcase / sequence (`dv-dev`)
- **`Constraint Conflict`** → cite exact `file:line`, propose minimal relaxation or dedicated profile (`dv-dev`)
- **`TB Sampling Gap`** → fix `sample()` trigger / `iff` guard (`dv-dev`), never fake hits
- **`Unreachable (Structural/Design)`** → `.el` candidate ONLY with exact RTL `file:line` proof, owner `ANNOTATION`, and explicit engineer approval
- **`RTL Bug`** → file bug / fix RTL, **never** waive an RTL bug

## Step 4: Propose Actionable Closure Plan (Do Not Auto-Run Coverage Merges)
Present a compact report ordered by coverage ROI (highest impact / P0 priority first):
1. **Verified Coverage Snapshot**: report path, VDB path, test count, exact `SCORE / LINE / COND / TOGGLE / FSM / BRANCH / ASSERT / GROUP` numbers, plus `waiver_inflation`, `baseline_diff`, and `fake_coverage_flags`.
2. **Ranked Holes & Classification**: exact module/covergroup/assertion, score, category, RTL/TB `file:line` evidence, and proposed action.
3. **Exclusion Guardrails**: if any `Unreachable` item needs `.el` edits, follow one concern per `.el` file, emit URG format (`CHECKSUM:` + `INSTANCE:`/`MODULE:` + concrete `ANNOTATION`), never paste VC Formal `VC_COV_UNR`, and wait for explicit engineer approval (guarded by `pretool_guard.py`).
4. **Next-Step Check Menu**:
   - Hand off new DV testcases / constraint / covergroup fixes to **[dv-dev](../dv-dev/SKILL.md)**.
   - Re-running coverage merge/report (via the project's approved build MCP or LSF scheduler command) requires explicit engineer selection.

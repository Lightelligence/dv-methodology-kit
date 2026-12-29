---
name: dv-coverage-closure
description: >-
  Structured ASIC DV code and functional coverage closure workflow. Use when
  analyzing URG reports or VCS VDB coverage databases, triaging low-scoring
  modules/covergroups/assertions, classifying coverage holes (stimulus gap vs
  constraint conflict vs TB sampling gap vs unreachable vs RTL bug), planning
  directed closure tests, or auditing `.el` exclusion files safely.
---

# Coverage Closure Workflow (`dv-coverage-closure`)

Close code and functional coverage systematically using deterministic summaries and evidence-backed hole classification. **Never** run bare `urg`/`vcs`/`verdi` on a login host, **never** dump raw URG HTML/text files wholesale into context, and **never** add `.el` exclusions/waivers without root-cause proof and explicit engineer approval.

## Step 1: Summarize Coverage Deterministically First
Choose the matching read-only inspection path:

### Path A: Existing URG Text Report Directory and/or `.el` Exclusion Directory
Run the stdlib Python summarizer first:

```bash
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-coverage-closure/scripts/summarize_coverage.py" \
  --report-dir <path/to/urg_report_dir> \
  --el-dir hw/dv/project_benches/sys/tb/coverage \
  --top 15
```

Optional filters:
- `--metric line|cond|toggle|fsm|branch|assert|score` to sort worst modules by a specific metric.
- `--filter <substring>` to focus on one subsystem (e.g., `pcie`, `eth`, `ucie`, `noc`, `crsc`).
- `--include-tb` if you also want UVM/TB packages (`uvm_pkg`, `svt_*`, `svlib_*`, etc.) included in the worst-module ranking (filtered out by default so DUT holes surface first).

### Path B: Live VDB Inspection via `xverif` (`xcov`) MCP
When you need exact uncovered lines, branches, FSM arcs, or covergroup bins inside a `.vdb` (without running bare `urg`):
1. Follow the [xverif plugin checks](../../integrations/xverif.md). Use `xverif_cov_session_open` with a unique name and the verified merged `vdb` path. If unavailable, report the gap. Path A can still summarize existing reports.
2. Inspect available actions via `xverif_cov_list_actions` / `xverif_cov_get_schema`.
3. Run targeted queries (`xverif_cov_query`) scoped to the top low-scoring module/instance/covergroup from Step 1.
4. Keep this inspection read-only. Close the exact session with `xverif_cov_session_close` even on errors. Never discard pending exclusion reasons.

## Step 2: Check Scope & Exclusion Hygiene Before Analyzing Holes
1. Verify `-cm_hier` scope (e.g., `hw/dv/project_benches/sys/tb/coverage/coverage_top.cfg`) so vendor IP subtrees intentionally excluded from scope are not misreported as missing DUT closure.
2. Check the `el_audit` section from `summarize_coverage.py`:
   - Flag any `.el` file containing VC Formal `ANNOTATION: "VC_COV_UNR"` syntax (URG rejects it with syntax error).
   - Flag orphaned `.el` files not referenced by `coverage_top_exclude.f` or missing manifest entries.
   - Remember URG **silently drops** exclusion blocks whose `CHECKSUM` drifts after an RTL or vendor-IP update.
3. Load only the matching Layer 4 protocol quirk card under `${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/protocols/` if the hole involves PCIe, Ethernet, UCIe, or AXI/NoC constraints.

## Step 3: Classify Every Top Coverage Hole
For each top uncovered item (module/FSM/branch/assertion/covergroup bin), inspect the exact RTL/SV/TB source lines and assign **exactly one** category:

| Category | Evidence Required | Action |
| :--- | :--- | :--- |
| **Stimulus Gap** | Logic/bin is reachable; no existing test/sequence exercises the mode/corner. | Propose targeted directed/constrained-random test or sequence update (hand off to `dv-dev`). |
| **Constraint Conflict** | Randomization constraints or base test `sim_opts` prevent hitting the value/cross. | Identify the exact constraint/override (`file:line`) and propose a minimal relaxation or dedicated profile. |
| **TB Sampling Gap** | DUT actually enters the state/event, but covergroup `sample()` trigger, `iff` guard, or SVA clock/disable condition misses it. | Fix sampling trigger or coverpoint definition in TB (`dv-dev`), never fake hits. |
| **Unreachable (Structural/Design)** | Tied-off input, parameter constant, dead defensive branch, or vendor-macro constraint proven from RTL (or formal UNR proof). | Candidate for `.el` exclusion ONLY with exact RTL `file:line` proof, owner `.el` file, and explicit engineer approval. |
| **RTL Bug** | Spec says the branch/transition/state should be reachable, but RTL logic blocks it erroneously. | File bug / hand off RTL fix — **never** waive an RTL bug. |

## Step 4: Propose Actionable Closure Plan (Do Not Auto-Run Coverage Merges)
Present a compact table sorted by coverage ROI (highest score impact / P0 priority first):
1. **Verified Coverage Snapshot**: report path, VDB path, test count, and exact `SCORE / LINE / COND / TOGGLE / FSM / BRANCH / ASSERT / GROUP` numbers from `summarize_coverage.py` or `xverif_cov_query`.
2. **Ranked Holes & Classification**: exact module/covergroup/assertion, score, category, RTL/TB `file:line` evidence, and proposed action.
3. **Exclusion Guardrails**: if any `Unreachable` item needs `.el` edits:
   - Respect **one concern per `.el` file** (add to the matching IP/metric owner file, never dump into a catch-all file).
   - Generate URG-format blocks (`CHECKSUM:` + `INSTANCE:`/`MODULE:`), never paste VC Formal `VC_COV_UNR` directly.
   - Editing `*.el` triggers `pretool_guard.py` confirmation — wait for explicit engineer approval first.
4. **Next-Step Check Menu**:
   - Hand off new tests/constraints/covergroup fixes to **`dv-dev`**.
   - Re-running coverage merge/report (`soc-build-bazel.soc_coverage` or `bsub -q syn` `make coverage-merge` / `make coverage-merge-cc` / `make coverage-fsm-proj`) requires explicit engineer selection.

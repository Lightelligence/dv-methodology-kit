---
name: dv-regression-triage
description: >-
  Closed-loop multi-test ASIC DV regression triage workflow. Use when triaging
  batch regression failures, clustering VCS/UVM error signatures across multiple
  run directories or .simmer/results.json, separating new vs known vs infra
  failures, selecting representative repro cases, or planning an authorized
  regression slice.
---

# DV Regression Triage (`dv-regression-triage`)

Follow this 5-step deterministic workflow for multi-test regressions. Use `dv-triage-debug` for deep root-cause debugging of a single failing case.

## Step 1: Deterministic Clustering First (Never Read Raw Multi-Run Logs)
Never open or grep dozens of regression logs manually. Run the stdlib clustering script first:

```bash
# Option A: From a regression directory (e.g., $SIMRESULTS/$USER/<checkout>)
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-regression-triage/scripts/cluster_regression.py" \
  --root <regression_dir> [--known-file <known_signatures.json>]

# Option B: From simmer's last run record
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-regression-triage/scripts/cluster_regression.py" \
  --results-json .simmer/results.json

# Option C: Explicit subset of run directories
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-regression-triage/scripts/cluster_regression.py" \
  --runs <run_dir_1> <run_dir_2> ...
```

Also inspect `python3 util/dv/simmer_status.py` (read-only) when checking leftover LSF jobs or coverage merge status after a `simmer` regression. Keep `.run.lock` runs visible as `RUNNING` (never mark active jobs as failures or delete their artifacts).

## Step 2: Separate Infra / Env vs Compile vs Functional Buckets
Group the clustered buckets strictly by causal layer before escalating to RTL/DV debug:
1. **Infra / Env (`env_license`)**: LSF queue misconfiguration (`No license key` outside `syn`), OOM/runlimit kills (`TERM_MEMLIMIT`/`TERM_RUNLIMIT`), missing tools, or VCOMP lock/corruption.
2. **Compile / Elaboration (`compile`, `elab`)**: Fix once before analyzing runtime failures.
3. **Runtime / SVA / Timeout (`runtime_uvm`, `runtime_sva`, `timeout`)**: Distinct functional/TB buckets ordered by failure count and blast radius.

## Step 3: Distinguish New vs Known Root Causes
Cross-check each non-infra bucket signature against:
- Optional `--known-file` baseline signatures passed to `cluster_regression.py`.
- Persistent verification memory in `$XWIKI_DIR/index.md` (when `XWIKI_DIR` is present) — never read or mutate `$XWIKI_DIR/.git`.
- Recent project commits (`git log -n 15 --oneline`) or known Jira issues when requested.

Tag every bucket explicitly as **`New`**, **`Known`** (with reference), or **`Infra`**.

## Step 4: Select the Representative Minimal Repro Per Bucket
For each unique **`New`** bucket, use the script's `representative` pick (lightest log/FSDB run with complete evidence, exact `selector`, `seed`, `run_dir`, and `fsdb` status).
- Hand off deep investigation of a chosen representative case to **`dv-triage-debug`**.
- Hand off specialist symptoms to their dedicated playbooks when matched:
  - Gatesim/GLS reset or netlist failure → `netlist-structural-check` / `reset-release-settle-check`
  - UVM RAL map alias warnings → `ral-csr-selfcheck`
  - Stalled/hung live LSF job → `sim-heartbeat-monitor`

## Step 5: Emit Triage Table & Enforce Regression Gate
Format output using [templates/triage_report.md](../../templates/triage_report.md).
- **Never launch a new regression or rerun automatically** as part of triage.
- When proposing a rerun or regression expansion, prefer registered **`soc-build-bazel.soc_regress`** (single `simmer` submission sharing `<bench>__VCS_VCOMP`; never fan out multiple `soc_sim` calls or pass `--dir-suffix`) and wait for explicit engineer selection of test selectors, seeds/iterations, and `jobs`.
- Never delete regression run directories or VCOMP artifacts during triage.

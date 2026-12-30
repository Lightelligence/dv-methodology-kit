---
name: dv-regression-triage
description: >-
  Closed-loop multi-test ASIC DV regression triage workflow for VCS/UVM. Use
  when triaging batch regression failures, clustering VCS/UVM error signatures
  across run directories or regression manifests, catching suspect fake passes,
  identifying flaky multi-seed DV testcases, diffing against a previous nightly
  baseline, or selecting representative repro cases.
---

# DV Regression Triage (`dv-regression-triage`)

Follow this 5-step deterministic workflow for multi-test VCS/UVM regressions. Use [dv-triage-debug](../dv-triage-debug/SKILL.md) for deep root-cause debugging of a single failing case.

## Step 1: Deterministic Clustering & Anti-Fake-Pass Audit First
Never open or grep dozens of regression logs manually. Run [cluster_regression.py](scripts/cluster_regression.py) first (it delegates every log — including `.pass` runs by default — through `parse_vcs_log.py` so fake passes never inflate pass rate):

```bash
# Option A: From a regression directory
python3 skills/dv-regression-triage/scripts/cluster_regression.py \
  --root <regression_dir> [--known-file <known_signatures.json>] [--baseline <prev_triage.json>]

# Option B: From a regression manifest (e.g., .simmer/results.json)
python3 skills/dv-regression-triage/scripts/cluster_regression.py \
  --results-json .simmer/results.json [--baseline <prev_triage.json>]

# Option C: Explicit subset of run directories
python3 skills/dv-regression-triage/scripts/cluster_regression.py \
  --runs <run_dir_1> <run_dir_2> ...
```

Keep active `.run.lock` runs visible as `RUNNING` (never mark active jobs as failures or delete their artifacts). Pass `--strict` in CI gates to fail on any `failed`, `suspect_passed`, or `incomplete` runs.

## Step 2: Audit Suspect Fake Passes & Separate Causal Layers
Before escalating to RTL/DV debug, audit in strict priority order:
1. **Suspect Fake Passes (`suspect_passes`)**: Any run flagged `SUSPECT_PASS` (e.g. `0ns $finish`, `0 transactions checked`, `-assert disable`, GLS timing violations in a passing run) is **never counted as `PASS`**. Surface every one and route to [wave-inspector](../wave-inspector/SKILL.md) / [dv-triage-debug](../dv-triage-debug/SKILL.md).
2. **Infra / Env (`env_license`)**: LSF queue misconfiguration (`No license key` outside approved license queue), OOM/runlimit kills (`TERM_MEMLIMIT`/`TERM_RUNLIMIT`), missing tools, or VCOMP lock/corruption.
3. **Compile / Elaboration (`compile`, `elab`)**: Fix once before analyzing runtime failures.
4. **Runtime / SVA / Timeout (`runtime_uvm`, `runtime_sva`, `timeout`)**: Distinct functional/TB buckets ordered by failure count and blast radius.

## Step 3: Distinguish New vs Known, Flaky Seeds & Nightly Delta
Cross-check each non-infra bucket against:
- Optional `--known-file` baseline signatures and `--baseline <prev_triage.json>` (`new_buckets`, `resolved_buckets`, `persistent_buckets`, `pass_rate_delta_pct`).
- `flaky_tests`: highlight DV testcases that pass on some seeds and fail/suspect-pass on others (prioritize same-seed deterministic repro before broad debugging).
- Persistent verification memory in `$XWIKI_DIR/index.md` (when set) — never read or mutate `$XWIKI_DIR/.git`.
- Recent commits (`git log -n 15 --oneline`) or tracked Jira bugs when requested.

Tag every bucket explicitly as **`New`**, **`Known`** (with reference), or **`Infra`**.

## Step 4: Select the Representative Minimal Repro Per Bucket
For each unique **`New`** bucket:
- Prefer `fsdb_representative` (lightest run that already has an `.fsdb` + `daidir` for immediate `xverif` debug without rerunning), falling back to `representative` (lightest log).
- Hand off deep root-cause debug to **[dv-triage-debug](../dv-triage-debug/SKILL.md)**.
- Follow `recommended_specialists` per bucket (`netlist-structural-check` / `reset-release-settle-check` for GLS, `ral-csr-selfcheck` for RAL alias warnings, `sim-heartbeat-monitor` for hung LSF jobs, `wave-inspector` for `SUSPECT_PASS`).

## Step 5: Emit Triage Table & Enforce Regression Gate
Format output using [templates/triage_report.md](../../templates/triage_report.md) (reporting `pass_rate_pct` strictly over full `total` denominator).
- **Never launch a new regression or rerun automatically** as part of triage.
- When proposing a rerun or regression expansion, use the project's approved regression launcher (from `adapters/<project>/profile.json`, sharing VCOMP cleanly without `--dir-suffix`) and wait for explicit engineer confirmation of DV testcase selectors, seeds/iterations, and parallel job count.
- Never delete regression run directories or VCOMP artifacts during triage.

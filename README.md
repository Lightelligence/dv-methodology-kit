# `dv-methodology-kit` — Standalone ASIC DV Flow Plugin

Version **0.8.0** is a **clean, standalone, project-agnostic** multi-client ASIC DV workflow plugin compatible with **Codex**, **Claude Code**, **Antigravity CLI (`agy`)**, and **OpenCode v2**.

- **Independent & Self-Contained**: Contains zero project-specific RTL/adapter coupling and does **not** bundle or register `xverif`.
- **Unified Distribution**: Distributed alongside the standalone [xverif-plugin](https://github.com/Lightelligence/xverif-plugin) through the unified [Lightelligence Plugin Marketplace (`Lightelligence/dv-plugins`)](https://github.com/Lightelligence/dv-plugins).
- **Zero-License Offline Core**: All 19 skills, lowRISC in-house DV style lint, VCS log/regression/coverage/RAL/GLS/reset analyzers, RHEL/LSF pre-flight checks, and the deterministic performance sign-off gate run with **pure Python 3 stdlib** and zero EDA licenses.

---

## Layout

```text
dv-methodology-kit/
├── plugin.json                         # Portable Agent Plugins 1.0.0 manifest (Codex / cross-client)
├── .antigravity-plugin/plugin.json     # Native Antigravity v1 manifest
├── .claude-plugin/plugin.json          # Native Claude Code plugin manifest
├── .agents/plugins/marketplace.json    # Standalone Codex marketplace manifest
├── .claude-plugin/marketplace.json     # Standalone Claude Code marketplace manifest
├── hooks.json                          # Generic RHEL/LSF/VCS SessionStart & PreToolUse hooks
├── hooks/
│   ├── session_env_check.py            # Generic SessionStart EDA/LSF env snapshot
│   └── pretool_guard.py                # Generic PreToolUse LSF/VCOMP/waiver/perf guardrails
├── rules/
│   ├── AGENTS.md                       # Layer 1: DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
│   └── performance.md                  # Performance scope, qualification, and release review policy
├── skills/                             # Layer 3: 19 Skills (6 Core + 4 Performance + 5 DV Specialists + 4 Infra)
│   ├── dv-triage-debug/                # Core 1: VCS log anti-fake-pass/first-error triage (`parse_vcs_log.py`)
│   ├── dv-regression-triage/           # Core 2: Multi-test clustering, flaky detection, baseline diff & SUSPECT_PASS (`cluster_regression.py`)
│   ├── dv-dev/                         # Core 3: UVM/SVA dev + lowRISC in-house style (`check_dv_diff.py`) + Check Menu
│   ├── dv-review/                      # Core 4: Read-only diff/MR review (`classify_diff.py` + `check_dv_diff.py`)
│   ├── dv-spec-to-testplan/            # Core 5: Spec ambiguity scan + Sim/Emu/GLS/Formal VP matrix (`audit_testplan.py`)
│   ├── dv-coverage-closure/            # Core 6: URG/VDB hole classification, waiver inflation & `.el` audit (`summarize_coverage.py`)
│   ├── dv-perf-plan/                   # Perf 1: Critical path audit & mandatory execution slots
│   ├── dv-perf-implement/              # Perf 2: Measurement instrumentation & qualification
│   ├── dv-perf-review/                 # Perf 3: Independent evidence & fake-pass review
│   ├── dv-perf-closure/                # Perf 4: Deterministic evidence gate (`gate.py`, `verify_samples.py`, `check_correlation.py`, `select_tier.py`)
│   ├── ral-csr-selfcheck/              # Specialist 1: Dual-Track Formal CSR RTL + UVM RAL auditor (`audit_ral.py`)
│   ├── netlist-structural-check/       # Specialist 2: Targeted VCS GLS LEC blind-spot triage (`trace_netlist.py`)
│   ├── reset-release-settle-check/     # Specialist 3: Multi-domain/on-the-fly reset & GLS timing audit (`check_reset_timing.py`)
│   ├── sim-heartbeat-monitor/          # Specialist 4: LSF/VCS liveness, 0-delay stall, OOM/License & SUSPECT_PASS (`sim_watch.py`)
│   ├── wave-inspector/                 # Specialist 5: Independent spoiler-free red-team FSDB verifier (`extract_tp_brief.py`)
│   ├── eda-env/                        # Infra 1: RHEL/LSF/worktree pre-flight (`check_eda_env.py`) & `bsub -q syn` mechanics
│   ├── soc-build-bazel/                # Infra 2: Bazel/VCS DV (`dv_*`) vs RTL/PD (`rtl_*`) MCP workflow + xverif-first policy
│   ├── soc-lsp/                        # Infra 3: Verible SystemVerilog LSP navigation & local dual-check workflow
│   └── jira-ticket/                    # Infra 4: Duplicate-checked, evidence-graded Jira filing via `atlassian-dc` MCP
├── checklists/                         # Layer 4: On-demand checklists (uvm, sva, scoreboard, dpi, rtl)
├── templates/                          # Layer 4: Report templates, `project_profile.example.json`, and `templates/perf/`
└── scripts/
    └── dv_kit_plugin.py                # OpenCode v2 safe installer (`install-opencode`), config emitter & `doctor`
```

---

## Multi-Client Installation

To install **both `dv-methodology-kit` and `xverif`** together, use the unified [Lightelligence/dv-plugins](https://github.com/Lightelligence/dv-plugins) marketplace. Below are direct install commands for `dv-methodology-kit`:

### 1. Codex

```bash
codex plugin marketplace add Lightelligence/dv-plugins
codex plugin add dv-methodology-kit@lightelligence
```

### 2. Claude Code

```text
/plugin marketplace add Lightelligence/dv-plugins
/plugin install dv-methodology-kit@lightelligence
```

### 3. Antigravity CLI (`agy`)

```bash
agy plugin install https://github.com/Lightelligence/dv-methodology-kit
```

### 4. OpenCode v2

Clone this repo to a stable path and safely merge it into your existing `opencode.json` (creates an automatic timestamped `.bak` backup and preserves existing MCP servers and skills):

```bash
python3 scripts/dv_kit_plugin.py install-opencode
# Or preview JSON without writing:
python3 scripts/dv_kit_plugin.py opencode
```

---

## Per-Project Configuration (Optional)

Keep project-specific parameters inside your chip repository — never inside this shared plugin. Copy [`templates/project_profile.example.json`](templates/project_profile.example.json) to `<chip_repo>/.dv-kit/profile.json` (or export `DV_KIT_PROFILE=/path/to/profile.json`) to configure:
- `env_script` (e.g. `env/digital_env.sh`) and licensed `lsf.queue` (default `syn`)
- `regression_root_env` (`SIMRESULTS`) and `bazel` target templates
- `jira` project key, components, and browse URL
- `wave_inspector` hierarchy map & report output path

---

## Deterministic Analyzer Examples (Zero EDA License)

```bash
# Plugin self-check
python3 scripts/dv_kit_plugin.py doctor

# Zero-license RHEL/LSF/worktree pre-flight
python3 skills/eda-env/scripts/check_eda_env.py --cwd . --profile .dv-kit/profile.json --strict

# Zero-license in-house DV diff style & anti-fake-pass lint
python3 skills/dv-dev/scripts/check_dv_diff.py --repo <checkout> --strict

# Single-case VCS first-error & anti-fake-pass audit
python3 skills/dv-triage-debug/scripts/parse_vcs_log.py <run_dir>/stdout.log --strict

# Multi-run regression clustering, flaky detection & SUSPECT_PASS audit
python3 skills/dv-regression-triage/scripts/cluster_regression.py --root <regression_root>/<checkout> --strict

# Diff classification & checklist routing for code review
python3 skills/dv-review/scripts/classify_diff.py --repo <checkout> --base origin/main --head HEAD --strict

# Testplan VP traceability & DV testcase registration audit
python3 skills/dv-spec-to-testplan/scripts/audit_testplan.py --plan <testplan.md> --tests-bzl <tests.bzl> --strict

# URG coverage report summary, waiver inflation & `.el` exclusion audit
python3 skills/dv-coverage-closure/scripts/summarize_coverage.py --report-dir <urg_report_dir> --el-dir <cov_el_dir> --strict

# UVM RAL static & runtime map-alias audit
python3 skills/ral-csr-selfcheck/scripts/audit_ral.py --ral <ral_dir> --log <stdout.log> --strict

# Targeted VCS GLS cross-hierarchy netlist trace, flop scan & stdcell.v UDP check
python3 skills/netlist-structural-check/scripts/trace_netlist.py trace --netlist <netlist.v.gz> --module <mod> --inst <flop> --pin CN

# VCS RTL-vs-GLS reset pulse, settle gap & $recovery/$removal violation audit
python3 skills/reset-release-settle-check/scripts/check_reset_timing.py --rtl-log <rtl.log> --gls-log <gls.log> --clk-period-ns 10 --strict

# LSF/VCS heartbeat, 0-delay stall, OOM/License & SUSPECT_PASS monitor
python3 skills/sim-heartbeat-monitor/scripts/sim_watch.py --dir <run_dir> --json

# Extract spoiler-free testpoint brief for wave-inspector
python3 skills/wave-inspector/scripts/extract_tp_brief.py --source <testplan.md> --case <testcase>

# Performance evidence gate (synthetic pilot example)
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan examples/perf/pilot/plan.json \
  --release examples/perf/pilot/release.json \
  --qualification examples/perf/pilot/qualification.json \
  --evidence examples/perf/pilot/evidence \
  --allow-demo
```

## Verification

```bash
python3 scripts/dv_kit_plugin.py doctor
python3 -m unittest discover -s tests -v
```

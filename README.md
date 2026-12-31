# `dv-methodology-kit` — Multi-Client ASIC DV Flow Plugin

Version **0.7.0** ships as a portable multi-client plugin compatible with **Codex**, **Claude Code**, **Antigravity CLI (`agy`)**, and **OpenCode v2**, distributed through the unified [Lightelligence Plugin Marketplace](https://github.com/Lightelligence/dv-plugins) alongside the standalone [xverif-plugin](https://github.com/Lightelligence/xverif-plugin) for FSDB waveform, design, and VDB queries. Planning, static style checks, log analysis, RAL/GLS/reset auditing, URG summaries, and the offline [performance gate](#performance-verification) work independently with zero EDA licenses.

- **Core** (`rules/`, `skills/`, `checklists/`, `templates/`): Project-agnostic, VCS/Linux-focused ASIC DV methodology (compatible with UVM-1.2 and IEEE 1800.2, `Sim`/`Emu`/`GLS`/`Formal` DV taxonomy, in-house lowRISC DV style rules, strict Anti-Fake-Pass gates).
- **Project Packs & Adapter** (`protocols/`, `adapters/xinanriver/`): Project-specific parameters (`env/digital_env.sh`, `bsub -q syn`, shared VCOMP, Bazel/Jira metadata, and PCIe/Ethernet/UCIe/AXI-NoC quirk cards).

## What's New in 0.7.0

- **All 19/19 Skills Audited & Upgraded** with strict **Anti-Fake-Pass** enforcement (`SUSPECT_PASS` detection across `parse_vcs_log.py`, `cluster_regression.py`, `sim_watch.py`, and `wave-inspector`), **VCS + Verdi/FSDB** focus, and **zero personal/project hardcoding** in core skills.
- **New Deterministic Zero-License Python Scripts**:
  - `dv-dev/scripts/check_dv_diff.py` — lowRISC DV coding style & anti-fake-pass static linter (in-house code only; auto-skips vendor IP/VIP)
  - `ral-csr-selfcheck/scripts/audit_ral.py` — UVM RAL 8/16/32/64/128-bit overlap/overflow/alias/`NO_REG_*` static & log auditor (paired with Dual-Track Formal CSR RTL checklist)
  - `netlist-structural-check/scripts/trace_netlist.py` — targeted VCS GLS LEC blind-spot cross-hierarchy tracer, flop scanner (`.CDN`/`.CD`/`.CN`/`.RN`/`.SDN`/`.SN`/`.SE`), and `stdcell.v` UDP quoter
  - `reset-release-settle-check/scripts/check_reset_timing.py` — VCS RTL-vs-GLS reset pulse, settle gap, acceleration plusarg diff, and `$recovery`/`$removal` violation correlator
  - `eda-env/scripts/check_eda_env.py` — zero-license RHEL/LSF/worktree `PROJ_DIR` / `xverif` / NFS disk-space pre-flight checker
- **Performance Verification P0+P1+P2**: model fidelity, fake-pass catalog, `pretool_guard.py` hard guardrails, raw-sample verifier (`verify_samples.py`), baseline drift, cross-platform correlation (`check_correlation.py`), waiver lifecycle, and CI tiering (`select_tier.py`).
- **Clear DV vs RTL/PD Tool Separation**: `soc-build-bazel` splits DV tools (`dv_list_modules` / `dv_flist` / `dv_comp` / `dv_sim` / `dv_regress` / `dv_coverage`) from RTL/PD jobs (`rtl_lint` / `rtl_unit_test` / `rtl_cdc` / `rtl_syn*`) and defaults all waveform/VDB queries to `xverif`.

## Layout

```text
dv-methodology-kit/
├── plugin.json                         # Portable Agent Plugins 1.0.0 manifest (Codex / cross-client)
├── .antigravity-plugin/plugin.json     # Native Antigravity v1 manifest (displayName, logo, suggestedPrompts)
├── .claude-plugin/plugin.json          # Native Claude Code plugin manifest
├── .agents/plugins/marketplace.json    # Standalone Codex marketplace manifest
├── .claude-plugin/marketplace.json     # Standalone Claude Code marketplace manifest
├── integrations/xverif.md              # Standalone xverif-plugin integration & LSF placement checks
├── hooks.json                          # Antigravity SessionStart env snapshot + PreToolUse guardrails
├── rules/
│   ├── AGENTS.md                       # Layer 1: DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
│   └── performance.md                  # Performance scope, qualification, and release review policy
├── skills/                             # Layer 3: 19 Skills (6 Core + 4 Performance + 5 DV Specialists + 4 Common Infra)
│   ├── dv-triage-debug/                # Core 1: VCS log anti-fake-pass/first-error triage + xverif FSDB debug
│   ├── dv-regression-triage/           # Core 2: Multi-test clustering, flaky detection, baseline diff & SUSPECT_PASS audit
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
│   ├── sim-heartbeat-monitor/          # Specialist 4: LSF/VCS liveness, 0-delay stall, OOM/License & SUSPECT_PASS monitor (`sim_watch.py`)
│   ├── wave-inspector/                 # Specialist 5: Independent spoiler-free red-team FSDB verifier (`extract_tp_brief.py`)
│   ├── eda-env/                        # Infra 1: RHEL/LSF/worktree pre-flight (`check_eda_env.py`) & `bsub -q syn` mechanics
│   ├── soc-build-bazel/                # Infra 2: Bazel/VCS DV (`dv_*`) vs RTL/PD (`rtl_*`) MCP workflow + xverif-first policy
│   ├── soc-lsp/                        # Infra 3: Verible SystemVerilog LSP navigation & local dual-check workflow
│   └── jira-ticket/                    # Infra 4: Duplicate-checked, evidence-graded Jira filing via `atlassian-dc` MCP
├── checklists/                         # Layer 4: On-demand checklists (uvm, sva, scoreboard, dpi, rtl)
├── templates/                          # Layer 4: Standard report templates + perf templates (`templates/perf/`)
├── examples/perf/pilot/                # Synthetic perf pilot inputs and expected evidence report
├── protocols/                          # Layer 4: On-demand protocol quirk cards (pcie, ethernet, ucie, axi_noc)
├── adapters/xinanriver/                # Project adapter (profile.json, run_dv_single.sh, hooks)
├── scripts/
│   ├── dv_kit_plugin.py                # OpenCode v2 config emitter & plugin doctor
│   └── install.sh                      # Mount into a project checkout + local skill deduplication
└── tests/
    ├── test_dv_methodology_kit.py      # Core & specialist script regression checks + manifest validation
    ├── test_install.py                 # Linux plugin isolation and remount tests
    └── test_perf_gate.py               # Performance gate, sample verifier, correlation & tier tests
```

## Multi-Client Installation (Unified Lightelligence Marketplace)

Install `dv-methodology-kit` (and optionally `xverif`) from the unified [Lightelligence Plugin Marketplace](https://github.com/Lightelligence/dv-plugins):

### Codex

```bash
codex plugin marketplace add Lightelligence/dv-plugins
codex plugin add dv-methodology-kit@lightelligence
codex plugin add xverif@lightelligence
```

### Claude Code

```text
/plugin marketplace add Lightelligence/dv-plugins
/plugin install dv-methodology-kit@lightelligence
/plugin install xverif@lightelligence
```

### Antigravity CLI

```bash
agy plugin install https://github.com/Lightelligence/dv-methodology-kit
agy plugin install https://github.com/Lightelligence/xverif-plugin
```

### OpenCode v2

Use the unified marketplace script in `Lightelligence/dv-plugins` to generate a combined `opencode.json` for both plugins, or emit a standalone config from a local checkout:

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/dv-methodology-kit"
export OPENCODE_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/dv-methodology-kit/opencode.json"
python3 scripts/dv_kit_plugin.py opencode > "$OPENCODE_CONFIG"
opencode
```

## Quick Mount (Project Checkout)

```bash
./scripts/install.sh --target /path/to/your/soc-checkout
```

For FSDB waveform and VDB queries, install [Lightelligence/xverif-plugin](https://github.com/Lightelligence/xverif-plugin) once per host, source your project environment script, and verify LSF placement (`XVERIF_MCP_BACKEND=lsf`, `XVERIF_LSF_SESSION_QUEUE=syn`). See [integrations/xverif.md](integrations/xverif.md).

## Deterministic Analyzer Examples (Layer 2)

```bash
# Zero-license RHEL/LSF/worktree pre-flight
python3 skills/eda-env/scripts/check_eda_env.py --cwd . --profile adapters/<project>/profile.json --strict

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
```

## Performance Verification

Start with the [performance policy](rules/performance.md) and [input guide](templates/perf/README.md).
Keep approved inputs and actual regression evidence in the consuming project. The offline gate checks evidence readiness deterministically and cannot authorize release by itself.

Run the synthetic UCIe → Ethernet → SerDes example from the plugin root (Python 3.9+):

```sh
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan examples/perf/pilot/plan.json \
  --release examples/perf/pilot/release.json \
  --qualification examples/perf/pilot/qualification.json \
  --evidence examples/perf/pilot/evidence \
  --allow-demo
```

Expect exit 1 and `BLOCKED` (2 of 4 slots pass; Contention exceeds P99 budget and Post Recovery is `NOT_RUN`). Never use `--allow-demo` for real projects.

## Verification

```bash
python3 scripts/dv_kit_plugin.py doctor
python3 -m unittest discover -s tests -v
```

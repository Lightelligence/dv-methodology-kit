# `dv-methodology-kit` — Native Antigravity ASIC DV Flow Plugin

Phase 1–3 complete closed-loop ASIC DV plugin for Antigravity CLI (`agy`) on RHEL + LSF, architected with strict **Core vs. Adapter separation**:
- **Core** (`rules/`, `skills/`, `checklists/`, `templates/`): Reusable across ASIC DV projects and compatible with both `agy` and Claude Code.
- **Project Packs & Adapter** (`protocols/`, `adapters/xinanriver/`): Tailored for XinAnRiver (`env/digital_env.sh`, `bsub -q syn`, shared VCOMP `simmer`/Bazel, `xverif` Verdi NPI MCP, and project-specific PCIe/Ethernet/UCIe/AXI-NoC quirk cards).

## Layout

```text
dv-methodology-kit/
├── plugin.json                         # Native agy plugin manifest (v0.4.0)
├── mcp_config.json                     # Standalone xverif MCP launcher (disabled by default when kit provides xverif)
├── hooks.json                          # SessionStart env snapshot + PreToolUse guardrails
├── rules/
│   └── AGENTS.md                       # Layer 1: DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
├── skills/                             # Layer 3: 15 Reusable Skills (6 Core + 5 DV Specialists + 4 Common Infra)
│   ├── dv-triage-debug/                # Core 1: Single-case log + xverif FSDB waveform debug
│   │   ├── SKILL.md
│   │   ├── scripts/parse_vcs_log.py    # Stdlib Python3 VCS/UVM/UVMF/SVA first-error JSON extractor
│   │   └── references/{waveform-playbook.md, root-cause-rubric.md}
│   ├── dv-regression-triage/           # Core 2: Multi-test regression clustering & representative repro selection
│   │   ├── SKILL.md
│   │   └── scripts/cluster_regression.py
│   ├── dv-dev/                         # Core 3: UVM / SVA development + post-edit Check Menu
│   │   ├── SKILL.md
│   │   └── references/check-menu.md
│   ├── dv-review/                      # Core 4: Read-only diff/MR review with auto-routed checklists
│   │   ├── SKILL.md
│   │   └── scripts/classify_diff.py
│   ├── dv-spec-to-testplan/            # Core 5: Spec ambiguity scan + VP traceability matrix & Bazel test audit
│   │   ├── SKILL.md
│   │   └── scripts/audit_testplan.py
│   ├── dv-coverage-closure/            # Core 6: URG/VDB coverage hole classification & `.el` exclusion audit
│   │   ├── SKILL.md
│   │   └── scripts/summarize_coverage.py
│   ├── ral-csr-selfcheck/              # Specialist 1: RAL/CSR model self-check & frontdoor verification ladder
│   ├── netlist-structural-check/       # Specialist 2: Read-only GLS/netlist reset-tree & polarity tracing
│   ├── reset-release-settle-check/     # Specialist 3: GLS reset-release & stimulus-port timing race checks
│   ├── sim-heartbeat-monitor/          # Specialist 4: LSF + run-dir liveness/hang monitor (`sim_watch.py`)
│   ├── wave-inspector/                 # Specialist 5: Independent red-team false-pass waveform verifier
│   ├── eda-env/                        # Infra 1: RHEL/LSF environment bootstrap & `bsub -q syn` mechanics
│   ├── soc-build-bazel/                # Infra 2: Unified Bazel build/lint/comp/sim/regress/cov/syn MCP workflow
│   ├── soc-lsp/                        # Infra 3: Verible SystemVerilog LSP navigation & diagnostics workflow
│   └── jira-ticket/                    # Infra 4: Project-aware Jira issue filing via `atlassian-dc` MCP
├── checklists/                         # Layer 4: On-demand checklists (uvm, sva, scoreboard, dpi, rtl)
├── templates/                          # Layer 4: Standard report templates (bug_report, evidence, triage_report, review_report, testplan)
├── protocols/                          # Layer 4: On-demand project quirk cards (pcie, ethernet, ucie, axi_noc)
├── adapters/
│   └── xinanriver/
│       ├── profile.json                # Project LSF/VCS/VCOMP/Bazel/Jira/xverif params & overlapping kit skills
│       ├── references/ucie_hierarchy_map.md
│       ├── xverif_mcp.sh               # Env-safe xverif MCP wrapper
│       ├── run_dv_single.sh            # Controlled bsub -q syn single-case comp/sim/lint/flist wrapper
│       ├── session_env_check.py        # SessionStart hook
│       └── pretool_guard.py            # PreToolUse guardrail hook
├── scripts/
│   └── install.sh                      # Mount into any XinAnRiver checkout + local skill deduplication
└── tests/
    └── test_dv_methodology_kit.py           # Unit tests for all Layer 2 analyzers and RHEL/LSF hooks
```

## Quick Mount (XinAnRiver)

```bash
./scripts/install.sh --target /nfs/workspace/XinAnRiver/lwang/x3
```

Then start `agy` from inside the checkout after `source env/digital_env.sh`.

## Deterministic Analyzer Examples (Layer 2)

```bash
# Single-case first-error extraction
./skills/dv-triage-debug/scripts/parse_vcs_log.py <run_dir>/stdout.log

# Multi-run regression signature clustering
./skills/dv-regression-triage/scripts/cluster_regression.py --root /nfs/regression/$USER/<checkout>

# Diff classification & checklist routing for review
./skills/dv-review/scripts/classify_diff.py --repo /nfs/workspace/XinAnRiver/lwang/x3 --base origin/main --head HEAD

# Testplan VP traceability & Bazel test registration audit
./skills/dv-spec-to-testplan/scripts/audit_testplan.py --plan <testplan.md> --tests-bzl /nfs/workspace/XinAnRiver/lwang/x3/hw/dv/project_benches/sys/tb/tests/iod_top_tests.bzl

# URG coverage report summary & `.el` exclusion audit
./skills/dv-coverage-closure/scripts/summarize_coverage.py --report-dir /nfs/regression/$USER/latest_cov/sys_tb__vcs_cov_report_waived --el-dir /nfs/workspace/XinAnRiver/lwang/x3/hw/dv/project_benches/sys/tb/coverage --top 10

# Check LSF/run-dir simulation heartbeat & post-$finish hang status
./skills/sim-heartbeat-monitor/scripts/sim_watch.py --dir <run_dir> --json

# Extract spoiler-free testpoint brief for wave-inspector
./skills/wave-inspector/scripts/extract_tp_brief.py --source <testpoints.md> --case <testcase>

# Dry-run single-case compile or sim (writes receipt JSON under out/logs/dv_single_receipts/)
./adapters/xinanriver/run_dv_single.sh comp --bench sys_tb --dry-run
./adapters/xinanriver/run_dv_single.sh sim --bench sys_tb --test sys_sanity --seed 1 --waves --dry-run
```

## Testing

```bash
python3 -m unittest discover -s tests -v
```

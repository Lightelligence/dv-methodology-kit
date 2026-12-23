# `dv_skills_config` — Native Antigravity ASIC DV Flow Plugin

Phase 1–3 complete closed-loop ASIC DV plugin for Antigravity CLI (`agy`) on RHEL + LSF, architected with strict **Core vs. Adapter separation**:
- **Core** (`rules/`, `skills/`, `checklists/`, `templates/`): Reusable across ASIC DV projects and compatible with both `agy` and Claude Code.
- **Project Packs & Adapter** (`protocols/`, `adapters/xinanriver/`): Tailored for XinAnRiver (`env/digital_env.sh`, `bsub -q syn`, shared VCOMP `simmer`/Bazel, `xverif` Verdi NPI MCP, and project-specific PCIe/Ethernet/UCIe/AXI-NoC quirk cards).

## Layout

```text
dv_skills_config/
├── plugin.json                         # Native agy plugin manifest (v0.3.0)
├── mcp_config.json                     # Standalone xverif MCP launcher (disabled by default when kit provides xverif)
├── hooks.json                          # SessionStart env snapshot + PreToolUse guardrails
├── rules/
│   └── AGENTS.md                       # Layer 1: DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
├── skills/                             # Layer 3: Closed-loop Core Skills (6 of 6)
│   ├── dv-triage-debug/                # 1. Single-case log + xverif FSDB waveform debug
│   │   ├── SKILL.md
│   │   ├── scripts/parse_vcs_log.py    # Stdlib Python3 VCS/UVM/UVMF/SVA first-error JSON extractor
│   │   └── references/{waveform-playbook.md, root-cause-rubric.md}
│   ├── dv-regression-triage/           # 2. Multi-test regression clustering & representative repro selection
│   │   ├── SKILL.md
│   │   └── scripts/cluster_regression.py
│   ├── dv-dev/                         # 3. UVM / SVA development + post-edit Check Menu
│   │   ├── SKILL.md
│   │   └── references/check-menu.md
│   ├── dv-review/                      # 4. Read-only diff/MR review with auto-routed checklists
│   │   ├── SKILL.md
│   │   └── scripts/classify_diff.py
│   ├── dv-spec-to-testplan/            # 5. Spec ambiguity scan + VP traceability matrix & Bazel test audit
│   │   ├── SKILL.md
│   │   └── scripts/audit_testplan.py
│   └── dv-coverage-closure/            # 6. URG/VDB coverage hole classification & `.el` exclusion audit
│       ├── SKILL.md
│       └── scripts/summarize_coverage.py
├── checklists/                         # Layer 4: On-demand checklists (uvm, sva, scoreboard, dpi, rtl)
├── templates/                          # Layer 4: Standard report templates (bug_report, evidence, triage_report, review_report, testplan)
├── protocols/                          # Layer 4: On-demand project quirk cards (pcie, ethernet, ucie, axi_noc)
├── adapters/
│   └── xinanriver/
│       ├── profile.json                # Project LSF/VCS/VCOMP/xverif parameters & overlapping kit skills
│       ├── xverif_mcp.sh               # Env-safe xverif MCP wrapper
│       ├── run_dv_single.sh            # Controlled bsub -q syn single-case comp/sim/lint/flist wrapper
│       ├── session_env_check.py        # SessionStart hook
│       └── pretool_guard.py            # PreToolUse guardrail hook
├── scripts/
│   └── install.sh                      # Mount into any XinAnRiver checkout + local skill deduplication
└── tests/
    └── test_dv_skills_config.py        # Unit tests for all Layer 2 analyzers and RHEL/LSF hooks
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

# Dry-run single-case compile or sim (writes receipt JSON under out/logs/dv_single_receipts/)
./adapters/xinanriver/run_dv_single.sh comp --bench sys_tb --dry-run
./adapters/xinanriver/run_dv_single.sh sim --bench sys_tb --test sys_sanity --seed 1 --waves --dry-run
```

## Testing

```bash
python3 -m unittest discover -s tests -v
```

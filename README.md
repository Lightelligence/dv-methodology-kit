# `dv_skills_config` — Native Antigravity ASIC DV Flow Plugin

Phase 1 closed-loop ASIC DV plugin for Antigravity CLI (`agy`) on RHEL + LSF, architected with strict **Core vs. Adapter separation**:
- **Core** (`rules/`, `skills/`): Reusable across ASIC DV projects and compatible with both `agy` and Claude Code.
- **Adapter** (`adapters/xinanriver/`): Tailored for XinAnRiver (`env/digital_env.sh`, `bsub -q syn`, shared VCOMP `simmer`/Bazel, and `xverif` Verdi NPI MCP).

## Layout

```text
dv_skills_config/
├── plugin.json                         # Native agy plugin manifest
├── mcp_config.json                     # Deterministic xverif MCP launcher (LSF syn backend)
├── hooks.json                          # SessionStart env snapshot + PreToolUse guardrails
├── rules/
│   └── AGENTS.md                       # DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
├── skills/
│   ├── dv-triage-debug/                # Closed-loop 1: Single-case log + xverif FSDB waveform debug
│   │   ├── SKILL.md
│   │   ├── scripts/parse_vcs_log.py    # Stdlib Python3 VCS/UVM/SVA first-error JSON extractor
│   │   └── references/{waveform-playbook.md, root-cause-rubric.md}
│   └── dv-dev/                         # Closed-loop 2: UVM / SVA development + post-edit Check Menu
│       ├── SKILL.md
│       └── references/{uvm-checklist.md, sva-checklist.md, check-menu.md}
├── adapters/
│   └── xinanriver/
│       ├── profile.json                # Project LSF/VCS/VCOMP/xverif parameters
│       ├── xverif_mcp.sh               # Env-safe xverif MCP wrapper
│       ├── run_dv_single.sh            # Controlled bsub -q syn single-case comp/sim/lint/flist wrapper
│       ├── session_env_check.py        # SessionStart hook
│       └── pretool_guard.py            # PreToolUse guardrail hook
├── scripts/
│   └── install.sh                      # Mount into any XinAnRiver checkout + optional agy-dv launcher
└── tests/
    └── test_dv_skills_config.py        # Unit tests for log parser, SessionStart hook, and PreToolUse guard
```

## Quick Mount (XinAnRiver)

```bash
./scripts/install.sh --target /nfs/workspace/XinAnRiver/lwang/x3 --install-agy-dv
```

Then start Antigravity from inside the checkout via `agy-dv` (or after `source env/digital_env.sh`).

## Single-Case Wrapper Examples (Option A)

```bash
# Dry-run single-case compile or sim (writes receipt JSON under out/logs/dv_single_receipts/)
./adapters/xinanriver/run_dv_single.sh comp --bench sys_tb --dry-run
./adapters/xinanriver/run_dv_single.sh sim --bench sys_tb --test sys_sanity --seed 1 --waves --dry-run
```

## Testing

```bash
python3 -m unittest discover -s tests -v
```

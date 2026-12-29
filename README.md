# `dv-methodology-kit` — Multi-Client ASIC DV Flow Plugin

Version 0.6.0 ships as a portable multi-client plugin compatible with **Codex**, **Claude Code**, **Antigravity CLI**, and **OpenCode v2**, distributed through the unified [Lightelligence Plugin Marketplace](https://github.com/Lightelligence/dv-plugins) alongside the standalone [xverif plugin](https://github.com/Lightelligence/xverif) for waveform, design and coverage database queries. Planning, log analysis, URG text summaries and the offline [performance gate](#performance-verification) work independently.
- **Core** (`rules/`, `skills/`, `checklists/`, `templates/`): Reusable across ASIC DV projects and compatible with Codex, Claude Code, `agy`, and OpenCode.
- **Project Packs & Adapter** (`protocols/`, `adapters/xinanriver/`): Tailored for XinAnRiver (`env/digital_env.sh`, `bsub -q syn`, shared VCOMP `simmer`/Bazel and project-specific PCIe/Ethernet/UCIe/AXI-NoC quirk cards).

## Layout

```text
dv-methodology-kit/
├── plugin.json                         # Portable Agent Plugins 1.0.0 manifest (Codex / cross-client)
├── .antigravity-plugin/plugin.json     # Native Antigravity v1 manifest (displayName, logo, suggestedPrompts)
├── .claude-plugin/plugin.json          # Native Claude Code plugin manifest
├── .agents/plugins/marketplace.json    # Standalone Codex marketplace manifest
├── .claude-plugin/marketplace.json     # Standalone Claude Code marketplace manifest
├── integrations/xverif.md              # External plugin for FSDB, design and VDB queries
├── hooks.json                          # Antigravity SessionStart env snapshot + PreToolUse guardrails
├── rules/
│   ├── AGENTS.md                       # Layer 1: DV guardrails (Facts vs Hypotheses, no silent sim, no checker weakening)
│   └── performance.md                  # Performance scope, qualification and release review
├── skills/                             # Layer 3: 19 Skills (6 Core + 4 Performance + 5 DV Specialists + 4 Common Infra)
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
│   ├── dv-perf-plan/                   # Audit paths and define mandatory execution slots
│   ├── dv-perf-implement/              # Instrument and qualify measurements
│   ├── dv-perf-review/                 # Independent evidence review
│   ├── dv-perf-closure/                # Run the deterministic evidence gate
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
├── templates/                          # Layer 4: Standard report templates
│   └── perf/                           # Plan, measurement, qualification, release and run records
├── examples/perf/pilot/                # Synthetic inputs and expected evidence report
├── protocols/                          # Layer 4: On-demand project quirk cards (pcie, ethernet, ucie, axi_noc)
├── adapters/
│   └── xinanriver/
│       ├── profile.json                # Project LSF/VCS/VCOMP/Bazel/Jira params & overlapping kit skills
│       ├── references/ucie_hierarchy_map.md
│       ├── run_dv_single.sh            # Controlled bsub -q syn single-case comp/sim/lint/flist wrapper
│       ├── session_env_check.py        # SessionStart hook
│       └── pretool_guard.py            # PreToolUse guardrail hook
├── scripts/
│   ├── dv_kit_plugin.py                # OpenCode v2 config emitter & plugin doctor
│   └── install.sh                      # Mount into any XinAnRiver checkout + local skill deduplication
└── tests/
    ├── test_dv_methodology_kit.py      # Analyzer, plugin and RHEL/LSF hook tests
    ├── test_install.py                 # Linux plugin isolation and remount tests
    └── test_perf_gate.py               # Performance evidence gate tests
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
agy plugin install https://github.com/Lightelligence/xverif
```

### OpenCode v2

Use the unified marketplace script in `Lightelligence/dv-plugins` to generate a combined `opencode.json` for both plugins, or emit a standalone config from a local checkout:

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/dv-methodology-kit"
export OPENCODE_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/dv-methodology-kit/opencode.json"
python3 scripts/dv_kit_plugin.py opencode > "$OPENCODE_CONFIG"
opencode
```

## Quick Mount (XinAnRiver)

```bash
./scripts/install.sh --target /nfs/workspace/XinAnRiver/lwang/x3
```

For database queries, follow the [xverif installation guide](https://github.com/Lightelligence/xverif/blob/master/doc/plugin.md) once per host. The kit does not install or register a second server.

```bash
agy plugin install https://github.com/Lightelligence/xverif
```

Start `agy` inside the project after sourcing `env/digital_env.sh`. Before opening
licensed sessions, verify the plugin uses the project's LSF backend and queue.
See [integration and migration](integrations/xverif.md) for the required checks.

Upgrading from 0.5.0? Remove the old `--no-xverif-skill-dedup` argument.
Mounting or unmounting this kit leaves existing xverif registrations and
skill links untouched.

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

## Performance verification

Start with the [performance policy](rules/performance.md) and [input guide](templates/perf/README.md).
The four perf skills share the existing plugin mount. Keep approved inputs and actual
regression evidence in the consuming project. This offline gate checks evidence
readiness only. It cannot authorize release.

Run the synthetic UCIe → Ethernet → SerDes example from the plugin root (Python 3.9+).

~~~sh
python3 skills/dv-perf-closure/scripts/gate.py --plan examples/perf/pilot/plan.json --release examples/perf/pilot/release.json --qualification examples/perf/pilot/qualification.json --evidence examples/perf/pilot/evidence --allow-demo
~~~

Expect exit 1 and BLOCKED. Two of four slots pass. Contention exceeds the illustrative
P99 budget (192 ns vs 180 ns), and post-recovery has no run. Never use demo inputs
or the demo flag for a project.

## Testing

```bash
python3 -m unittest discover -s tests -v
```

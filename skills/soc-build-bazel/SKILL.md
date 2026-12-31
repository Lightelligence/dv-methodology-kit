---
name: soc-build-bazel
description: >-
  Unified Bazel-based VCS DV build, compile, single-case simulation, regression,
  and coverage workflow via the registered `soc-build-bazel` MCP server, with clear
  separation from RTL/PD jobs (`rtl_lint`, `rtl_unit_test`, `rtl_cdc`, `rtl_syn*`)
  and `xverif`-first waveform policy. Use when planning or running DV testbench
  compile, DV testcases, regressions, URG coverage, Bazel filelist queries, or
  explicitly requested RTL/PD Bazel targets.
---

# SoC Build Bazel (`soc-build-bazel`)

Use the registered `soc-build-bazel` MCP tools (discover exact tool prefix from the host tool list, e.g., `kit_soc-build-bazel`) as the primary execution interface for Bazel/VCS builds and verification runs. Do **not** invoke bare `vcs`, `urg`, `dc_shell`, or unlicensed `bazel test` on a login host.

## License Queue, Wrapper & `xverif` Policy
- **Primary Simulator**: **VCS** on RHEL/LSF.
- **Licensed LSF Queue**: Licensed EDA jobs require the configured LSF queue (default `syn`; see project `.dv-kit/profile.json` `lsf.queue`). Registered `soc-build-bazel` MCP tools already submit EDA steps under `bsub -q syn` — **never** double-wrap MCP calls.
- **Zero-License Host Queries**: Non-EDA Bazel commands (`bazel query`, `bazel run //:buildifier_fix`) can run directly on the host. After adding or renaming a DV testcase in `BUILD` / `*.bzl`, verify target visibility with `bazel query` before proposing `dv_comp` / `dv_sim`.
- **Manual Fallback**: If MCP is unavailable and the engineer explicitly authorizes a manual single-case run, use the project's approved LSF wrapper or `bsub -Is -q syn` — never drop `-q syn` and never pass `--dir-suffix` to fork shared `<bench>__VCS_VCOMP` while simulations are queued/running.
- **Waveform Policy (`xverif` First)**: All automated FSDB waveform and VDB queries **must** use the companion **`xverif` MCP plugin** (installed separately via `Lightelligence/dv-plugins`). Only invoke `soc_verdi` if the engineer explicitly requests opening an interactive Verdi GUI session.

## Registered MCP Tool Map

### 1. DV Primary Tools (`dv_*` Prefix — VCS)

| Preferred Tool Name | Legacy Server Alias *(if not yet renamed)* | Purpose & Scope |
| :--- | :--- | :--- |
| `dv_list_modules()` | `list_modules` | List RTL/DV modules via Bazel query |
| `dv_flist(module_dir)` | `soc_flist` | Generate/query filelist (`bazel query deps(...)`) |
| `dv_comp(module_dir, top_module, simulator="vcs")` | `soc_comp` | Compile & elaborate DV testbench (`--no-run`, no simulation) |
| `dv_sim(test, module_dir, simulator="vcs")` | `soc_sim` | Compile (if needed) and run a single selected **DV testcase** |
| `dv_regress(module_dir, tests, seeds, simulator="vcs", jobs)` | `soc_regress` | Multi-test DV regression with shared VCOMP (explicit approval required) |
| `dv_coverage(module_dir, simulator="vcs")` | `soc_coverage` | Collect/merge VCS/URG coverage (explicit approval required) |
| `soc_verdi(module_dir, scope)` | `soc_verdi` | **GUI fallback only** when engineer explicitly requests interactive Verdi GUI (default waveform queries go to `xverif` MCP) |

### 2. RTL / PD Tools (`rtl_*` Prefix — Not DV Methods)

Lint, RTL unit tests, CDC, and Synthesis belong to **RTL/PD jobs**, not DV verification plan methods (`Sim` / `Emu` / `GLS` / `Formal`). Do **not** invoke these during normal DV tasks unless explicitly requested for RTL/PD work:

| Preferred Tool Name | Legacy Server Alias *(if not yet renamed)* | Purpose & Scope |
| :--- | :--- | :--- |
| `rtl_lint(module)` | `soc_lint` | RTL-only lint (`//hw/rtl/<module>:lint_test`) |
| `rtl_unit_test(target, simulator="vcs")` | `soc_unit_test` | Explicitly selected RTL unit-test Bazel target (never used for DV testcases) |
| `rtl_cdc(module_dir, rtl_top, cdc_tool)` | `soc_cdc` | RTL CDC check (explicit approval required) |
| `rtl_syn_pr(block)` / `rtl_syn(...)` | `soc_syn_pr` / `soc_syn` | Block synthesis / PnR flow (explicit approval required) |

> **Live Discovery Rule**: Check the host's active MCP tool list before calling — prefer `dv_*` / `rtl_*` tool names, and fall back to legacy `soc_*` / `list_modules` aliases only if the currently deployed MCP server still exposes the legacy names.

Target templates and default bench names are configured per project in `.dv-kit/profile.json` (`bazel` section; see `templates/project_profile.example.json`).

## Execution & Anti-Fake-Pass Guardrails
1. **Explicit Engineer Selection Required**: never launch `dv_sim`, `dv_regress`, `dv_coverage`, `rtl_unit_test`, `rtl_syn*`, or `rtl_cdc` without explicit engineer confirmation from the Check Menu / Validation Menu.
2. **Compile != Simulation**: `dv_comp` validates compilation/elaboration only; never report it as simulation pass.
3. **Post-Run Anti-Fake-Pass Audit**: never treat MCP exit code 0 alone as PASS evidence. Route completed `dv_sim` logs through `skills/dv-triage-debug/scripts/parse_vcs_log.py --strict` and `dv_regress` results through `skills/dv-regression-triage/scripts/cluster_regression.py --strict` to catch `SUSPECT_PASS` runs; use `sim-heartbeat-monitor` when a job appears stalled.
4. **Pipeline Evidence (`loop_evidence`)**: successful `dv_sim` and compatible `rtl_syn` calls return `loop_evidence` (`run_id`, `source_fingerprint`, `tool_family`, `artifacts`). Note that `rtl_syn_pr` and `rtl_unit_test` do not close DV pipeline stages by themselves.
5. **Report Exact Status**: always report selected, skipped, failed, and unverified checks along with exact target, simulator (`VCS`), seed, and log/FSDB/artifact paths.

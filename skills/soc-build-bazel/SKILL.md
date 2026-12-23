---
name: soc-build-bazel
description: >-
  Unified Bazel-based SoC build, lint, compile, simulation, regression,
  coverage, synthesis, and CDC workflow via the registered `soc-build-bazel`
  MCP server (with controlled `bsub -q syn` fallback rules). Use when running
  or planning RTL lint, unit tests, DV testbench compile, single-case sim,
  regression, coverage, filelist queries, synthesis, or CDC checks.
---

# SoC Build Bazel (`soc-build-bazel`)

Use the registered `soc-build-bazel` MCP tools (e.g., `kit_soc-build-bazel`) as the primary execution interface for Bazel/EDA builds and verification runs. Do **not** invoke bare `vcs`, `verilator`, `urg`, `dc_shell`, or unlicensed `bazel test` on a login host.

## License Queue & Wrapper Rules
- Licensed EDA jobs require LSF queue `syn` (defined in adapter `profile.json`, e.g., `adapters/xinanriver/profile.json`).
- Registered `soc-build-bazel` MCP tools already submit EDA steps under `bsub -q syn` — **never** double-wrap MCP calls.
- Non-EDA Bazel commands (`bazel query`, `bazel run //:buildifier_fix`) can run directly on the host.
- If MCP is unavailable and the engineer explicitly authorizes a manual single-case run, use the controlled adapter wrapper (`adapters/xinanriver/run_dv_single.sh`) or `bsub -Is -q syn` — never drop `-q syn` (missing license fails with `No license key`) and never pass `--dir-suffix` to fork shared VCOMP.

## Registered MCP Tool Map

| Tool | Purpose & Scope |
| :--- | :--- |
| `list_modules()` | List RTL modules via Bazel query |
| `soc_flist(module_dir)` | Generate/query filelist (`bazel query deps(...)`) |
| `soc_lint(module)` | Run RTL-only VCS lint (`//hw/rtl/<module>:lint_test`) |
| `soc_unit_test(target, simulator)` | Run an explicitly selected RTL unit-test Bazel target (`vcs` / `xcelium`) |
| `soc_comp(module_dir, top_module, simulator)` | Compile & elaborate DV testbench (`--no-run`, no simulation) |
| `soc_sim(test, module_dir, simulator)` | Compile (if needed) and simulate a single selected test |
| `soc_regress(module_dir, tests, seeds, simulator, jobs)` | Multi-test regression with shared VCOMP (explicit approval required) |
| `soc_coverage(module_dir, simulator)` | Collect/merge coverage (explicit approval required) |
| `soc_syn_pr(block)` / `soc_syn(...)` | Block synthesis (Flowkit `syn_pr` or Bazel/DC route; explicit approval required) |
| `soc_cdc(module_dir, rtl_top, cdc_tool)` | CDC check (explicit approval required) |
| `soc_verdi(module_dir, scope)` | Open Verdi |

Target templates and default bench names are configured per project in `adapters/<project>/profile.json` (`bazel` section; default XinAnRiver bench is `sys_tb`).

## Execution & Evidence Guardrails
1. **Explicit Engineer Selection Required**: never launch `soc_sim`, `soc_unit_test`, `soc_regress`, `soc_coverage`, `soc_syn*`, or `soc_cdc` without explicit engineer confirmation from the Check Menu / Validation Menu.
2. **Compile != Simulation**: `soc_comp` validates compilation/elaboration only; never report it as simulation pass.
3. **Pipeline Evidence (`loop_evidence`)**: successful `soc_sim` and compatible `soc_syn` calls return `loop_evidence` (`run_id`, `source_fingerprint`, `tool_family`, `artifacts`). Note that `soc_syn_pr` and `soc_unit_test` do not close pipeline stages by themselves.
4. **Report Exact Status**: always report selected, skipped, failed, and unverified checks along with exact target, simulator, seed, and log/artifact paths.

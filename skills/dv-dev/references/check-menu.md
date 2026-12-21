# Post-Edit DV Check Menu

Present this menu after completing DV/RTL/SVA edits. Run **only** what the engineer explicitly selects.

```markdown
### Proposed Validation Checks (Select by number or name)

**Quick / Static Checks (Recommended first):**
1. `buildifier` — Format changed Bazel files (`bazel run //:buildifier_fix`, local, non-EDA)
2. `soc_flist` — Verify Bazel filelist/dependency graph (`soc-build-bazel.soc_flist`)
3. `soc_lint` — RTL VCS lint (`soc-build-bazel.soc_lint`, RTL changes only)
4. `soc_comp` — Compile/elaborate DV bench without simulating (`soc-build-bazel.soc_comp` or `adapters/xinanriver/run_dv_single.sh comp --bench sys_tb`)

**Explicit-Approval Execution Checks (Not run unless you select):**
5. `soc_sim` (Single Case) — Compile + run one test (`bench=<sys_tb>`, `test=<test_name>`, `seed=<seed>`, via `soc-build-bazel.soc_sim` or `adapters/xinanriver/run_dv_single.sh sim ...` under `bsub -q syn`)
6. `soc_sim +wave` — Single-case sim with FSDB enabled for `xverif` waveform verification
7. `soc_regress` — Multi-test/multi-seed regression (single `simmer` submission sharing VCOMP)
8. `soc_coverage` — Coverage collection/merge
9. `none` — Keep edits local only; defer EDA execution
```

## Rules When Presenting the Menu
- Fill in concrete `<bench>`, `<test_name>`, and `<seed>` values when known.
- Never start items 5–8 without explicit selection in the current task.
- Always state clearly in the final summary which checks were **Executed** vs **Not Run / Deferred**.

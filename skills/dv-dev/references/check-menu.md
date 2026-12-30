# Post-Edit DV Check Menu

Present this menu after completing DV/SVA/TB edits (and after running the local
zero-license pre-flight check). Run **only** what the engineer explicitly selects.

```markdown
### Proposed Validation Checks (Select by number or name)

**Zero-License / Quick Pre-Flight Checks (Recommended first):**
0. `static-preflight` — Zero-license SV/UVM/SVA static check (`python3 skills/dv-dev/scripts/check_dv_diff.py --repo <repo> --strict`) [already run / rerun]
1. `format` — Format changed build files if Bazel is used (`bazel run //:buildifier_fix`, local, non-EDA)
2. `flist` — Verify filelist / dependency graph (e.g. `soc_flist`)
3. `rtl-lint` — RTL lint (RTL changes only; Lint/CDC belong to RTL jobs)
4. `comp` — Compile/elaborate DV bench without simulating (`bench=<bench>`, via project build MCP or approved LSF compile wrapper)

**Explicit-Approval Execution Checks (Not run unless you select):**
5. `sim-single` — Compile + run one DV testcase (`bench=<bench>`, `test=<dv_testcase>`, `seed=<seed>`, via approved scheduler/queue)
6. `sim-multiseed` — Run 2–3 seeds of a constrained-random DV testcase to check RNG stability
7. `sim-wave` — Single-case DV sim with FSDB/waveform dump enabled for `xverif` / `wave-inspector` verification
8. `checker-kill` — Run negative DV testcase / fault-injection check to prove new scoreboard/SVA catches real failures
9. `gls-or-formal` — Targeted GLS DV testcase (for reset/init/timing) or Formal FPV check (for SVA invariants/deadlocks)
10. `regress` — Multi-test/multi-seed DV regression (single shared-VCOMP submission)
11. `coverage` — Coverage collection/merge
12. `none` — Keep edits local only; defer EDA execution
```

## Rules When Presenting the Menu
- Fill in concrete `<bench>`, `<dv_testcase>`, and `<seed>` values from the project adapter / Change Plan when known.
- Never start items 5–11 without explicit engineer selection in the current task.
- Always state clearly in the final summary which checks were **Executed** vs **Not Run / Deferred**.

# Verification Evidence Record Template

```markdown
### Delivery Evidence Summary
- **Scope**: `<target/module/test>` | **Git SHA**: `<short_sha>` | **Worktree**: `<clean|dirty>`
- **Simulator / Toolchain**: `VCS` (`env/stools.yaml`) | **VCOMP**: `<bench>__VCS_VCOMP`

| Check | Status | Tool / Command | Target / Selector | Seed | Run ID / Artifact Path |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `check_dv_diff` | PASS / SKIPPED / NOT RUN | `skills/dv-dev/scripts/check_dv_diff.py` | `<in-house sv diff>` | - | - |
| `buildifier` | PASS / SKIPPED / NOT RUN | `bazel run //:buildifier_fix` | `<files>` | - | - |
| `soc_flist` | PASS / SKIPPED / NOT RUN | `soc-build-bazel.soc_flist` | `<module>` | - | `<log>` |
| `rtl_lint` *(RTL-only)* | PASS / SKIPPED / NOT RUN | `soc-build-bazel.rtl_lint` *(alias: `soc_lint`)* | `<module>` | - | `<log>` |
| `soc_comp` | PASS / SKIPPED / NOT RUN | `soc-build-bazel.soc_comp` | `<bench>` | - | `<cmp.log>` |
| `soc_sim` | PASS / FAIL / SUSPECT_PASS / NOT RUN | `soc-build-bazel.soc_sim` + `parse_vcs_log.py --strict` | `<bench>:<test>` | `<seed>` | `<stdout.log>` |
| `wave_check` | PASS / SKIPPED / NOT RUN | `xverif` / `wave-inspector` | `<test>` | `<seed>` | `<waves.fsdb>` |

### Open Risks & Deferred Checks
- <Explicitly list every skipped, blocked, or not-run check; never treat compile-only as simulation validation.>
```

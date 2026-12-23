# Verification Evidence Record Template

```markdown
### Delivery Evidence Summary
- **Scope**: `<target/module/test>` | **Git SHA**: `<short_sha>` | **Worktree**: `<clean|dirty>`
- **Simulator / Toolchain**: `VCS` (`env/stools.yaml`) | **VCOMP**: `<bench>__VCS_VCOMP`

| Check | Status | Tool / Command | Target / Selector | Seed | Run ID / Artifact Path |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `buildifier` | PASS / SKIPPED / NOT RUN | `bazel run //:buildifier_fix` | `<files>` | - | - |
| `soc_flist` | PASS / SKIPPED / NOT RUN | `soc-build-bazel.soc_flist` | `<module>` | - | `<log>` |
| `soc_lint` | PASS / SKIPPED / NOT RUN | `soc-build-bazel.soc_lint` | `<module>` | - | `<log>` |
| `soc_comp` | PASS / SKIPPED / NOT RUN | `soc-build-bazel.soc_comp` | `<bench>` | - | `<cmp.log>` |
| `soc_sim` | PASS / FAIL / NOT RUN | `soc-build-bazel.soc_sim` | `<bench>:<test>` | `<seed>` | `<stdout.log>` |
| `wave_check` | PASS / SKIPPED / NOT RUN | `xverif` / `wave-inspector` | `<test>` | `<seed>` | `<waves.fsdb>` |

### Open Risks & Deferred Checks
- <Explicitly list every skipped, blocked, or not-run check; never treat compile-only as simulation validation.>
```

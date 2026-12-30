# Regression Triage Report Template

```markdown
### Regression Overview
- **Root / Run ID**: `<regression_dir>` | **Git SHA**: `<short_sha>` | **Source**: `<root | results.json>`
- **Totals**: `<total>` runs — `<passed>` PASS (`<pass_rate_pct>%`), `<suspect_passed>` SUSPECT_PASS, `<failed>` FAIL, `<running>` RUNNING, `<incomplete>` INCOMPLETE
- **Unique Failure Buckets**: `<K>` | **Flaky Multi-Seed Tests**: `<F>`
- **Delta vs Baseline** *(if `--baseline` provided)*: pass rate `<delta>%`, `<new>` new buckets, `<resolved>` resolved, `<persistent>` persistent

### Suspect Fake Passes (`SUSPECT_PASS` — Never Counted as PASS)
| Run | DV Testcase (`seed`) | Fake-Pass Flags | Next Action |
| :--- | :--- | :--- | :--- |
| `<run_name>` | `<selector> (seed=<S>)` | `<zero_time_finish / zero_checked / ...>` | `wave-inspector` / `dv-triage-debug` |

*(State "None" if `suspect_passed == 0`.)*

### Failure Clusters (Ordered by Count / Stage)
| Bucket | Count | Stage | Status (`New` / `Known` / `Infra`) | Representative Repro (FSDB preferred) | Normalized First-Error Signature |
| :--- | :---: | :--- | :--- | :--- | :--- |
| B1 | `<N>` | `<stage>` | `<New/Known/Infra>` | `<run_dir>` (`seed=<S>`, log=`<KB>`, fsdb=`<MB or N/A>`) | `<signature>` |

### Flaky / Seed-Dependent DV Testcases
- `<test>`: `<P>` PASS / `<F>` FAIL / `<S>` SUSPECT_PASS (failing seeds: `<...>`) — confirm same-seed repro first.

### Bucket Deep-Dive & Recommended Next Actions
- **B1 (`<count>` failures)**:
  - **First Causal Error**: `<file>:<line> @ <time>` — `<message>`
  - **Recommended Specialists**: `<dv-triage-debug / xverif / ...>`
  - **Known Issue / xwiki Match**: `<Jira/xwiki link or "None found">`
  - **Smallest Next Step**: `<e.g., run dv-triage-debug on fsdb_representative <run_dir>>`

### Running / Incomplete Runs
- <List runs with active `.run.lock`, missing finish markers, or missing primary logs.>
```

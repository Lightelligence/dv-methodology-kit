# Regression Triage Report Template

```markdown
### Regression Overview
- **Root / Run ID**: `<regression_dir>` | **Git SHA**: `<short_sha>` | **Command**: `<cmd or simmer results.json>`
- **Totals**: `<total>` runs — `<passed>` PASS, `<failed>` FAIL, `<incomplete>` INCOMPLETE/RUNNING
- **Unique Failure Buckets**: `<K>`

### Failure Clusters (Ordered by Count / Severity)
| Bucket | Count | Stage | Status (`New` / `Known` / `Infra`) | Representative Repro (Fastest/Lightest) | Normalized First-Error Signature |
| :--- | :---: | :--- | :--- | :--- | :--- |
| B1 | `<N>` | `<stage>` | `<New/Known/Infra>` | `<run_dir>` (`seed=<S>`, log=`<KB>`, fsdb=`<MB>`) | `<signature>` |

### Bucket Deep-Dive & Recommended Next Actions
- **B1 (`<count>` failures)**:
  - **First Causal Error**: `<file>:<line> @ <time>` — `<message>`
  - **Known Issue / xwiki Match**: `<Jira/xwiki link or "None found">`
  - **Smallest Next Step**: `<e.g., run dv-triage-debug on representative case <run_dir> or fix infra/queue issue>`

### Unresolved / Incomplete Runs
- <List runs with active `.run.lock`, missing finish markers, or truncated logs.>
```

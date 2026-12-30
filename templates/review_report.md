# Code Review Report Template (`dv-review`)

```markdown
### Review Scope & Mounted Checklists
- **Diff Target**: `<branch/commit/working tree>` (`<N>` files, `+<add>/-<del>`)
- **Active Checklists**: `<uvm | sva | scoreboard | dpi | rtl | lowrisc-dv-style (in-house only)>`
- **Recommended Specialists**: `<none | dv-perf-review | ral-csr-selfcheck | dv-spec-to-testplan | wave-inspector | gls>`
- **Static Pre-Flight (`check_dv_diff.py`)**: `<PASS (0 errors, N warnings) | FAIL (X errors) | Skipped vendor files: K>`
- **Boundary Audit**: Vendor/VIP=`<OK|VIOLATION>` | Generated=`<OK|VIOLATION>` | Waivers/Checkers=`<OK|FLAGGED>` | Perf Governance=`<OK|FLAGGED>`

### VP Traceability & Checker Effectiveness
- **Claimed VP / Bug ID(s)**: `<VP-xxx / JIRA-xxx, or "Not provided">`
- **New Checker Proof**: `<negative DV testcase / fault-injection / SVA cover hit, or "Missing — positive-only">`

### Findings (Ordered by Severity: P0 Blocker -> P1 Major -> P2 Minor -> P3 Nit)
| Severity | Location | Category | Issue & Evidence | Minimal Fix Direction |
| :--- | :--- | :--- | :--- | :--- |
| **P0/P1/P2/P3** | `<file>:<line>` | `<UVM/SVA/SCB/DPI/RTL/Build/Boundary>` | <Concrete defect observed in diff> | <Smallest safe fix> |

*(If no defects found, state "No correctness defects observed in reviewed diff" explicitly.)*

### Verification & Evidence Gaps (Distinct from Code Findings)
- **Observed Evidence**: `<exact checks/logs seen, or "None provided">`
- **Smallest Follow-Up Checks Recommended**:
  - [ ] `<e.g., check_dv_diff / buildifier / flist / comp / sim-single / checker-kill>`
```

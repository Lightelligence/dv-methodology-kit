# Code Review Report Template (`dv-review`)

```markdown
### Review Scope & Mounted Checklists
- **Diff Target**: `<branch/commit/working tree>` (`<N>` files, `+<add>/-<del>`)
- **Active Checklists**: `<uvm | sva | scoreboard | dpi | rtl | bazel | boundary>`
- **Boundary Audit**: Vendor/VIP=`<OK|VIOLATION>` | Generated=`<OK|VIOLATION>` | `third_party/claude_kit`=`<OK|VIOLATION>` | Waivers/Checkers=`<OK|FLAGGED>`

### Findings (Ordered by Severity: P0 Blocker -> P1 Major -> P2 Minor -> P3 Nit)
| Severity | Location | Category | Issue & Evidence | Minimal Fix Direction |
| :--- | :--- | :--- | :--- | :--- |
| **P0/P1/P2/P3** | `<file>:<line>` | `<UVM/SVA/SCB/DPI/RTL/Build>` | <Concrete defect observed in diff> | <Smallest safe fix> |

*(If no defects found, state "No correctness defects observed in reviewed diff" explicitly.)*

### Verification & Evidence Gaps (Distinct from Code Findings)
- **Observed Evidence**: `<exact checks/logs seen, or "None provided">`
- **Smallest Follow-Up Checks Recommended**:
  - [ ] `<e.g., buildifier_fix / soc_flist / soc_comp / soc_sim>`
```

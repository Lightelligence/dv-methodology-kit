# Bug & Root-Cause Report Template

```markdown
### Triage Summary
- **Class**: <RTL Bug | TB / Checker / Stimulus Bug | Spec Ambiguity | Env / Build / Infra Issue | Unconfirmed>
- **Repro Identity**: `selector=<bench:test>` | `seq=<sequence>` | `seed=<N>` | `sim=VCS` | `sha=<short_sha>` | `run_id=<id>`
- **Artifacts**: log=`<path>`, fsdb=`<path or N/A>`, rerun=`<path or N/A>`

### Confirmed Facts (Directly Observed)
1. [Log L<n> @ T=<t>] `<first_causal_error>`
2. [Code `<file>:<line>`] `<offending logic or check>`
3. [Wave @ T=<t_div>] `<signal>=<val>` (first divergence; or `N/A — log conclusive`)

### Hypotheses / Open Questions
- <Only unverified theories explicitly labeled as hypotheses; write "None" when proven.>

### Minimal Fix & Proposed Next Check
- **Proposed Change**: `<file>:<line>` — <minimal scoped fix>
- **Checker Integrity**: Confirmed no assertion/scoreboard/waiver weakening.
- **Proposed Check (Awaiting Selection)**:
  - [ ] `soc_comp` (`<bench>`)
  - [ ] `soc_sim` (`<bench>:<test>`, `seed=<N>`)
```

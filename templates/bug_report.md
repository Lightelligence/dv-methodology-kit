# Bug & Root-Cause Report Template

```markdown
### Triage Summary
- **Class**: <RTL Bug | TB / Checker / Stimulus Bug | Spec Ambiguity | Env / Build / Infra Issue | Fake Pass / Unverified | Unconfirmed>
- **Repro Identity**: `selector=<bench:dv_testcase>` | `seq=<sequence>` | `seed=<N>` | `sim=VCS` | `sha=<short_sha>` | `run_id=<id>`
- **Artifacts**: log=`<path>`, fsdb=`<path or N/A>`, daidir=`<path or N/A>`, rerun=`<path or N/A>`
- **Anti-Fake-Pass Status**: `verdict=<FAIL|SUSPECT_PASS|PASS>` | `fake_pass_flags=<none | list>`

### Confirmed Facts (Directly Observed)
1. [Log L<n> @ T=<t>] `<first_causal_error>`
2. [Code `<file>:<line>`] `<offending logic or check>`
3. [Wave @ T=<t_div>] `<signal>=<val>` (first divergence; or `N/A — log conclusive`)

### Hypotheses / Open Questions
- <Only list unverified theories explicitly labeled as hypotheses; write "None" when proven.>

### Minimal Fix & Proposed Next Check
- **Proposed Change**: `<file>:<line>` — <minimal scoped fix>
- **Checker Integrity**: Confirmed no assertion/scoreboard/waiver weakening.
- **Proposed Check (Awaiting Selection)**:
  - [ ] Compile check (`<bench>`)
  - [ ] Single-case VCS DV sim (`<bench>:<dv_testcase>`, `seed=<N>`) + `parse_vcs_log.py --strict`
```

# Root-Cause Classification & Evidence Contract

## 1. Five-Way Classification Criteria

| Class | Required Proof |
| :--- | :--- |
| **RTL Bug** | Inputs at module boundary satisfy spec/protocol up to $T_{\text{div}}$, yet RTL produces wrong output/state/handshake at $T_{\text{div}}$ (backed by RTL `file:line` + waveform values). |
| **TB / Checker / Stimulus Bug** | DUT matches spec, but stimulus violates protocol/constraints, or monitor/scoreboard/SVA has wrong sampling edge, clone/aliasing bug, reset gating bug, or stale expectation. |
| **Spec Ambiguity / Mismatch** | RTL and TB implement two mutually incompatible interpretations and the spec is silent or contradictory; cite exact spec section/table alongside both implementations. |
| **Env / Build / Infra Issue** | License/queue error, stale/corrupted VCOMP, missing project EDA env, wrong filelist/define/plusarg, or LSF OOM/timeout kill. |
| **Fake Pass / Unverified** | Log reported exit 0 / PASS banner, yet `parse_vcs_log.py` flagged `SUSPECT_PASS` (0ns finish, 0 checked transactions, disabled/demoted assertions, missing UVM activity, or GLS timing violations) or waveform shows target behavior never occurred. |

## 2. Standard Debug & Evidence Report Format

```markdown
### Triage Summary
- **Verdict / Class**: <RTL Bug | TB Bug | Spec Ambiguity | Env Issue | Fake Pass / Unverified | Unconfirmed>
- **Repro Identity**: `bench:test` | `seed=<N>` | `sim=VCS` | `sha=<short_sha>` | `run_id=<id>`
- **Artifacts**: log=`<path>`, fsdb=`<path or N/A>`, daidir=`<path or N/A>`
- **Anti-Fake-Pass Check**: `fake_pass_flags=<none | list>`

### Confirmed Facts (Directly Observed)
1. [Log L<n> @ T=<t>] `<first_error_summary>`
2. [Code `<file>:<line>`] `<relevant logic>`
3. [Wave @ T=<t_div>] `<sig>=<val>` (first divergence)

### Hypotheses / Open Questions
- <Only list unverified theories explicitly labeled as hypotheses; write "None" if root cause is proven.>

### Minimal Fix & Proposed Next Check
- **Proposed Change**: `<file>:<line>` — <concise description>
- **Checker Integrity**: Confirmed no assertion/scoreboard/waiver weakening.
- **Selected / Proposed Check**:
  - [ ] Compile check (`comp`)
  - [ ] Single-case VCS DV sim (`<bench>:<dv_testcase>`, `seed=<N>`) + `parse_vcs_log.py --strict` — awaiting explicit approval
```

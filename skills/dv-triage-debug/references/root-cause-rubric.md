# Root-Cause Classification & Evidence Contract

## 1. Four-Way Classification Criteria

| Class | Required Proof |
| :--- | :--- |
| **RTL Bug** | Inputs at module boundary satisfy spec/protocol up to $T_{\text{div}}$, yet RTL produces wrong output/state/handshake at $T_{\text{div}}$ (backed by RTL file:line + waveform values). |
| **TB / Checker / Stimulus Bug** | DUT matches spec, but stimulus violates protocol/constraints, or monitor/scoreboard/SVA has wrong sampling edge, clone/aliasing bug, reset gating bug, or stale expectation. |
| **Spec Ambiguity / Mismatch** | RTL and TB implement two mutually incompatible interpretations and the spec is silent or contradictory; cite exact spec section/table alongside both implementations. |
| **Env / Build / Infra Issue** | License/queue error (`syn` vs default queue), stale/corrupted VCOMP, missing `env/digital_env.sh`, wrong filelist/define/plusarg, or LSF OOM/timeout kill. |

## 2. Standard Debug & Evidence Report Format

```markdown
### Triage Summary
- **Verdict / Class**: <RTL Bug | TB Bug | Spec Ambiguity | Env Issue | Unconfirmed>
- **Repro Identity**: `bench:test` | `seed=<N>` | `sim=VCS` | `sha=<short_sha>` | `run_id=<id>`
- **Artifacts**: log=`<path>`, fsdb=`<path or N/A>`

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
  - [ ] `soc_comp` (compile check)
  - [ ] `soc_sim` / `run_dv_single.sh sim` (`<bench>:<test>`, `seed=<N>`) — awaiting explicit approval
```

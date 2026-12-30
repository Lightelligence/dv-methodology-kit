# Coverage Closure & Anti-Fake-Coverage Rubric (`dv-coverage-closure`)

Use this rubric alongside `summarize_coverage.py` and `xverif` (`xcov`) before
approving coverage closure or adding any `.el` exclusion.

## 1. Eight "Fake Coverage" Anti-Patterns to Reject

| # | Anti-Pattern | How It Inflates Coverage Falsely | Concrete Audit Check |
| :--- | :--- | :--- | :--- |
| 1 | **Waiver Inflation (Exclusion Laundering)** | Line/Branch/FSM jumps from 72% to 96% purely via broad `.el` exclusions rather than real stimulus. | Compare raw vs waived reports with `summarize_coverage.py --unwaived-report-dir`; audit every metric where waiver inflation is high. |
| 2 | **Unjustified / Blank `.el` Exclusions** | `.el` blocks have missing `ANNOTATION` or placeholder text (`TBD`, `waive`, `ok`) with no RTL proof or owner. | Run `summarize_coverage.py --el-dir ... --strict` and reject any `unjustified_exclusions`. |
| 3 | **Silent Assertion Exclusions** | Excluding SVA assertions (`Assert ...`) inside `.el` hides dead or broken protocol checkers. | Treat every `assertion_exclusions` hit as a P0 review item requiring explicit architect/DV Lead proof. |
| 4 | **Vacuous / Unattempted Assertions** | Assertion score reads 100% because failures == 0, while `Without Attempts > 0` or companion `cover property` is uncovered. | Audit `fake_coverage_flags` for `unattempted_assertions` and `uncovered_cover_properties`. |
| 5 | **Unsampled (`--`) or `0%` Covergroups** | Covergroups are declared in TB but never instantiated or `sample()` is never invoked, so URG prints `--` and skips them from the weighted average. | Inspect `groups.unscored_names` and `groups.zero_score_names` from `summarize_coverage.py`. |
| 6 | **Stimulus-Only Functional Coverage** | Covergroups sample sequence randomization knobs instead of observed DUT/interface/monitor behavior. | Trace `sample()` triggers to DUT/monitor observation points, not sequence item request fields. |
| 7 | **Stale `CHECKSUM` Silent Drop / VC Formal Syntax** | RTL edits shift `CHECKSUM` so URG silently ignores stale `.el` blocks, or pasting VC Formal `ANNOTATION: "VC_COV_UNR"` breaks URG parsing. | Check `vc_formal_syntax_risks`, `manifest_missing_files`, `unlisted_el_files`, and verify post-merge applied exclusions in `xcov`. |
| 8 | **Reset-Only Toggle Illusion** | High toggle score comes only from reset assert/deassert flipping bits `0->1->0` without real datapath traffic exercising bit combinations. | Cross-check toggle closure against functional coverpoints and real datapath activity. |

## 2. Five-Way Coverage Hole Classification Contract

| Category | Required Evidence | Allowed Action |
| :--- | :--- | :--- |
| **Stimulus Gap** | Reachable in RTL; no existing DV testcase/sequence exercises the mode or corner. | Add targeted directed or constrained-random DV testcase/sequence (`dv-dev`). |
| **Constraint Conflict** | Existing constraints or test overrides block the bin/value/cross (`file:line` cited). | Relax constraint minimally or create a dedicated constraint profile (`dv-dev`). |
| **TB Sampling Gap** | Waveform/log proves DUT entered the state, but covergroup `sample()` or `iff` guard missed it. | Fix TB sampling trigger/coverpoint (`dv-dev`); never fake hits. |
| **Unreachable (Structural/Design)** | Tied-off input, parameter constant, dead defensive branch, or formal UNR proof with exact RTL `file:line`. | Candidate for `.el` exclusion ONLY with detailed `ANNOTATION` (RTL `file:line` + rationale + owner) and explicit engineer approval. |
| **RTL Bug** | Spec requires the state/branch/transition to be reachable, yet RTL blocks it erroneously. | File bug / fix RTL — **never** waive an RTL bug with `.el`. |

## 3. `.el` Exclusion Governance Rules
- One concern/subsystem per `.el` file (never dump unrelated waivers into a catch-all file).
- Every exclusion block must include URG `CHECKSUM:` + `INSTANCE:`/`MODULE:` header and a concrete `ANNOTATION: "<owner>: <RTL file:line & structural reason>"`.
- Never paste VC Formal `VC_COV_UNR` blocks directly into URG exclusion files.
- Editing any `*.el` file requires explicit engineer confirmation (guarded by `pretool_guard.py`).

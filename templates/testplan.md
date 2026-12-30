# Verification Testplan: <Block / Feature / Requirement ID>

> Standard Layer 4 template for `dv-spec-to-testplan`. Keep every Verification Point (VP) atomic, tied to a concrete DV verification method (`Sim` / `Emu` / `GLS` / `Formal`), and traceable to a DV testcase (or formal property), checker/SVA, and coverpoint. Run `skills/dv-spec-to-testplan/scripts/audit_testplan.py --strict` after editing.

## 1. Metadata & Spec Baseline
- **Feature / Subsystem**: `<block or subsystem name>`
- **Spec Source(s)**: `<document path / Confluence / Jira / version / section>`
- **RTL / RDL Baseline**: `<git SHA or tag>`
- **Testplan Revision / Approver**: `<v1.0 / DV Lead / review link>`
- **Related Wiki / Protocol Cards**: `<$XWIKI_DIR/... , protocols/...>`
- **Owner / Date**: `<engineer> / <YYYY-MM-DD>`

## 2. Scope, Out-of-Scope & Block-to-Top Ownership
- **In Scope**: `<functional paths, boundary/error handling, reset/recovery, clock/low-power, concurrency/perf, CSR/security>`
- **Explicitly Out of Scope (with rationale)**: `<items deferred or handled elsewhere; note Lint/CDC belong to RTL jobs>`

| Boundary / Assumption | Owned By (`Block` / `Subsystem` / `Top` / `FW`) | Verified By (Testplan / Bench Ref) | Notes |
| :--- | :--- | :--- | :--- |
| `<e.g. top-level strap tie-off or upstream credit init>` | `<Subsystem / Top>` | `<target testplan or VP ID>` | `<handoff contract>` |

## 3. Spec Ambiguities & Open Questions
> Log every underspecified, contradictory, or unverified requirement BEFORE writing TB code or DV testcases. Every `Open` ambiguity must have an assigned owner; resolve or obtain explicit sign-off on all `Blocking` items.

| Amb ID | Spec Ref | Issue / Contradiction | Impact | Severity | Status | Resolution / Owner |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| AMB-001 | `<Sec X.Y>` | `<conflicting reset default or missing error behavior>` | `<checker/RTL ambiguity>` | `Blocking` / `Non-Blocking` | `Open` / `Resolved` | `<owner or resolution link>` |

## 4. Verification Point (VP) Matrix
> Rules:
> - Every `VP ID` must be unique (e.g., `VP-BLK-001`) and must never be silently deleted after baseline freeze.
> - `Spec Ref`: exact spec section, requirement ID, or RDL register path (never `TBD`).
> - `Method`: `Sim` | `Emu` | `GLS` | `Formal` (DV verification methods only; Lint/CDC belong to RTL jobs).
> - `Category`: `Positive` | `Boundary` | `Negative` | `Reset/Recovery` | `Clock/LowPower` | `Concurrency/Perf` | `CSR/Register` | `Security/Isolation` | `Debug/Telemetry`
> - `Test Target / Seq`: concrete DV testcase target and UVM sequence (for `Sim`/`Emu`/`GLS`), or formal harness/property target (for `Formal`). Never use RTL unit tests.
> - `Checker / SVA`: exact scoreboard check, SVA property, or self-checking routine. Never use manual/visual waveform inspection for `P0` VPs.
> - `Coverpoint`: exact `covergroup::coverpoint` or `cover property` (or `N/A (<justification>)` for directed-only sanity).
> - `Status`: `Planned` | `Implemented` | `Verified` | `Waived (<approver>: <reason>)`
> - For quantitative `Concurrency/Perf` targets, include the linked `PERF-xxx` requirement ID from `dv-perf-plan`.

| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| VP-BLK-001 | `<Sec 3.1>` | P0 | Sim | Positive | `<concise atomic checkable behavior>` | `<dv_testcase> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-002 | `<Sec 3.2>` | P0 | Sim | Boundary | `<min/max burst, MTU, alignment, FIFO full/empty>` | `<dv_testcase> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-003 | `<Sec 3.3>` | P1 | Sim | Negative | `<error injection, illegal CSR, timeout containment>` | `<dv_testcase> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-004 | `<Sec 3.4>` | P1 | GLS | Reset/Recovery | `<soft/domain reset mid-traffic + post-reset recovery>` | `<gls_dv_testcase>` | `<reset_scb/sva>` | `<cg::cp_reset>` | Planned |
| VP-BLK-005 | `<Sec 3.5>` | P1 | Formal | Concurrency/Perf | `<deadlock-free arbitration invariant>` | `<fpv_arb_target>` | `<a_no_deadlock>` | `<c_arb_grant>` | Planned |

## 5. Coverage & Sign-off Criteria
- **Functional Coverage Goals**: `<covergroups and target %>`
- **Code Coverage Scope**: `<coverage config / subsystem hierarchy>`
- **Checker / SVA Closure**: `<zero failures; all P0 assertions attempted and covered>`
- **Performance Sign-off Link**: `<PERF-xxx / dv-perf-plan baseline if applicable>`
- **Evidence Link**: `<regression summary / VDB / URG report path once executed>`

# Verification Testplan: <Block / Feature / Requirement ID>

> Standard Layer 4 template for `dv-spec-to-testplan`. Keep every Verification Point (VP) atomic and traceable to a concrete test target/sequence, checker/SVA, and coverpoint. Run `skills/dv-spec-to-testplan/scripts/audit_testplan.py` after editing.

## 1. Metadata & Spec Baseline
- **Feature / Subsystem**: `<block or top-level feature>`
- **Spec Source(s)**: `<document path / Confluence page / version / section>`
- **RTL / RDL Baseline**: `<git SHA or branch>`
- **Related Wiki / Protocol Cards**: `<$XWIKI_DIR/... , protocols/...>`
- **Owner / Date**: `<engineer> / <YYYY-MM-DD>`

## 2. Scope & Out-of-Scope
- **In Scope**: `<functional paths, error handling, reset/recovery, performance/concurrency>`
- **Explicitly Out of Scope (with rationale)**: `<items deferred or covered by another bench/block>`

## 3. Spec Ambiguities & Open Questions
> Log every underspecified, contradictory, or unverified requirement BEFORE writing TB code. Resolve or get explicit sign-off on `Blocking` items.

| Amb ID | Spec Ref | Issue / Contradiction | Impact | Severity | Status | Resolution / Owner |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| AMB-001 | `<Sec X.Y>` | `<conflicting reset default or missing error behavior>` | `<checker/RTL ambiguity>` | `Blocking` / `Non-Blocking` | `Open` / `Resolved` | `<owner or link>` |

## 4. Verification Point (VP) Matrix
> Rules:
> - Every VP ID must be unique (e.g., `VP-PCIE-001`).
> - `Category`: `Positive` | `Boundary` | `Negative` | `Reset/Recovery` | `Concurrency/Perf` | `CSR/Register` | `Security/Isolation`
> - `Test Target / Seq`: exact Bazel/test target name (e.g., from `iod_top_tests.bzl`) and sequence class; do not leave `TBD` for `P0` VPs once implementation starts.
> - `Checker / SVA`: exact scoreboard check, SVA property name, or self-checking assertion.
> - `Coverpoint`: exact covergroup/coverpoint or cover property name (or `N/A (directed-only)` with justification).
> - `Status`: `Planned` | `Implemented` | `Verified` | `Waived`

| VP ID | Spec Ref | Priority | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| VP-BLK-001 | `<Sec 3.1>` | P0 | Positive | `<concise atomic checkable behavior>` | `<test_name> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-002 | `<Sec 3.2>` | P0 | Boundary | `<min/max burst, MTU, alignment, FIFO full/empty>` | `<test_name> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-003 | `<Sec 3.3>` | P1 | Negative | `<error injection, illegal CSR, timeout containment>` | `<test_name> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |
| VP-BLK-004 | `<Sec 3.4>` | P1 | Reset/Recovery | `<soft/domain reset mid-traffic + post-reset recovery>` | `<test_name> (<seq_class>)` | `<scb/sva name>` | `<cg::cp_name>` | Planned |

## 5. Coverage & Sign-off Criteria
- **Functional Coverage Goals**: `<covergroups and target %>`
- **Code Coverage Scope**: `<coverage_top.cfg / subsystem hierarchy>`
- **Checker / SVA Closure**: `<zero failures; all P0 assertions attempted and covered>`
- **Evidence Link**: `<regression summary / VDB / URG report path once executed>`

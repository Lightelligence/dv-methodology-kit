---
name: dv-spec-to-testplan
description: >-
  Structured ASIC DV specification-to-testplan workflow. Use when decomposing a
  design/architecture spec, RDL/register spec, or requirement change into atomic
  Verification Points (VPs), scanning specs for ambiguities and contradictions,
  mapping VPs across Sim/Emu/GLS/Formal DV methods to concrete DV testcases,
  UVM sequences, SVA/scoreboards, and coverpoints, or auditing a Markdown
  testplan against a frozen baseline and project test registries.
---

# Spec-to-Testplan Workflow (`dv-spec-to-testplan`)

Turn requirements and specifications into an auditable, ambiguity-checked DV Verification Plan before writing TB code or DV testcases. Do **not** edit RTL/TB code or launch simulations during testplanning unless explicitly requested afterward (hand off implementation to [dv-dev](../dv-dev/SKILL.md)).

Use the [spec audit checklist](references/spec-audit-checklist.md) and [testplan template](../../templates/testplan.md) alongside project rules.

## Step 1: Gather Spec Baseline & Project Context
1. Identify the authoritative spec inputs (architecture/design spec, Confluence/Jira requirement, `.rdl`, or RTL integration header) and record the exact version/SHA.
2. Check project adapter configuration (e.g., `adapters/<project>/profile.json` if present) for the project's test registry paths (such as Bazel `.bzl` files or UVM test directories), sequence roots, and bench naming conventions.
3. Check `$XWIKI_DIR` (if configured, e.g., `docs/xwiki/de/` and `docs/xwiki/dv/`) for existing subsystem contracts, known spec discrepancies, and existing test/coverage architecture.
4. Load only the matching Layer 4 protocol quirk card(s) under [protocols/](../../protocols/README.md) (`pcie.md`, `ethernet.md`, `ucie.md`, `axi_noc.md`) — never bulk-load unrelated cards.
5. Inspect existing DV testcase registrations and UVM sequences/covergroups so new VPs reuse existing benches and DV testcases where appropriate instead of duplicating infrastructure.

## Step 2: Run the 10-Lens Spec Ambiguity & Gap Scan First
Before listing VPs, walk all 10 lenses in [spec-audit-checklist.md](references/spec-audit-checklist.md) (contradictions, reset/power-up, boundary/capacity, error/timeout, clock/CDC/low-power, ordering/concurrency/flow-control, CSR semantics, security/isolation, debug/telemetry, and block↔subsystem↔top ownership boundaries).

Log every finding in Section 3 (`Spec Ambiguities & Open Questions`) with `Severity` (`Blocking` vs `Non-Blocking`), `Status` (`Open` vs `Resolved`), and an explicit `Owner`. **Never silently guess expected behavior for a `Blocking` ambiguity.**

## Step 3: Decompose into Atomic Verification Points (VPs)
Start from [templates/testplan.md](../../templates/testplan.md). Break each requirement into atomic, independently checkable VPs:
- Cover all applicable categories from the 9-category matrix (`Positive`, `Boundary`, `Negative`, `Reset/Recovery`, `Clock/LowPower`, `Concurrency/Perf`, `CSR/Register`, `Security/Isolation`, `Debug/Telemetry`). Never deliver a happy-path-only plan.
- Assign each VP a DV execution `Method`:
  - **`Sim`**: Dynamic RTL DV testcase (UVM / directed / constrained-random; never RTL unit tests).
  - **`Emu`**: Emulation / FPGA DV testcase for long-window traffic, boot, refresh, or recovery tails.
  - **`GLS`**: Gate-level simulation DV testcase for post-synthesis/post-P&R reset, X-prop, and timing-sensitive init.
  - **`Formal`**: Formal property verification (deadlock, fairness, protocol invariants, exhaustive corner proofs).
  - *(Lint and CDC checks belong to RTL jobs, not the DV VP matrix.)*
- Explicitly fill the **Block ↔ Subsystem ↔ Top Ownership** table so cross-level assumptions are never dropped.
- For quantitative `Concurrency/Perf` budgets (latency, throughput, P99, bandwidth, recovery time), link the VP to a `PERF-xxx` requirement in [dv-perf-plan](../dv-perf-plan/SKILL.md). Testcase registration alone never proves measured performance.
- For `CSR/Register` VPs, coordinate with [ral-csr-selfcheck](../ral-csr-selfcheck/SKILL.md).

## Step 4: Enforce 3-Way Mapping & Anti-Fake-Traceability Rules
Every VP row must specify:
1. **`Spec Ref`**: exact spec section, requirement ID, or RDL register path (never `TBD`).
2. **`Test Target / Seq`**: concrete DV testcase target and sequence class (or formal target for `Formal`), marked `Planned` if not yet implemented.
3. **`Checker / SVA`**: concrete scoreboard comparison, SVA property, or self-checking routine. **Never use manual/visual waveform inspection for `P0` VPs.**
4. **`Coverpoint`**: exact `covergroup::coverpoint` or `cover property` (or `N/A (<justification>)` for directed-only sanity).
5. **`Status`**: `Planned` | `Implemented` | `Verified` | `Waived (<approver>: <reason>)` — never silently waive a VP without named approver and rationale.

Reject all 8 "Paper Testplan" anti-patterns listed in [spec-audit-checklist.md](references/spec-audit-checklist.md).

## Step 5: Run the Deterministic Traceability Auditor
Always run [audit_testplan.py](scripts/audit_testplan.py) on the generated or updated Markdown testplan (pass `--strict` for review/CI gates, and `--baseline <prev_testplan.md>` whenever updating a frozen testplan):

```bash
python3 skills/dv-spec-to-testplan/scripts/audit_testplan.py \
  --plan <path/to/testplan.md> \
  --tests-bzl <project_tests.bzl> \
  --strict
```

Non-Bazel projects can cross-check DV testcases via `--sv-dir <uvm_tests_dir>` or `--tests-list <tests.txt>`.

Inspect the compact JSON output and resolve or surface every finding:
- `duplicate_vp_ids`, `missing_vp_id_rows`, `unmapped_spec_refs`
- `blocking_open_ambiguities`, `duplicate_amb_ids`, `unowned_open_ambiguities`
- `unmapped_tests`, `unmapped_checkers`, `unmapped_coverpoints`, `p0_gaps`, `p0_weak_checkers`
- `unjustified_waivers`, `unlinked_perf_vps`, `missing_recommended_categories`
- `unregistered_tests` (for `Sim`/`Emu`/`GLS` VPs; `Formal` targets are exempted from Bazel sim registry false positives)
- `baseline_diff` (when `--baseline` is passed: catches silently deleted VPs, downgraded priorities, weakened checkers, and newly waived P0 VPs)

## Step 6: Handoff
Present:
1. Summary counts from `audit_testplan.py` (total VPs by priority/method/category/status, open blocking ambiguities, any baseline diff regressions).
2. Top `Blocking` spec ambiguities requiring designer/architect resolution (with owners).
3. Proposed DV implementation order (prioritizing `P0` positive + checker VPs first), handing off TB/SVA/DV testcase implementation to **[dv-dev](../dv-dev/SKILL.md)** once the engineer approves the plan.

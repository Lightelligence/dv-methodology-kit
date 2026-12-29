---
name: dv-spec-to-testplan
description: >-
  Structured ASIC DV specification-to-testplan workflow. Use when decomposing a
  design/architecture spec, RDL/register spec, or requirement change into atomic
  Verification Points (VPs), scanning specs for ambiguities and contradictions,
  mapping VPs to concrete Bazel tests, UVM sequences, SVA/scoreboards, and
  coverpoints, or auditing an existing Markdown testplan for traceability gaps.
---

# Spec-to-Testplan Workflow (`dv-spec-to-testplan`)

Turn requirements and specifications into an auditable, ambiguity-checked Verification Plan before writing TB code. Do **not** edit RTL/TB code or launch simulations during testplanning unless explicitly requested afterward (hand off implementation to `dv-dev`).

## Step 1: Gather Spec Baseline & Project Context
1. Identify the authoritative spec inputs (design doc, Confluence/Jira requirement, `.rdl`, or RTL integration header) and record the exact version/SHA.
2. Check `$XWIKI_DIR` (if set, e.g., `docs/xwiki/de/` and `docs/xwiki/dv/`) for existing subsystem contracts, known spec discrepancies, and existing test/coverage architecture.
3. Load only the matching Layer 4 protocol quirk card(s) under `${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/protocols/` (`pcie.md`, `ethernet.md`, `ucie.md`, `axi_noc.md`) — never bulk-load unrelated cards.
4. Check existing test registrations (e.g., `hw/dv/project_benches/sys/tb/tests/iod_top_tests.bzl` and existing `sys_env_pkg` sequences/covergroups) so new VPs reuse existing test targets where appropriate instead of duplicating benches.

## Step 2: Run Spec Ambiguity & Gap Scan First
Before listing tests, explicitly scan the spec for defects that cause RTL-vs-TB divergence later:
- **Contradictions**: conflicting default values, register reset values, mode strap polarities, or signal names across sections (e.g., `eth_c2c_axi_sel` §5.1 vs §7.4, `ucie_freq_state` vs `ucie_state`).
- **Missing Boundary/Error Semantics**: unspecified behavior on illegal CSR writes, burst length > MTU, timeout, backpressure/full FIFO, mid-transaction reset, or ID collision.
- **Unstated Clock/Reset/Ordering Assumptions**: CDC sync latency, posted vs non-posted write ordering (`AWCACHE=4'b0001`), minimum reset hold cycles, or shared arbiter contention.

Log every finding in Section 3 (`Spec Ambiguities & Open Questions`) of the testplan with `Severity` (`Blocking` vs `Non-Blocking`) and `Status` (`Open` vs `Resolved`). **Never silently guess expected behavior for a `Blocking` ambiguity.**

## Step 3: Decompose into Atomic Verification Points (VPs)
Start from the Layer 4 template:
- `${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/templates/testplan.md`

Break each requirement into atomic, independently checkable VPs covering all relevant categories:
- **Positive**: nominal datapaths, mode matrices, valid configuration sweeps.
- **Boundary**: min/max payload/MTU, burst-length limits (e.g., 32-beat / 1 KiB cap), address window edges, FIFO empty/full/wrap, counter overflow.
- **Negative**: error injection, malformed transactions, illegal CSR access, timeout containment, ECC/FEC fault isolation.
- **Reset / Recovery**: POR, domain/soft reset mid-traffic, post-reset clean recovery without stale state or hung credits.
- **Concurrency / Perf**: multi-route overlap, shared arbiter contention, backpressure stress, QoS/throughput targets. For quantitative targets, link the VP to a requirement in [dv-perf-plan](../dv-perf-plan/SKILL.md). Test registration alone does not establish measured performance.
- **CSR / Register**: reset value, RW/RO/W1C/RW1S semantics, alias/reserved-bit handling (coordinate with `ral-csr-selfcheck` when applicable).

## Step 4: Enforce 3-Way Mapping per VP
Every VP row in the matrix must map to:
1. **Test Target / Sequence**: exact Bazel test name (e.g., `sys_iod_*` in `iod_top_tests.bzl`) and sequence class, or an explicit new test name marked `Planned`.
2. **Checker / SVA**: exact scoreboard comparison, SVA property, or self-checking routine that proves pass/fail (never "manual waveform inspection only" for `P0` VPs).
3. **Coverpoint**: exact `covergroup::coverpoint` or `cover property` that proves the scenario actually occurred (or `N/A (<justification>)` for purely directed sanity checks).

## Step 5: Run the Deterministic Traceability Auditor
Always run the stdlib Python auditor on the generated or updated Markdown testplan:

```bash
python3 "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/dv-spec-to-testplan/scripts/audit_testplan.py" \
  --plan <path/to/testplan.md> \
  --tests-bzl hw/dv/project_benches/sys/tb/tests/iod_top_tests.bzl
```

Inspect the compact JSON output and fix or explicitly report:
- `duplicate_vp_ids` (must be empty)
- `blocking_open_ambiguities` (must be surfaced to the engineer before TB coding)
- `unmapped_tests`, `unmapped_checkers`, `unmapped_coverpoints`
- `unregistered_tests` (VP references marked `Implemented`/`Verified` whose test name is not present in `--tests-bzl`)

## Step 6: Handoff
Present:
1. Summary counts from `audit_testplan.py` (total VPs by priority/category/status, open blocking ambiguities).
2. Top spec ambiguities requiring designer/architect clarification.
3. Proposed implementation order (prioritizing `P0` positive + checker VPs first), handing off TB/SVA implementation to **`dv-dev`** once the engineer approves the plan.

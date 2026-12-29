---
name: dv-perf-closure
description: Audit completed performance runs against mandatory slots and generate requirement-level closure reports. Use for regression gaps and milestone readiness.
---

# dv-perf-closure

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Use the approved plan, release manifest, qualification and immutable regression snapshot. Record the input revisions and collector identity. Never edit results, discard failed retries or change acceptance criteria.
2. Run a trusted copy of [gate.py](scripts/gate.py) as shown in the input guide. Omit `--allow-demo` for project data. Pass `--include-metrics` when publishing a baseline snapshot, `--baseline <prev_report_or_evidence_dir> --drift-pct <pct>` (optionally `--fail-on-drift`) to detect relative margin erosion, `--waivers <waivers.json> --milestone <M>` to audit structured waiver expiry without inflating `PASS`, and `--tiers <tiers.json> --tier <name>` for scoped `pr`/`nightly` CI checks (never substitute a non-milestone tier for full milestone closure). Check exit status, mode and global errors before interpreting counts.
3. Where raw transaction sample artifacts (JSONL/CSV) are collected, run [verify_samples.py](scripts/verify_samples.py) with `--evidence <run.json>` to independently confirm P50/P95/P99/P99.9/Max, steady-state convergence, zero censored samples, per-flow fairness and hop-by-hop reconciliation. For multi-platform programs, run [check_correlation.py](scripts/check_correlation.py) (with `--release` and `--evidence`) to verify RTL↔Emulation↔Arch-Model error bounds, and use [select_tier.py](scripts/select_tier.py) for CI change-impact slot dispatch.
4. Report verified passes over all mandatory slots, baseline drift regressions, and open slots per requirement. For each gap give scenario, owner, run IDs, observed reason (plus offending hop if `hop_latencies` is available) and next action. Distinguish missing execution, stale evidence, invalid measurement and genuine DUT failure.
5. Look up pending independent reviews, open blockers and formal risk decisions separately. Keep waived items out of verified passes. Even a passing evidence gate leaves release approval with the release authority.

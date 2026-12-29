# Using the performance evidence gate

Keep the reusable plugin mounted once. Place project inputs and collected results in
the consuming project's storage. The [pilot](../../examples/perf/pilot) illustrates
the file formats with synthetic measurements. The templates intentionally start
incomplete. Review the [policy](../../rules/performance.md) before setting budgets.

| Stage | Skill | Project deliverable |
| --- | --- | --- |
| Plan | [dv-perf-plan](../../skills/dv-perf-plan/SKILL.md) | Audit, requirement IDs linked to existing VPs, execution slots and measurement contracts |
| Implement | [dv-perf-implement](../../skills/dv-perf-implement/SKILL.md) | Monitor, checker, qualification evidence and regression adapter |
| Review | [dv-perf-review](../../skills/dv-perf-review/SKILL.md) | Independent observations and open issues |
| Close | [dv-perf-closure](../../skills/dv-perf-closure/SKILL.md) | Per-requirement gaps and a decision on evidence completeness |

## Prepare inputs

1. Fill [plan.json](plan.json) using the [example rows](../../examples/perf/pilot/plan.json).
   Map mandatory audit entries to requirements and each requirement to at least one
   slot. A slot fixes one requirement, scenario, configuration, platform and integer
   seed. Allocate random seeds before freezing the plan. Multiple required repeats
   need separate slots. Preserve the originating VP or spec reference in source.
2. Complete [measurement.md](measurement.md). Each slot references a relative path
   and SHA-256 digest in measurement_contract. Use validity criteria for observed
   input load, sample count and correlation. Use acceptance criteria for DUT behavior,
   integrity and target performance. Comparisons use matching units and inclusive
   min, max or exact eq. All criteria must hold. Define percentile and window semantics
   in the contract and check them independently.
3. Record the exact SHA-256 of the approved plan in [release.json](release.json),
   [qualification.json](qualification.json) and every execution record. Use lowercase
   hexadecimal over the exact file bytes, including line endings. Freeze the RTL, TB,
   spec, plan, config and VIP revisions. Review each qualification artifact relative
   to the qualification file. All eight [base checks](../../examples/perf/pilot/qualification.json)
   and any added checks must pass.
4. Have the regression adapter produce one [record](evidence.json) per run with its
   unique run ID, observed identity, revisions, status, exit code, measurements and
   hashes of nonempty raw artifacts. Keep the records directly under the evidence
   directory. Store raw JSON files in a subdirectory. Artifact paths are relative to
   the evidence directory and must stay within it.
5. At collection time a trusted service freezes [index.json](index.json) in that
   directory. Map every run JSON filename to its SHA-256 as in the [pilot index](../../examples/perf/pilot/evidence/index.json).
   Preserve this snapshot read-only. Do not regenerate the index during evaluation.
   An empty index with no runs produces NOT_RUN. A missing index blocks the check.

## Evaluate

Run from the kit root with Python 3.9+ and the standard library. Set PERF to the
project's input directory. Write optional reports to a new path outside evidence.

~~~sh
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan "$PERF/plan.json" --release "$PERF/release.json" \
  --qualification "$PERF/qualification.json" --evidence "$PERF/evidence"
~~~

To save a metrics-bearing snapshot for future drift tracking or compare against a
previous baseline report (or previous `evidence/` directory):

~~~sh
# Save baseline snapshot with per-slot observed_metrics and optional hop_latencies
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan "$PERF/plan.json" --release "$PERF/release.json" \
  --qualification "$PERF/qualification.json" --evidence "$PERF/evidence" \
  --include-metrics --out "$PERF/reports/baseline_report.json"

# Evaluate current run with relative baseline drift detection (alert > 5%; add --fail-on-drift for strict CI)
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan "$PERF/plan.json" --release "$PERF/release.json" \
  --qualification "$PERF/qualification.json" --evidence "$PERF/evidence" \
  --include-metrics --baseline "$PERF/reports/baseline_report.json" --drift-pct 5.0
~~~

To independently recompute percentiles, steady-state split-window convergence,
censored/in-flight sample counts, per-flow Jain's Fairness Index, and hop-by-hop
reconciliation from raw transaction samples (JSONL or CSV):

~~~sh
python3 skills/dv-perf-closure/scripts/verify_samples.py \
  "$PERF/evidence/raw/run1_samples.jsonl" \
  --evidence "$PERF/evidence/run1.json" \
  --max-drift-pct 10.0 --min-fairness 0.95
~~~

### Standard optional metrics & hop breakdown conventions
- Fairness / starvation: `jains_fairness` (`ratio`), `max_inter_grant_ns` (`ns`)
- Recovery / low-power: `recovery_time_us` (`us`), `wakeup_latency_ns` (`ns`)
- Hop breakdown: optional `hop_latencies` object on `evidence.json` (e.g. `{"ucie_rx": {"mean_ns": 32.0, "p99_ns": 38.0}, ...}`) validated by `gate.py` and surfaced with `--include-metrics`.

### Chip-wide rollout: Cross-platform correlation, Waivers & CI Tiering

```sh
# 1. Verify RTL <-> Emulation / Arch Perf Model correlation against trusted evidence & release RTL
python3 skills/dv-perf-closure/scripts/check_correlation.py \
  --correlation "$PERF/correlation.json" \
  --release "$PERF/release.json" \
  --evidence "$PERF/evidence"

# 2. Audit structured waivers with automatic date & milestone expiry (never inflates PASS)
python3 skills/dv-perf-closure/scripts/gate.py \
  --plan "$PERF/plan.json" --release "$PERF/release.json" \
  --qualification "$PERF/qualification.json" --evidence "$PERF/evidence" \
  --waivers "$PERF/waivers.json" --milestone "M3_RTL_FREEZE"

# 3. Select CI slots by tier + git change-impact, and run scoped tier evaluation
python3 skills/dv-perf-closure/scripts/select_tier.py \
  --plan "$PERF/plan.json" --tiers "$PERF/tiers.json" \
  --tier pr --git-diff-base origin/main --repo /path/to/chip_repo

python3 skills/dv-perf-closure/scripts/gate.py \
  --plan "$PERF/plan.json" --release "$PERF/release.json" \
  --qualification "$PERF/qualification.json" --evidence "$PERF/evidence" \
  --tiers "$PERF/tiers.json" --tier pr
```

| Result | Interpretation |
| --- | --- |
| NOT_RUN | No record for a required slot |
| STALE | Only other revisions or plan digests available |
| INVALID | Duplicate current results, identity mismatch, incomplete run, missing artifact or metric, wrong unit or insufficient stimulus |
| FAIL | Valid measurement misses a DUT criterion |
| PASS | Current evidence satisfies the recorded criteria |

Exit 0 requires every slot to pass. Exit 1 means blocked. Check errors before
interpreting counts. A global input error can prevent any slot assessment.
The gate always returns release_authorized=false. Keep [issues.csv](issues.csv),
pending reviews, risk dispositions and release approval separate.

## Limits

Digests detect changes relative to trusted snapshots. Anyone able to rewrite the
snapshots and inputs together can replace both. The gate cannot authenticate
reviewers, prove the collector included every attempt, recompute P99 from raw
samples or verify that a claimed scenario occurred. Project permissions,
qualified adapters and independent checks remain essential. No simulator,
scheduler, project CI or release workflow is installed by this module.

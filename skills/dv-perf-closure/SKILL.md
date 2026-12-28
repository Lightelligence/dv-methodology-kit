---
name: dv-perf-closure
description: Audit completed performance runs against mandatory slots and generate requirement-level closure reports. Use for regression gaps and milestone readiness.
---

# dv-perf-closure

Use the [policy](../../rules/performance.md) and [input guide](../../templates/perf/README.md) with the project rules.

1. Use the approved plan, release manifest, qualification and immutable regression snapshot. Record the input revisions and collector identity. Never edit results, discard failed retries or change acceptance criteria.
2. Run a trusted copy of [gate.py](scripts/gate.py) as shown in the input guide. Omit --allow-demo for project data. Check exit status, mode and global errors before interpreting counts. If input validation fails, report the blocker and leave completion unknown.
3. Report verified passes over all mandatory slots and open slots per requirement. For each gap give scenario, owner, run IDs, observed reason and next action. Distinguish missing execution, stale evidence, invalid measurement and genuine DUT failure.
4. Look up pending independent reviews, open blockers and formal risk decisions separately. Keep waived items out of verified passes. Even a passing evidence gate leaves release approval with the release authority.

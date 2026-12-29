#!/usr/bin/env python3
"""Deterministic CI tier & change-impact slot selector (Python 3.9+ stdlib only).

Maps a requested CI tier (`pr` / `nightly` / `milestone`) plus optional changed
file paths (or a git diff against a base ref) onto the exact mandatory slots in
`plan.json`. Enforces that `milestone` (or any `require_full_closure: true`
tier) covers 100% of mandatory slots.
"""

from __future__ import annotations

import argparse
from fnmatch import fnmatch
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any


def _parse(data: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        d: dict[str, Any] = {}
        for k, v in pairs:
            if k in d:
                raise ValueError(f"duplicate JSON key: {k}")
            d[k] = v
        return d

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def _norm_path(p: str) -> str:
    return p.replace("\\", "/").lstrip("./")


def _matches_pattern(path: str, pattern: str) -> bool:
    norm = _norm_path(path)
    pat = _norm_path(pattern)
    if fnmatch(norm, pat):
        return True
    # Support `prefix/**` matching files at any depth under prefix/
    if pat.endswith("/**"):
        prefix = pat[:-3].rstrip("/")
        return norm == prefix or norm.startswith(prefix + "/")
    return False


def resolve_tier_slots(
    plan_path: Path,
    tiers_path: Path,
    tier_name: str,
    *,
    changed_files: list[str] | None = None,
) -> dict[str, Any]:
    plan_bytes = plan_path.read_bytes()
    plan_hash = hashlib.sha256(plan_bytes).hexdigest()
    plan = _parse(plan_bytes)
    tiers_cfg = _parse(tiers_path.read_bytes())

    if tiers_cfg.get("plan_sha256") and tiers_cfg["plan_sha256"] != plan_hash:
        raise ValueError("tiers plan_sha256 mismatch with plan.json")

    plan_slots = {s["id"]: s for s in plan.get("slots", [])}
    if not plan_slots:
        raise ValueError("plan.json contains no slots")

    tiers = tiers_cfg.get("tiers")
    if not isinstance(tiers, dict) or tier_name not in tiers:
        raise ValueError(f"unknown tier {tier_name!r}; available: {sorted(tiers or {})}")

    t = tiers[tier_name]
    if not isinstance(t, dict):
        raise ValueError(f"invalid tier definition: {tier_name}")

    all_ids = list(plan_slots.keys())
    selected_reasons: dict[str, list[str]] = {}

    if t.get("all_slots"):
        base_ids = list(all_ids)
    else:
        raw_slots = t.get("slots")
        if not isinstance(raw_slots, list) or not raw_slots:
            raise ValueError(f"tier {tier_name!r} must specify non-empty `slots` or `all_slots: true`")
        for sid in raw_slots:
            if sid not in plan_slots:
                raise ValueError(f"tier {tier_name!r} references unknown slot {sid!r}")
        base_ids = list(dict.fromkeys(raw_slots))

    for sid in base_ids:
        selected_reasons.setdefault(sid, []).append(f"tier:{tier_name}")

    # Apply change-impact rules (additive; never removes base tier slots)
    impact_rules = tiers_cfg.get("change_impact_rules") or []
    if not isinstance(impact_rules, list):
        raise ValueError("change_impact_rules must be a list")
    matched_rules: list[dict[str, Any]] = []
    for idx, rule in enumerate(impact_rules):
        patterns = rule.get("paths") or []
        rule_slots = rule.get("slots") or []
        for sid in rule_slots:
            if sid not in plan_slots:
                raise ValueError(f"change_impact_rules[{idx}] references unknown slot {sid!r}")
        if not changed_files:
            continue
        hits = [
            f for f in changed_files if any(_matches_pattern(f, pat) for pat in patterns)
        ]
        if hits:
            reason = rule.get("reason") or f"change_impact_rule[{idx}]"
            matched_rules.append({"reason": reason, "matched_files": hits, "slots": rule_slots})
            for sid in rule_slots:
                selected_reasons.setdefault(sid, []).append(f"impact:{reason}")

    ordered_selected = [sid for sid in all_ids if sid in selected_reasons]
    skipped = [sid for sid in all_ids if sid not in selected_reasons]

    require_full = bool(t.get("require_full_closure")) or tier_name == "milestone"
    if require_full and skipped:
        raise ValueError(
            f"full-closure tier {tier_name!r} omits mandatory slots: {', '.join(skipped)}"
        )

    return {
        "tier": tier_name,
        "full_milestone_closure": require_full and not skipped,
        "budget_minutes": t.get("budget_minutes"),
        "total_mandatory_slots": len(all_ids),
        "selected_count": len(ordered_selected),
        "selected_slots": [
            {
                "slot_id": sid,
                "requirement_id": plan_slots[sid]["requirement_id"],
                "scenario": plan_slots[sid]["scenario"],
                "owner": plan_slots[sid]["owner"],
                "reasons": selected_reasons[sid],
            }
            for sid in ordered_selected
        ],
        "skipped_mandatory_slots": skipped,
        "matched_impact_rules": matched_rules,
    }


def _git_changed_files(repo: Path, base_ref: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(repo), "diff", "--name-only", f"{base_ref}...HEAD"],
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--tiers", required=True, type=Path)
    p.add_argument("--tier", required=True)
    p.add_argument("--changed-file", action="append", default=[], help="changed file path (repeatable)")
    p.add_argument("--git-diff-base", default=None, help="optional git base ref to derive changed files")
    p.add_argument("--repo", type=Path, default=Path("."), help="git repository path for --git-diff-base")
    p.add_argument("--slot-ids", action="store_true", help="print selected slot IDs one per line")
    a = p.parse_args(argv)

    changed = list(a.changed_file)
    if a.git_diff_base:
        changed.extend(_git_changed_files(a.repo, a.git_diff_base))

    res = resolve_tier_slots(a.plan, a.tiers, a.tier, changed_files=changed)
    if a.slot_ids:
        for row in res["selected_slots"]:
            print(row["slot_id"])
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"select_tier: {exc}", file=sys.stderr)
        sys.exit(1)

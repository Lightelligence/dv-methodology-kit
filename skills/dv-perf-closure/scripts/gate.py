#!/usr/bin/env python3
"""Fail-closed evidence gate. No simulator integration or release authorization."""

import argparse
import datetime
import hashlib
import json
import math
import re
import sys
from pathlib import Path

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WAIVER_SEVERITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
WAIVER_STATUSES = {"APPROVED", "REVOKED"}

QUAL = {
    "timestamp",
    "byte_count",
    "correlation",
    "statistics",
    "boundary",
    "negative",
    "invalid",
    "independent_crosscheck",
}
REVS = ("rtl", "tb", "spec", "plan", "config", "vip")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse(data):
    def unique(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("duplicate JSON key: " + k)
            d[k] = v
        return d

    def reject_constant(value):
        raise ValueError("invalid JSON number: " + value)

    return json.loads(
        data.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=reject_constant,
    )


def read(path):
    return parse(Path(path).read_bytes())


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def text(v):
    return isinstance(v, str) and bool(v.strip())


def index(rows):
    require(isinstance(rows, list), "expected list")
    d = {}
    for r in rows:
        k = r["id"]
        require(text(k) and k not in d, "missing/duplicate ID: " + str(k))
        d[k] = r
    return d


def approval(r):
    return all(text(r.get(k)) for k in ("reviewer", "review_record"))


def numeric(v):
    return type(v) in (int, float) and math.isfinite(v)


def artifact(base, a):
    try:
        if Path(a["path"]).is_absolute():
            return False
        p = (base / a["path"]).resolve()
        p.relative_to(base.resolve())
        return p.is_file() and p.stat().st_size > 0 and digest(p) == a["sha256"]
    except (ValueError, KeyError, TypeError, OSError):
        return False


def criteria(rows):
    require(isinstance(rows, list) and len(rows) > 0, "empty criteria")
    for c in rows:
        require(
            text(c["metric"])
            and text(c["unit"])
            and c["op"] in ("min", "max", "eq")
            and numeric(c["value"]),
            "invalid criterion",
        )


def compare(rows, metrics):
    bad = []
    missing = []
    for c in rows:
        k = c["metric"]
        m = metrics.get(k)
        if not isinstance(m, dict) or m.get("unit") != c["unit"] or not numeric(m.get("value")):
            missing.append(k)
            continue
        x = m["value"]
        y = c["value"]
        ok = {"min": x >= y, "max": x <= y, "eq": x == y}[c["op"]]
        if not ok:
            bad.append(f"{k}: {x} {c['unit']}, expected {c['op']} {y}")
    return missing, bad


def records(directory):
    # The trusted collector publishes this index separately from writable run outputs.
    require(directory.is_dir(), "missing evidence directory")
    manifest = read(directory / "index.json")
    files = sorted(
        p for p in directory.iterdir() if p.suffix.lower() == ".json" and p.name != "index.json"
    )
    require(
        isinstance(manifest, dict) and set(manifest) == {p.name for p in files},
        "evidence index does not match collected records",
    )
    for path in files:
        require(path.is_file() and not path.is_symlink(), "invalid record: " + path.name)
        data = path.read_bytes()
        require(
            hashlib.sha256(data).hexdigest() == manifest[path.name],
            "evidence digest mismatch: " + path.name,
        )
        yield path, parse(data)


def validate_plan(plan, plan_path):
    req = index(plan["requirements"])
    audit = index(plan["audit"])
    slots = index(plan["slots"])
    require(req and audit and slots, "empty mandatory inventory")
    mapped = set()
    for a in audit.values():
        require(
            approval(a) and text(a.get("domain")) and text(a.get("dimension")),
            "unreviewed audit: " + a["id"],
        )
        if a["disposition"] == "MANDATORY":
            ids = a["requirement_ids"]
            require(
                isinstance(ids, list) and ids and all(x in req for x in ids),
                "unmapped audit: " + a["id"],
            )
            mapped.update(ids)
        else:
            require(
                a["disposition"] == "N/A"
                and text(a.get("reason"))
                and not a.get("requirement_ids"),
                "unresolved/invalid audit: " + a["id"],
            )
    require(mapped == set(req), "requirement missing audit mapping")
    for r in req.values():
        require(
            approval(r) and all(text(r.get(k)) for k in ("source", "statement", "owner")),
            "incomplete requirement: " + r["id"],
        )
    slotkeys = set()
    covered = set()
    for s in slots.values():
        require(s["requirement_id"] in req and approval(s), "unmapped/unreviewed slot: " + s["id"])
        covered.add(s["requirement_id"])
        require(
            all(text(s.get(k)) for k in ("scenario", "configuration", "platform", "owner"))
            and type(s.get("seed")) is int,
            "incomplete slot: " + s["id"],
        )
        require(
            artifact(plan_path.parent, s["measurement_contract"]),
            "missing or modified measurement contract: " + s["id"],
        )
        key = tuple(
            s[k] for k in ("requirement_id", "scenario", "configuration", "platform", "seed")
        )
        require(key not in slotkeys, "duplicate slot identity")
        slotkeys.add(key)
        criteria(s["validity"])
        criteria(s["acceptance"])
    require(covered == set(req), "requirement missing execution slot")
    return slots


def load_runs(evidence_dir, mode, slots):
    evs = {k: [] for k in slots}
    run_ids = set()
    for p, e in records(evidence_dir):
        require(e.get("mode") == mode, "mixed evidence mode: " + p.name)
        k = e["slot_id"]
        require(k in slots, "unknown slot: " + str(k))
        rid = e["run_id"]
        require(text(rid) and rid not in run_ids, "duplicate/missing run ID")
        run_ids.add(rid)
        evs[k].append(e)
    return evs


def _validate_hop_latencies(hops):
    if not isinstance(hops, dict) or not hops:
        return False
    for k, v in hops.items():
        if not text(k) or not isinstance(v, dict):
            return False
        if "value" in v:
            if not text(v.get("unit")) or not numeric(v.get("value")):
                return False
        else:
            numeric_keys = [nk for nk in ("mean_ns", "p50_ns", "p95_ns", "p99_ns", "max_ns") if nk in v]
            if not numeric_keys or not all(numeric(v[nk]) for nk in numeric_keys):
                return False
    return True


def _load_baseline_metrics(baseline_path):
    bp = Path(baseline_path)
    by_slot = {}
    if bp.is_dir():
        for _, e in records(bp):
            sid = e.get("slot_id")
            if text(sid) and isinstance(e.get("metrics"), dict):
                by_slot[sid] = e["metrics"]
        return by_slot
    data = read(bp)
    require(isinstance(data, dict) and isinstance(data.get("results"), list), "invalid baseline report")
    for row in data["results"]:
        sid = row.get("slot_id")
        obs = row.get("observed_metrics")
        if text(sid) and isinstance(obs, dict):
            by_slot[sid] = obs
    return by_slot


def _compute_drift(slots, current_metrics, baseline_metrics, drift_pct):
    slot_reports = []
    regressed_count = 0
    for sid, s in slots.items():
        cur_m = current_metrics.get(sid)
        base_m = baseline_metrics.get(sid)
        if not cur_m or not base_m:
            continue
        deltas = []
        for c in s["acceptance"]:
            k = c["metric"]
            cm = cur_m.get(k)
            bm = base_m.get(k)
            if (
                not isinstance(cm, dict)
                or not isinstance(bm, dict)
                or cm.get("unit") != c["unit"]
                or bm.get("unit") != c["unit"]
                or not numeric(cm.get("value"))
                or not numeric(bm.get("value"))
            ):
                continue
            cv = float(cm["value"])
            bv = float(bm["value"])
            delta = cv - bv
            if bv != 0:
                pct = (delta / abs(bv)) * 100.0
            else:
                pct = 0.0 if cv == 0 else (100.0 if delta > 0 else -100.0)
            op = c["op"]
            if op == "max":
                # Higher is worse
                if pct > drift_pct:
                    direction = "REGRESSED"
                elif pct < -drift_pct:
                    direction = "IMPROVED"
                else:
                    direction = "STABLE"
            elif op == "min":
                # Lower is worse
                if pct < -drift_pct:
                    direction = "REGRESSED"
                elif pct > drift_pct:
                    direction = "IMPROVED"
                else:
                    direction = "STABLE"
            else:
                direction = "REGRESSED" if cv != bv else "STABLE"
            if direction == "REGRESSED":
                regressed_count += 1
            deltas.append(
                {
                    "metric": k,
                    "unit": c["unit"],
                    "op": op,
                    "baseline": bv,
                    "current": cv,
                    "delta": round(delta, 6),
                    "delta_pct": round(pct, 4),
                    "direction": direction,
                }
            )
        if deltas:
            slot_reports.append({"slot_id": sid, "scenario": s["scenario"], "metrics": deltas})
    return {
        "threshold_pct": drift_pct,
        "regressed_count": regressed_count,
        "slots": slot_reports,
    }


def assess_slot(s, candidates, rev, plan_hash, evidence_dir, include_metrics=False):
    status = "NOT_RUN"
    why = []
    observed_metrics = None
    hop_latencies = None
    current = [
        e for e in candidates if e.get("revisions") == rev and e.get("plan_sha256") == plan_hash
    ]
    if candidates and not current:
        status = "STALE"
        why = ["release revisions or plan digest differ"]
    elif not candidates:
        why = ["no execution record"]
    elif len(current) > 1:
        status = "INVALID"
        why = ["duplicate current records; resolve via reviewed retest process"]
    elif current:
        e = current[0]
        status = "INVALID"
        if type(e.get("seed")) is not int or any(
            e.get(f) != s[f] for f in ("scenario", "configuration", "platform", "seed")
        ):
            why = ["execution identity mismatch"]
        elif (
            e.get("execution_status") != "COMPLETED"
            or type(e.get("exit_code")) is not int
            or e["exit_code"] != 0
        ):
            why = ["execution incomplete or simulator exit nonzero"]
        elif (
            not isinstance(e.get("artifacts"), list)
            or not e["artifacts"]
            or not all(artifact(evidence_dir, a) for a in e["artifacts"])
        ):
            why = ["missing or hash-mismatched artifact"]
        elif not isinstance(e.get("metrics"), dict):
            why = ["missing metrics"]
        elif "hop_latencies" in e and not _validate_hop_latencies(e["hop_latencies"]):
            why = ["invalid hop_latencies structure"]
        else:
            observed_metrics = e["metrics"]
            if "hop_latencies" in e:
                hop_latencies = e["hop_latencies"]
            invalid_inputs, unmet_inputs = compare(s["validity"], e["metrics"])
            invalid_outputs, missed_targets = compare(s["acceptance"], e["metrics"])
            if invalid_inputs or unmet_inputs or invalid_outputs:
                why = [
                    "missing/invalid metric: " + v for v in invalid_inputs + invalid_outputs
                ] + unmet_inputs
            elif missed_targets:
                status = "FAIL"
                why = missed_targets
            else:
                status = "PASS"
    row = {
        "slot_id": s["id"],
        "requirement_id": s["requirement_id"],
        "scenario": s["scenario"],
        "owner": s["owner"],
        "run_ids": [e["run_id"] for e in candidates],
        "status": status,
        "reasons": why,
    }
    if include_metrics and observed_metrics is not None:
        row["observed_metrics"] = observed_metrics
    if include_metrics and hop_latencies is not None:
        row["hop_latencies"] = hop_latencies
    return row, observed_metrics


def _parse_iso_date(val):
    require(isinstance(val, str) and bool(DATE_RE.match(val)), "invalid ISO date: " + str(val))
    return datetime.date.fromisoformat(val)


def _select_tier_slot_ids(slots, tiers_path, tier_name, plan_hash):
    cfg = read(tiers_path)
    require(isinstance(cfg, dict), "invalid tiers config")
    if cfg.get("plan_sha256"):
        require(cfg["plan_sha256"] == plan_hash, "tiers plan digest mismatch")
    tiers = cfg.get("tiers")
    require(isinstance(tiers, dict) and tier_name in tiers, "unknown tier: " + str(tier_name))
    t = tiers[tier_name]
    require(isinstance(t, dict), "invalid tier definition: " + str(tier_name))
    all_ids = list(slots.keys())
    if t.get("all_slots"):
        selected = list(all_ids)
    else:
        raw = t.get("slots")
        require(isinstance(raw, list) and bool(raw), "empty tier slots: " + str(tier_name))
        for sid in raw:
            require(sid in slots, "tier references unknown slot: " + str(sid))
        selected = [sid for sid in all_ids if sid in set(raw)]
    skipped = [sid for sid in all_ids if sid not in set(selected)]
    require_full = bool(t.get("require_full_closure")) or tier_name == "milestone"
    require(not (require_full and skipped), "full-closure tier omits mandatory slots: " + ", ".join(skipped))
    return selected, {
        "name": tier_name,
        "full_milestone_closure": require_full and not skipped,
        "selected_slots": selected,
        "skipped_mandatory_slots": skipped,
    }


def _audit_waivers(waivers_path, mode, plan_hash, slots, results, milestone=None, as_of=None):
    data = read(waivers_path)
    require(isinstance(data, dict), "invalid waivers file")
    require(data.get("mode") == mode, "mixed waivers mode")
    require(data.get("plan_sha256") == plan_hash, "waivers plan digest mismatch")
    entries = data.get("waivers")
    require(isinstance(entries, list), "waivers must be a list")

    check_date = _parse_iso_date(as_of) if as_of else datetime.date.today()
    status_by_slot = {r["slot_id"]: r["status"] for r in results}
    seen_ids = set()
    active_by_slot = {}
    records_out = []
    expired = []
    revoked = []

    for w in entries:
        wid = w.get("id")
        require(text(wid) and wid not in seen_ids, "missing/duplicate waiver ID: " + str(wid))
        seen_ids.add(wid)
        sid = w.get("slot_id")
        require(text(sid) and sid in slots, "waiver references unknown slot: " + str(sid))
        require(
            w.get("requirement_id") == slots[sid]["requirement_id"],
            "waiver requirement mismatch: " + wid,
        )
        require(w.get("status") in WAIVER_STATUSES, "invalid waiver status: " + wid)
        require(w.get("risk_severity") in WAIVER_SEVERITIES, "invalid waiver risk_severity: " + wid)
        require(
            all(text(w.get(k)) for k in ("quantified_risk", "mitigation", "approver", "approval_record")),
            "incomplete waiver record: " + wid,
        )
        exp_date = _parse_iso_date(w.get("expires_date"))
        exp_ms = w.get("expires_milestone")
        require(text(exp_ms), "missing expires_milestone: " + wid)
        disallowed = w.get("disallowed_milestones") or []
        require(
            isinstance(disallowed, list) and all(text(m) for m in disallowed),
            "invalid disallowed_milestones: " + wid,
        )

        eff_status = "ACTIVE"
        eff_reasons = []
        if w["status"] == "REVOKED":
            eff_status = "REVOKED"
            eff_reasons.append("waiver revoked")
            revoked.append(wid)
        else:
            if check_date > exp_date:
                eff_status = "EXPIRED"
                eff_reasons.append(f"expired on {exp_date.isoformat()} (as_of={check_date.isoformat()})")
            if milestone and (milestone == exp_ms or milestone in disallowed):
                eff_status = "EXPIRED"
                eff_reasons.append(f"not valid at milestone {milestone!r}")
            if eff_status == "EXPIRED":
                expired.append(wid)
            else:
                require(sid not in active_by_slot, "multiple active waivers for slot: " + sid)
                active_by_slot[sid] = wid

        records_out.append(
            {
                "id": wid,
                "slot_id": sid,
                "requirement_id": w["requirement_id"],
                "risk_severity": w["risk_severity"],
                "effective_status": eff_status,
                "slot_evidence_status": status_by_slot.get(sid, "SKIPPED"),
                "expires_date": exp_date.isoformat(),
                "expires_milestone": exp_ms,
                "reasons": eff_reasons,
            }
        )

    open_slots = [r["slot_id"] for r in results if r["status"] != "PASS"]
    active_waived_slots = [sid for sid in open_slots if sid in active_by_slot]
    unwaived_open_slots = [sid for sid in open_slots if sid not in active_by_slot]
    return {
        "as_of": check_date.isoformat(),
        "milestone": milestone,
        "waivers_never_inflate_pass": True,
        "active_waived_slots": active_waived_slots,
        "unwaived_open_slots": unwaived_open_slots,
        "expired_waivers": expired,
        "revoked_waivers": revoked,
        "records": records_out,
    }


def evaluate(
    plan_path,
    release_path,
    qual_path,
    evidence_dir,
    allow_demo=False,
    *,
    baseline_path=None,
    drift_pct=5.0,
    fail_on_drift=False,
    include_metrics=False,
    waivers_path=None,
    milestone=None,
    as_of=None,
    tiers_path=None,
    tier_name=None,
):
    errors = []
    results = []
    mode = "UNKNOWN"
    baseline_drift = None
    waiver_audit = None
    tier_info = None
    try:
        plan_data = plan_path.read_bytes()
        plan, release, qual = parse(plan_data), read(release_path), read(qual_path)
        qual_dir = qual_path.parent
        plan_hash = hashlib.sha256(plan_data).hexdigest()
        require(
            all(x.get("mode") in ("DEMO", "PROJECT") for x in (plan, release, qual)),
            "missing/invalid mode",
        )
        require(all(x["mode"] == plan["mode"] for x in (release, qual)), "mixed modes")
        mode = plan["mode"]
        require(mode != "DEMO" or allow_demo, "demo inputs disallowed")
        require(mode != "PROJECT" or not allow_demo, "--allow-demo is for DEMO only")
        require(approval(plan) and approval(release) and approval(qual), "missing approval record")
        rev = release["revisions"]
        require(all(text(rev.get(k)) for k in REVS), "missing release revisions")
        require(
            plan["revision"] == rev["plan"] and plan["spec_revision"] == rev["spec"],
            "plan/release revision mismatch",
        )
        require(qual["tb_revision"] == rev["tb"], "stale qualification")
        require(release.get("plan_sha256") == plan_hash, "release plan digest mismatch")
        require(qual.get("plan_sha256") == plan_hash, "qualification plan digest mismatch")
        checks = index(qual["checks"])
        require(QUAL <= checks.keys(), "missing qualification checks")
        for k in sorted(checks):
            q = checks[k]
            require(
                q.get("status") == "PASS" and artifact(qual_dir, q["artifact"]), "unqualified: " + k
            )
        slots = validate_plan(plan, plan_path)
        if tiers_path is not None or tier_name is not None:
            require(tiers_path is not None and text(tier_name), "both --tiers and --tier are required")
            active_slot_ids, tier_info = _select_tier_slot_ids(slots, tiers_path, tier_name, plan_hash)
            active_slots = {sid: slots[sid] for sid in active_slot_ids}
        else:
            active_slots = slots
        evs = load_runs(evidence_dir, mode, slots)
        current_metrics = {}
        for k, s in active_slots.items():
            row, obs = assess_slot(
                s, evs[k], rev, plan_hash, evidence_dir, include_metrics=include_metrics
            )
            results.append(row)
            if obs is not None:
                current_metrics[k] = obs
        if baseline_path is not None:
            require(numeric(drift_pct) and drift_pct >= 0, "invalid drift_pct")
            base_metrics = _load_baseline_metrics(baseline_path)
            baseline_drift = _compute_drift(active_slots, current_metrics, base_metrics, float(drift_pct))
            if fail_on_drift and baseline_drift["regressed_count"] > 0:
                errors.append(
                    f"baseline drift regression detected: {baseline_drift['regressed_count']} metric(s) exceeded {drift_pct}%"
                )
        if waivers_path is not None:
            waiver_audit = _audit_waivers(
                waivers_path,
                mode,
                plan_hash,
                slots,
                results,
                milestone=milestone,
                as_of=as_of,
            )
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        OverflowError,
        RuntimeError,
    ) as exc:
        errors.append(str(exc))
    counts = {
        s: sum(r["status"] == s for r in results)
        for s in ("PASS", "FAIL", "INVALID", "STALE", "NOT_RUN")
    }
    ok = not errors and bool(results) and counts["PASS"] == len(results)
    by_requirement = {}
    for r in results:
        row = by_requirement.setdefault(
            r["requirement_id"], {"slots": 0, "passed": 0, "open_slots": []}
        )
        row["slots"] += 1
        if r["status"] == "PASS":
            row["passed"] += 1
        else:
            row["open_slots"].append(r["slot_id"])
    report = {
        "mode": mode,
        "requirements": by_requirement,
        "evidence_gate": "PASS" if ok else "BLOCKED",
        "release_authorized": False,
        "errors": errors,
        "counts": counts,
        "results": results,
    }
    if tier_info is not None:
        report["tier"] = tier_info
    if baseline_drift is not None:
        report["baseline_drift"] = baseline_drift
    if waiver_audit is not None:
        report["waiver_audit"] = waiver_audit
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--plan", required=True)
    p.add_argument("--release", required=True)
    p.add_argument("--qualification", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--allow-demo", action="store_true")
    p.add_argument("--include-metrics", action="store_true")
    p.add_argument("--baseline", help="previous gate report (--include-metrics) or evidence dir for drift comparison")
    p.add_argument("--drift-pct", type=float, default=5.0, help="relative regression alert threshold pct (default: 5.0)")
    p.add_argument("--fail-on-drift", action="store_true", help="block gate when baseline drift exceeds --drift-pct")
    p.add_argument("--waivers", help="optional structured waivers.json (audited separately; never inflates PASS)")
    p.add_argument("--milestone", help="current milestone label for waiver expiry checks (e.g. M3_RTL_FREEZE, TAPE_OUT)")
    p.add_argument("--as-of", help="ISO date YYYY-MM-DD for waiver expiry evaluation (defaults to today)")
    p.add_argument("--tiers", help="optional tiers.json for scoped CI tier evaluation")
    p.add_argument("--tier", help="tier name in --tiers (e.g. pr, nightly, milestone)")
    p.add_argument("--out")
    a = p.parse_args()
    report = evaluate(
        Path(a.plan),
        Path(a.release),
        Path(a.qualification),
        Path(a.evidence),
        a.allow_demo,
        baseline_path=Path(a.baseline) if a.baseline else None,
        drift_pct=a.drift_pct,
        fail_on_drift=a.fail_on_drift,
        include_metrics=a.include_metrics,
        waivers_path=Path(a.waivers) if a.waivers else None,
        milestone=a.milestone,
        as_of=a.as_of,
        tiers_path=Path(a.tiers) if a.tiers else None,
        tier_name=a.tier,
    )
    output = json.dumps(report, indent=2, ensure_ascii=False)
    print(output)
    if a.out:
        # Never clobber a reviewed input or earlier report.
        with Path(a.out).open("x", encoding="utf-8") as f:
            f.write(output + "\n")
    return 0 if report["evidence_gate"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

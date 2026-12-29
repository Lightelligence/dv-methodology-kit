#!/usr/bin/env python3
"""Fail-closed evidence gate. No simulator integration or release authorization."""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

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


def assess_slot(s, candidates, rev, plan_hash, evidence_dir):
    status = "NOT_RUN"
    why = []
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
        else:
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
    return {
        "slot_id": s["id"],
        "requirement_id": s["requirement_id"],
        "scenario": s["scenario"],
        "owner": s["owner"],
        "run_ids": [e["run_id"] for e in candidates],
        "status": status,
        "reasons": why,
    }


def evaluate(plan_path, release_path, qual_path, evidence_dir, allow_demo=False):
    errors = []
    results = []
    mode = "UNKNOWN"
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
        evs = load_runs(evidence_dir, mode, slots)
        for k, s in slots.items():
            results.append(assess_slot(s, evs[k], rev, plan_hash, evidence_dir))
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
    return {
        "mode": mode,
        "requirements": by_requirement,
        "evidence_gate": "PASS" if ok else "BLOCKED",
        "release_authorized": False,
        "errors": errors,
        "counts": counts,
        "results": results,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--plan", required=True)
    p.add_argument("--release", required=True)
    p.add_argument("--qualification", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--allow-demo", action="store_true")
    p.add_argument("--out")
    a = p.parse_args()
    report = evaluate(
        Path(a.plan), Path(a.release), Path(a.qualification), Path(a.evidence), a.allow_demo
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

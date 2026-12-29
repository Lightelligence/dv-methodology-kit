#!/usr/bin/env python3
"""Independent raw-sample performance verifier (Python 3.9+ stdlib only).

Recomputes latency tails (P50/P95/P99/P99.9/Max), checks warm-up steady-state
convergence, detects censored/dropped/in-flight transactions, computes per-flow
Jain's Fairness Index, reconciles hop-by-hop latency breakdowns, and optionally
cross-checks reported metrics in an evidence JSON file.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import statistics
import sys
from typing import Any


OK_STATUSES = {"ok", "pass", "passed", "completed", ""}


def _finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        x = float(val)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def percentile(sorted_vals: list[float], pct: float, method: str = "nearest-rank") -> float:
    if not sorted_vals:
        raise ValueError("cannot compute percentile of empty sample set")
    n = len(sorted_vals)
    if pct <= 0:
        return sorted_vals[0]
    if pct >= 100:
        return sorted_vals[-1]
    if method == "nearest-rank":
        idx = max(0, min(n - 1, math.ceil((pct / 100.0) * n) - 1))
        return sorted_vals[idx]
    if method == "linear":
        pos = (pct / 100.0) * (n - 1)
        lo = math.floor(pos)
        hi = math.ceil(pos)
        if lo == hi:
            return sorted_vals[lo]
        frac = pos - lo
        return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])
    raise ValueError(f"unsupported percentile method: {method!r}")


def jains_fairness(values: list[float]) -> float:
    if not values:
        return 1.0
    total = sum(values)
    sq_total = sum(v * v for v in values)
    if sq_total == 0:
        return 1.0
    return (total * total) / (len(values) * sq_total)


def load_samples(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        rows: list[dict[str, Any]] = []
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            obj = json.loads(stripped)
            if not isinstance(obj, dict):
                raise ValueError(f"line {lineno}: expected JSON object")
            rows.append(obj)
        return rows
    if suffix == ".csv":
        rows = []
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                item: dict[str, Any] = {}
                hops: dict[str, Any] = {}
                for k, v in row.items():
                    if k is None:
                        continue
                    key = k.strip()
                    if key.startswith("hop."):
                        if v is not None and str(v).strip() != "":
                            hops[key[4:]] = v
                    else:
                        item[key] = v
                if hops:
                    item["hops"] = hops
                rows.append(item)
        return rows
    raise ValueError(f"unsupported sample file format {suffix!r}; expected .jsonl, .ndjson, or .csv")


def summarize_latencies(values: list[float], method: str) -> dict[str, float | int]:
    sv = sorted(values)
    mean_v = statistics.fmean(sv)
    std_v = statistics.pstdev(sv) if len(sv) > 1 else 0.0
    return {
        "count": len(sv),
        "min": round(sv[0], 6),
        "mean": round(mean_v, 6),
        "stddev": round(std_v, 6),
        "p50": round(percentile(sv, 50.0, method), 6),
        "p95": round(percentile(sv, 95.0, method), 6),
        "p99": round(percentile(sv, 99.0, method), 6),
        "p99_9": round(percentile(sv, 99.9, method), 6),
        "max": round(sv[-1], 6),
    }


def analyze_samples(
    rows: list[dict[str, Any]],
    *,
    percentile_method: str = "nearest-rank",
    warmup_ns: float | None = None,
    warmup_count: int = 0,
    min_samples: int = 10,
    max_censored: int = 0,
    max_drift_pct: float = 10.0,
    min_fairness: float | None = None,
    hop_tolerance_ns: float = 1.0,
    evidence: dict[str, Any] | None = None,
    evidence_tolerance_pct: float = 1.0,
) -> dict[str, Any]:
    failures: list[str] = []
    censored_counts: dict[str, int] = {}
    corrupt_count = 0
    ok_records: list[dict[str, Any]] = []
    warmup_excluded = 0

    for idx, row in enumerate(rows):
        status = str(row.get("status", "ok") or "").strip().lower()
        start_ns = _finite_float(row.get("start_ns"))
        end_ns = _finite_float(row.get("end_ns"))
        if warmup_ns is not None and start_ns is not None and start_ns < warmup_ns:
            warmup_excluded += 1
            continue
        if status not in OK_STATUSES:
            censored_counts[status] = censored_counts.get(status, 0) + 1
            continue

        lat = _finite_float(row.get("latency_ns"))
        if lat is None and start_ns is not None and end_ns is not None:
            lat = end_ns - start_ns
        if lat is None or lat < 0:
            corrupt_count += 1
            continue

        rec: dict[str, Any] = {
            "order": start_ns if start_ns is not None else float(idx),
            "latency_ns": lat,
        }
        if row.get("flow_id") is not None and str(row.get("flow_id")).strip() != "":
            rec["flow_id"] = str(row["flow_id"]).strip()
        b = _finite_float(row.get("bytes"))
        if b is not None and b >= 0:
            rec["bytes"] = b
        raw_hops = row.get("hops")
        if isinstance(raw_hops, dict) and raw_hops:
            parsed_hops: dict[str, float] = {}
            hop_ok = True
            for hk, hv in raw_hops.items():
                hf = _finite_float(hv)
                if hf is None or hf < 0:
                    hop_ok = False
                    break
                parsed_hops[str(hk)] = hf
            if hop_ok:
                rec["hops"] = parsed_hops
            else:
                corrupt_count += 1
                continue
        ok_records.append(rec)

    ok_records.sort(key=lambda r: r["order"])
    if warmup_count > 0:
        dropped_warm = min(warmup_count, len(ok_records))
        warmup_excluded += dropped_warm
        ok_records = ok_records[dropped_warm:]

    censored_total = sum(censored_counts.values())
    if corrupt_count > 0:
        failures.append(f"corrupt/negative latency samples: {corrupt_count}")
    if censored_total > max_censored:
        failures.append(
            f"censored/non-ok samples exceed limit: {censored_total} > {max_censored} ({censored_counts})"
        )
    if len(ok_records) < min_samples:
        failures.append(f"insufficient post-warmup samples: {len(ok_records)} < {min_samples}")

    latencies = [r["latency_ns"] for r in ok_records]
    stats = summarize_latencies(latencies, percentile_method) if latencies else None

    # Steady-state convergence (first half vs second half mean drift)
    convergence: dict[str, Any] = {"checked": False}
    if len(latencies) >= 4:
        mid = len(latencies) // 2
        mean_h1 = statistics.fmean(latencies[:mid])
        mean_h2 = statistics.fmean(latencies[mid:])
        if mean_h1 > 0:
            drift_pct = abs(mean_h2 - mean_h1) / mean_h1 * 100.0
        else:
            drift_pct = 0.0 if mean_h2 == 0 else 100.0
        converged = drift_pct <= max_drift_pct
        convergence = {
            "checked": True,
            "half1_mean_ns": round(mean_h1, 6),
            "half2_mean_ns": round(mean_h2, 6),
            "drift_pct": round(drift_pct, 4),
            "max_drift_pct": max_drift_pct,
            "converged": converged,
        }
        if not converged:
            failures.append(
                f"non-stationary window: half-window mean drift {drift_pct:.2f}% > {max_drift_pct:.2f}%"
            )

    # Per-flow fairness & starvation check
    fairness_section: dict[str, Any] | None = None
    flow_buckets: dict[str, list[dict[str, Any]]] = {}
    for rec in ok_records:
        if "flow_id" in rec:
            flow_buckets.setdefault(rec["flow_id"], []).append(rec)
    if flow_buckets:
        use_bytes = all(any("bytes" in r for r in recs) for recs in flow_buckets.values())
        per_flow: dict[str, Any] = {}
        weights: list[float] = []
        for fid in sorted(flow_buckets):
            recs = flow_buckets[fid]
            fl = [r["latency_ns"] for r in recs]
            entry: dict[str, Any] = {
                "count": len(fl),
                "mean_ns": round(statistics.fmean(fl), 6),
                "p99_ns": round(percentile(sorted(fl), 99.0, percentile_method), 6),
                "max_ns": round(max(fl), 6),
            }
            if use_bytes:
                total_b = sum(r.get("bytes", 0.0) for r in recs)
                entry["bytes"] = round(total_b, 3)
                weights.append(total_b)
            else:
                weights.append(float(len(fl)))
            per_flow[fid] = entry
        jfi = round(jains_fairness(weights), 6)
        fairness_section = {
            "metric": "bytes" if use_bytes else "count",
            "flow_count": len(flow_buckets),
            "jains_fairness": jfi,
            "flows": per_flow,
        }
        if min_fairness is not None and jfi < min_fairness:
            failures.append(f"per-flow Jain's fairness {jfi:.4f} < {min_fairness:.4f}")

    # Hop-by-hop latency breakdown & reconciliation
    hops_section: dict[str, Any] | None = None
    hop_samples: dict[str, list[float]] = {}
    max_hop_diff = 0.0
    hop_record_count = 0
    for rec in ok_records:
        hops = rec.get("hops")
        if not hops:
            continue
        hop_record_count += 1
        hop_sum = sum(hops.values())
        diff = abs(rec["latency_ns"] - hop_sum)
        if diff > max_hop_diff:
            max_hop_diff = diff
        for hk, hv in hops.items():
            hop_samples.setdefault(hk, []).append(hv)
    if hop_samples:
        hops_summary = {}
        for hk in sorted(hop_samples):
            vals = sorted(hop_samples[hk])
            hops_summary[hk] = {
                "count": len(vals),
                "mean_ns": round(statistics.fmean(vals), 6),
                "p99_ns": round(percentile(vals, 99.0, percentile_method), 6),
                "max_ns": round(vals[-1], 6),
            }
        reconciled = max_hop_diff <= hop_tolerance_ns
        hops_section = {
            "records_with_hops": hop_record_count,
            "max_e2e_diff_ns": round(max_hop_diff, 6),
            "tolerance_ns": hop_tolerance_ns,
            "reconciled": reconciled,
            "hops": hops_summary,
        }
        if not reconciled:
            failures.append(
                f"hop-by-hop sum does not reconcile with e2e latency: max diff {max_hop_diff:.3f} ns > {hop_tolerance_ns:.3f} ns"
            )

    # Evidence cross-check
    evidence_check: dict[str, Any] | None = None
    if evidence is not None and stats is not None:
        metrics = evidence.get("metrics") or {}
        discrepancies: list[str] = []
        checked_metrics: list[str] = []

        if "samples" in metrics:
            checked_metrics.append("samples")
            rep_n = metrics["samples"].get("value")
            if rep_n != stats["count"]:
                discrepancies.append(f"samples mismatch: reported={rep_n}, recomputed={stats['count']}")

        latency_map = {
            "mean_latency": "mean",
            "p50_latency": "p50",
            "p95_latency": "p95",
            "p99_latency": "p99",
            "p99_9_latency": "p99_9",
            "max_latency": "max",
        }
        for ev_key, stat_key in latency_map.items():
            if ev_key in metrics:
                entry = metrics[ev_key]
                if entry.get("unit") != "ns":
                    discrepancies.append(f"{ev_key} unit mismatch: reported={entry.get('unit')!r}, expected='ns'")
                    continue
                rep_val = _finite_float(entry.get("value"))
                rec_val = float(stats[stat_key])
                checked_metrics.append(ev_key)
                if rep_val is None:
                    discrepancies.append(f"{ev_key} non-numeric reported value")
                else:
                    denom = max(abs(rec_val), 1e-9)
                    err_pct = abs(rep_val - rec_val) / denom * 100.0
                    if err_pct > evidence_tolerance_pct:
                        discrepancies.append(
                            f"{ev_key} mismatch: reported={rep_val} ns vs recomputed={rec_val} ns ({err_pct:.2f}% > {evidence_tolerance_pct:.2f}%)"
                        )

        if fairness_section and "jains_fairness" in metrics:
            checked_metrics.append("jains_fairness")
            rep_f = _finite_float(metrics["jains_fairness"].get("value"))
            rec_f = float(fairness_section["jains_fairness"])
            if rep_f is None or abs(rep_f - rec_f) * 100.0 > evidence_tolerance_pct:
                discrepancies.append(
                    f"jains_fairness mismatch: reported={rep_f} vs recomputed={rec_f}"
                )

        evidence_check = {
            "checked_metrics": checked_metrics,
            "tolerance_pct": evidence_tolerance_pct,
            "matched": not discrepancies,
            "discrepancies": discrepancies,
        }
        failures.extend(discrepancies)

    return {
        "ok": not failures,
        "percentile_method": percentile_method,
        "total_input_rows": len(rows),
        "warmup_excluded": warmup_excluded,
        "corrupt_count": corrupt_count,
        "censored_total": censored_total,
        "censored_counts": censored_counts,
        "latency_ns": stats,
        "convergence": convergence,
        "fairness": fairness_section,
        "hop_breakdown": hops_section,
        "evidence_crosscheck": evidence_check,
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("samples", type=Path, help="path to raw transaction samples (.jsonl/.ndjson/.csv)")
    p.add_argument("--percentile-method", choices=["nearest-rank", "linear"], default="nearest-rank")
    p.add_argument("--warmup-ns", type=float, default=None, help="exclude records with start_ns < warmup-ns")
    p.add_argument("--warmup-count", type=int, default=0, help="exclude first N ok samples after sorting")
    p.add_argument("--min-samples", type=int, default=10, help="minimum post-warmup ok samples required")
    p.add_argument("--max-censored", type=int, default=0, help="maximum allowed dropped/timeout/in_flight samples")
    p.add_argument("--max-drift-pct", type=float, default=10.0, help="max allowed half-window steady-state mean drift pct")
    p.add_argument("--min-fairness", type=float, default=None, help="minimum required Jain's Fairness Index across flows")
    p.add_argument("--hop-tolerance-ns", type=float, default=1.0, help="max allowed |e2e - sum(hops)| discrepancy in ns")
    p.add_argument("--evidence", type=Path, default=None, help="optional evidence JSON file to cross-check against")
    p.add_argument("--tolerance-pct", type=float, default=1.0, help="cross-check tolerance pct against evidence JSON")
    a = p.parse_args(argv)

    rows = load_samples(a.samples)
    ev = json.loads(a.evidence.read_text(encoding="utf-8")) if a.evidence else None
    report = analyze_samples(
        rows,
        percentile_method=a.percentile_method,
        warmup_ns=a.warmup_ns,
        warmup_count=a.warmup_count,
        min_samples=a.min_samples,
        max_censored=a.max_censored,
        max_drift_pct=a.max_drift_pct,
        min_fairness=a.min_fairness,
        hop_tolerance_ns=a.hop_tolerance_ns,
        evidence=ev,
        evidence_tolerance_pct=a.tolerance_pct,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

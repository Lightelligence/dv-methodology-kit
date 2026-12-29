#!/usr/bin/env python3
"""Fail-closed cross-platform correlation checker (RTL <-> Emulation <-> Arch Model).

Pure Python 3.9+ stdlib only. Verifies that architectural performance models or
emulation runs correlate within approved error bounds against trusted RTL (or
reference platform) measurements, and flags stale revisions or optimistic bias.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

ALLOWED_PLATFORMS = {"RTL", "EMULATION", "FPGA", "ARCH_MODEL", "SILICON"}


def _parse(data: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        d: dict[str, Any] = {}
        for k, v in pairs:
            if k in d:
                raise ValueError(f"duplicate JSON key: {k}")
            d[k] = v
        return d

    def reject_constant(val: str) -> None:
        raise ValueError(f"invalid JSON number: {val}")

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)


def _read(path: Path) -> Any:
    return _parse(path.read_bytes())


def _text(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _num(v: Any) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def _require(ok: bool, msg: str) -> None:
    if not ok:
        raise ValueError(msg)


def _approval(row: dict[str, Any]) -> bool:
    return _text(row.get("reviewer")) and _text(row.get("review_record"))


def _load_evidence_by_slot(evidence_dir: Path) -> dict[str, list[dict[str, Any]]]:
    _require(evidence_dir.is_dir(), "missing evidence directory")
    manifest = _read(evidence_dir / "index.json")
    files = sorted(
        p for p in evidence_dir.iterdir() if p.suffix.lower() == ".json" and p.name != "index.json"
    )
    _require(
        isinstance(manifest, dict) and set(manifest) == {p.name for p in files},
        "evidence index does not match collected records",
    )
    by_slot: dict[str, list[dict[str, Any]]] = {}
    for path in files:
        _require(path.is_file() and not path.is_symlink(), f"invalid record: {path.name}")
        raw = path.read_bytes()
        _require(
            hashlib.sha256(raw).hexdigest() == manifest[path.name],
            f"evidence digest mismatch: {path.name}",
        )
        rec = _parse(raw)
        sid = rec.get("slot_id")
        if _text(sid):
            by_slot.setdefault(sid, []).append(rec)
    return by_slot


def evaluate_correlation(
    corr_path: Path,
    *,
    release_path: Path | None = None,
    evidence_dir: Path | None = None,
    allow_demo: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    results: list[dict[str, Any]] = []
    mode = "UNKNOWN"
    try:
        corr = _read(corr_path)
        _require(isinstance(corr, dict), "correlation file must be a JSON object")
        mode = corr.get("mode", "UNKNOWN")
        _require(mode in ("DEMO", "PROJECT"), "missing/invalid mode")
        _require(mode != "DEMO" or allow_demo, "demo inputs disallowed")
        _require(mode != "PROJECT" or not allow_demo, "--allow-demo is for DEMO only")
        _require(_approval(corr), "missing top-level correlation approval record")
        _require(_text(corr.get("plan_sha256")), "missing plan_sha256")

        release_rtl: str | None = None
        release_plan_hash: str | None = None
        if release_path is not None:
            rel = _read(release_path)
            _require(rel.get("mode") == mode, "mixed release/correlation modes")
            release_plan_hash = rel.get("plan_sha256")
            _require(
                corr.get("plan_sha256") == release_plan_hash,
                "correlation plan_sha256 mismatch with release",
            )
            release_rtl = rel.get("revisions", {}).get("rtl")

        evidence_by_slot: dict[str, list[dict[str, Any]]] | None = None
        if evidence_dir is not None:
            evidence_by_slot = _load_evidence_by_slot(evidence_dir)

        entries = corr.get("correlations")
        _require(isinstance(entries, list) and bool(entries), "empty correlations inventory")
        seen_ids: set[str] = set()
        for entry in entries:
            cid = entry.get("id")
            _require(_text(cid) and cid not in seen_ids, f"missing/duplicate correlation ID: {cid}")
            seen_ids.add(cid)
            _require(_approval(entry), f"unreviewed correlation entry: {cid}")
            ref_plat = entry.get("reference_platform")
            mod_plat = entry.get("model_platform")
            _require(ref_plat in ALLOWED_PLATFORMS, f"{cid}: invalid reference_platform {ref_plat!r}")
            _require(mod_plat in ALLOWED_PLATFORMS, f"{cid}: invalid model_platform {mod_plat!r}")
            _require(ref_plat != mod_plat, f"{cid}: reference_platform and model_platform must differ")
            _require(
                _text(entry.get("workload"))
                and _text(entry.get("reference_revision"))
                and _text(entry.get("model_revision"))
                and _text(entry.get("owner")),
                f"incomplete correlation entry: {cid}",
            )
            max_err = entry.get("max_error_pct")
            _require(_num(max_err) and max_err >= 0, f"{cid}: invalid max_error_pct")
            metrics = entry.get("metrics")
            _require(isinstance(metrics, list) and bool(metrics), f"{cid}: empty metrics")

            status = "PASS"
            reasons: list[str] = []

            if release_rtl is not None and ref_plat == "RTL" and entry["reference_revision"] != release_rtl:
                status = "STALE"
                reasons.append(
                    f"reference RTL revision {entry['reference_revision']!r} != release RTL {release_rtl!r}"
                )

            # Resolve trusted reference metrics from evidence snapshot when provided
            trusted_ref_metrics: dict[str, Any] | None = None
            if evidence_by_slot is not None and _text(entry.get("reference_slot_id")):
                sid = entry["reference_slot_id"]
                candidates = evidence_by_slot.get(sid, [])
                matched = [
                    r
                    for r in candidates
                    if r.get("mode") == mode
                    and r.get("plan_sha256") == corr["plan_sha256"]
                    and (
                        ref_plat != "RTL"
                        or r.get("revisions", {}).get("rtl") == entry["reference_revision"]
                    )
                ]
                if not matched:
                    if status == "PASS":
                        status = "INVALID"
                    reasons.append(f"no matching trusted evidence record for reference_slot_id {sid!r}")
                elif len(matched) > 1:
                    if status == "PASS":
                        status = "INVALID"
                    reasons.append(f"duplicate evidence records for reference_slot_id {sid!r}")
                elif matched[0].get("execution_status") != "COMPLETED" or matched[0].get("exit_code") != 0:
                    if status == "PASS":
                        status = "INVALID"
                    reasons.append(f"reference_slot_id {sid!r} did not complete cleanly")
                else:
                    trusted_ref_metrics = matched[0].get("metrics") or {}

            metric_rows: list[dict[str, Any]] = []
            for m in metrics:
                m_name = m.get("metric")
                m_unit = m.get("unit")
                _require(_text(m_name) and _text(m_unit), f"{cid}: invalid metric name/unit")
                mod_val = m.get("model_value")
                _require(_num(mod_val), f"{cid}: non-numeric model_value for {m_name}")

                if trusted_ref_metrics is not None:
                    tr = trusted_ref_metrics.get(m_name)
                    if not isinstance(tr, dict) or tr.get("unit") != m_unit or not _num(tr.get("value")):
                        if status == "PASS":
                            status = "INVALID"
                        reasons.append(f"trusted evidence missing metric {m_name!r} ({m_unit})")
                        continue
                    ref_val = float(tr["value"])
                else:
                    ref_val = m.get("reference_value")
                    _require(_num(ref_val), f"{cid}: non-numeric reference_value for {m_name}")
                    ref_val = float(ref_val)

                mod_f = float(mod_val)
                if ref_val == 0:
                    err_pct = 0.0 if mod_f == 0 else 100.0
                    bias_pct = 0.0 if mod_f == 0 else (100.0 if mod_f > 0 else -100.0)
                else:
                    bias_pct = ((mod_f - ref_val) / abs(ref_val)) * 100.0
                    err_pct = abs(bias_pct)

                within = err_pct <= float(max_err)
                if not within and status == "PASS":
                    status = "FAIL"
                if not within:
                    reasons.append(
                        f"{m_name}: {mod_plat}={mod_f} {m_unit} vs {ref_plat}={ref_val} {m_unit} "
                        f"(error {err_pct:.2f}% > {float(max_err):.2f}%)"
                    )
                metric_rows.append(
                    {
                        "metric": m_name,
                        "unit": m_unit,
                        "reference_value": ref_val,
                        "model_value": mod_f,
                        "bias_pct": round(bias_pct, 4),
                        "error_pct": round(err_pct, 4),
                        "max_error_pct": float(max_err),
                        "within_bound": within,
                    }
                )

            results.append(
                {
                    "id": cid,
                    "workload": entry["workload"],
                    "reference_platform": ref_plat,
                    "model_platform": mod_plat,
                    "owner": entry["owner"],
                    "status": status,
                    "metrics": metric_rows,
                    "reasons": reasons,
                }
            )
    except (ValueError, KeyError, TypeError, OSError) as exc:
        errors.append(str(exc))

    counts = {
        s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "INVALID", "STALE")
    }
    ok = not errors and bool(results) and counts["PASS"] == len(results)
    return {
        "ok": ok,
        "mode": mode,
        "correlation_gate": "PASS" if ok else "BLOCKED",
        "counts": counts,
        "errors": errors,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--correlation", required=True, type=Path)
    p.add_argument("--release", type=Path, default=None, help="optional release.json to verify RTL & plan revisions")
    p.add_argument("--evidence", type=Path, default=None, help="optional trusted evidence dir to pull reference values directly")
    p.add_argument("--allow-demo", action="store_true")
    a = p.parse_args(argv)
    report = evaluate_correlation(
        a.correlation,
        release_path=a.release,
        evidence_dir=a.evidence,
        allow_demo=a.allow_demo,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
